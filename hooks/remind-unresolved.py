"""Stop: 해결된 것 같은데 노트에 해결법이 없는 에러가 있으면 한 번만 되돌려 기록하게 한다 (exit 2)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def main() -> int:
    from errnote import db, hook
    event = hook.read_event()
    if event.get("stop_hook_active"):  # 이미 한 번 되돌려 보낸 상태면 통과 (무한 루프 방지)
        return 0
    found = db.take_reminders(event.get("session_id"))
    if not found:
        return 0
    lines = ["[에러 노트] 해결된 것 같은데 해결법이 노트에 없는 에러가 있습니다."]
    for e in found:
        sig = e["signatures"][0]["signature"] if e["signatures"] else ""
        lines.append(f"- #{e['id']} {sig[:150]}")
    lines.append("해결됐으면 errnote의 record_fix로 원인과 방법을 남기세요. 이번 대화에서 사용자가 방법을 말해 줬으면 "
                 "trust=\"내가 정함\", 노트에 있던 방법을 썼으면 fix_id를 넣으세요. 해결되지 않았으면 남기지 말고 끝내세요. "
                 "사용자에게는 무엇을 남겼는지 한 줄로만 알리세요.")
    sys.stderr.buffer.write("\n".join(lines).encode("utf-8"))
    return 2


if __name__ == "__main__":
    try:
        code = main()
    except Exception as e:  # Hook 오류가 작업을 막지 않게 한다
        print(f"remind-unresolved: {e!r}", file=sys.stderr)
        code = 0
    sys.exit(code)
