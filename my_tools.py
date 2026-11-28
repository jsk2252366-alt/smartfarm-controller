"""
my_tools.py - LangChain 툴 모음 (현재 시간 / 계산기 / 레이다 파라미터 / 스마트팜 파라미터)

게이트웨이(llm_gateway_vllm.py)는 그대로 두고 `from my_tools import tools` 만 하면 된다.

툴 목록
  1. get_current_time     : 현재 날짜/시간 (기본 Asia/Seoul)
  2. calculate            : 안전한 수식 계산기 (eval 사용 안 함, AST 만 허용)
  3. get_radar_params     : 레이다 파라미터 조회
  4. set_radar_param      : 레이다 파라미터 변경 (JSON 파일에 즉시 저장)
  5. reset_radar_params   : 레이다 파라미터 기본값 복원
  6. get_farm_params      : 스마트팜 파라미터 조회
  7. set_farm_param       : 스마트팜 파라미터 변경 (JSON 파일에 즉시 저장)
  8. reset_farm_params    : 스마트팜 파라미터 기본값 복원
  9. get_farm_status      : 최근 센서값, 장치 명령, 운영자 승인 상태

설계 원칙
  - 파라미터 정의는 RADAR_SCHEMA / FARM_SCHEMA 한 곳에만 둔다. 검증 / 툴 설명 / 출력 문구가 전부
    여기서 자동 생성된다. -> 새 파라미터는 해당 SCHEMA 에 항목 하나만 추가하면 된다.
  - 새 파라미터 묶음(예: 드론)이 필요하면 ParamStore + _param_tools 로 같은 방식으로 추가한다.
  - JSON 파일에는 "이름: 값" 만 저장한다. 사람이 직접 편집해도 되며, 다음 호출 때 바로 반영된다.
  - 툴은 예외를 던지지 않고 오류 문자열을 돌려준다. (모델이 스스로 고쳐서 재시도할 수 있고,
    게이트웨이가 죽지 않는다)

환경변수
  - RADAR_PARAMS_PATH     : 레이다 JSON 경로 (기본: 이 파일과 같은 폴더의 radar_params.json)
  - SMARTFARM_PARAMS_PATH : 스마트팜 JSON 경로 (기본: 이 파일과 같은 폴더의 smartfarm_params.json)
"""

import ast
import json
import math
import operator
import os
import shutil
import tempfile
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Literal, Union
from zoneinfo import ZoneInfo

from langchain_core.tools import StructuredTool
from pydantic import Field, create_model

from smartfarm import get_farm_status
from smartfarm_config import FARM_SCHEMA, params_path, validate_operating_limits
from smartfarm_config import coerce_param as _coerce


# =====================================================================
# 1. 현재 시간
# =====================================================================
DEFAULT_TZ = "Asia/Seoul"
WEEKDAYS = "월화수목금토일"


def _get_tz(name: str):
    try:
        return ZoneInfo(name)
    except Exception:
        # Windows 등에서 tzdata 가 없을 때 한국 시간은 고정 오프셋으로 대체
        if name == DEFAULT_TZ:
            return timezone(timedelta(hours=9), "KST")
        raise ValueError(f"알 수 없는 시간대입니다: {name} (예: Asia/Seoul, UTC, America/New_York)")


def get_current_time(timezone_name: str = DEFAULT_TZ) -> str:
    try:
        tz = _get_tz(timezone_name)
    except ValueError as e:
        return f"오류: {e}"
    now = datetime.now(tz)
    return f"{now:%Y-%m-%d %H:%M:%S} ({WEEKDAYS[now.weekday()]}요일, {timezone_name})"


# =====================================================================
# 2. 계산기 (AST 기반 - eval 을 쓰지 않으므로 코드 실행 위험이 없다)
# =====================================================================
_BIN_OPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
}
_UNARY_OPS = {ast.UAdd: operator.pos, ast.USub: operator.neg}
_FUNCS = {
    name: getattr(math, name)
    for name in (
        "sqrt", "sin", "cos", "tan", "asin", "acos", "atan", "atan2",
        "log", "log10", "log2", "exp", "radians", "degrees", "hypot", "floor", "ceil",
    )
}
_FUNCS.update({"abs": abs, "round": round, "min": min, "max": max})
_CONSTS = {"pi": math.pi, "e": math.e}
_MAX_EXPR_LEN = 200
_MAX_EXPONENT = 1000  # 2**99999999 같은 입력으로 멈추는 것 방지


def _eval_node(node: ast.AST):
    if isinstance(node, ast.Expression):
        return _eval_node(node.body)
    if isinstance(node, ast.Constant):
        if isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
            return node.value
        raise ValueError("숫자만 사용할 수 있습니다")
    if isinstance(node, ast.Name):
        if node.id in _CONSTS:
            return _CONSTS[node.id]
        raise ValueError(f"알 수 없는 이름: {node.id}")
    if isinstance(node, ast.BinOp) and type(node.op) in _BIN_OPS:
        left, right = _eval_node(node.left), _eval_node(node.right)
        if isinstance(node.op, ast.Pow) and abs(right) > _MAX_EXPONENT:
            raise ValueError("지수가 너무 큽니다")
        return _BIN_OPS[type(node.op)](left, right)
    if isinstance(node, ast.UnaryOp) and type(node.op) in _UNARY_OPS:
        return _UNARY_OPS[type(node.op)](_eval_node(node.operand))
    if (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id in _FUNCS
        and not node.keywords
    ):
        return _FUNCS[node.func.id](*[_eval_node(a) for a in node.args])
    raise ValueError("지원하지 않는 식입니다")


def calculate(expression: str) -> str:
    expr = expression.strip().replace("^", "**")
    if not expr:
        return "오류: 수식이 비어 있습니다"
    if len(expr) > _MAX_EXPR_LEN:
        return "오류: 수식이 너무 깁니다"
    try:
        result = _eval_node(ast.parse(expr, mode="eval"))
        if isinstance(result, complex):
            raise ValueError("복소수 결과는 지원하지 않습니다")
    except ZeroDivisionError:
        return "오류: 0 으로 나눌 수 없습니다"
    except (ValueError, TypeError, OverflowError, SyntaxError) as e:
        return f"오류: {e}"
    if isinstance(result, float) and result.is_integer() and abs(result) < 1e15:
        result = int(result)
    return f"{expression.strip()} = {result if isinstance(result, int) else format(result, '.10g')}"


# =====================================================================
# 3. 파라미터 저장소 (JSON 으로 관리) - 레이다 / 스마트팜이 공통으로 사용
# =====================================================================
# SCHEMA 항목 형식 (둘 중 하나)
#   [선택지형]  options : 허용값 -> 의미 / aliases : (선택) 다른 표현 -> 정식 값 / bool : (선택) "true"/"false" 허용
#   [범위형]    min, max : 허용 범위 / unit : 단위 / type : int 또는 float (기본 float)
#   공통        desc : 설명 (모델이 보는 툴 설명에 들어간다) / default : 기본값


class ParamStore:
    """SCHEMA 하나와 JSON 파일 하나를 묶어서 조회 / 변경 / 복원을 처리한다."""

    def __init__(self, path: Path, schema: dict[str, dict], validate=None):
        self.path = Path(path)
        self.schema = schema
        self.validate = validate
        self.name_map = {name.lower(): name for name in schema}  # 대소문자 무시 매칭용
        self.lock = threading.RLock()

    # ---- 표시 ----
    def describe(self, name: str, value) -> str:
        spec = self.schema[name]
        if "options" in spec:
            return f"{value} ({spec['options'][value]})"
        return f"{value} {spec.get('unit', '')}".strip()

    def fmt(self, name: str, value) -> str:
        return f"{name} = {self.describe(name, value)}"

    def allowed_text(self, name: str) -> str:
        spec = self.schema[name]
        if "options" in spec:
            return ", ".join(f"{k}={v}" for k, v in spec["options"].items())
        return f"{spec['min']}~{spec['max']} {spec.get('unit', '')}".strip()

    def schema_text(self) -> str:
        """툴 description 에 넣을 파라미터 목록 (SCHEMA 에서 자동 생성)."""
        lines = []
        for n, s in self.schema.items():
            line = f"  - {n}: {s['desc']} / 허용값 {self.allowed_text(n)}"
            if "aliases" in s:
                line += f" (셀 개수 {', '.join(map(str, s['aliases']))} 로 말해도 됨)"
            lines.append(line)
        return "\n".join(lines)

    def _unknown(self, name: str) -> str:
        return f"오류: '{name}' 파라미터는 없습니다. 사용 가능: {', '.join(self.schema)}"

    # ---- 파일 입출력 ----
    def _save(self, params: dict) -> None:
        """임시 파일에 쓴 뒤 교체(atomic). 쓰는 도중 꺼져도 JSON 이 깨지지 않는다."""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=self.path.parent, suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(params, f, ensure_ascii=False, indent=2)
                f.write("\n")
            os.replace(tmp, self.path)
        except BaseException:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise

    def load(self) -> dict:
        """JSON 을 읽어 검증한다. 파일이 없거나 값이 잘못됐으면 기본값으로 채우고 파일도 고쳐 둔다."""
        raw: dict = {}
        need_save = not self.path.exists()
        if not need_save:
            try:
                loaded = json.loads(self.path.read_text(encoding="utf-8-sig"))
                raw = loaded if isinstance(loaded, dict) else {}
                need_save = not isinstance(loaded, dict)
            except (OSError, json.JSONDecodeError):
                # 깨진 파일은 .bak 으로 보존하고 새로 만든다 (사용자 편집 내용 보호)
                try:
                    shutil.copy2(self.path, self.path.with_suffix(".json.bak"))
                except OSError:
                    pass
                print(f"  [경고] {self.path.name} 읽기 실패 -> 기본값으로 복원 (원본은 .bak 에 보존)")
                need_save = True

        params: dict = {}
        for name, spec in self.schema.items():
            value = _coerce(spec, raw.get(name))
            if value is None:
                value = spec["default"]
                need_save = True
            params[name] = value
        if need_save:
            self._save(params)
        return params

    # ---- 툴 본체 ----
    def get(self, name: str = "all") -> str:
        key = name.strip().lower()
        with self.lock:
            params = self.load()
        if key in ("", "all"):
            return "\n".join(self.fmt(n, v) for n, v in params.items())
        if key not in self.name_map:
            return self._unknown(name)
        canon = self.name_map[key]
        return self.fmt(canon, params[canon])

    def set(self, name: str, value) -> str:
        key = str(name).strip().lower()
        if key not in self.name_map:
            return self._unknown(name)
        canon = self.name_map[key]
        new = _coerce(self.schema[canon], value)
        if new is None:
            return f"오류: {canon} 에 '{value}' 는 허용되지 않습니다. 허용값: {self.allowed_text(canon)}"
        with self.lock:
            params = self.load()
            old = params[canon]
            if old == new:
                return f"변경 없음: {self.fmt(canon, new)}"
            params[canon] = new
            if error := self._validation_error(params):
                return error
            self._save(params)
        return f"변경 완료: {canon}  {self.describe(canon, old)} -> {self.describe(canon, new)}"

    def reset(self, name: str = "all") -> str:
        key = name.strip().lower()
        if key not in ("", "all") and key not in self.name_map:
            return self._unknown(name)
        with self.lock:
            params = self.load()
            targets = list(self.schema) if key in ("", "all") else [self.name_map[key]]
            for n in targets:
                params[n] = self.schema[n]["default"]
            self._save(params)
        return "기본값으로 복원했습니다.\n" + "\n".join(self.fmt(n, params[n]) for n in targets)


# ---------------------------------------------------------------------
# 3-1. 레이다 파라미터
# ---------------------------------------------------------------------
RADAR_SCHEMA: dict[str, dict] = {
    "RSP_Plot": {
        "desc": "결과 표시 여부",
        "options": {0: "표시 안 함 (false)", 1: "표시 (true)"},
        "default": 0,
        "bool": True,
    },
    "PC_Window_Type": {
        "desc": "PC 윈도우 종류",
        "options": {0: "윈도윙 안 함", 1: "해밍 윈도우"},
        "default": 1,
    },
    "Beam_Mode": {
        "desc": "빔 포밍 모드",
        "options": {0: "DBF 안 함", 1: "ABF", 2: "ABF (autonomous)"},
        "default": 0,
    },
    "CTD_CFAR_Ref_Cell": {
        "desc": "CFAR 참조 셀(ref cell) 개수",
        "options": {1: "8 cell", 2: "12 cell", 3: "16 cell", 4: "32 cell"},
        "default": 2,
        "aliases": {8: 1, 12: 2, 16: 3, 32: 4},
    },
}
radar = ParamStore(
    os.environ.get("RADAR_PARAMS_PATH", Path(__file__).with_name("radar_params.json")),
    RADAR_SCHEMA,
)

# ---------------------------------------------------------------------
# 3-2. 스마트팜 파라미터
# ---------------------------------------------------------------------

farm = ParamStore(
    params_path(),
    FARM_SCHEMA,
    validate_operating_limits,
)


# =====================================================================
# 4. 툴 등록 (게이트웨이는 이 `tools` 리스트만 사용한다)
# =====================================================================
_COMMON = dict(handle_tool_error=True, handle_validation_error=True)


def _param_tools(store: ParamStore, subject: str, get_name: str, set_name: str, reset_name: str) -> list:
    """ParamStore 하나에 대한 조회 / 변경 / 복원 툴 3개를 만든다."""
    schema_text = store.schema_text()
    # 변경 툴의 인자 스키마: name 은 enum 으로 보이고, value 는 숫자/문자열 모두 받는다
    set_args = create_model(
        f"{set_name}_args",
        name=(Literal[tuple(store.schema)], Field(description=f"{subject} 파라미터 이름")),  # type: ignore[valid-type]
        value=(Union[int, float, str], Field(description="새 값 (숫자)")),
    )
    return [
        StructuredTool.from_function(
            func=store.get,
            name=get_name,
            description=(
                f"{subject} 파라미터의 현재 값을 조회한다. name 을 생략하거나 'all' 이면 전체를 보여준다.\n"
                "파라미터 목록:\n" + schema_text
            ),
            **_COMMON,
        ),
        StructuredTool.from_function(
            func=store.set,
            name=set_name,
            args_schema=set_args,
            description=(
                f"{subject} 파라미터 하나의 값을 변경하고 JSON 파일에 저장한다. 한 번에 하나만 변경하므로 "
                "여러 개를 바꿀 때는 각각 호출한다. 값은 숫자로 전달한다.\n"
                "파라미터 목록:\n" + schema_text
            ),
            **_COMMON,
        ),
        StructuredTool.from_function(
            func=store.reset,
            name=reset_name,
            description=f"{subject} 파라미터를 기본값으로 되돌린다. name 을 생략하거나 'all' 이면 전체를 복원한다.",
            **_COMMON,
        ),
    ]


tools = [
    StructuredTool.from_function(
        func=get_current_time,
        name="get_current_time",
        description="현재 날짜와 시간을 알려준다. timezone_name 은 IANA 이름이며 기본값은 Asia/Seoul.",
        **_COMMON,
    ),
    StructuredTool.from_function(
        func=calculate,
        name="calculate",
        description=(
            "수식을 정확히 계산한다. 사칙연산, ** 또는 ^ (거듭제곱), //, %, 괄호, "
            "sqrt/sin/cos/tan/log/log10/exp/abs/round/min/max 함수, pi/e 상수를 지원한다. "
            "sin/cos/tan 은 라디안 단위이며 각도는 radians(도) 로 변환해서 쓴다."
        ),
        **_COMMON,
    ),
    *_param_tools(radar, "레이다", "get_radar_params", "set_radar_param", "reset_radar_params"),
    *_param_tools(farm, "스마트팜", "get_farm_params", "set_farm_param", "reset_farm_params"),
    StructuredTool.from_function(
        func=get_farm_status,
        name="get_farm_status",
        description="제어기의 최근 센서값, 장치에 보낸 명령, 텔레그램 승인 대기를 조회한다.",
        **_COMMON,
    ),
]
