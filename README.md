# Claude & Codex 정보 창

Claude Code와 Codex의 **5시간·주간 잔여량, 초기화 시각, 작업 알림**을 한눈에 보는 Windows용 미니 위젯입니다. 두 앱을 번갈아 열지 않아도 작업이 끝났는지, 내 답변이 필요한지 확인할 수 있습니다.

- **상단 사용량 칸**에서 알림 표시를 제외한 영역을 클릭하면 해당 앱을 앞으로 가져옵니다. 특정 세션으로 이동하지 않으며, 앱이 꺼져 있으면 실행합니다. 드래그하면 위젯을 이동합니다.
- **파란색**은 작업 완료, **빨간색**은 답변·승인 대기입니다. 알림을 클릭하면 해당 세션으로 이동합니다. 파란 표시는 알림을 누르거나 앱에서 직접 읽으면 사라집니다. 빨간 표시는 세션을 열어도 유지되며, 답변·승인·거절 또는 작업 재개·취소로 대기 상태가 끝나면 사라집니다. 같은 서비스에 다른 대기 요청이 남아 있으면 빨간 표시도 남습니다.
- 새 알림이 오면 창이 두 번 깜빡입니다. 하단에는 최근 응답의 요약이나 발췌가 표시됩니다.
- 우클릭으로 항상 위에 표시하거나 트레이로 숨길 수 있습니다. 배경은 Windows 테마와 투명 효과 설정을 따릅니다.

> **실행 전 확인:** 관리 서버는 기본적으로 한국 시간 11:00~23:00에 초기화 후 3분이 지나고 새 세션이 없으면 짧은 요청을 자동 전송합니다. 실제 구독 한도를 사용합니다. 우클릭 메뉴에서 서비스별로 끌 수 있으며, 끄면 해당 서비스의 사용량 조회도 중지됩니다.

## AI에게 설치 맡기기

Windows에서 파일과 터미널을 사용할 수 있는 코딩 에이전트에 아래 내용을 그대로 붙여 넣으세요.

```text
https://github.com/zclans/Claude-GPT-info-window 를 이 Windows PC에 설치해 주세요.
저장소의 README와 실행 코드를 확인한 뒤 아래 순서로 진행해 주세요.

1. 기존 설치, 18751 포트, LLM-Session-Local-18751 예약 작업을 확인하고 다른 설치를 덮어쓰거나 종료하지 마세요.
2. 새 설치라면 내 사용자 폴더 아래 Claude-GPT-info-window에 저장소를 받아 주세요. Git이 없으면 GitHub의 main ZIP을 사용해 주세요.
3. Python 3.10 이상 64비트와 Tkinter, Claude Code CLI, Codex 데스크톱 설치 상태를 확인해 주세요. 프로젝트 안에 .venv를 만들고 requirements.txt를 설치해 주세요.
4. 필요한 로그인이 있으면 제가 직접 진행할 수 있게 안내해 주세요. 인증 정보나 대화 내용은 출력하거나 공유하지 마세요.
5. 관리 서버를 처음 실행하기 전에 짧은 요청이 자동 전송되어 구독 한도가 사용된다는 점을 설명하고, 자동 전송 및 로그인 시 서버 자동 실행 여부를 각각 확인해 주세요. 자동 전송을 원하지 않으면 서버를 시작하지 말고 위젯만 열어 주세요.
6. 선택에 맞춰 README의 실행 방법으로 시작해 주세요. 예약 작업과 수동 서버를 중복 실행하지 마세요. 위젯이 실행되고 서버를 켠 경우 로컬 페이지가 응답하는지 확인해 주세요. 별도 테스트 메시지는 보내지 마세요.
7. 설치 위치와 다음에 위젯을 여는 방법, 종료 방법을 간단히 알려 주세요.
```

## 직접 설치하기

Windows 11, Python 3.10 이상 64비트(Tkinter 포함), Claude Code CLI와 Codex 데스크톱을 사용하는 환경을 기준으로 합니다. Claude는 Claude Pro 계정으로 CLI에, Codex는 ChatGPT 계정으로 앱에 로그인해 주세요. Claude 데스크톱 알림은 **Code** 세션을 대상으로 합니다.

저장소를 내려받고 해당 폴더에서 PowerShell을 여세요.

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\pythonw.exe window.pyw
```

위젯만 열면 세션 알림을 볼 수 있습니다. 사용량 조회와 자동 전송을 사용하려면 아래에서 **한 가지**를 선택하세요.

| 실행 방식 | PowerShell 명령 |
| --- | --- |
| 수동 실행 (Ctrl+C로 종료) | `.\.venv\Scripts\python.exe manager.py` |
| 지금 실행하고 Windows 로그인 때마다 서버 시작 | `.\install.ps1` |

서버 실행 후 [로컬 관리 화면](http://127.0.0.1:18751/)에서도 상태를 볼 수 있습니다. 예약 작업은 서버만 시작합니다. 위젯은 위의 마지막 명령으로 다시 열 수 있습니다.

## 선택 사항: Codex 계정 두 개 연결하기

기본은 Claude와 Codex 두 칸입니다. 두 계정을 연결하면 오른쪽에 청록색 사용량 칸이 추가됩니다. 주간 초기화가 24시간 이내면 `d1` 대신 `24h`, `3h`처럼 남은 시간을 올림해 표시합니다.

- 가운데 계정만 알림과 하단 메시지를 표시합니다. 두 Codex 칸 모두 클릭하면 계정이나 세션을 전환하지 않고 앱만 엽니다.
- 두 계정은 사용량 조회와 초기화 후 자동 전송을 각각 수행합니다. **두 번째 계정도 기본적으로 자동 전송이 켜집니다.** 우클릭 메뉴에서 각각 변경할 수 있습니다.
- 아래는 최초 설정용입니다. 위젯과 관리 서버를 종료한 상태에서 프로젝트 폴더의 PowerShell에서 실행하세요. 브라우저가 열리면 가운데에 둘 계정부터 차례로 로그인하세요. CLI의 `accountSession/list` 기능이 필요합니다.

```powershell
@'
import json, os, subprocess
import limits

config = limits.root / "dual-codex.enabled"
if config.exists():
    raise SystemExit("Already configured")
for folder in ("Codex1", "Codex2"):
    home = limits.Path(os.environ["LOCALAPPDATA"]) / "LLM-Session" / folder
    home.mkdir(parents=True, exist_ok=True)
    print(folder, flush=True)
    subprocess.run([limits.codex(), "login"], env=dict(os.environ, CODEX_HOME=str(home)), check=True)
config.touch(exist_ok=False)
try:
    limits.dual = True
    ids = {name: limits.query(name, identify=True) for name in ("Codex", "Codex2")}
    if len(set(ids.values())) != 2:
        raise SystemExit("Choose two different accounts")
    config.write_text(json.dumps(ids))
except BaseException:
    config.unlink(missing_ok=True)
    raise
'@ | .\.venv\Scripts\python.exe -
```

설정 후 서버와 위젯을 다시 실행하세요. 계정 구분용 해시는 로컬 파일 `dual-codex.enabled`에만 저장되며 Git에서 제외됩니다. 이 파일과 로그인 폴더는 공유하지 마세요.

## 동작 및 개인정보

- 한도 조회가 성공하면 계정별 조회 시각, 5시간·주간 사용률과 초기화 시각을 로컬 `usage_history.sqlite`의 `usage_history` 테이블에 기록합니다. 시각은 Unix 초, 사용률은 0~100입니다. **최근 90일**만 유지하며 서버 시작 시, 조회 성공 시, 그리고 일시정지 중에도 5분마다 만료 기록을 삭제합니다. 기존 상태 변경 로그의 보관 기간은 별도입니다.

- 미사용 상태는 `5:00 / —`로 표시합니다. Codex에서 사용량이 0%이고 예상 초기화 시각이 조회 시점에서 정확히 5시간 뒤라면, 이를 실제 초기화 시각으로 저장하지 않습니다. 전송 전에는 약 10초 간격의 두 조회를 비교합니다. 시각이 고정되면 사용 중으로 판단하고, 조회 시각과 함께 움직일 때만 미사용으로 판단합니다. 실제 초기화 시각을 모르는 첫 실행은 최소 3분 기다립니다.

- Claude와 모든 Codex 계정의 사용량은 한국 시간 11:00부터 다음 날 04:59까지 5분마다 조회합니다. 05:00부터 11:00 전까지는 조회하지 않습니다. 자동 전송은 11:00 이상 23:00 미만에만 가능합니다. 순간 부하를 줄이기 위해 각 정기 조회의 시작 시각을 30초 간격으로 나누고 조회 프로세스는 낮은 우선순위(Below Normal)로 실행합니다. 초기화 후 3분이 되는 시점의 확인은 정기 조회 순서를 기다리지 않습니다. 자동 요청은 Claude Haiku와 Codex GPT-6 Luna를 낮은 노력 수준으로 사용합니다. 해당 모델 또는 CLI가 지원되지 않으면 전송이 실패할 수 있습니다.
- 위젯은 로컬 세션 파일을 읽어 알림을 판별합니다. 응답 미리보기는 메모리에서만 처리하지만 화면 공유 시 보일 수 있습니다. 앱 버전이나 저장 형식에 따라 세션 이동·상태 감지가 제한될 수 있습니다.
- 서버 상태와 최근 30일 이내의 상태 변경 기록은 `state.json`, 창 설정은 `window.json`에 저장됩니다. 두 파일 모두 Git에서 제외됩니다. 선택 사항인 `approval_signal.py`는 Codex PermissionRequest 훅에 연결한 경우에만 턴 ID 해시와 시각을 로컬에 남기며, 승인하거나 거절하지 않습니다.
- Codex 실행 파일을 찾지 못한다면 프로젝트 폴더의 `codex.path`에 `codex.exe`의 전체 경로를 한 줄로 저장하세요.

## 종료하기

위젯은 트레이 메뉴에서 종료하세요. 창을 닫아도 서버는 계속 실행됩니다. `install.ps1`로 등록한 경우에만 다음 명령으로 서버를 중지하고 자동 실행을 해제하세요.

```powershell
Stop-ScheduledTask -TaskName LLM-Session-Local-18751
Unregister-ScheduledTask -TaskName LLM-Session-Local-18751 -Confirm:$false
```
