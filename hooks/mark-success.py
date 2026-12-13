"""PostToolUse / Bash·PowerShell: 미해결 에러와 같은 프로그램이 성공하면 '해결된 듯' 표시한다.

`명령; echo "exit=$?"`처럼 실패가 가려진 명령은 여기로 들어오므로, 출력에 실패 흔적이 있으면 실패로 처리한다.
항상 exit 0.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def main() -> None:
    from errnote import command as cmd
    from errnote import db, hook
    from errnote.mask import tidy
    event = hook.read_event()
    command = (event.get("tool_input") or {}).get("command", "")
    output = tidy(hook.output_text(event.get("tool_response")))
    if cmd.hidden_failure(command, output):
        text = hook.handle_failure(event, output)
        if text:
            hook.inject("PostToolUse", text)
        return
    db.mark_success(event.get("session_id"), cmd.programs(command))


if __name__ == "__main__":
    try:
        main()
    except Exception as e:  # Hook 오류가 작업을 막지 않게 한다
        print(f"mark-success: {e!r}", file=sys.stderr)
    sys.exit(0)
