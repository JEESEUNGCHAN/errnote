"""노트 저장소: SQLite + FTS5.

원인을 기준으로 에러 하나를 만들고 문구(signatures), 해결법(fixes), 발생 기록(occurrences)을 나눠 저장한다.
위치는 ~/.errnote/errnote.db, 환경변수 ERRNOTE_DB로 바꿀 수 있다. 쓰는 함수는 모두 저장 전에 mask를 거친다.
"""
import json
import os
import re
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

from errnote import match
from errnote.mask import mask, tidy
from errnote.normalize import signature as make_signature

KST = timezone(timedelta(hours=9))
VERSION = 3  # 3: fixes.applies_when (쓰는 조건)
MAX_RAW = 4000  # 에러 원문은 마지막 이만큼만 (긴 빌드 로그 대비)
UNRESOLVED, RESOLVED = "미해결", "해결"
PROJECT, COMMON = "프로젝트", "공통"
BY_USER, VERIFIED, UNVERIFIED = "내가 정함", "확인됨", "확인 안 됨"
TRUST_ORDER = {BY_USER: 0, VERIFIED: 1, UNVERIFIED: 2}
SUCCESS, FAILED = "성공", "실패"

SCHEMA = """
CREATE TABLE errors (
    id INTEGER PRIMARY KEY,
    project TEXT NOT NULL DEFAULT '',
    scope TEXT NOT NULL DEFAULT '프로젝트',
    cause TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT '미해결',
    env_tags TEXT NOT NULL DEFAULT '[]',
    source TEXT NOT NULL DEFAULT 'hook',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX errors_project ON errors(project, scope);
CREATE TABLE signatures (
    id INTEGER PRIMARY KEY,
    error_id INTEGER NOT NULL REFERENCES errors(id) ON DELETE CASCADE,
    signature TEXT NOT NULL,
    key_names TEXT NOT NULL DEFAULT '[]',
    key_terms TEXT NOT NULL DEFAULT '[]',
    error_raw TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);
CREATE INDEX signatures_error ON signatures(error_id);
CREATE TABLE fixes (
    id INTEGER PRIMARY KEY,
    error_id INTEGER NOT NULL REFERENCES errors(id) ON DELETE CASCADE,
    fix TEXT NOT NULL,
    fix_commands TEXT NOT NULL DEFAULT '[]',
    applies_when TEXT NOT NULL DEFAULT '',
    trust TEXT NOT NULL DEFAULT '확인됨',
    hits INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX fixes_error ON fixes(error_id);
CREATE TABLE occurrences (
    id INTEGER PRIMARY KEY,
    error_id INTEGER NOT NULL REFERENCES errors(id) ON DELETE CASCADE,
    signature_id INTEGER REFERENCES signatures(id) ON DELETE SET NULL,
    command TEXT NOT NULL DEFAULT '',
    program TEXT NOT NULL DEFAULT '',
    session_id TEXT,
    tool_use_id TEXT UNIQUE,
    shown INTEGER NOT NULL DEFAULT 0,
    fix_id INTEGER REFERENCES fixes(id) ON DELETE SET NULL,
    result TEXT NOT NULL DEFAULT '',
    resolved_hint INTEGER NOT NULL DEFAULT 0,
    reminded INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX occurrences_error ON occurrences(error_id);
CREATE INDEX occurrences_session ON occurrences(session_id, result);
CREATE TABLE rules (
    id INTEGER PRIMARY KEY,
    project TEXT NOT NULL,
    rule TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE VIRTUAL TABLE notes_fts USING fts5(signature, error_raw, command, cause, fix, env_tags);
"""

# 검색어에서 뺄 것: 정규화 자리표시자, 너무 흔한 단어
_STOPWORDS = {"path", "hex", "url", "the", "a", "an", "of", "to", "in", "is", "for", "and", "or", "not", "no"}
_WORD = re.compile(r"[\w가-힣]+")


def db_path() -> Path:
    p = os.environ.get("ERRNOTE_DB")
    return Path(p) if p else Path.home() / ".errnote" / "errnote.db"


def now_kst() -> str:
    return datetime.now(KST).isoformat(timespec="seconds")


def project_of(start: str | os.PathLike | None = None) -> str:
    """git 저장소면 최상위 폴더, 아니면 Claude를 켠 폴더. 하위 폴더에서 실행해도 같은 프로젝트가 된다.

    사용자 폴더 자체가 git 저장소여도 그 아래를 모두 한 프로젝트로 묶지는 않는다.
    """
    base = Path(start or os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd()).resolve()
    top = next((d for d in (base, *base.parents) if (d / ".git").exists() and d != Path.home()), base)
    return os.path.normcase(str(top))


@contextmanager
def connect():
    """with connect() as conn: 끝나면 commit 후 닫는다 (Windows에서 파일이 잠긴 채 남지 않게)."""
    path = db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, timeout=5)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA foreign_keys=ON")
        if conn.execute("PRAGMA user_version").fetchone()[0] != VERSION:
            _create(conn)
        yield conn
        conn.commit()
    finally:
        conn.close()


def _create(conn: sqlite3.Connection) -> None:
    conn.execute("BEGIN IMMEDIATE")  # Hook과 MCP가 동시에 처음 열어도 한쪽만 만든다
    have = conn.execute("PRAGMA user_version").fetchone()[0]
    if have == VERSION:
        conn.commit()
        return
    if have == 2:  # 쓰는 조건 칸만 더한다. 있던 노트는 그대로
        conn.execute("ALTER TABLE fixes ADD COLUMN applies_when TEXT NOT NULL DEFAULT ''")
        conn.execute(f"PRAGMA user_version={VERSION}")
        conn.commit()
        return
    if conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' LIMIT 1").fetchone():
        raise RuntimeError(f"{db_path()}는 예전 구조의 노트라 쓸 수 없습니다. 파일 이름을 바꾼 뒤 다시 실행하세요")
    for stmt in SCHEMA.split(";"):
        if stmt.strip():
            conn.execute(stmt)
    if os.environ.get("ERRNOTE_NO_SEED") != "1":
        from errnote.seed import load
        load(conn)
    conn.execute(f"PRAGMA user_version={VERSION}")
    conn.commit()


def _json(v) -> str:
    return json.dumps(v, ensure_ascii=False)


def clean_tags(tags: list[str] | None) -> list[str]:
    """소문자와 하이픈, 중복 없이."""
    out: list[str] = []
    for t in tags or []:
        t = re.sub(r"[^a-z0-9-]+", "-", str(t).strip().lower()).strip("-")
        if t and t not in out:
            out.append(t)
    return out


# --- 안에서 쓰는 저장 함수 (conn을 받는다) ---

def _insert_error(conn, project: str, scope: str, cause: str, tags: list[str] | None, source: str) -> int:
    now = now_kst()
    return conn.execute(
        "INSERT INTO errors (project, scope, cause, env_tags, source, created_at, updated_at) VALUES (?,?,?,?,?,?,?)",
        (project, scope, mask(cause), _json(clean_tags(tags)), source, now, now)).lastrowid


def _insert_signature(conn, error_id: int, raw: str) -> int:
    """같은 문구가 이미 있으면 그것을 쓴다."""
    raw = tidy(raw)
    sig = make_signature(raw)
    names, terms = _json(sorted(match.key_names(raw))), _json(sorted(match.key_terms(raw)))
    old = conn.execute("SELECT id FROM signatures WHERE error_id=? AND signature=? AND key_names=?",
                       (error_id, sig, names)).fetchone()
    if old:
        return old["id"]
    return conn.execute(
        "INSERT INTO signatures (error_id, signature, key_names, key_terms, error_raw, created_at) VALUES (?,?,?,?,?,?)",
        (error_id, sig, names, terms, raw[-MAX_RAW:], now_kst())).lastrowid


def _insert_fix(conn, error_id: int, fix: str, commands: list[str] | None, trust: str, applies_when: str = "") -> int:
    """같은 설명의 해결법이 있으면 새로 만들지 않고, 더 믿을 만한 표시로만 올린다. 쓰는 조건은 새로 주면 바꾼다."""
    if trust not in TRUST_ORDER:
        raise ValueError(f"trust는 {', '.join(TRUST_ORDER)} 중 하나여야 합니다")
    now, fix = now_kst(), mask(fix).strip()
    cmds = _json([mask(c) for c in commands or []])
    when = mask(applies_when or "").strip()
    if trust == BY_USER:  # 사용자가 기준을 바꾸면 예전 기준은 '확인됨'으로 내려간다
        conn.execute("UPDATE fixes SET trust=?, updated_at=? WHERE error_id=? AND trust=? AND fix<>?",
                     (VERIFIED, now, error_id, BY_USER, fix))
    old = conn.execute("SELECT * FROM fixes WHERE error_id=? AND fix=?", (error_id, fix)).fetchone()
    if old:
        best = min(old["trust"], trust, key=TRUST_ORDER.get)
        conn.execute("UPDATE fixes SET trust=?, fix_commands=CASE WHEN ?='[]' THEN fix_commands ELSE ? END, "
                     "applies_when=CASE WHEN ?='' THEN applies_when ELSE ? END, updated_at=? WHERE id=?",
                     (best, cmds, cmds, when, when, now, old["id"]))
        return old["id"]
    return conn.execute(
        "INSERT INTO fixes (error_id, fix, fix_commands, applies_when, trust, created_at, updated_at) "
        "VALUES (?,?,?,?,?,?,?)", (error_id, fix, cmds, when, trust, now, now)).lastrowid


def _reindex(conn, error_id: int) -> None:
    """에러 하나의 검색 내용을 다시 만든다."""
    conn.execute("DELETE FROM notes_fts WHERE rowid=?", (error_id,))
    e = conn.execute("SELECT * FROM errors WHERE id=?", (error_id,)).fetchone()
    if e is None:
        return

    def joined(sql: str) -> str:
        return "\n".join(r[0] for r in conn.execute(sql, (error_id,)))
    conn.execute(
        "INSERT INTO notes_fts (rowid, signature, error_raw, command, cause, fix, env_tags) VALUES (?,?,?,?,?,?,?)",
        (error_id, joined("SELECT signature FROM signatures WHERE error_id=?"),
         joined("SELECT error_raw FROM signatures WHERE error_id=?"),
         joined("SELECT DISTINCT command FROM occurrences WHERE error_id=?"),
         e["cause"], joined("SELECT fix || ' ' || applies_when || ' ' || fix_commands FROM fixes WHERE error_id=?"), e["env_tags"]))


def _full(conn, error_id: int) -> dict | None:
    e = conn.execute("SELECT * FROM errors WHERE id=?", (error_id,)).fetchone()
    if e is None:
        return None
    d = dict(e)
    d["env_tags"] = json.loads(d["env_tags"])
    d["signatures"] = [{"id": r["id"], "signature": r["signature"], "key_names": json.loads(r["key_names"])}
                       for r in conn.execute("SELECT * FROM signatures WHERE error_id=? ORDER BY id", (error_id,))]
    d["fixes"] = sorted(
        ({"id": r["id"], "fix": r["fix"], "fix_commands": json.loads(r["fix_commands"]),
          "applies_when": r["applies_when"], "trust": r["trust"],
          "hits": r["hits"],
          "used": conn.execute("SELECT count(*) FROM occurrences WHERE fix_id=? AND result=?",
                               (r["id"], SUCCESS)).fetchone()[0]}
         for r in conn.execute("SELECT * FROM fixes WHERE error_id=? ORDER BY updated_at DESC, id DESC", (error_id,))),
        key=lambda f: TRUST_ORDER[f["trust"]])
    d["times"] = conn.execute("SELECT count(*) FROM occurrences WHERE error_id=?", (error_id,)).fetchone()[0]
    return d


_VISIBLE = "(e.scope = '공통' OR e.project = ?)"


def _find_same(conn, project: str, raw: str) -> tuple[int, str] | None:
    """이 프로젝트 노트 → 공통 노트 순으로 원인이 같은 에러를 찾는다. 해결법이 있는 것을 먼저 본다."""
    rows = conn.execute(
        f"""SELECT s.*, e.scope, e.project, EXISTS(SELECT 1 FROM fixes f WHERE f.error_id=e.id) AS solved
            FROM signatures s JOIN errors e ON e.id = s.error_id WHERE {_VISIBLE}
            ORDER BY solved DESC, e.scope = '공통', e.updated_at DESC""", (project,)).fetchall()
    raw = tidy(raw)
    best = None
    for r in rows:
        why = match.same_cause(raw, r["signature"], set(json.loads(r["key_names"])), set(json.loads(r["key_terms"])))
        if why and (best is None or (r["solved"], r["scope"] != COMMON, why == "에러 문구가 같음") > best[0]):
            best = ((r["solved"], r["scope"] != COMMON, why == "에러 문구가 같음"), r["error_id"], why)
    return (best[1], best[2]) if best else None


# --- Hook이 쓰는 함수 ---

def record_failure(project: str, raw: str, command: str = "", program: str = "", session_id: str | None = None,
                   tool_use_id: str | None = None, env_tags: list[str] | None = None) -> dict | None:
    """실패 하나를 기록하고 {error, why, occurrence_id}를 돌려준다. 이미 처리한 tool_use_id면 None.

    원인이 같은 에러가 있으면 발생 기록만 더하고, 없으면 미해결 에러를 새로 만든다.
    """
    with connect() as conn:
        if tool_use_id and conn.execute("SELECT 1 FROM occurrences WHERE tool_use_id=?", (tool_use_id,)).fetchone():
            return None
        found = _find_same(conn, project, raw)
        error_id, why = found if found else (_insert_error(conn, project, PROJECT, "", env_tags, "hook"), None)
        sig_id = None
        if found is None or why.startswith(("핵심 단어", "항목 이름")):
            # 근거가 뚜렷한 새 문구만 붙인다. '비슷함'은 잘못 묶일 수 있어 붙이지 않는다
            sig_id = _insert_signature(conn, error_id, raw)
        else:
            r = conn.execute("SELECT id FROM signatures WHERE error_id=? AND signature=?",
                             (error_id, make_signature(tidy(raw)))).fetchone()
            sig_id = r["id"] if r else None
        now = now_kst()
        if session_id:
            # 이번 대화에서 해결법을 보여 줬는데 또 났으면 그 방법은 아직 통하지 않은 것
            again = conn.execute("UPDATE occurrences SET result=?, updated_at=? WHERE error_id=? AND session_id=? "
                                 "AND result='' AND shown=1", (FAILED, now, error_id, session_id)).rowcount
            conn.execute("UPDATE occurrences SET result=?, updated_at=? WHERE error_id=? AND session_id=? AND result=''",
                         (FAILED, now, error_id, session_id))
            if again:
                conn.execute("UPDATE errors SET status=? WHERE id=?", (UNRESOLVED, error_id))
        occ = conn.execute(
            """INSERT INTO occurrences (error_id, signature_id, command, program, session_id, tool_use_id,
                                        created_at, updated_at) VALUES (?,?,?,?,?,?,?,?)""",
            (error_id, sig_id, mask(command).strip()[:2000], program, session_id, tool_use_id, now, now)).lastrowid
        conn.execute("UPDATE errors SET updated_at=? WHERE id=?", (now, error_id))
        _reindex(conn, error_id)
        return {"error": _full(conn, error_id), "why": why, "occurrence_id": occ}


def mark_shown(occurrence_id: int, fix_ids: list[int]) -> None:
    with connect() as conn:
        conn.execute("UPDATE occurrences SET shown=1 WHERE id=?", (occurrence_id,))
        conn.executemany("UPDATE fixes SET hits=hits+1 WHERE id=?", [(i,) for i in fix_ids])


def solved_causes(project: str, limit: int = 10) -> list[dict]:
    """이 프로젝트에서 해결한 에러의 원인 목록 (문구가 다른 같은 에러를 Claude가 알아보게)."""
    with connect() as conn:
        ids = [r["id"] for r in conn.execute(
            "SELECT id FROM errors e WHERE project=? AND scope=? AND EXISTS(SELECT 1 FROM fixes f WHERE f.error_id=e.id) "
            "ORDER BY updated_at DESC LIMIT ?", (project, PROJECT, limit))]
        return [_full(conn, i) for i in ids]


def mark_success(session_id: str, programs: list[str]) -> list[int]:
    """이번 대화의 미해결 발생 중 같은 프로그램이 성공한 것에 '해결된 듯' 표시하고 에러 id를 돌려준다."""
    if not session_id or not programs:
        return []
    with connect() as conn:
        done = []
        for r in conn.execute("SELECT o.*, (SELECT key_terms FROM signatures s WHERE s.id=o.signature_id) AS terms "
                              "FROM occurrences o WHERE session_id=? AND result='' AND resolved_hint=0",
                              (session_id,)).fetchall():
            missing = f"명령 {r['program']}" in json.loads(r["terms"] or "[]")
            if r["program"] in programs or missing:  # 없는 명령은 다른 프로그램으로 해결하는 일이 많다
                conn.execute("UPDATE occurrences SET resolved_hint=1, updated_at=? WHERE id=?", (now_kst(), r["id"]))
                done.append(r["error_id"])
        return done


def take_reminders(session_id: str) -> list[dict]:
    """해결된 듯한데 기록이 없는 에러. 한 번 돌려준 것은 다시 나오지 않는다.

    믿을 만한 해결법을 보여 준 뒤 바로 성공한 것은 묻지 않고 성공으로 남긴다.
    이때 쓴 해결법은 보여 준 것이 하나뿐일 때만 그것으로 적고, 여러 개면 비워 둔다.
    """
    with connect() as conn:
        rows = conn.execute("SELECT * FROM occurrences WHERE session_id=? AND result='' AND resolved_hint=1 "
                            "AND reminded=0", (session_id,)).fetchall()
        out = []
        for r in rows:
            conn.execute("UPDATE occurrences SET reminded=1 WHERE id=?", (r["id"],))
            e = _full(conn, r["error_id"])
            if e and r["shown"] and e["status"] == RESOLVED and e["fixes"] and e["fixes"][0]["trust"] != UNVERIFIED:
                used = e["fixes"][0]["id"] if len(e["fixes"]) == 1 else None
                conn.execute("UPDATE occurrences SET result=?, fix_id=? WHERE id=?", (SUCCESS, used, r["id"]))
                continue
            if e and not any(x["id"] == e["id"] for x in out):
                out.append({**e, "command": r["command"], "shown": r["shown"]})
        return out


# --- MCP가 쓰는 함수 ---

def get(error_id: int, project: str | None = None) -> dict | None:
    """에러 하나의 전체 내용. project를 주면 이 프로젝트와 공통 노트의 것만."""
    with connect() as conn:
        d = _full(conn, error_id)
        if d is None or (project and d["scope"] != COMMON and d["project"] != project):
            return None
        d["occurrences"] = [dict(r) for r in conn.execute(
            "SELECT id, command, session_id, fix_id, result, created_at FROM occurrences WHERE error_id=? "
            "ORDER BY id DESC LIMIT 20", (error_id,))]
        return d


def record_fix(project: str, cause: str, fix: str, fix_commands: list[str] | None = None,
               env_tags: list[str] | None = None, error_id: int | None = None, error_raw: str = "",
               command: str = "", scope: str | None = None, trust: str = VERIFIED, source: str = "manual",
               applies_when: str = "") -> dict:
    """원인·해결법을 저장하고 '해결'로 바꾼다. 다른 방법으로 고쳤으면 앞의 해결법을 지우지 않고 더한다.

    error_id가 없으면 error_raw(에러 원문이나 증상)로 같은 에러를 찾고, 없으면 새로 만든다.
    scope를 안 주면 지금 분류를 그대로 쓴다 (새 에러는 프로젝트 노트).
    공통 노트의 에러에 프로젝트 해결법을 정하면 공통은 그대로 두고 이 프로젝트 것을 따로 만든다.
    """
    if scope not in (None, PROJECT, COMMON):
        raise ValueError(f"scope는 {PROJECT}, {COMMON} 중 하나여야 합니다")
    if not fix.strip():
        raise ValueError("fix(어떻게 고쳤는지)가 비어 있습니다")
    with connect() as conn:
        if error_id is None:
            if not error_raw.strip():
                raise ValueError("error_id나 error_raw(에러 원문 또는 증상) 중 하나는 있어야 합니다")
            found = _find_same(conn, project, error_raw)
            error_id = found[0] if found else _insert_error(conn, project, scope or PROJECT, cause, env_tags, source)
            sig_id = _insert_signature(conn, error_id, error_raw)
            now = now_kst()
            conn.execute("INSERT INTO occurrences (error_id, signature_id, command, created_at, updated_at) "
                         "VALUES (?,?,?,?,?)", (error_id, sig_id, mask(command), now, now))
        row = conn.execute("SELECT * FROM errors WHERE id=?", (error_id,)).fetchone()
        if row is None or (row["scope"] != COMMON and row["project"] != project):
            raise ValueError(f"이 프로젝트 노트에 에러 #{error_id}가 없습니다")
        if row["scope"] == COMMON and scope == PROJECT:
            error_id = _copy_to_project(conn, row, project)
        scope = scope or row["scope"]
        fix_id = _insert_fix(conn, error_id, fix, fix_commands, trust, applies_when)
        now = now_kst()
        tags = clean_tags(json.loads(row["env_tags"]) + (env_tags or []))
        conn.execute("UPDATE errors SET cause=CASE WHEN ?='' THEN cause ELSE ? END, env_tags=?, scope=?, status=?, "
                     "updated_at=? WHERE id=?", (cause, mask(cause), _json(tags), scope, RESOLVED, now, error_id))
        result = "" if trust == UNVERIFIED else SUCCESS
        last = conn.execute("SELECT id FROM occurrences WHERE error_id=? ORDER BY id DESC LIMIT 1", (error_id,)).fetchone()
        if last and result:
            conn.execute("UPDATE occurrences SET fix_id=?, result=?, updated_at=? WHERE id=?",
                         (fix_id, result, now, last["id"]))
        _reindex(conn, error_id)
        return _full(conn, error_id)


def _copy_to_project(conn, common: sqlite3.Row, project: str) -> int:
    new = _insert_error(conn, project, PROJECT, common["cause"], json.loads(common["env_tags"]), "manual")
    conn.execute("INSERT INTO signatures (error_id, signature, key_names, key_terms, error_raw, created_at) "
                 "SELECT ?, signature, key_names, key_terms, error_raw, created_at FROM signatures WHERE error_id=?",
                 (new, common["id"]))
    last = conn.execute("SELECT id FROM occurrences WHERE error_id=? ORDER BY id DESC LIMIT 1",
                        (common["id"],)).fetchone()
    if last:
        conn.execute("UPDATE occurrences SET error_id=?, signature_id=NULL WHERE id=?", (new, last["id"]))
    return new


def confirm_fix(project: str, error_id: int, fix_id: int, trust: str = VERIFIED) -> dict:
    """노트에 있던 해결법을 그대로 써서 성공했을 때. '확인 안 됨'은 '확인됨'으로 올라간다."""
    with connect() as conn:
        d = _full(conn, error_id)
        f = next((x for x in d["fixes"] if x["id"] == fix_id), None) if d else None
        if f is None or (d["scope"] != COMMON and d["project"] != project):
            have = ", ".join(str(x["id"]) for x in d["fixes"]) if d else "없음"
            raise ValueError(f"에러 #{error_id}에 해결법 {fix_id}번이 없습니다. 있는 해결법 번호: {have}")
    return record_fix(project, "", f["fix"], error_id=error_id, scope=d["scope"],
                      trust=min(trust, f["trust"], key=TRUST_ORDER.get))


def _fts_query(query: str) -> str:
    """한글은 조사가 붙어도 찾게 앞부분으로 찾는다. 예: 포트가 → 포트*"""
    words: list[str] = []
    for w in _WORD.findall(query.lower()):
        if len(w) < 2 or w in _STOPWORDS or w.isdigit():
            continue
        term = f'"{w[:2] if len(w) <= 4 else w[:-2]}"*' if re.search("[가-힣]", w) else f'"{w}"'
        if term not in words:
            words.append(term)
    return " OR ".join(words[:40])


def search(project: str, query: str, env_tags: list[str] | None = None, limit: int = 5) -> list[dict]:
    """에러 메시지나 증상으로 이 프로젝트 노트와 공통 노트를 찾는다. 해결법이 있는 것만.

    순서: 원인이 같다고 확인된 것 → 프로젝트 노트 → 해결법 우선순위 → 환경 태그 겹침 → BM25.
    """
    fts = _fts_query(make_signature(query) + "\n" + query)
    if not fts:
        return []
    want = set(clean_tags(env_tags))
    with connect() as conn:
        same = _find_same(conn, project, query)
        rows = conn.execute(
            f"""SELECT e.id, bm25(notes_fts, 5.0, 1.0, 1.0, 3.0, 2.0, 0.5) AS rank
                FROM notes_fts JOIN errors e ON e.id = notes_fts.rowid
                WHERE notes_fts MATCH ? AND {_VISIBLE} AND EXISTS(SELECT 1 FROM fixes f WHERE f.error_id=e.id)
                ORDER BY rank LIMIT ?""", (fts, project, max(limit, 1) * 4)).fetchall()
        scores = {r["id"]: round(-r["rank"], 3) for r in rows}
        if same and same[0] not in scores and _full(conn, same[0])["fixes"]:
            scores[same[0]] = 0.0
        out = []
        for i, score in scores.items():
            d = _full(conn, i)
            d.update(score=score, why=same[1] if same and same[0] == i else "검색어가 겹침 (같은 에러인지 확인 필요)",
                     env_match=sorted(want & set(d["env_tags"])))
            out.append(d)
    out.sort(key=lambda d: (not (same and same[0] == d["id"]), d["scope"] == COMMON,
                            TRUST_ORDER[d["fixes"][0]["trust"]] if want or same else 0, -len(d["env_match"]), -d["score"]))
    return out[:limit]


def list_unresolved(project: str, limit: int = 30) -> list[dict]:
    with connect() as conn:
        ids = [r["id"] for r in conn.execute("SELECT id FROM errors WHERE project=? AND status=? "
                                             "ORDER BY updated_at DESC, id DESC LIMIT ?", (project, UNRESOLVED, limit))]
        return [_full(conn, i) for i in ids]


def merge(project: str, error_id: int, into_id: int) -> dict:
    """문구가 달라도 원인이 같은 에러를 하나로 묶는다. error_id의 문구·해결법·발생 기록이 into_id로 옮겨진다."""
    with connect() as conn:
        a, b = _full(conn, error_id), _full(conn, into_id)
        if error_id == into_id or not a or not b or a["project"] != project \
                or (b["scope"] != COMMON and b["project"] != project):
            raise ValueError("묶을 수 없습니다. 이 프로젝트 노트에 있는 서로 다른 에러 번호 두 개가 필요합니다")
        moved = {f["id"]: _insert_fix(conn, into_id, f["fix"], f["fix_commands"],
                                      VERIFIED if f["trust"] == BY_USER else f["trust"], f["applies_when"])
                 for f in a["fixes"]}
        for old, new in moved.items():
            conn.execute("UPDATE occurrences SET fix_id=? WHERE fix_id=?", (new, old))
        conn.execute("UPDATE signatures SET error_id=? WHERE error_id=?", (into_id, error_id))
        conn.execute("UPDATE occurrences SET error_id=? WHERE error_id=?", (into_id, error_id))
        conn.execute("DELETE FROM errors WHERE id=?", (error_id,))
        conn.execute("UPDATE errors SET updated_at=? WHERE id=?", (now_kst(), into_id))
        _reindex(conn, error_id)
        _reindex(conn, into_id)
        return _full(conn, into_id)


def split(project: str, signature_id: int) -> dict:
    """잘못 묶은 문구를 떼어 미해결 에러로 되돌린다."""
    with connect() as conn:
        s = conn.execute("SELECT s.*, e.project, e.env_tags FROM signatures s JOIN errors e ON e.id=s.error_id "
                         "WHERE s.id=?", (signature_id,)).fetchone()
        if s is None or s["project"] != project:
            raise ValueError(f"이 프로젝트 노트에 문구 {signature_id}가 없습니다")
        new = _insert_error(conn, project, PROJECT, "", json.loads(s["env_tags"]), "manual")
        conn.execute("UPDATE signatures SET error_id=? WHERE id=?", (new, signature_id))
        conn.execute("UPDATE occurrences SET error_id=?, fix_id=NULL WHERE signature_id=?", (new, signature_id))
        _reindex(conn, s["error_id"])
        _reindex(conn, new)
        return _full(conn, new)


def rules(project: str) -> list[dict]:
    with connect() as conn:
        return [{"id": r["id"], "rule": r["rule"]}
                for r in conn.execute("SELECT * FROM rules WHERE project=? ORDER BY id", (project,))]


def add_rule(project: str, rule: str) -> list[dict]:
    rule = mask(rule).strip()
    if not rule:
        raise ValueError("rule이 비어 있습니다")
    with connect() as conn:
        if not conn.execute("SELECT 1 FROM rules WHERE project=? AND rule=?", (project, rule)).fetchone():
            conn.execute("INSERT INTO rules (project, rule, created_at) VALUES (?,?,?)", (project, rule, now_kst()))
    return rules(project)


def delete_rule(project: str, rule_id: int) -> list[dict]:
    with connect() as conn:
        if not conn.execute("DELETE FROM rules WHERE project=? AND id=?", (project, rule_id)).rowcount:
            raise ValueError(f"이 프로젝트에 규칙 #{rule_id}가 없습니다")
    return rules(project)
