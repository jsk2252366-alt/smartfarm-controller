import argparse
import json
import sys
from urllib.error import HTTPError
from urllib.request import ProxyHandler, Request, build_opener

from smartfarm import get_farm_status


OLLAMA_CHAT_URL = "http://127.0.0.1:11434/api/chat"
DEFAULT_MODEL = "hf.co/unsloth/gemma-4-E2B-it-GGUF:UD-Q4_K_XL"
LOCAL_HTTP = build_opener(ProxyHandler({}))


def stream_reply(model, messages):
    payload = {"model": model, "messages": messages, "stream": True, "think": False}
    request = Request(
        OLLAMA_CHAT_URL,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )

    parts = []
    with LOCAL_HTTP.open(request, timeout=300) as response:
        for line in response:
            if not line.strip():
                continue
            chunk = json.loads(line)
            if error := chunk.get("error"):
                raise RuntimeError(error)
            if content := chunk.get("message", {}).get("content"):
                print(content, end="", flush=True)
                parts.append(content)
            if chunk.get("done"):
                return "".join(parts)

    raise RuntimeError("Ollama 응답이 끝나기 전에 연결이 끊겼습니다.")


def main():
    parser = argparse.ArgumentParser(description="로컬 Ollama로 Gemma와 채팅합니다.")
    parser.add_argument("--model", default=DEFAULT_MODEL, help="Ollama에 등록된 모델 이름")
    args = parser.parse_args()
    history = []

    print(f"모델: {args.model}")
    print("/farm 농장 상태 · /clear 대화 초기화 · /exit 종료")

    try:
        while True:
            prompt = input("\n나> ").strip()
            if not prompt:
                continue
            if prompt == "/exit":
                return 0
            if prompt == "/farm":
                print(get_farm_status())
                continue
            if prompt == "/clear":
                history.clear()
                print("대화 기록을 지웠습니다.")
                continue

            user_message = {"role": "user", "content": prompt}
            print("Gemma> ", end="", flush=True)
            try:
                answer = stream_reply(args.model, [*history, user_message])
            except HTTPError as exc:
                detail = exc.read().decode("utf-8", errors="replace")
                print(f"\nOllama 오류 ({exc.code}): {detail}", file=sys.stderr)
                if exc.code == 404:
                    if args.model == DEFAULT_MODEL:
                        print(
                            'PowerShell에서 모델을 먼저 받으세요.\n'
                            '& "$env:LOCALAPPDATA\\Programs\\Ollama\\ollama.exe" '
                            f'pull "{DEFAULT_MODEL}"',
                            file=sys.stderr,
                        )
                    else:
                        print("Ollama에 등록된 모델 이름을 확인하세요.", file=sys.stderr)
                    return 1
            except OSError as exc:
                print(f"\nOllama 연결 오류: {exc}\nOllama 앱이 실행 중인지 확인하세요.", file=sys.stderr)
                return 1
            except (RuntimeError, ValueError) as exc:
                print(f"\n응답 오류: {exc}", file=sys.stderr)
            else:
                print()
                if answer:
                    history.extend([user_message, {"role": "assistant", "content": answer}])
                else:
                    print("Ollama가 빈 응답을 반환했습니다.")
    except (EOFError, KeyboardInterrupt):
        print("\n채팅을 종료합니다.")
        return 0


if __name__ == "__main__":
    sys.exit(main())
