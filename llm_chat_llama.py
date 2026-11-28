"""
[LLM Chat] Python <-> Ollama(Llama) 터미널 대화 프로그램 (툴 콜링 포함)

역할:
  - 흐름:  터미널 질문 입력 -> Ollama(Llama, 툴 콜링) -> 답변을 생성되는 즉시 터미널에 스트리밍 출력

툴: my_tools.py 의 `tools` (현재 시간 / 계산기 / 레이다·스마트팜 파라미터 조회·변경·복원)

종료: exit / quit / stop 입력, 또는 Ctrl+C / Ctrl+D

Ollama 서버 쪽 조건 (Llama 3.1 예시):
  ollama pull llama3.1:8b
  ollama serve   (원격 접속이면 OLLAMA_HOST=0.0.0.0 으로 실행)
  툴 콜링을 지원하는 모델이어야 한다. OpenAI 호환 API 는 /v1 경로로 제공된다.

설정 (환경변수):
  - LLM_BASE_URL, LLM_API_KEY, LLM_MODEL
  - 예전 VLLM_BASE_URL, VLLM_API_KEY, VLLM_MODEL 도 값이 있으면 대체용으로 읽는다.
"""

import os
import sys

from langchain_core.messages import (
    AIMessageChunk,
    BaseMessage,
    HumanMessage,
    SystemMessage,
    ToolMessage,
)
from langchain_openai import ChatOpenAI

from my_tools import tools

# ---------------------------------------------------------------------
# 설정값
# ---------------------------------------------------------------------
LLM_BASE_URL = os.environ.get("LLM_BASE_URL") or os.environ.get("VLLM_BASE_URL", "http://localhost:11434/v1")
LLM_API_KEY = os.environ.get("LLM_API_KEY") or os.environ.get("VLLM_API_KEY", "ollama")
DEFAULT_MODEL = "hf.co/unsloth/gemma-4-E2B-it-GGUF:UD-Q4_K_XL"
LLM_MODEL = os.environ.get("LLM_MODEL") or os.environ.get("VLLM_MODEL", DEFAULT_MODEL)

EXIT_COMMANDS = {"exit", "quit", "stop"}

MAX_TOOL_ROUNDS = 5      # 질문 하나당 툴 호출 반복 최대 횟수
MAX_HISTORY_TURNS = 10   # 기억할 대화 턴 수 (질문 1개 = 1턴). 넘으면 오래된 턴부터 삭제

SYSTEM_PROMPT = (
    "당신은 친절한 한국어 어시스턴트입니다. "
    "현재 시간, 계산, 레이다·스마트팜 파라미터 조회·변경이 필요하면 추측하지 말고 반드시 제공된 툴을 사용해서 답하세요. "
    "스마트팜 파라미터는 set_farm_param 으로 바꾸고, 여러 개를 바꾸면 각각 호출하세요. "
    "스마트팜 센서값, 장치 명령, 승인 대기는 get_farm_status 로 확인하세요. "
    "관수·분무 승인과 거절은 관리자의 텔레그램 버튼에서 처리합니다. "
    "장치 명령과 실제 장치 작동을 구분해 답하세요. "
    "툴이 오류를 반환하면 오류 내용을 참고해 인자를 고쳐서 다시 호출하거나, 사용자에게 사유를 알려 주세요. "
    "툴 결과에 없는 값은 지어내지 마세요."
)

tool_registry = {t.name: t for t in tools}

llm = ChatOpenAI(
    base_url=LLM_BASE_URL,
    api_key=LLM_API_KEY,  # type: ignore[arg-type]
    model=LLM_MODEL,
    temperature=0.2,
    max_tokens=1024,
    reasoning_effort="none" if LLM_MODEL == DEFAULT_MODEL else None,
)
llm_with_tools = llm.bind_tools(tools)

history: list[BaseMessage] = [SystemMessage(content=SYSTEM_PROMPT)]


# ---------------------------------------------------------------------
# 대화 기록 / 청크 도우미
# ---------------------------------------------------------------------
def trim_history() -> None:
    """새 질문을 넣기 전에 호출. 최근 (MAX_HISTORY_TURNS - 1) 턴만 남기고 오래된 턴을 지운다.

    턴 경계(HumanMessage)에서만 자르므로 AI 툴 호출과 ToolMessage 짝이 깨지지 않는다.
    """
    keep = max(MAX_HISTORY_TURNS - 1, 1)
    human_idx = [i for i, m in enumerate(history) if isinstance(m, HumanMessage)]
    if len(human_idx) > keep:
        del history[1 : human_idx[-keep]]  # history[0] 은 시스템 프롬프트라 유지


def run_tool(name: str, args: dict) -> str:
    """툴 실행. 어떤 예외가 나도 오류 문자열로 바꿔 돌려줘서 프로그램이 죽지 않게 한다."""
    tool = tool_registry.get(name)
    if tool is None:
        return f"오류: '{name}' 라는 툴은 없습니다. 사용 가능한 툴: {', '.join(tool_registry)}"
    try:
        return str(tool.invoke(args))
    except Exception as e:  # noqa: BLE001
        return f"오류: 툴 '{name}' 실행 중 예외 발생 ({type(e).__name__}: {e})"


# ---------------------------------------------------------------------
# 질문 하나 처리
# ---------------------------------------------------------------------
def answer(user_input: str) -> None:
    """질문 1건을 처리한다. 툴 호출이 필요하면 최대 MAX_TOOL_ROUNDS 번 반복한다.

    - 답변은 생성되는 즉시 터미널에 출력한다.
    - 도중에 실패하면 질문 전 상태로 history 를 통째로 되돌린다.
    """
    trim_history()
    mark = len(history)
    history.append(HumanMessage(content=user_input))

    try:
        for round_no in range(1, MAX_TOOL_ROUNDS + 1):
            full: AIMessageChunk | None = None
            printed_any = False

            for chunk in llm_with_tools.stream(history):
                full = chunk if full is None else full + chunk
                text = chunk.text
                if text:
                    if not printed_any:
                        print("[답변] ", end="", flush=True)
                        printed_any = True
                    print(text, end="", flush=True)
            if printed_any:
                print()

            if full is None:
                raise RuntimeError("LLM 으로부터 응답을 받지 못했습니다.")

            for bad in full.invalid_tool_calls:
                print(f"[경고] 툴 인자 파싱 실패: {bad.get('name')} / {bad.get('args')}")

            history.append(full)

            if not full.tool_calls:
                return  # 툴 호출 없음 -> 최종 답변 완료

            for call in full.tool_calls:
                print(f"[툴 호출 {round_no}] {call['name']}({call['args']})")
                result = run_tool(call["name"], call["args"])
                print(f"[툴 결과] {result}")
                history.append(ToolMessage(content=result, tool_call_id=call["id"]))

        print(f"[경고] 툴 호출이 {MAX_TOOL_ROUNDS}회를 넘어 중단했습니다.")

    except KeyboardInterrupt:
        del history[mark:]
        print("\n[중단] 이번 질문을 취소했습니다.")
    except Exception as e:  # noqa: BLE001
        del history[mark:]
        print(f"\n[오류] LLM 호출 실패: {type(e).__name__}: {e}")


# ---------------------------------------------------------------------
# 메인 루프
# ---------------------------------------------------------------------
def main() -> None:
    print(f"[시작] 모델: {LLM_MODEL} / 서버: {LLM_BASE_URL}")
    print(f"[안내] 종료: {' / '.join(sorted(EXIT_COMMANDS))} 입력 또는 Ctrl+C")

    while True:
        try:
            user_input = input("\n[질문] ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            break

        if not user_input:
            continue
        if user_input.lower() in EXIT_COMMANDS:
            break

        answer(user_input)

    print("프로그램을 종료합니다.")


if __name__ == "__main__":
    sys.exit(main())
