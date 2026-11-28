"""스마트팜 설정 정의와 운전용 설정 검증."""

import json
import os
from pathlib import Path


DEFAULT_PARAMS_PATH = Path(__file__).with_name("smartfarm_params.json")


def params_path() -> Path:
    return Path(os.environ.get("SMARTFARM_PARAMS_PATH", DEFAULT_PARAMS_PATH))


def coerce_param(spec: dict, value) -> int | float | None:
    """입력값을 정식 값(int/float)으로 변환. 허용되지 않는 값이면 None."""
    if isinstance(value, str):
        s = value.strip().lower()
        if spec.get("bool") and s in ("true", "false"):
            value = int(s == "true")
        else:
            try:
                value = float(s)
            except ValueError:
                return None
    if isinstance(value, bool):
        value = int(value)
    if not isinstance(value, (int, float)):
        return None

    if "options" in spec:
        if isinstance(value, float):
            if not value.is_integer():
                return None
            value = int(value)
        value = spec.get("aliases", {}).get(value, value)
        return int(value) if value in spec["options"] else None

    if not spec["min"] <= value <= spec["max"]:  # NaN / inf 도 여기서 걸러진다
        return None
    if spec.get("type", float) is int:
        if isinstance(value, float):
            if not value.is_integer():
                return None
            value = int(value)
        return value
    return float(value)



_ON_OFF = {0: "끔", 1: "켬"}
FARM_SCHEMA: dict[str, dict] = {
    # --- 제어 모드 ---
    "Farm_Mode": {
        "desc": "제어기 운전 모드",
        "options": {0: "수동·모니터링", 1: "자동 환기", 2: "자동 환기와 물 사용 승인"},
        "default": 0,
    },
    # --- 환경 목표값 ---
    "Target_Temp": {
        "desc": "목표 온도", "min": 15, "max": 35, "unit": "°C", "type": float, "default": 24.0,
    },
    "Target_Humidity": {
        "desc": "목표 상대습도", "min": 40, "max": 90, "unit": "%", "type": float, "default": 65.0,
    },
    "CO2_Target": {
        "desc": "목표 CO2 농도", "min": 400, "max": 1500, "unit": "ppm", "type": int, "default": 800,
    },
    "Soil_Moisture_Min": {
        "desc": "토양 수분 하한 (이 값보다 낮으면 관수 승인 요청)",
        "min": 10, "max": 80, "unit": "%", "type": float, "default": 40.0,
    },
    # --- 조명 / 관수 설정 ---
    "LED_Brightness": {
        "desc": "생장 LED 밝기", "min": 0, "max": 100, "unit": "%", "type": int, "default": 70,
    },
    "LED_Light_Hours": {
        "desc": "하루 조명 시간", "min": 0, "max": 24, "unit": "시간", "type": int, "default": 14,
    },
    "Irrigation_Duration": {
        "desc": "1회 관수 시간", "min": 10, "max": 600, "unit": "초", "type": int, "default": 60,
    },
    # --- 반자동 제어 ---
    "Fan_Temp_Offset": {
        "desc": "목표 온도보다 이만큼 높아지면 환기", "min": 0.5, "max": 10, "unit": "°C", "default": 2.0,
    },
    "Fan_Humidity_Offset": {
        "desc": "목표 상대습도보다 이만큼 높아지면 환기", "min": 1, "max": 20, "unit": "%p", "default": 5.0,
    },
    "Critical_Temp_Offset": {
        "desc": "목표 온도보다 이만큼 높아지면 긴급 알림", "min": 1, "max": 20, "unit": "°C", "default": 7.0,
    },
    "Critical_Humidity": {
        "desc": "긴급 고습 알림 기준", "min": 50, "max": 100, "unit": "%", "default": 90.0,
    },
    "Mist_Enabled": {
        "desc": "냉각 분무 승인 기능", "options": _ON_OFF, "default": 0, "bool": True,
    },
    "Mist_Humidity_Max": {
        "desc": "냉각 분무 허용 상대습도 상한", "min": 10, "max": 75, "unit": "%", "default": 55.0,
    },
    "Mist_Duration": {
        "desc": "1회 냉각 분무 시간", "min": 1, "max": 60, "unit": "초", "type": int, "default": 10,
    },
    "Tank_Level_Min": {
        "desc": "물 사용에 필요한 물탱크 수위", "min": 1, "max": 99, "unit": "%", "default": 20.0,
    },
    "Sensor_Max_Age": {
        "desc": "센서 데이터 유효 시간", "min": 5, "max": 300, "unit": "초", "type": int, "default": 30,
    },
    "Approval_Timeout": {
        "desc": "승인 요청 유효 시간", "min": 10, "max": 1800, "unit": "초", "type": int, "default": 180,
    },
    "Water_Cooldown": {
        "desc": "물 사용 종료 후 최소 대기 시간과 거절·만료 후 재요청 간격",
        "min": 30, "max": 86400, "unit": "초", "type": int, "default": 600,
    },
    # --- 기존 수동 장치 설정 ---
    "Vent_Fan": {"desc": "환기 팬 스위치", "options": _ON_OFF, "default": 0, "bool": True},
    "Irrigation_Pump": {"desc": "관수 펌프 스위치", "options": _ON_OFF, "default": 0, "bool": True},
    "Heater": {"desc": "히터 스위치", "options": _ON_OFF, "default": 0, "bool": True},
}


def validate_operating_limits(params: dict) -> None:
    if params["Critical_Temp_Offset"] <= params["Fan_Temp_Offset"]:
        raise ValueError("긴급 온도는 환기 시작 온도보다 높아야 합니다.")
    fan_humidity = params["Target_Humidity"] + params["Fan_Humidity_Offset"]
    if fan_humidity > 100:
        raise ValueError("환기 시작 습도는 100% 이하여야 합니다.")
    if params["Mist_Enabled"] and params["Mist_Humidity_Max"] >= fan_humidity:
        raise ValueError("분무 허용 습도는 고습 환기 기준보다 낮아야 합니다.")


def read_operating_params(path: Path) -> dict:
    raw = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(raw, dict):
        raise ValueError("스마트팜 설정은 JSON 객체여야 합니다.")
    params = {}
    for name, spec in FARM_SCHEMA.items():
        value = coerce_param(spec, raw.get(name, spec["default"]))
        if value is None:
            raise ValueError(f"{name} 설정값이 허용 범위를 벗어났습니다.")
        params[name] = value
    validate_operating_limits(params)
    return params
