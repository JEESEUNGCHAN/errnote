"""Hook 세 개가 같이 쓰는 처리: 입력 읽기, 실패 기록, Claude에게 보여 줄 글 만들기."""
import json
import os
import sys

from errnote import command as cmd
from errnote import db
from errnote.mask import tidy


def read_event() -> dict:
    return json.loads(sys.stdin.buffer.read().decode("utf-8"))


def project(event: dict) -> str:
    return db.project_of(os.environ.get("CLAUDE_PROJECT_DIR") or event.get("cwd"))


def output_text(response) -> str:
    """PostToolUse의 tool_response에서 화면에 나온 글만."""
    if isinstance(response, dict):
        return "\n".join(str(response[k]) for k in ("stdout", "stderr", "output") if response.get(k))
    if isinstance(response, list):
        return "\n".join(str(c.get("text", "")) for c in response if isinstance(c, dict))
    return str(response or "")


def inject(event_name: str, text: str) -> None:
    out = {"hookSpecificOutput": {"hookEventName": event_name, "additionalContext": text}}
    sys.stdout.buffer.write(json.dumps(out, ensure_ascii=False).encode("utf-8"))


def _short(text: str, n: int = 300) -> str:
    text = " ".join(text.split())
    return text if len(text) <= n else text[:n] + "…"


def fix_lines(error: dict, limit: int = 3) -> list[str]:
    lines = []
    for f in error["fixes"][:limit]:
        used = f", {f['used']}번 성공" if f["used"] else ""
        lines.append(f"- 해결법 {f['id']}번 [{f['trust']}{used}] {_short(f['fix'])}")
        if f.get("applies_when"):
            lines.append("  쓰는 조건: " + _short(f["applies_when"], 200))
        if f["fix_commands"]:
            lines.append("  그때 쓴 명령: " + _short(" ; ".join(f["fix_commands"]), 400))
    return lines


def handle_failure(event: dict, error: str) -> str | None:
    """실패를 노트에 적고, Claude에게 보여 줄 글을 돌려준다. 기록할 필요가 없는 실패면 None."""
    command, error = (event.get("tool_input") or {}).get("command", ""), tidy(error)
    if cmd.noise_reason(command, error, bool(event.get("is_interrupt"))):
        return None
    proj = project(event)
    rec = db.record_failure(proj, error, command, cmd.main_program(command, error), event.get("session_id"),
                            event.get("tool_use_id"), cmd.env_tags(event.get("tool_name", ""), command))
    if rec is None:
        return None
    e, rules = rec["error"], db.rules(proj)
    if e["fixes"]:
        shown = e["fixes"][:3]
        db.mark_shown(rec["occurrence_id"], [f["id"] for f in shown])
        where = "공통 노트" if e["scope"] == db.COMMON else "이 프로젝트 노트"
        lines = [f"[에러 노트] 전에 해결한 에러와 같아 보입니다: #{e['id']} ({where}, {rec['why']}, 지금까지 {e['times']}번 발생)"]
        if e["cause"]:
            lines.append(f"그때 원인: {_short(e['cause'])}")
        lines.append("1. 먼저 원인이 같은지 확인하세요. 에러 문구가 같아도 원인은 다를 수 있습니다. "
                     "해결법을 쓰기 전에 에러가 난 코드와 그 코드가 읽는 데이터·설정·입력을 직접 열어, "
                     "위 원인과 쓰는 조건에 맞는지 보세요. 명령이 성공해도 원인이 다르면 틀린 결과일 수 있습니다.")
        if e["status"] == db.UNRESOLVED:
            lines.append("주의: 이번 대화에서 이 해결법을 보여 준 뒤에도 같은 에러가 났습니다. 아직 적용하지 않았다면 적용하고, "
                         "적용했는데 난 것이라면 통하지 않은 것입니다.")
        lines += ["2. 원인이 같으면 아래 해결법을 위에 있는 것부터 쓰세요:", *fix_lines(e)]
        if shown[0]["trust"] == db.BY_USER:
            lines.append("[내가 정함]은 사용자가 이 프로젝트에서 쓰기로 정한 방법입니다. 원인이 같으면 다른 방법으로 바꾸지 말고 그대로 쓰세요. "
                         "통하지 않으면 다른 방법을 쓰기 전에 사용자에게 알리고 물어보세요.")
        if shown[0]["trust"] == db.UNVERIFIED:
            lines.append(f"[확인 안 됨]은 아직 써 보지 않은 방법입니다. 다시 실행해 성공하면 "
                         f"record_fix(error_id={e['id']}, fix_id=해결법 번호)로 남기세요.")
        else:
            lines.append("이 방법으로 다시 실행해 성공하면 자동으로 기록되니 record_fix를 부르지 않아도 됩니다.")
        lines.append("3. 원인이 다르면 위 해결법을 쓰지 말고 실제 원인에 맞게 고치세요. 다시 실행해 성공하면 "
                     f"record_fix(error_id={e['id']}, fix=..., applies_when=이번 원인을 확인할 수 있는 사실)로 남기고 "
                     "(cause는 비우기), 노트의 방법을 쓰지 않은 이유를 사용자에게 한 줄로 알리세요.")
    else:
        lines = [f"[에러 노트] 아직 해결법이 없는 에러라 #{e['id']}로 적어 두었습니다."]
        known = [k for k in db.solved_causes(proj) if k["id"] != e["id"]]
        if known:
            lines.append("이 프로젝트에서 전에 해결한 에러입니다. 원인이 같은 것이 있으면 그 해결법부터 쓰세요. 없으면 무시하세요.")
            lines += [f"- #{k['id']} {_short(k['cause'] or k['signatures'][0]['signature'], 120)} → "
                      f"[{k['fixes'][0]['trust']}] {_short(k['fixes'][0]['fix'], 120)}" for k in known]
            lines.append(f"같은 원인으로 해결됐으면 link_error(action=\"묶기\", error_id={e['id']}, into_id=위의 번호)로 묶으세요.")
        lines.append(f"해결하고 다시 실행해 성공하면 record_fix(error_id={e['id']}, cause=..., fix=..., applies_when=...)로 남기세요. "
                     "방법을 사용자가 말해 줬으면 trust=\"내가 정함\"으로 남기세요.")
    if rules:
        lines += ["이 프로젝트에서 하지 말 것 (해결법과 부딪치면 이것을 따르고 사용자에게 묻기):", *[f"- {r['rule']}" for r in rules]]
    return "\n".join(lines)
