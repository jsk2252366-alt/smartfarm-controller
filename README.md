# 반자동 스마트팜

온실이 더워지면 자동으로 환기하고, 물을 줄 때는 운영자에게 텔레그램으로 먼저 묻는 Python 프로젝트다. 센서값이 들어오는 순간부터 팬 명령, 관수 승인, 누수로 인한 중단까지 장비 없이 데모로 따라가 볼 수 있다.

[스마트팜 사용법](SMARTFARM.md) · [기술 블로그](https://jsk2252366-alt.github.io/smartfarm-controller/) · [문제 제보](https://github.com/jsk2252366-alt/smartfarm-controller/issues)

<details>
<summary>목차</summary>

- [만들게 된 이유](#about)
- [시작하기](#getting-started)
- [제어 규칙](#control-rules)
- [코드와 파일 구성](#project-layout)
- [테스트](#tests)
- [다음에 확인할 것](#next-steps)
- [참고 자료](#references)

</details>

<a id="about"></a>
## 만들게 된 이유

처음에는 목표 온도와 습도, 팬과 펌프의 스위치 값을 JSON에 저장하는 코드가 있었다. 여기서 농장 운영에 필요한 동작을 생각해 보니, 값을 저장한 뒤에도 센서를 계속 봐주는 프로그램이 필요했다. 온실을 비운 사이에 온도가 오르면 팬은 바로 켜고, 그동안 어떤 일이 있었는지는 휴대폰에서 확인할 수 있게 하고 싶었다.

관수는 토양 센서가 마르다고 알려와도 한 번 더 확인할 여지가 있다. 버튼을 누르기까지 시간이 걸릴 수 있고, 그 사이 토양 수분이 회복되거나 누수가 생길 수도 있다. 그래서 관수를 제안한 시점과 승인받은 시점에 각각 조건을 확인하도록 만들었다. 냉각 분무에도 같은 방식을 쓴다.

<a id="getting-started"></a>
## 시작하기

### 준비와 데모

Python 3.10 이상이면 제어기와 테스트를 실행할 수 있다. 데모에는 별도 Python 패키지, 텔레그램 계정, 센서, Ollama가 필요 없다.

```powershell
git clone https://github.com/jsk2252366-alt/smartfarm-controller.git
cd smartfarm-controller
python smartfarm.py demo
```

기본 설정에서 데모는 **26.1°C, 상대습도 70%, 토양 수분 39%**를 넣는다. 아래는 실행 출력에서 중복된 알림과 시각을 덜어낸 부분이다.

```text
[fan_command] 자동 환기 팬 켜기 명령 · 온도 26.1 °C / 상대습도 70%
[approval_requested] 승인 요청 · 관수 펌프 60초
토양 수분 39%
180초 안에 응답해 주세요.
[approval_accepted] 승인 확인 · 관수 펌프 60초 제어 요청
[leak] 누수가 감지되었습니다.
[water_stopped] 관수 펌프 · 센서·운전 조건이 바뀌어 중단
켜기 명령 · 환기 팬
```

승인 전에는 팬만, 모의 승인 후에는 팬과 펌프가 켜기 목록에 들어간다. 누수를 넣으면 펌프가 목록에서 빠진다. 이때 온습도는 그대로라 팬 명령은 유지된다. 데모는 임시 폴더를 만들고 끝날 때 정리한다.

### 계속 감시하거나 상태 보기

제어기를 켜 둔 터미널과 상태를 보는 터미널을 따로 연다.

```powershell
python smartfarm.py run
```

```powershell
python smartfarm.py status
```

`run`은 기본적으로 **시험 운전**이다. 런타임 폴더에서 센서 파일을 기다리고, 들어온 값으로 상태와 이벤트를 남긴다. 폴더에 모의 센서를 넣는 예시와 텔레그램 연결 절차는 [스마트팜 사용법](SMARTFARM.md)에 있다. 텔레그램을 연결한 뒤에는 개인 채팅에서 `/status`로 같은 상태를 볼 수 있다.

Ollama와 함께 쓰려면 `python project.py`에서 `/farm`을 입력한다. 이 명령은 로컬 상태 파일을 바로 읽으므로 모델 서버를 켜기 전에도 사용할 수 있다. `llm_chat_llama.py`에는 자연어 질문에서 상태 조회 도구를 호출하는 경로도 있다. 제어기와 채팅은 각각 별도 프로세스로 실행한다.

<a id="control-rules"></a>
## 제어 규칙

`smartfarm_params.json`의 `Farm_Mode`가 운전 방식을 정한다. 저장소의 초기값은 `0`이며, 데모는 내부에서만 `2`를 사용한다.

| `Farm_Mode` | 운전 방식 |
| --- | --- |
| `0` | 센서 감시, 상태 기록, 설정된 텔레그램 알림 |
| `1` | 감시와 자동 환기 |
| `2` | 자동 환기와 관수·냉각 분무 승인 요청 |

| 기본 설정에서 읽은 값 | 제어기 동작 |
| --- | --- |
| 온도 26°C 이상 또는 상대습도 70% 이상 | 자동 환기 모드에서 팬 켜기 명령 |
| 온도 25°C 미만이고 상대습도 67.5% 미만 | 켜져 있던 팬 끄기 명령 |
| 온도 31°C 이상 또는 상대습도 90% 이상 | 긴급 온습도 알림 |
| 토양 수분 40% 미만 | 반자동 모드에서 60초 관수 승인 요청 |
| 온도 31°C 이상이고 상대습도 55% 이하 | 반자동 모드에서 10초 분무 승인 요청. `Mist_Enabled`를 켠 경우에만 해당 |
| 누수 감지, 수위 20% 미만, 누수 또는 수위 값 확인 불가 | 관수·분무 요청을 막고 진행 중이던 물 사용 명령을 해제 |
| 온습도 측정값이 오래됐거나 유효하지 않음 | 모든 장치의 켜기 명령 해제 |

위 숫자는 제어 동작을 재현하기 위한 초기값이다. 환기에서는 팬을 켜는 기준과 유지하는 기준을 따로 뒀다. 예를 들어 습도가 낮을 때 팬은 26°C에서 켜지고, 25.5°C에서도 켜진 채로 있다가 25°C 아래에서 꺼진다.

물 사용은 한 번에 한 건씩 제안한다. 기본 승인 시간은 180초다. 해당 요청의 ID와 최신 센서값, 운전 모드, 작동 시간이 맞아야 장치 켜기 명령으로 이어진다. 관수와 분무는 공통 대기 시간을 사용해 연달아 실행되지 않도록 했다.

<a id="project-layout"></a>
## 코드와 파일 구성

```mermaid
flowchart LR
    sensor["센서 프로그램"] --> sample["sensors.json"]
    sample --> control["Python 제어기"]
    control -->|"알림과 승인 요청"| bot["텔레그램 개인 채팅"]
    bot -->|"승인 또는 거절"| control
    control -->|"장치 명령 발행 모드"| command["commands.json"]
    command --> relay["릴레이 연동 프로그램"]
    control --> state["status.json / events.jsonl"]
```

센서 프로그램과 릴레이 연동 프로그램은 현장의 장비에 맞춰 연결한다. 제어기는 약 2초마다 센서를 읽고, 장치 명령 발행 모드에서만 `commands.json`을 쓴다. 이 파일에는 장치별 켜기 기한이 있다. 상태 화면의 **켜기 명령**은 제어기가 발행한 값이며, 실제 릴레이의 상태는 별도로 확인해야 한다.

| 파일 | 어디를 볼 때 쓰나 |
| --- | --- |
| [`smartfarm.py`](smartfarm.py) | 센서 검증, 운전 판단, 승인 처리, 상태·명령 파일 저장 |
| [`smartfarm_config.py`](smartfarm_config.py), [`smartfarm_params.json`](smartfarm_params.json) | 설정값의 기본값, 범위, 항목 간 제약 |
| [`smartfarm_telegram.py`](smartfarm_telegram.py) | 새 알림 전송, 버튼 응답 수신, 관리자 개인 채팅 확인 |
| [`project.py`](project.py), [`llm_chat_llama.py`](llm_chat_llama.py), [`my_tools.py`](my_tools.py) | Ollama 채팅과 파라미터·상태 조회 도구 |
| [`tests/test_smartfarm.py`](tests/test_smartfarm.py) | 센서값이나 승인 응답을 바꿨을 때 명령 파일이 어떻게 달라지는지 확인 |
| [`docs/`](docs/) | GitHub Pages 블로그 소스. 게시와 수정은 [블로그 관리 문서](GITHUB_PAGES.md) 참고 |

제어기와 테스트는 Python 표준 라이브러리를 쓰고, 휴대폰 기능에는 Telegram Bot API를 사용한다. 모델과 도구를 연결하는 선택 기능에는 Ollama와 LangChain을 사용한다. 블로그는 GitHub Pages에서 Jekyll로 빌드한다.

<a id="tests"></a>
## 테스트

```powershell
python -m unittest discover -s tests -v
```

| 확인한 상황 | 테스트에서 확인한 결과 |
| --- | --- |
| 온도 26°C → 25.5°C → 24.9°C | 팬 켜기 → 유지 → 끄기 |
| 같은 승인 두 번, 이후 누수와 제어기 재시작 | 승인은 한 번만 처리된다. 누수 시 펌프만 꺼지고, 재시작 뒤 이전 승인은 다시 실행되지 않는다. |
| 분무 요청 후 습도 45% → 80% | 승인해도 분무 명령이 생기지 않는다. |
| 승인 거절 또는 승인 유효 시간 경과 | 관수 펌프가 켜지지 않는다. |
| 실행 중 온습도 측정값 만료 | 팬과 펌프의 켜기 명령이 해제된다. |
| 다른 사용자나 그룹 채팅에서 버튼 응답 | 제어기 승인 큐에 들어가지 않는다. |

테스트는 임시 센서 파일과 명령 파일을 사용하고 버튼 응답은 코드에서 만들어 넣는다. 센서 보정, 실제 텔레그램 전송, 팬·펌프 동작은 현장 검증 항목으로 남아 있다.

<a id="next-steps"></a>
## 다음에 확인할 것

- 센서가 끊긴 뒤에도 파일의 측정 시각이 갱신되는 일이 없는지, 실제 센서 프로그램에서 확인한다.
- 릴레이 연동 프로그램이 `on_until`을 지키는지 본다. 팬이 켜진 상태에서 제어기를 종료해 마지막 켜기 명령이 만료된 뒤 릴레이가 꺼지는지 확인한다.
- 휴대폰에서 요청 도착, 승인·거절 응답, `/status`를 확인한다. 승인 버튼을 누른 뒤 최신 센서값이 바뀐 경우도 재현한다.

문제를 제보할 때는 실행한 명령과 `Farm_Mode`, 문제가 나온 직전 이벤트를 같이 남기면 같은 상황을 재현하기 쉽다. 공개 이슈에는 텔레그램 토큰과 개인 채팅 ID를 뺀다.

<a id="references"></a>
## 참고 자료

- 목차와 섹션 구성은 [othneildrew의 Best-README-Template](https://github.com/othneildrew/Best-README-Template)을 참고했다.
- 관수 승인과 시간 제한의 구현 과정은 [첫 기술 블로그 글](https://jsk2252366-alt.github.io/smartfarm-controller/posts/smartfarm-operator-approval/)에 적었다.
- 텔레그램 승인 버튼의 메시지 형식은 [Telegram Bot API](https://core.telegram.org/bots/api)를 참고했다.
