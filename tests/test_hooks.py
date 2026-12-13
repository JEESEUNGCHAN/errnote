"""Hook을 Claude 없이 stdin JSON으로 단독 실행한다."""
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

from errnote import db

ROOT = Path(__file__).resolve().parents[1]
TB = ('Traceback (most recent call last):\n  File "C:\\x\\run.py", line 9, in <module>\n'
      '    text = v["summary"][:40]\nTypeError: \'NoneType\' object is not subscriptable')


@pytest.fixture
def proj(tmp_path, monkeypatch):
    p = tmp_path / "proj"
    (p / ".git").mkdir(parents=True)
    monkeypatch.setenv("ERRNOTE_DB", str(tmp_path / "t.db"))
    monkeypatch.setenv("ERRNOTE_NO_SEED", "1")
    monkeypatch.setenv("CLAUDE_PROJECT_DIR", str(p))
    return p


def run(name: str, **event) -> subprocess.CompletedProcess:
    event = {"session_id": "s1", "tool_name": "Bash", **event}
    return subprocess.run([sys.executable, str(ROOT / "hooks" / name)],
                          input=json.dumps(event).encode("utf-8"), capture_output=True, env=os.environ.copy())


def fail(command="python run.py", error="Exit code 1\n" + TB, **kw) -> str:
    r = run("capture-error.py", tool_input={"command": command}, error=error, **kw)
    assert r.returncode == 0 and not r.stderr, r.stderr.decode("utf-8")
    return json.loads(r.stdout)["hookSpecificOutput"]["additionalContext"] if r.stdout else ""


def ok(command="python run.py", stdout="done") -> str:
    r = run("mark-success.py", tool_input={"command": command}, tool_response={"stdout": stdout, "stderr": ""})
    assert r.returncode == 0 and not r.stderr, r.stderr.decode("utf-8")
    return json.loads(r.stdout)["hookSpecificOutput"]["additionalContext"] if r.stdout else ""


def test_whole_flow(proj):
    """처음 실패 → 해결 → 기록 요구 → 기록 → 새 대화에서 정한 방법 제시."""
    assert "#1" in fail()
    ok()
    r = run("remind-unresolved.py")
    assert r.returncode == 2 and "#1" in r.stderr.decode("utf-8")
    assert run("remind-unresolved.py").returncode == 0  # 한 번만 묻는다

    db.record_fix(db.project_of(proj), "요약이 null", "제목으로 대신함", error_id=1, trust=db.BY_USER)
    text = fail(command="python other.py", session_id="s2",
                error=TB.replace("[:40]", ".split()").replace("TypeError: 'NoneType' object is not subscriptable",
                                                              "AttributeError: 'NoneType' object has no attribute 'split'"))
    assert "[내가 정함, 1번 성공] 제목으로 대신함" in text and "summary" in text


def test_known_fix_asks_to_check_cause_first(proj):
    """원인 확인이 해결법보다 먼저 나오고, 쓰는 조건과 원인이 다를 때 할 일이 함께 나온다."""
    fail()
    db.record_fix(db.project_of(proj), "요약이 null", "제목으로 대신함", error_id=1, trust=db.BY_USER,
                  applies_when="요약이 데이터 어디에도 없을 때")
    text = fail(session_id="s2")
    assert text.index("원인이 같은지 확인") < text.index("제목으로 대신함")
    assert "쓰는 조건: 요약이 데이터 어디에도 없을 때" in text
    assert "원인이 다르면 위 해결법을 쓰지 말고" in text and "applies_when=" in text


def test_hidden_failure_is_captured(proj):
    assert "#1" in ok('python run.py; echo "exit=$?"', TB + "\nexit=1")
    assert len(db.list_unresolved(db.project_of(proj))) == 1


def test_huge_output_does_not_slow_hook(proj):
    t = time.perf_counter()
    assert "#1" in ok('python run.py; echo "exit=$?"', "x" * 300_000 + "\n" + "로그 줄 a/b/c.py 123\n" * 5000 + TB + "\nexit=1")
    assert time.perf_counter() - t < 2


def test_rules_are_shown_even_for_new_error(proj):
    db.add_rule(db.project_of(proj), "포트 번호를 바꾸지 않는다")
    assert "포트 번호를 바꾸지 않는다" in fail()


def test_noise_is_not_recorded(proj):
    assert fail("grep foo a.txt", "Exit code 1") == ""
    assert db.list_unresolved(db.project_of(proj)) == []


def test_stop_hook_active_passes(proj):
    assert run("remind-unresolved.py", stop_hook_active=True).returncode == 0


@pytest.mark.parametrize("name", ["capture-error.py", "mark-success.py", "remind-unresolved.py"])
def test_hook_never_blocks_on_broken_input(proj, name):
    r = subprocess.run([sys.executable, str(ROOT / "hooks" / name)], input=b"not json", capture_output=True)
    assert r.returncode == 0


def test_hook_is_fast(proj):
    ok()
    t = time.perf_counter()
    for _ in range(5):
        ok()
    assert (time.perf_counter() - t) / 5 < 1.0  # 목표는 0.5초. 시험 PC가 바쁠 때를 생각해 넉넉히
