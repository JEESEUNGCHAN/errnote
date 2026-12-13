"""KB 모듈(normalize, mask, db) 단독 테스트. DB는 임시 파일을 쓴다."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from errnote import db  # noqa: E402
from errnote.mask import mask  # noqa: E402
from errnote.normalize import signature, split_exit_code  # noqa: E402

# 2단계에서 실제로 받은 PostToolUseFailure의 error 값
HOOK_ERROR = (
    "Exit code 1\nTraceback (most recent call last):\r\n"
    '  File "<string>", line 1, in <module>\r\n'
    "ModuleNotFoundError: No module named 'nope'"
)


@pytest.fixture(autouse=True)
def temp_db(tmp_path, monkeypatch):
    monkeypatch.setenv("ERRNOTE_DB", str(tmp_path / "t.db"))
    monkeypatch.setenv("ERRNOTE_NO_SEED", "1")


# --- normalize ---

def test_split_exit_code():
    code, rest = split_exit_code(HOOK_ERROR)
    assert code == 1
    assert rest.startswith("Traceback")
    assert "\r" not in rest


def test_signature_keeps_error_line_only():
    assert signature(HOOK_ERROR) == "ModuleNotFoundError: No module named 'nope'"


def test_signature_same_for_different_paths_and_lines():
    a = 'File "C:\\Users\\a\\생성형 심화\\x.py", line 12\nPermissionError: [Errno 13] Permission denied: \'C:\\tmp\\a.db\''
    b = 'File "/home/ubuntu/proj/x.py", line 98\nPermissionError: [Errno 13] Permission denied: \'/var/data/b.db\''
    assert signature(a) == signature(b) == "PermissionError: [Errno <N>] Permission denied: '<PATH>'"


def test_signature_hides_hex_uuid_time_url():
    s = signature(
        "2026-12-12T13:16:20+09:00 ERROR request 3f2a9c1e-1b2c-4d5e-8f90-123456789abc failed "
        "at 0x7ffd1234 https://example.com/api/v1"
    )
    assert s == "ERROR request <HEX> failed at <HEX> <URL>"


def test_signature_falls_back_to_last_lines():
    assert signature("some\nplain\noutput\nhere") == "plain | output | here"


def test_signature_powershell_not_recognized():
    s = signature("claude : 'claude' 용어가 cmdlet, 함수, 스크립트 파일 또는 실행할 수 있는 프로그램 이름으로 인식되지 않습니다.\n"
                  "위치 줄:1 문자:1\n+ claude\n    + CategoryInfo          : ObjectNotFound: (claude:String) [], CommandNotFoundException")
    assert "CommandNotFoundException" in s


def test_signature_uses_last_traceback_only():
    """소스 코드를 같이 출력해도 마지막 예외 줄만 본다."""
    out = ("except ValueError:  # error 처리\n" + HOOK_ERROR + "\nexit=1\nerror.log")
    assert signature(out) == "ModuleNotFoundError: No module named 'nope'"


def test_signature_keeps_path_cause_marks():
    forbidden = signature("OSError: [Errno 22] Invalid argument: 'C:\\\\out\\\\what?.txt'")
    escaped = signature("OSError: [Errno 22] Invalid argument: 'C:\\\\data\\new.txt'")
    assert "<PATH:금지문자>" in forbidden and "<PATH:이스케이프>" in escaped


def test_git_bash_octal_path_is_hidden():
    s = signature("ls: cannot access '/c/Users/'$'\\354\\247\\200''/a.txt': No such file or directory")
    assert s == "ls: cannot access <PATH>: No such file or directory"


# --- mask ---

@pytest.mark.parametrize("secret", [
    "AKIAIOSFODNN7EXAMPLE",
    "sk-ant-api03-abcdefghijklmnopqrstuvwxyz012345",
    "ghp_abcdefghijklmnopqrstuvwxyz0123456789",
])
def test_mask_known_tokens(secret):
    out = mask(f"key is {secret} here")
    assert secret not in out and "***" in out


@pytest.mark.parametrize("text, leaked", [
    ("password=hunter2", "hunter2"),
    ('{"api_key": "abc123xyz"}', "abc123xyz"),
    ("aws_secret_access_key = wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY", "wJalrXUtnFEMI"),
    ("Authorization: Bearer abcdefghijklmnop.qrstuv", "abcdefghijklmnop"),
    ("git clone https://user:s3cretpw@github.com/a/b.git", "s3cretpw"),
    ("mysql --password hunter2", "hunter2"),
    ("-----BEGIN RSA PRIVATE KEY-----\nMIIEow\n-----END RSA PRIVATE KEY-----", "MIIEow"),
])
def test_mask_key_values(text, leaked):
    assert leaked not in mask(text)


def test_mask_leaves_normal_text():
    t = "ssh -i key.pem -p 22 ubuntu@1.2.3.4\nModuleNotFoundError: No module named 'nope'"
    assert mask(t) == t


# --- db ---

A, B = "c:\\proj-a", "c:\\proj-b"


def tb(code: str, exc: str) -> str:
    return f'Exit code 1\nTraceback (most recent call last):\n  File "C:\\x\\run.py", line 9, in <module>\n    {code}\n{exc}'


# 산학프로젝트에서 실제로 난 빈 요약 에러 세 가지 모양
SPLIT = tb('words = v["summary"].split()', "AttributeError: 'NoneType' object has no attribute 'split'")
SLICE = tb("text = v['summary'][:40]", "TypeError: 'NoneType' object is not subscriptable")
STRIP = tb('s = row.get("summary").strip()', "AttributeError: 'NoneType' object has no attribute 'strip'")
OTHER = tb('n = cfg["port"].split()', "AttributeError: 'NoneType' object has no attribute 'split'")
PORT = tb("server = Server((HOST, PORT), Handler)", "OSError: [WinError 10048] 각 소켓 주소는 하나만 사용할 수 있습니다")
ZIP = "Exit code 127\n/usr/bin/bash: line 1: zip: command not found"


def fail(raw, project=A, session="s1", program="python run.py", tool=None):
    return db.record_failure(project, raw, "python run.py", program, session, tool)


def solve(raw, fix, project=A, **kw):
    return db.record_fix(project, "원인", fix, error_raw=raw, **kw)


def test_failure_is_masked_before_saving():
    e = fail("Exit code 1\nerror: bad token=abcdef123456")["error"]
    with db.connect() as conn:
        raw = conn.execute("SELECT error_raw FROM signatures").fetchone()[0]
    assert "abcdef123456" not in raw and e["status"] == "미해결" and e["created_at"].endswith("+09:00")


def test_same_tool_use_is_recorded_once():
    assert fail(SPLIT, tool="t1") and fail(SPLIT, tool="t1") is None


def test_three_summary_errors_are_one_error():
    solve(SPLIT, "제목으로 대신함", trust=db.BY_USER)
    for raw in (SLICE, STRIP, SPLIT):
        r = fail(raw, session=raw[-9:])
        assert r["error"]["fixes"][0]["fix"] == "제목으로 대신함"
        assert "summary" in r["why"]
    e = db.get(1)
    assert len(e["signatures"]) == 3 and e["times"] == 4


def test_different_cause_is_not_matched():
    solve(SPLIT, "제목으로 대신함")
    solve("OSError: [Errno 22] Invalid argument: 'C:\\\\out\\\\what?.txt'", "금지 문자 빼기")
    solve("ModuleNotFoundError: No module named 'requests'", "pip install requests")
    solve(ZIP, "파이썬 zipfile 사용")
    for raw in (OTHER, "OSError: [Errno 22] Invalid argument: 'C:\\\\data\\new.txt'",
                "ModuleNotFoundError: No module named 'nope'", "Exit code 127\nbash: line 1: pdftoppm: command not found",
                tb("f(1)", "TypeError: f() takes 0 positional arguments but 1 was given")):
        assert fail(raw)["error"]["fixes"] == [], raw


def test_project_notes_do_not_leak_but_common_notes_do():
    solve(PORT, "이전 서버를 끔", project=A)
    solve(ZIP, "파이썬 zipfile 사용", project=A, scope=db.COMMON)
    assert fail(PORT, project=B)["error"]["fixes"] == []
    assert fail(ZIP, project=B)["error"]["fixes"][0]["fix"] == "파이썬 zipfile 사용"
    assert db.search(B, "포트 소켓 주소") == [] and db.search(A, "포트 소켓 주소")


def test_user_decision_comes_first_and_old_fix_is_kept():
    e = solve(PORT, "포트를 8766으로 바꿈")
    db.record_fix(A, "", "이전 서버를 끔", error_id=e["id"], trust=db.BY_USER)
    e = db.record_fix(A, "", "포트를 환경변수로 받음", error_id=e["id"])
    assert [f["trust"] for f in e["fixes"]] == ["내가 정함", "확인됨", "확인됨"]
    e = db.record_fix(A, "", "포트를 9000으로 고정", error_id=e["id"], trust=db.BY_USER)  # 사용자가 기준을 바꿈
    assert [f["fix"] for f in e["fixes"] if f["trust"] == "내가 정함"] == ["포트를 9000으로 고정"]
    assert len(e["fixes"]) == 4


def test_applies_when_is_kept_and_carried():
    """쓰는 조건은 저장되고, 조건 없이 같은 방법을 다시 기록해도 지워지지 않고, 묶어도 따라간다."""
    e = solve(SLICE, "제목을 넣음", trust=db.BY_USER, applies_when="요약이 데이터 어디에도 없을 때")
    assert e["fixes"][0]["applies_when"] == "요약이 데이터 어디에도 없을 때"
    e = db.confirm_fix(A, e["id"], e["fixes"][0]["id"])
    assert e["fixes"][0]["applies_when"] == "요약이 데이터 어디에도 없을 때"
    e = db.record_fix(A, "", "detail.summary를 읽음", error_id=e["id"], applies_when="요약이 detail 안에 있을 때")
    assert [f["applies_when"] for f in e["fixes"]] == ["요약이 데이터 어디에도 없을 때", "요약이 detail 안에 있을 때"]
    assert e["cause"] == "원인"  # cause를 비우면 처음 원인이 남는다
    assert db.search(A, "detail 안에")[0]["id"] == e["id"]
    other = fail(PORT)["error"]
    db.record_fix(A, "포트", "이전 서버를 끔", error_id=other["id"], applies_when="이 프로젝트가 띄운 서버일 때")
    merged = db.merge(A, other["id"], e["id"])
    assert "이 프로젝트가 띄운 서버일 때" in [f["applies_when"] for f in merged["fixes"]]


def test_version_2_note_gets_applies_when(tmp_path, monkeypatch):
    """예전(2) 노트는 지우지 않고 쓰는 조건 칸만 더한다."""
    import sqlite3
    path = tmp_path / "old.db"
    monkeypatch.setenv("ERRNOTE_DB", str(path))
    conn = sqlite3.connect(path)
    for stmt in db.SCHEMA.replace("    applies_when TEXT NOT NULL DEFAULT '',\n", "").split(";"):
        if stmt.strip():
            conn.execute(stmt)
    conn.execute("INSERT INTO errors (project, created_at, updated_at) VALUES (?, 'x', 'x')", (A,))
    conn.execute("INSERT INTO fixes (error_id, fix, created_at, updated_at) VALUES (1, '이전 서버를 끔', 'x', 'x')")
    conn.execute("PRAGMA user_version=2")
    conn.commit()
    conn.close()
    e = db.get(1)
    assert e["fixes"][0] == {**e["fixes"][0], "fix": "이전 서버를 끔", "applies_when": ""}
    with db.connect() as conn:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == db.VERSION


def test_project_decision_on_common_error_makes_project_copy():
    common = solve(ZIP, "파이썬 zipfile 사용", scope=db.COMMON)
    mine = db.record_fix(B, "", "tar를 사용", error_id=common["id"], scope=db.PROJECT, trust=db.BY_USER)
    assert mine["id"] != common["id"] and mine["project"] == B
    assert fail(ZIP, project=B)["error"]["fixes"][0]["fix"] == "tar를 사용"
    assert fail(ZIP, project=A)["error"]["fixes"][0]["fix"] == "파이썬 zipfile 사용"


def test_unverified_fix_becomes_verified():
    e = solve(PORT, "이전 서버를 끔", trust=db.UNVERIFIED)
    assert e["fixes"][0]["trust"] == "확인 안 됨"
    assert db.confirm_fix(A, e["id"], e["fixes"][0]["id"])["fixes"][0]["trust"] == "확인됨"


def test_shown_fix_that_fails_again_reopens_error():
    solve(PORT, "이전 서버를 끔")
    r = fail(PORT)
    db.mark_shown(r["occurrence_id"], [r["error"]["fixes"][0]["id"]])
    assert fail(PORT)["error"]["status"] == "미해결"
    assert db.get(1)["fixes"][0]["hits"] == 1


def test_reminder_once_after_same_program_succeeds():
    fail(SPLIT, program="python run.py")
    assert db.take_reminders("s1") == []
    assert db.mark_success("s1", ["python other.py"]) == []
    assert db.mark_success("s2", ["python run.py"]) == []
    assert db.mark_success("s1", ["python run.py"]) == [1]
    assert [e["id"] for e in db.take_reminders("s1")] == [1]
    assert db.take_reminders("s1") == []


def test_missing_command_is_solved_by_another_program():
    fail(ZIP, program="zip")
    assert db.mark_success("s1", ["python -c"]) == [1]


def test_no_reminder_when_trusted_fix_was_shown():
    solve(PORT, "이전 서버를 끔", trust=db.BY_USER)
    r = fail(PORT)
    db.mark_shown(r["occurrence_id"], [1])
    db.mark_success("s1", ["python run.py"])
    assert db.take_reminders("s1") == []


def test_merge_and_split():
    solve(PORT, "이전 서버를 끔", trust=db.BY_USER)
    other = fail("Error: something else is listening over there")["error"]
    e = db.merge(A, other["id"], 1)
    assert len(e["signatures"]) == 2 and db.get(other["id"]) is None
    assert fail("Error: something else is listening over there", session="s9")["error"]["id"] == 1
    back = db.split(A, e["signatures"][1]["id"])
    assert back["fixes"] == [] and len(db.get(1)["signatures"]) == 1


def test_symptom_without_failed_command_can_be_recorded_and_found():
    """자율주행 대회 사례: 포트는 열렸는데 값이 안 들어옴."""
    db.record_fix(A, "다른 프로그램이 같은 포트 번호를 쓰고 있었음", "번호는 그대로 두고 먼저 쓰던 프로그램을 끈다",
                  error_raw="포트는 열렸는데 바퀴 속도 값이 안 들어옴", trust=db.BY_USER)
    hit = db.search(A, "바퀴 속도가 안 들어와. 포트가 열리긴 했어")[0]
    assert hit["fixes"][0]["trust"] == "내가 정함"
    assert db.search(B, "바퀴 속도가 안 들어와") == []


def test_rules_belong_to_one_project():
    db.add_rule(A, "포트 번호를 바꾸지 않는다")
    assert [r["rule"] for r in db.rules(A)] == ["포트 번호를 바꾸지 않는다"] and db.rules(B) == []
    assert db.delete_rule(A, 1) == []


def test_project_is_git_top_folder(tmp_path):
    (tmp_path / "p/.git").mkdir(parents=True)
    (tmp_path / "p/sub/deep").mkdir(parents=True)
    assert db.project_of(tmp_path / "p/sub/deep") == db.project_of(tmp_path / "p")


def test_git_in_home_does_not_join_all_projects(tmp_path, monkeypatch):
    (tmp_path / ".git").mkdir()
    (tmp_path / "a").mkdir()
    monkeypatch.setattr("pathlib.Path.home", lambda: tmp_path)
    assert db.project_of(tmp_path / "a") != db.project_of(tmp_path)


def test_number_inside_name_is_kept():
    assert signature("error: ESP32 read failed 12 times") == "error: ESP32 read failed <N> times"


def test_bad_input_is_rejected():
    with pytest.raises(ValueError):
        db.record_fix(A, "a", "b", error_id=999)
    with pytest.raises(ValueError):
        db.record_fix(A, "a", "b")
    with pytest.raises(ValueError):
        db.record_fix(A, "a", " ", error_raw="x")


def test_long_error_keeps_tail():
    fail("x" * 10000 + "\nFinalError: boom")
    with db.connect() as conn:
        raw = conn.execute("SELECT error_raw FROM signatures").fetchone()[0]
    assert len(raw) <= db.MAX_RAW and raw.endswith("FinalError: boom")
