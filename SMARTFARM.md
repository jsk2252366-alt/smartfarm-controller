# 반자동 스마트팜 사용법

## 먼저 시험하기

```powershell
python smartfarm.py demo
```

모의 센서로 자동 환기, 관수 승인, 누수 시 급수 중단을 순서대로 재현합니다. 데모는 임시 폴더를 사용하며 휴대폰에는 예시 메시지를 표시합니다.

| 상황 | 기본 제어 |
| --- | --- |
| 실내 온도 26 °C 이상 또는 상대습도 70% 이상 | 자동 모드에서 환기 팬 켜기 명령을 내리고 텔레그램에 알립니다. 두 값이 모두 25 °C와 67.5% 미만으로 내려가면 팬을 끕니다. |
| 실내 온도 31 °C 이상 또는 상대습도 90% 이상 | 긴급 알림을 보냅니다. |
| 토양 수분 40% 미만 | 반자동 모드에서 60초 관수 승인 버튼을 보냅니다. |
| 실내 온도 31 °C 이상, 상대습도 55% 이하 | 반자동 모드에서 `Mist_Enabled`가 `1`이면 별도 냉각 분무기 10초 작동을 요청합니다. |
| 누수, 낮은 수위, 센서 이상 | 운영자에게 알립니다. 누수나 수위 확인이 필요하면 관수와 분무를 차단합니다. 온습도 데이터가 만료되면 새 장치 켜기 명령을 발행하지 않습니다. |

장치 제어기는 2초마다 확인합니다. 승인 요청은 한 건씩 발행하고, 승인 시 센서와 운전 조건을 다시 확인합니다. 기본 승인 유효 시간은 180초, 물 사용 종료 후 대기 시간은 600초입니다. 요청이 거절되거나 만료되면 같은 작업은 대기 시간 뒤에 다시 제안합니다. 물을 사용 중에도 조건이 바뀌면 조기 중단합니다.

`smartfarm_params.json`의 `Farm_Mode`는 `0`이면 모니터링, `1`이면 자동 환기, `2`이면 자동 환기와 물 사용 승인입니다. 현재 파일은 기존 모드 `0`입니다. 실제 센서나 모의 센서와 함께 운영 흐름을 보려면 `2`로 설정하세요. 표의 수치는 현재 파일의 목표값을 기준으로 계산했으므로 작물과 재배 단계에 맞춰 조정하세요. 기존 LED, 히터, CO₂, 수동 스위치 설정은 이 제어기의 장치 명령 범위 밖입니다.

## 휴대폰 알림 연결

1. 텔레그램에서 `@BotFather`로 전용 봇을 만든 후 휴대폰에서 새 봇에 `/start`를 보냅니다.
2. 제어기를 시작하기 전에 PowerShell에서 봇 토큰을 입력하고 봇과의 개인 채팅 ID를 확인합니다. `getUpdates`에 메시지가 없으면 휴대폰에서 `/start`를 한 번 더 보냅니다.

   ```powershell
   $env:SMARTFARM_TELEGRAM_TOKEN = [System.Net.NetworkCredential]::new('', (Read-Host '봇 토큰' -AsSecureString)).Password
   (Invoke-RestMethod -Uri "https://api.telegram.org/bot$env:SMARTFARM_TELEGRAM_TOKEN/getUpdates").result |
       ForEach-Object { $_.message.chat } | Where-Object { $_.type -eq 'private' } |
       Select-Object id, username -Unique
   $env:SMARTFARM_TELEGRAM_CHAT_ID = Read-Host '내 개인 채팅 ID'
   python smartfarm.py run
   ```

3. 제어기는 이 개인 채팅과 동일한 텔레그램 계정에서 누른 승인·거절만 받습니다. 휴대폰에서 `/status`로 최근 상태를 볼 수 있습니다. 위 명령으로 실행하면 `[시험]` 알림을 받으며 장치 명령 파일은 발행되지 않습니다. 두 환경 변수를 생략하면 로컬에서 감시와 이벤트 기록이 동작합니다.

봇 설정과 메시지 API는 [Telegram Bot API](https://core.telegram.org/bots/api)를 참고하세요.

## 센서와 장치 연결

센서 프로그램이 `smartfarm_runtime/sensors.json`을 임시 파일에 쓴 뒤 교체하는 방식으로 주기적으로 갱신해야 합니다. `sampled_at`은 **실제 측정 시각**을 Unix 초로 기록하며, 기본 유효 시간은 30초입니다. 센서와 제어기는 같은 시계를 사용해야 합니다. 아래는 센서 하드웨어 없이 시험 운전에 데이터를 한 번 넣는 PowerShell 예시입니다. 제어기를 실행하면 런타임 폴더가 만들어집니다.

```powershell
$sensor = @{
    sampled_at = [DateTimeOffset]::UtcNow.ToUnixTimeSeconds()
    temperature = 28.0
    humidity = 74.0
    soil_moisture = 30.0
    tank_level = 75.0
    leak_detected = $false
}
$sensor | ConvertTo-Json | Set-Content -Encoding UTF8 smartfarm_runtime/sensors.json
```

`temperature`는 °C, `humidity`는 상대습도 %, `soil_moisture`와 `tank_level`은 각각 토양 수분과 수위 %입니다. `leak_detected`에는 JSON 불리언을 사용합니다. 누수나 수위 값을 확인할 수 없으면 두 물 장치를 차단하고, 토양 수분 값만 없으면 관수 요청을 중단합니다.

장치 연동 프로그램을 연결한 뒤에는 `python smartfarm.py run --publish-commands`로 `smartfarm_runtime/commands.json`을 발행할 수 있습니다. 이 파일에서 `issued_at`과 `on_until`은 Unix 초입니다. `on_until`에는 `vent_fan`, `irrigation_pump`, `cooling_mist`별 켜기 기한 또는 `null`이 들어갑니다. 장치 연동 프로그램은 파일이 없거나 잘못되었을 때, 해당 값이 `null`일 때, 또는 기한이 지났을 때 릴레이를 끄도록 구현해야 합니다. 켜기 명령의 갱신 기한은 최대 8초이며, 급수 장치는 승인된 종료 시각을 넘겨 갱신하지 않습니다. 제어기는 릴레이의 실제 작동 여부를 읽지 않습니다.

```powershell
python smartfarm.py status
```

Ollama 채팅에서는 `project.py`의 `/farm` 또는 `llm_chat_llama.py`의 상태 조회를 사용할 수 있습니다. 자세한 이벤트는 `smartfarm_runtime/events.jsonl`에 남습니다. 다른 폴더를 사용하려면 제어기와 상태 조회에 같은 `SMARTFARM_RUNTIME_DIR`을 지정하세요.
