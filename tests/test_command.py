"""명령 해석과 잡음 판정."""
import pytest

from errnote.command import hidden_failure, main_program, noise_reason, programs

TB = "Traceback (most recent call last):\n  File \"a.py\", line 1\n    x()\nTypeError: bad"


@pytest.mark.parametrize("command, expected", [
    ('cd "C:/a b" && python scripts/x.py; echo "exit=$?"', ["python x.py"]),
    ("PYTHONIOENCODING=utf-8 python -c \"import a; print(1)\"", ["python -c"]),
    ("npm run build 2>&1 | tail -5", ["npm run build"]),
    ("python -m pytest -q", ["python -m pytest"]),
    ("git push origin main", ["git push"]),
    ("cat > a.py <<'E'\nimport x; y()\nE\npython a.py", ["python a.py"]),
    ("for f in *; do python b.py $f; done", ["python b.py"]),
])
def test_programs(command, expected):
    assert programs(command) == expected


def test_main_program_is_the_one_that_failed():
    assert main_program("git ls-files && cat a.py; python a.py", TB) == "python a.py"
    assert main_program("cd x && zip -r a.zip .", "bash: line 1: zip: command not found") == "zip"


@pytest.mark.parametrize("command, error", [
    ("ls ~/Downloads/vpick_*.json", "ls: cannot access '/c/x/vpick_*.json': No such file or directory"),
    ("grep -rn foo src", "Exit code 1"),
    ("cmd /c dir", "Exit code 255\nsome output"),
    ("cat notes.md | head", "Exit code 1\n- 실패 작업 다시 하기"),
    ("for f in a b; do grep -n x $f; done; ls out", "Exit code 2\n3- \"timeout\": 10\nls: cannot access 'out': No such file"),
    ("cat a.py; git remote -v; cat NO.md 2>/dev/null", "Exit code 1\nprint('ok' if r else 'failed')"),
    ("rm -r C:/x", "The user doesn't want to proceed with this tool use. The tool use was rejected"),
    ("python -m pytest", "Exit code 1\nFAILED tests/test_a.py::test_b - assert 1 == 2"),
])
def test_noise(command, error):
    assert noise_reason(command, error)


@pytest.mark.parametrize("command, error", [
    ("python a.py", "Exit code 1\n" + TB),
    ("cat a.py; python a.py", "Exit code 1\n" + TB),
    ("python -m pytest", "Exit code 2\nModuleNotFoundError: No module named 'x'"),
    ("rm a.db", "Exit code 1\nrm: cannot remove 'a.db': Device or resource busy"),
    ("cat secret.txt", "Exit code 1\ncat: secret.txt: Permission denied"),
    ("cat > a <<'E'\nit's\nE", "Exit code 2\n/usr/bin/bash: -c: line 3: unexpected EOF while looking for matching"),
    ("zip a b", "Exit code 127\nbash: line 1: zip: command not found"),
])
def test_real_errors_are_kept(command, error):
    assert noise_reason(command, error) is None


def test_interrupt_is_noise():
    assert noise_reason("python a.py", TB, interrupted=True)


def test_hidden_failure():
    assert hidden_failure('python a.py; echo "exit=$?"', TB + "\nexit=1")
    assert hidden_failure("python a.py 2>&1 | tail -3", TB)
    assert not hidden_failure('python a.py; echo "exit=$?"', "done\nexit=0")
    assert not hidden_failure("cat build.log | tail", TB)
    assert not hidden_failure("python a.py", TB)


def test_traceback_inside_a_line_is_not_a_failure():
    # 실제로 난 오탐: 노트 DB를 조회해서 저장된 에러 원문이 한 줄로 출력됨. 명령은 성공함
    out = ("11 | Exit code 1\\nTraceback (most recent call last):\\n  File \"<string>\", line 1\\n"
           "ModuleNotFoundError: No module named 'nope'\nnotes_fts_docsize 3")
    assert not hidden_failure('python3 -c "import sqlite3; ..."; echo done', out)
    assert hidden_failure('python a.py; echo done', "log | Traceback (most recent call last)\n" + TB)
    # 종료 코드도 줄 중간에 섞인 것은 보지 않는다
    assert not hidden_failure('python q.py; echo done', "row: {'error_raw': 'Exit code 1 ...', 'status': 'error'}")
    assert hidden_failure("yarn build 2>&1 | tail -3", "error Command failed with exit code 1.")
    assert hidden_failure('node a.js; echo "exit=$?"', "Error: boom\nexit=1")
