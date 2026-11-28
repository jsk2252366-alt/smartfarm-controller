# 스마트팜 실행과 장비 연결

## 처음 실행할 때

저장소 폴더에서 `python smartfarm.py demo`를 실행하면 팬 명령, 모의 관수 승인, 누수로 인한 급수 중단을 한 번에 볼 수 있다. 설정 파일은 그대로 두고 임시 폴더에서 실행한다.

센서값을 직접 바꿔 보고 싶다면 아래 두 터미널을 사용한다. 텔레그램 연결은 뒤에서 따로 진행해도 된다.

1. `smartfarm_params.json`의 `Farm_Mode`를 `2`로 바꾼다. 파일의 초기값 `0`에서는 센서를 읽고 기록한다. 모드 `1`은 자동 환기까지, 모드 `2`는 관수·분무 승인 요청까지 처리한다.
2. 첫 번째 PowerShell에서 제어기를 실행한다.

   ```powershell
   python smartfarm.py run
   ```

   센서 파일이 들어오기 전에는 `센서 파일을 기다리고 있습니다.`라는 메시지가 나온다. 이 명령은 시험 운전이며 상태와 이벤트를 기록한다.

3. 두 번째 PowerShell에서도 저장소 폴더를 열고 다음 코드를 붙여 넣는다. 실행 중인 제어기가 읽을 센서 파일을 한 번 갱신한다.

   ```powershell
   @'
   import time
   from smartfarm import runtime_path, write_json

   write_json(runtime_path() / "sensors.json", {
       "sampled_at": time.time(),
       "temperature": 28.0,
       "humidity": 74.0,
       "soil_moisture": 30.0,
       "tank_level": 75.0,
       "leak_detected": False,
   })
   '@ | python -
   python smartfarm.py status
   ```

   제어기가 다음 주기에 파일을 읽으면 환기 팬 켜기와 60초 관수 승인 대기가 나타난다. 명령을 붙여 넣은 직후 이전 상태가 보이면 2초 뒤 `status`를 다시 실행한다. 샘플을 한 번만 썼으므로 기본 설정에서는 30초가 지나면 센서가 만료된다. 제어기는 첫 번째 터미널의 `Ctrl+C`로 닫는다.

## 텔레그램에서 받아 보기

1. 휴대폰의 텔레그램에서 `@BotFather`로 봇을 만든다. 새 봇과의 **개인 채팅**을 열어 `/start`를 보낸다.
2. 제어기가 꺼진 상태에서 PowerShell을 열고 봇 토큰을 입력한다. 아래 명령은 방금 메시지를 보낸 개인 채팅의 ID를 표시한다.

   ```powershell
   $env:SMARTFARM_TELEGRAM_TOKEN = [System.Net.NetworkCredential]::new('', (Read-Host '봇 토큰' -AsSecureString)).Password
   $updatesUrl = "https://api.telegram.org/bot${env:SMARTFARM_TELEGRAM_TOKEN}/getUpdates"
   (Invoke-RestMethod -Uri $updatesUrl).result |
       ForEach-Object { $_.message.chat } | Where-Object { $_.type -eq 'private' } |
       Select-Object id, username -Unique
   Remove-Variable updatesUrl
   $env:SMARTFARM_TELEGRAM_CHAT_ID = Read-Host '내 개인 채팅 ID'
   python smartfarm.py run
   ```

3. 휴대폰에서 `/status`를 보낸다. 답이 오면 `Farm_Mode`가 `2`인 상태에서 위의 센서 예시를 다시 넣는다. `[시험]`이 붙은 관수 요청에 **승인** 또는 **거절**을 눌러 결과를 확인한다. 샘플을 한 번 넣은 경우 30초 안에 눌러야 센서가 유효하다.

봇은 환경 변수에 적은 개인 채팅 ID와 버튼을 누른 사용자의 ID가 일치할 때 응답을 받는다. PowerShell에 설정한 환경 변수는 그 터미널에서 실행한 제어기에 전달된다. 토큰을 설정 JSON이나 커밋에 적지 않는다. ID가 안 보이면 봇과의 개인 채팅에서 `/start`를 다시 보내고 제어기를 실행하기 전에 `getUpdates`를 확인한다. [Telegram Bot API의 getUpdates](https://core.telegram.org/bots/api#getupdates)

## 자주 바꾸는 설정

| 항목 | 초기값 | 동작 |
| --- | --- | --- |
| `Target_Temp`, `Fan_Temp_Offset` | 24°C, 2°C | 합계인 26°C부터 온도에 따른 환기를 시작한다. 팬이 켜져 있으면 차이의 절반을 적용해 25°C부터 유지한다. |
| `Target_Humidity`, `Fan_Humidity_Offset` | 65%, 5%p | 70%부터 습도에 따른 환기를 시작하고, 팬이 켜져 있으면 67.5%부터 유지한다. |
| `Critical_Temp_Offset`, `Critical_Humidity` | 7°C, 90% | 목표 온도에서 7°C를 더한 값 또는 습도 90%부터 긴급 알림을 보낸다. |
| `Soil_Moisture_Min`, `Irrigation_Duration` | 40%, 60초 | 토양 수분이 40% 미만이면 60초 관수를 제안한다. |
| `Mist_Enabled`, `Mist_Humidity_Max`, `Mist_Duration` | 0, 55%, 10초 | `Mist_Enabled`가 `1`일 때 긴급 온도 이상이고 습도 상한 이하면 분무를 제안한다. 긴급 고습 기준도 넘지 않아야 한다. |
| `Tank_Level_Min` | 20% | 수위가 이 값보다 낮거나 누수가 감지되면 두 물 장치를 막는다. |
| `Sensor_Max_Age`, `Approval_Timeout` | 30초, 180초 | 측정값과 승인 요청의 유효 시간을 각각 정한다. |
| `Water_Cooldown` | 600초 | 승인하면 승인한 종료 시각부터 두 물 장치가 공통으로 기다린다. 거절·만료 후에는 같은 작업의 재요청을 늦춘다. |

환기는 둘 중 한 값만 기준에 도달해도 시작하고, 두 값 모두 유지 기준 미만일 때 끈다. 설정 수치는 테스트에 쓴 초기값이다. 항목별 허용 범위와 조합 검사는 [smartfarm_config.py](smartfarm_config.py)에 있다. 조명, 히터, CO₂ 및 기존 수동 스위치 값은 설정에서 조회할 수 있다. 이 제어기가 명령 파일에 쓰는 장치는 환기 팬, 관수 펌프, 냉각 분무기 세 가지다.

## 센서 프로그램과 연결

기본 입력 경로는 `smartfarm_runtime/sensors.json`이다. 센서 프로그램에서 데이터를 한 번 읽을 때마다 측정 시각과 값을 같은 JSON 객체에 담는다. 제어기가 읽는 도중 파일이 반만 보이지 않도록 같은 폴더의 임시 파일에 쓴 뒤 교체한다. 같은 장비에서 Python으로 읽고 쓴다면 위 예시의 `write_json`을 쓸 수 있다.

| 키 | 값의 형식 | 값이 없거나 유효하지 않을 때 |
| --- | --- | --- |
| `sampled_at` | 실제 측정 시각을 담은 Unix 초 | 모든 켜기 명령을 해제한다. 측정 시각이 제어기 시계보다 2초를 넘겨 앞서도 거부한다. |
| `temperature`, `humidity` | 온도 -40~85°C, 상대습도 0~100% | 모든 켜기 명령을 해제한다. |
| `soil_moisture` | 토양 수분 0~100% | 관수를 막는다. 분무는 자체 조건을 확인한다. |
| `tank_level`, `leak_detected` | 수위 0~100%, JSON 불리언 `true` 또는 `false` | 관수와 분무를 모두 막는다. |

센서가 읽히지 않을 때는 이전 값을 다시 쓰면서 시각만 갱신하지 않는다. 제어기가 오래된 측정값으로 계속 동작하지 않으려면 `sampled_at`이 실제 측정 시각이어야 한다.

## 릴레이 연동에서 읽을 값

릴레이 연동 프로그램에서 아래 파일 형식과 기한 처리를 구현한 뒤 `python smartfarm.py run --publish-commands`로 제어기를 실행한다. 개발 중에는 시험 운전으로 센서와 승인부터 확인할 수 있다.

```json
{
  "issued_at": 1800000000,
  "on_until": {
    "vent_fan": 1800000008,
    "irrigation_pump": null,
    "cooling_mist": null
  }
}
```

이 예시에서 릴레이 프로그램은 환기 팬을 Unix 시각 `1800000008` 전까지 켜고, 관수와 분무 출력은 끈다. 제어기가 두 초마다 이 기한을 갱신한다. 다음 값이 `null`이거나 파일이 사라지거나 유효한 기한이 지나면 해당 릴레이를 끄도록 연동한다. 마지막 정상 파일을 계속 읽더라도 같은 기한을 넘기면 꺼져야 한다. 승인받은 관수·분무는 그 작업의 종료 시각과 8초 갱신 기한 중 더 이른 시각을 사용한다.

제어기의 명령에는 릴레이에서 돌려받은 동작 확인값이 없다. 장비가 실제로 꺼지는지 볼 때는 릴레이나 펌프에서 따로 확인한다. 특히 제어기를 갑자기 종료한 경우를 재현해 마지막 명령의 기한도 지키는지 본다.

## 상태를 확인할 곳

| 방법 | 볼 수 있는 것 |
| --- | --- |
| `python smartfarm.py status`, 텔레그램 `/status`, `project.py`의 `/farm` | 최근 센서값, 감지 상태, 켜기 명령 목록, 승인 대기 |
| `smartfarm_runtime/events.jsonl` | 줄마다 하나의 이벤트. 환기 시작, 요청, 승인, 거절, 만료, 누수 등 변경 사항 |
| `smartfarm_runtime/commands.json` | 장치 명령 발행 모드에서 기록하는 장치별 켜기 기한 |
| `smartfarm_runtime/water_cooldown.json` | 장치 명령 발행 모드에서 승인 후 저장하는 공통 대기 종료 시각 |

파일 위치를 바꾸려면 제어기와 센서 작성 프로그램, 상태를 읽는 터미널에 같은 `SMARTFARM_RUNTIME_DIR`을 지정한다. 제어기와 상태 명령은 `python smartfarm.py --runtime-dir 폴더경로 run`, `python smartfarm.py --runtime-dir 폴더경로 status` 형태도 지원한다. 설정 파일을 따로 실험할 때는 `SMARTFARM_PARAMS_PATH`를 지정한다.
