"""kb/seed/*.md의 공통 에러를 노트를 처음 만들 때 공통 노트로 불러온다."""
import re
from pathlib import Path

SEED_DIR = Path(__file__).resolve().parents[1] / "kb" / "seed"


def parse(text: str) -> dict:
    m = re.match(r"---\n(.*?)\n---\n(.*)", text.replace("\r\n", "\n"), re.S)
    if not m:
        raise ValueError("맨 위에 --- 로 감싼 정보가 없습니다")
    tags = re.search(r"env_tags:\s*\[(.*?)\]", m.group(1))
    parts = dict(re.findall(r"^## (\S[^\n]*)\n(.*?)(?=^## |\Z)", m.group(2), re.S | re.M))
    parts = {k.strip(): re.sub(r"^```\w*\n|\n```$", "", v.strip()) for k, v in parts.items()}
    return {
        "env_tags": [t.strip() for t in tags.group(1).split(",")] if tags else [],
        "errors": [e.strip() for e in parts["에러"].split("\n\n") if e.strip()],
        "cause": parts["원인"], "fix": parts["해결"],
        "fix_commands": [c for c in parts.get("해결 명령", "").splitlines() if c.strip()],
    }


def load(conn) -> int:
    from errnote import db
    files = [p for p in sorted(SEED_DIR.glob("*.md")) if p.name != "README.md"]
    for p in files:
        s = parse(p.read_text(encoding="utf-8"))
        eid = db._insert_error(conn, "", db.COMMON, s["cause"], s["env_tags"], "seed")
        for raw in s["errors"]:
            db._insert_signature(conn, eid, raw)
        db._insert_fix(conn, eid, s["fix"], s["fix_commands"], db.UNVERIFIED)
        conn.execute("UPDATE errors SET status=? WHERE id=?", (db.RESOLVED, eid))
        db._reindex(conn, eid)
    return len(files)
