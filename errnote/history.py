"""이 프로젝트의 지난 Claude Code 대화 기록에서 '실패 → 나중에 성공'한 에러를 후보로 뽑는다.

무엇을 바꿔서 성공했는지까지만 알 수 있어서, 원인과 해결법은 /import-errors에서 Claude가 정리하고
사용자가 승인한 것만 '확인 안 됨'으로 저장한다.
"""
import json
import re
from pathlib import Path
from typing import Literal, NotRequired, TypedDict

from errnote import command as cmd
from errnote import db, match
from errnote.mask import tidy
from errnote.normalize import signature

LOGS = Path.home() / ".claude" / "projects"
SHELLS = {"Bash", "PowerShell"}


class PastFix(TypedDict):
    error: str
    cause: str
    fix: str
    fix_commands: NotRequired[list[str]]
    env_tags: NotRequired[list[str]]
    scope: NotRequired[Literal["프로젝트", "공통"]]


def _sessions(project: str) -> list[Path]:
    slug = re.sub(r"[^a-z0-9]", "-", project.lower())
    if not LOGS.exists():
        return []
    files = [f for d in LOGS.iterdir() if d.is_dir() and d.name.lower().startswith(slug) for f in d.glob("*.jsonl")]
    return sorted(files, key=lambda f: f.stat().st_mtime)


def _steps(path: Path, project: str, seen: set[str]) -> list[dict]:
    """대화 하나를 도구 실행 순서로. 다른 프로젝트에서 한 것과 복사된 기록은 뺀다."""
    uses, steps, mine = {}, [], None
    with path.open(encoding="utf-8", errors="replace") as f:
        for line in f:
            try:
                e = json.loads(line)
            except ValueError:
                continue
            if mine is None and e.get("cwd"):
                mine = Path(e["cwd"]).exists() and db.project_of(e["cwd"]) == project
                if not mine:
                    return []
            content = (e.get("message") or {}).get("content")
            for c in content if isinstance(content, list) else []:
                if c.get("type") == "tool_use":
                    uses[c["id"]] = c
                elif c.get("type") == "tool_result" and c.get("tool_use_id") in uses and c["tool_use_id"] not in seen:
                    seen.add(c["tool_use_id"])
                    u, text = uses[c["tool_use_id"]], c.get("content") or ""
                    if isinstance(text, list):
                        text = "\n".join(x.get("text", "") for x in text if isinstance(x, dict))
                    steps.append({"tool": u["name"], "input": u.get("input") or {}, "text": tidy(text),
                                  "error": bool(c.get("is_error")), "at": (e.get("timestamp") or "")[:10]})
    return steps


def _action(s: dict) -> str | None:
    i = s["input"]
    if s["tool"] in SHELLS:
        return tidy(i.get("command", ""))[:300]
    if s["tool"] == "Edit":
        return tidy(f"{Path(i.get('file_path', '')).name} 수정: {i.get('old_string', '')[:200]} → {i.get('new_string', '')[:200]}")
    if s["tool"] == "Write":
        return f"{Path(i.get('file_path', '')).name} 새로 씀"
    return None


def candidates(project: str, limit: int = 20) -> list[dict]:
    """해결된 에러 후보. 원인이 같아 보이는 것은 한 줄로 모으고 몇 번 났는지 센다. 노트에 이미 있는 것은 뺀다."""
    seen: set[str] = set()
    found: list[dict] = []
    for path in _sessions(project):
        steps = _steps(path, project, seen)
        for n, s in enumerate(steps):
            if s["tool"] not in SHELLS:
                continue
            command = s["input"].get("command", "")
            if not (s["error"] or cmd.hidden_failure(command, s["text"])) or cmd.noise_reason(command, s["text"]):
                continue
            program = cmd.main_program(command, s["text"])
            missing = f"명령 {program}" in match.key_terms(s["text"])
            done = next((k for k in range(n + 1, min(n + 30, len(steps)))
                         if steps[k]["tool"] in SHELLS and not steps[k]["error"]
                         and not cmd.hidden_failure(steps[k]["input"].get("command", ""), steps[k]["text"])
                         and (missing or program in cmd.programs(steps[k]["input"].get("command", "")))), None)
            if done is None:
                continue
            actions = [a for a in map(_action, steps[n + 1:done + 1]) if a][-6:]
            same = next((c for c in found if match.same_cause(s["text"], c["signature"], c["_names"], c["_terms"])), None)
            item = {"date": s["at"], "failed_command": tidy(command)[:300], "what_changed": actions}
            if same:
                same["times"] += 1
                same["examples"] = (same["examples"] + [item])[-3:]
            else:
                found.append({"error": s["text"][-600:], "signature": signature(s["text"]), "times": 1, "examples": [item],
                              "_names": match.key_names(s["text"]), "_terms": match.key_terms(s["text"])})
    with db.connect() as conn:
        new = [c for c in found if not ((hit := db._find_same(conn, project, c["error"])) and db._full(conn, hit[0])["fixes"])]
    new.sort(key=lambda c: -c["times"])
    return [{k: v for k, v in c.items() if not k.startswith("_")} for c in new[:limit]]


def save(project: str, items: list[PastFix]) -> list[dict]:
    """사용자가 승인한 것만 '확인 안 됨'으로 저장한다."""
    return [db.record_fix(project, i["cause"], i["fix"], i.get("fix_commands"), i.get("env_tags"),
                          error_raw=i["error"], scope=i.get("scope"), trust=db.UNVERIFIED, source="import")
            for i in items]
