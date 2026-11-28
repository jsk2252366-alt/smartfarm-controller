"""반자동 스마트팜 제어기. 센서와 장치 연동 규약은 SMARTFARM.md 참조."""

import argparse
import json
import math
import os
import secrets
import sys
import tempfile
import time
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

from smartfarm_config import params_path, read_operating_params
from smartfarm_telegram import Telegram


DEVICES = ("vent_fan", "irrigation_pump", "cooling_mist")
LABELS = {"vent_fan": "환기 팬", "irrigation_pump": "관수 펌프", "cooling_mist": "냉각 분무"}
TICK_SECONDS = 2
COMMAND_LEASE = 8
KST = timezone(timedelta(hours=9))
CONDITION_LABELS = {
    "high_climate": "환기 기준 도달", "critical_climate": "긴급 온습도", "leak": "누수",
    "tank_low": "물탱크 수위 부족", "water_sensors": "수위·누수 센서 확인", "soil_sensor": "토양 센서 확인",
    "sensor_error": "온습도 데이터 확인", "config_error": "운전 설정 확인",
}


def runtime_path() -> Path:
    return Path(os.environ.get("SMARTFARM_RUNTIME_DIR", Path(__file__).with_name("smartfarm_runtime")))


def read_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def write_json(path: Path, value: dict) -> None:
    fd, temporary = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(value, stream, ensure_ascii=False, indent=2)
            stream.write("\n")
        for attempt in range(4):
            try:
                os.replace(temporary, path)
                break
            except PermissionError:
                if attempt == 3:
                    raise
                time.sleep(0.02)
    finally:
        Path(temporary).unlink(missing_ok=True)


@contextmanager
def exclusive_controller(directory: Path):
    """한 런타임 폴더에 제어기 하나만 쓴다. 프로세스 종료 시 OS가 잠금을 해제한다."""
    with (directory / "controller.lock").open("a+b") as lock:
        try:
            if os.name == "nt":
                import msvcrt

                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise RuntimeError("이 런타임 폴더에 다른 제어기가 실행 중이거나 잠금을 열 수 없습니다.") from exc
        yield


def sensor_number(value, minimum: float, maximum: float) -> float | None:
    if type(value) in (int, float) and minimum <= value <= maximum:
        return float(value)
    return None


@dataclass(frozen=True)
class Sample:
    sampled_at: float
    temperature: float
    humidity: float
    soil_moisture: float | None
    tank_level: float | None
    leak_detected: bool | None

    @classmethod
    def read(cls, path: Path, now: float, max_age: int):
        raw = read_json(path)
        if not isinstance(raw, dict):
            raise ValueError("센서 데이터는 JSON 객체여야 합니다.")
        stamp = sensor_number(raw.get("sampled_at"), now - max_age, now + 2)
        if stamp is None:
            raise ValueError("센서 측정 시각이 없거나 유효 시간을 벗어났습니다.")
        temperature = sensor_number(raw.get("temperature"), -40, 85)
        humidity = sensor_number(raw.get("humidity"), 0, 100)
        if temperature is None or humidity is None:
            raise ValueError("온도 또는 습도 센서 값이 유효하지 않습니다.")
        leak = raw.get("leak_detected")
        return cls(
            stamp, temperature, humidity,
            sensor_number(raw.get("soil_moisture"), 0, 100),
            sensor_number(raw.get("tank_level"), 0, 100),
            leak if type(leak) is bool else None,
        )

    def climate(self) -> str:
        return f"온도 {self.temperature:g} °C / 상대습도 {self.humidity:g}%"


@dataclass(frozen=True)
class Approval:
    id: str
    device: str
    duration: int
    expires_at: float


@dataclass(frozen=True)
class WaterRun:
    device: str
    ends_at: float


def read_cooldown(path: Path) -> float:
    try:
        value = read_json(path)
    except FileNotFoundError:
        return 0
    until = value.get("until") if isinstance(value, dict) else None
    if type(until) not in (int, float) or not 0 <= until <= 1e12:
        raise ValueError("관수·분무 대기 시간 기록이 잘못되었습니다.")
    return float(until)


class Controller:
    def __init__(self, directory, config_path, *, publish=False, notify=None):
        self.directory = directory
        self.config_path = config_path
        self.publish = publish
        self.notify = notify
        self.conditions = set()
        self.fan = False
        self.pending = None
        self.water = None
        self.cooldown_path = directory / "water_cooldown.json"
        self.water_ready_at = read_cooldown(self.cooldown_path) if publish else 0
        self.request_after = {}
        self.snapshot = {}

    def event(self, now, kind, message, *, phone=False, approval=None):
        entry = {"at": now, "event": kind, "message": message}
        if approval:
            entry["approval"] = asdict(approval)
        with (self.directory / "events.jsonl").open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(entry, ensure_ascii=False) + "\n")
        print(f"[{kind}] {message}", flush=True)
        if phone and self.notify:
            prefix = "" if self.publish else "[시험] "
            self.notify(prefix + message, approval)

    def condition(self, now, kind, active, message, *, phone=True):
        if active and kind not in self.conditions:
            self.conditions.add(kind)
            self.event(now, kind, message, phone=phone)
        elif not active and kind in self.conditions:
            self.conditions.remove(kind)
            self.event(now, f"{kind}_cleared", f"상황 해제 · {message}", phone=True)

    def evaluate_climate(self, now, sample, config):
        if sample is None:
            return False, False
        temp = config["Target_Temp"]
        humidity = config["Target_Humidity"]
        temp_offset = config["Fan_Temp_Offset"]
        humidity_offset = config["Fan_Humidity_Offset"]
        # 팬을 끄는 기준은 켜는 기준보다 낮게 잡아 스위칭 반복을 줄인다.
        factor = 0.5 if self.fan else 1.0
        warm = sample.temperature >= temp + temp_offset * factor
        humid = sample.humidity >= humidity + humidity_offset * factor
        critical_hot = sample.temperature >= temp + config["Critical_Temp_Offset"]
        critical_humid = sample.humidity >= config["Critical_Humidity"]
        self.condition(
            now, "high_climate", warm or humid, f"환기 기준 · {sample.climate()}",
            phone=config["Farm_Mode"] == 0,
        )
        self.condition(
            now, "critical_climate", critical_hot or critical_humid,
            f"긴급 온습도 기준 · {sample.climate()}",
        )
        return warm or humid, critical_hot

    def water_options(self, now, sample, config, critical_hot):
        if sample is None:
            return {}
        leak = sample.leak_detected is True
        unverified = sample.leak_detected is None or sample.tank_level is None
        tank_low = sample.tank_level is not None and sample.tank_level < config["Tank_Level_Min"]
        if sample.leak_detected is not None:
            self.condition(now, "leak", leak, "누수가 감지되었습니다." if leak else "누수 감지 해제")
        self.condition(
            now, "water_sensors", unverified,
            "누수 또는 수위 센서 확인이 필요합니다." if unverified else "수위·누수 센서 정상",
        )
        if sample.tank_level is not None:
            self.condition(now, "tank_low", tank_low, f"물탱크 수위 {sample.tank_level:g}%")
        self.condition(
            now, "soil_sensor", sample.soil_moisture is None,
            "토양 수분 센서 확인이 필요합니다." if sample.soil_moisture is None else "토양 수분 센서 정상",
        )
        if leak or unverified or tank_low or config["Farm_Mode"] != 2:
            return {}
        options = {}
        if (
            config["Mist_Enabled"] and critical_hot
            and sample.humidity <= config["Mist_Humidity_Max"]
            and sample.humidity < config["Critical_Humidity"]
        ):
            options["cooling_mist"] = (config["Mist_Duration"], sample.climate())
        if sample.soil_moisture is not None and sample.soil_moisture < config["Soil_Moisture_Min"]:
            options["irrigation_pump"] = (
                config["Irrigation_Duration"], f"토양 수분 {sample.soil_moisture:g}%",
            )
        return options

    def handle_water(self, now, options, config, decisions):
        if self.water and (now >= self.water.ends_at or self.water.device not in options):
            action = "시간 종료" if now >= self.water.ends_at else "센서·운전 조건이 바뀌어 중단"
            self.event(now, "water_stopped", f"{LABELS[self.water.device]} · {action}", phone=True)
            self.water = None

        if self.pending:
            request = self.pending
            duration, _ = options.get(request.device, (0, ""))
            if now >= request.expires_at:
                self.pending = None
                self.request_after[request.device] = now + config["Water_Cooldown"]
                self.event(now, "approval_expired", f"{LABELS[request.device]} 승인 만료", phone=True)
            elif duration != request.duration or now < self.water_ready_at:
                self.pending = None
                self.event(now, "approval_cancelled", f"{LABELS[request.device]} 승인 요청 취소 · 조건 변경", phone=True)

        for decision in decisions:
            request = self.pending
            if not request or decision.request_id != request.id:
                decision.reply("이미 처리되었거나 만료된 요청입니다.")
                continue
            self.pending = None
            label = LABELS[request.device]
            if decision.approve:
                ends_at = now + request.duration
                self.water_ready_at = ends_at + config["Water_Cooldown"]
                if self.publish:
                    write_json(self.cooldown_path, {"until": self.water_ready_at})
                self.water = WaterRun(request.device, ends_at)
                self.event(now, "approval_accepted", f"승인 확인 · {label} {request.duration}초 제어 요청", phone=True)
                decision.reply("승인했습니다. 장치 제어 요청을 반영합니다.")
            else:
                self.request_after[request.device] = now + config["Water_Cooldown"]
                self.event(now, "approval_declined", f"{label} 승인 거절", phone=True)
                decision.reply("거절했습니다.")

        if self.pending or self.water or now < self.water_ready_at:
            return
        for device, (duration, reason) in options.items():
            if now >= self.request_after.get(device, 0):
                timeout = config["Approval_Timeout"]
                self.pending = Approval(secrets.token_hex(8), device, duration, now + timeout)
                message = f"승인 요청 · {LABELS[device]} {duration}초\n{reason}\n{timeout}초 안에 응답해 주세요."
                self.event(now, "approval_requested", message, phone=True, approval=self.pending)
                break

    def tick(self, now, decisions=()):
        config = None
        sample = None
        config_error = None
        sensor_error = None
        try:
            config = read_operating_params(self.config_path)
        except (OSError, ValueError) as exc:
            config_error = str(exc)
        self.condition(now, "config_error", config is None, config_error or "운전 설정 정상")
        if config is not None:
            try:
                sample = Sample.read(self.directory / "sensors.json", now, config["Sensor_Max_Age"])
            except FileNotFoundError:
                sensor_error = "센서 파일을 기다리고 있습니다."
            except (OSError, ValueError) as exc:
                sensor_error = str(exc)
            self.condition(now, "sensor_error", sample is None, sensor_error or "온습도 센서 정상")

        want_fan, critical_hot = self.evaluate_climate(now, sample, config)
        fan = want_fan and config["Farm_Mode"] in (1, 2)
        if fan != self.fan:
            self.fan = fan
            state = "켜기" if fan else "끄기"
            self.event(now, "fan_command", f"자동 환기 팬 {state} 명령 · {sample.climate() if sample else '센서·설정 확인'}", phone=True)

        options = self.water_options(now, sample, config, critical_hot)
        # 설정이 깨졌다면 실행 중인 물 장치와 승인 요청을 먼저 철회한다.
        self.handle_water(now, options, config or {"Water_Cooldown": 600}, decisions)
        self.record(now, config, sample, config_error or sensor_error)

    def record(self, now, config, sample, error, *, running=True):
        deadlines = {device: None for device in DEVICES}
        if running and self.fan:
            deadlines["vent_fan"] = now + COMMAND_LEASE
        if running and self.water:
            deadlines[self.water.device] = min(now + COMMAND_LEASE, self.water.ends_at)
        if self.publish:
            write_json(self.directory / "commands.json", {"issued_at": now, "on_until": deadlines})
        self.snapshot = {
            "running": running, "updated_at": now, "publish_commands": self.publish,
            "phone_configured": self.notify is not None,
            "mode": config["Farm_Mode"] if config is not None else None,
            "sample": asdict(sample) if sample else None,
            "active_conditions": sorted(self.conditions), "error": error,
            "commanded_on": [device for device, until in deadlines.items() if until is not None],
            "pending_approval": asdict(self.pending) if running and self.pending else None,
        }
        write_json(self.directory / "status.json", self.snapshot)


def format_status(status: dict) -> str:
    lines = []
    updated = datetime.fromtimestamp(status["updated_at"], KST).isoformat(timespec="seconds")
    if not status["running"] or time.time() - status["updated_at"] > COMMAND_LEASE:
        lines.append("제어기가 정지했거나 상태 갱신이 끊겼습니다. 마지막 기록입니다.")
    kind = "장치 명령 발행" if status["publish_commands"] else "시험 운전"
    phone = "설정됨" if status["phone_configured"] else "미설정"
    lines.append(f"{updated} · {kind} · 모드 {status['mode']} · 휴대폰 알림 {phone}")
    if conditions := status["active_conditions"]:
        lines.append("감지 상태 · " + ", ".join(CONDITION_LABELS.get(name, name) for name in conditions))
    if status["error"]:
        lines.append(status["error"])
    if data := status["sample"]:
        sample = Sample(**data)
        soil = f"{sample.soil_moisture:g}%" if sample.soil_moisture is not None else "미확인"
        tank = f"{sample.tank_level:g}%" if sample.tank_level is not None else "미확인"
        leak = {True: "감지", False: "정상", None: "미확인"}[sample.leak_detected]
        lines.append(f"{sample.climate()} / 토양 수분 {soil} / 수위 {tank} / 누수 {leak}")
    devices = ", ".join(LABELS[name] for name in status["commanded_on"]) or "없음"
    lines.append(f"켜기 명령 · {devices}")
    if pending := status["pending_approval"]:
        remaining = max(0, math.ceil(pending["expires_at"] - time.time()))
        lines.append(f"승인 대기 · {LABELS[pending['device']]} {pending['duration']}초 (남은 {remaining}초)")
    return "\n".join(lines)


def read_status(directory: Path) -> str:
    try:
        return format_status(read_json(directory / "status.json"))
    except FileNotFoundError:
        return "스마트팜 상태 기록이 없습니다. python smartfarm.py run 으로 제어기를 시작하세요."
    except (OSError, ValueError, KeyError, TypeError, OverflowError) as exc:
        return f"스마트팜 상태 읽기 실패 · {exc}"


def get_farm_status() -> str:
    return read_status(runtime_path())


def run(directory, publish):
    directory.mkdir(parents=True, exist_ok=True)
    with exclusive_controller(directory):
        bot = Telegram.from_environment(lambda: read_status(directory))
        controller = Controller(directory, params_path(), publish=publish, notify=bot.notify if bot else None)
        if bot:
            bot.start()
        print("스마트팜 시작 · " + ("장치 명령 발행" if publish else "시험 운전"), flush=True)
        if not bot:
            print("휴대폰 알림 미설정 · 이벤트와 승인 요청은 로컬 기록에서 확인할 수 있습니다.", flush=True)
        try:
            while True:
                started = time.monotonic()
                controller.tick(time.time(), bot.get_decisions() if bot else ())
                time.sleep(max(0, TICK_SECONDS - (time.monotonic() - started)))
        except KeyboardInterrupt:
            pass
        finally:
            if bot:
                bot.stop()
            controller.record(time.time(), None, None, "제어기 종료", running=False)


def demo():
    from smartfarm_telegram import Decision

    with tempfile.TemporaryDirectory(prefix="smartfarm-demo-") as temporary:
        directory = Path(temporary)
        config_path = directory / "params.json"
        config = read_operating_params(params_path())
        config.update(Farm_Mode=2, Mist_Enabled=0)
        write_json(config_path, config)
        controller = Controller(directory, config_path, notify=lambda message, _: print("[휴대폰 예시]", message))
        now = time.time()
        sensor = {
            "sampled_at": now, "temperature": config["Target_Temp"] + config["Fan_Temp_Offset"] + 0.1,
            "humidity": max(config["Target_Humidity"], config["Target_Humidity"] + config["Fan_Humidity_Offset"]),
            "soil_moisture": config["Soil_Moisture_Min"] - 1, "tank_level": 100, "leak_detected": False,
        }
        write_json(directory / "sensors.json", sensor)
        controller.tick(now)
        print("\n" + format_status(controller.snapshot) + "\n")
        simulated_approval = Decision(controller.pending.id, True, lambda message: print("[버튼 응답 예시]", message))
        controller.tick(now + 1, [simulated_approval])
        print("\n" + format_status(controller.snapshot) + "\n")
        sensor.update(sampled_at=now + 2, leak_detected=True)
        write_json(directory / "sensors.json", sensor)
        controller.tick(now + 2)
        print("\n" + format_status(controller.snapshot))


def main() -> int:
    parser = argparse.ArgumentParser(description="반자동 스마트팜 제어기")
    parser.add_argument("--runtime-dir", type=Path, default=runtime_path())
    commands = parser.add_subparsers(dest="command", required=True)
    run_parser = commands.add_parser("run", help="센서를 계속 감시합니다.")
    run_parser.add_argument("--publish-commands", action="store_true", help="릴레이 연동용 commands.json을 발행합니다.")
    commands.add_parser("status", help="최근 센서·제어·승인 상태를 표시합니다.")
    commands.add_parser("demo", help="자동 환기, 관수 승인, 누수 시 중단을 모의 실행합니다.")
    args = parser.parse_args()
    try:
        if args.command == "run":
            run(args.runtime_dir, args.publish_commands)
        elif args.command == "status":
            print(read_status(args.runtime_dir))
        else:
            demo()
    except (OSError, RuntimeError, ValueError) as exc:
        print(f"스마트팜 오류 · {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
