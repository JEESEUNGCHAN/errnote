"""공통 노트 불러오기, 지난 기록 가져오기, MCP 서버."""
import asyncio
import json
import os
import sys
from pathlib import Path

import pytest

from errnote import db, history, seed

ROOT = Path(__file__).resolve().parents[1]
SEEDS = {p.stem: seed.parse(p.read_text(encoding="utf-8")) for p in seed.SEED_DIR.glob("*.md") if p.name != "README.md"}


@pytest.fixture(autouse=True)
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("ERRNOTE_DB", str(tmp_path / "t.db"))
    monkeypatch.delenv("ERRNOTE_NO_SEED", raising=False)


def test_ten_seeds():
    assert len(SEEDS) == 10


@pytest.mark.parametrize("name", list(SEEDS))
def test_each_seed_error_finds_its_own_fix(name):
    for raw in SEEDS[name]["errors"]:
        e = db.record_failure("p", raw, session_id=raw[:20])["error"]
        assert e["fixes"] and e["fixes"][0]["fix"] == SEEDS[name]["fix"], raw
        assert e["fixes"][0]["trust"] == "확인 안 됨"


def _line(kind, **block):
    return {"type": kind, "cwd": block.pop("cwd"), "timestamp": "2026-12-01T00:00:00Z", "message": {"content": [block]}}


def _run(cwd, n, command, text, error=False, tool="Bash", **inp):
    return [_line("assistant", cwd=cwd, type="tool_use", id=n, name=tool, input=inp or {"command": command}),
            _line("user", cwd=cwd, type="tool_result", tool_use_id=n, content=text, is_error=error)]


def test_past_errors_are_found_once_and_saved_only_as_unverified(tmp_path, monkeypatch):
    proj = tmp_path / "proj"
    (proj / ".git").mkdir(parents=True)
    project = db.project_of(proj)
    monkeypatch.setattr(history, "LOGS", tmp_path / "logs")
    import re
    folder = tmp_path / "logs" / re.sub(r"[^A-Za-z0-9]", "-", str(proj))
    folder.mkdir(parents=True)
    tb = ('Exit code 1\nTraceback (most recent call last):\n  File "a.py", line 3, in <module>\n'
          '    x = v["summary"].split()\nAttributeError: \'NoneType\' object has no attribute \'split\'\ntoken=abcdef123456')
    cwd = str(proj)
    log = [*_run(cwd, "1", "python a.py", tb, True),
           *_run(cwd, "2", "", "ok", tool="Edit", file_path="a.py", old_string='v["summary"]', new_string='v["title"]'),
           *_run(cwd, "3", "python a.py", "done"),
           *_run(cwd, "4", "ls nothing", "ls: cannot access 'nothing': No such file", True),
           *_run(cwd, "5", "python never.py", tb.replace("summary", "other"), True)]
    for name in ("a.jsonl", "copy.jsonl"):  # 복사된 기록은 한 번만 센다
        (folder / name).write_text("\n".join(json.dumps(x) for x in log), encoding="utf-8")
    found = history.candidates(project)
    assert len(found) == 1 and found[0]["times"] == 1
    assert 'v["title"]' in found[0]["examples"][0]["what_changed"][0]
    assert "abcdef123456" not in json.dumps(found)

    saved = history.save(project, [{"error": found[0]["error"], "cause": "요약이 빔", "fix": "제목을 넣는다"}])
    assert saved[0]["fixes"][0]["trust"] == "확인 안 됨"
    assert history.candidates(project) == []


def test_mcp_server_over_stdio(tmp_path):
    """MCP 서버를 실제로 켜서 검색, 저장, 잘못 쓴 이유 표시를 확인한다."""
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client
    params = StdioServerParameters(command=sys.executable, args=[str(ROOT / "mcp_server/server.py")], cwd=str(tmp_path),
                                   env={**os.environ, "CLAUDE_PROJECT_DIR": str(tmp_path), "PYTHONIOENCODING": "utf-8"})

    async def go():
        async with stdio_client(params) as (r, w), ClientSession(r, w) as s:
            await s.initialize()
            names = {t.name for t in (await s.list_tools()).tools}
            saved = await s.call_tool("record_fix", {"error_raw": "포트는 열렸는데 값이 안 들어옴", "cause": "다른 프로그램이 사용 중",
                                                     "fix": "먼저 쓰던 프로그램을 끈다", "trust": "내가 정함"})
            found = await s.call_tool("search_errors", {"query": "포트 값이 안 들어와"})
            bad = await s.call_tool("record_fix", {"error_id": 999, "fix_id": 1})
            return names, saved.content[0].text, found.content[0].text, bad.content[0].text
    names, saved, found, bad = asyncio.run(go())
    assert {"search_errors", "record_fix", "link_error", "project_rules", "find_past_errors"} <= names
    assert "내가 정함" in saved and "먼저 쓰던 프로그램을 끈다" in found
    assert "해결법 1번이 없습니다" in bad
