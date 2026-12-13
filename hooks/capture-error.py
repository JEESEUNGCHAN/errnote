"""PostToolUseFailure / Bash·PowerShell: 실패를 노트에 적고 전에 정한 해결법을 Claude에게 보여 준다.

어떤 경우에도 작업을 막지 않는다 (항상 exit 0).
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def main() -> None:
    from errnote import hook
    event = hook.read_event()
    text = hook.handle_failure(event, event.get("error") or "")
    if text:
        hook.inject("PostToolUseFailure", text)


if __name__ == "__main__":
    try:
        main()
    except Exception as e:  # Hook 오류가 작업을 막지 않게 한다
        print(f"capture-error: {e!r}", file=sys.stderr)
    sys.exit(0)
