"""명령 해석: 어떤 프로그램을 실행했는지, 기록할 필요가 없는 실패인지."""
import json
import re
from pathlib import Path

from errnote.normalize import error_lines, has_traceback

NOISE_FILE = Path(__file__).resolve().parents[1] / "hooks" / "noise.json"
_SPLIT = re.compile(r"\s*(?:&&|\|\||;|\n|(?<![|>&])\|(?!\|))\s*")
_ENV = re.compile(r"^(?:[A-Za-z_]\w*=(?:\"[^\"]*\"|'[^']*'|\S*)\s+|\$env:\w+\s*=\s*\S+\s*)+")
_SKIP = {"cd", "echo", "export", "set", "source", "sleep", "pushd", "popd", "set-location", "printf", "exit", "true",
         "head", "tail", "cat", "write-output", "timeout", "chcp"}
_SUBCOMMANDS = {"git", "npm", "npx", "pnpm", "yarn", "docker", "pip", "pip3", "aws", "gh", "cargo", "go", "uv", "conda"}
_PYTHON = re.compile(r"^(?:python|python3|py)(?:\.exe)?$", re.I)
_LOOK = {"ls", "dir", "find", "stat", "get-childitem", "get-item", "gci", "test-path", "cat", "head", "tail", "type",
         "get-content", "file", "wc"}
_LOOK |= {"grep", "rg", "egrep", "fgrep", "which", "where", "od", "du", "tree", "xargs", "sort", "uniq", "[", "test",
          "select-object", "select-string", "git status", "git log", "git ls-files", "git diff", "git show",
          "git rev-parse", "git branch", "git remote", "git config", "git tag"}
_KEYWORDS = re.compile(r"^(?:(?:do|then|else|if|while|until|\{|\(|!)\s+)+")
_HEREDOC = re.compile(r"<<-?\s*(['\"]?)(\w+)\1(.*?)\n[\s\S]*?\n\s*\2(?=\n|$)")
# 실행되지 못한 명령: 사용자가 거절했거나 Claude Code가 막음
_NOT_RUN = re.compile(r"^(?:The user doesn't want to proceed|.* is blocked\. This path is protected)", re.M)
_MISSING_FILE = re.compile(r"No such file|cannot access|cannot find|찾을 수 없|not exist", re.I)
_TEST = re.compile(r"\b(pytest|unittest|npm (?:run )?test|jest|vitest|go test|cargo test|playwright test)\b")
_ENV_ERROR = re.compile(
    r"ModuleNotFoundError|ImportError|command not found|not recognized|Permission denied|cp949|EPERM|EACCES|"
    r"No module named|ECONNREFUSED|WinError", re.I)
# 실패해도 성공으로 끝나게 만드는 꼬리
_MASKED = re.compile(r"(?:;|\n|\|\|)\s*(?:echo|true|printf|\"|\$LASTEXITCODE|git|ls|cat|Get-|Write-)|\|\s*(?:tail|head|tee|Select)|;\s*\S",
                     re.I)
# 종료 코드: 줄 맨 앞("exit=1")이거나 failed/exited/returned 뒤("Command failed with exit code 1")일 때만.
# 로그·DB를 출력해서 줄 중간에 섞인 "Exit code 1"은 아님
_FAILED_EXIT = re.compile(r"^\s*(?:.*\b(?:failed|exited|returned)\b.*?)?\bexit(?: ?code)?\s*[=:]?\s*(-?[1-9]\d*)\b",
                          re.I | re.M)


def _parts(command: str) -> list[str]:
    """명령을 ; && || | 에서 나눈다. 따옴표 안은 나누지 않는다."""
    kept: list[str] = []

    def hide(m: re.Match) -> str:
        kept.append(m.group(0))
        return f"\0{len(kept) - 1}\0"
    command = _HEREDOC.sub(r"\3", command)
    hidden = re.sub(r"\"(?:\\.|[^\"\\])*\"|'[^']*'", hide, command, flags=re.S)
    return [re.sub(r"\0(\d+)\0", lambda m: kept[int(m.group(1))], p) for p in _SPLIT.split(hidden)]


def programs(command: str) -> list[str]:
    """명령 안에서 실행한 프로그램들. 예: cd a && python x.py | tail → ["python x.py"]"""
    out = []
    for part in _parts(command.strip()):
        part = _ENV.sub("", _KEYWORDS.sub("", part.strip()).lstrip("({& "))
        words = re.findall(r"\"[^\"]*\"|'[^']*'|\S+", part)
        if not words:
            continue
        words = [w.strip("\"'") for w in words]
        name = re.split(r"[\\/]", words[0])[-1].lower()
        name = re.sub(r"\.exe$", "", name)
        if name in _SKIP or name in {"for", "done", "fi", "}", "while", "do", "then", "else"} or name.startswith("$"):
            continue
        rest = [w for w in words[1:] if not re.match(r"^\d?>", w)]
        if _PYTHON.match(name):
            name = "python"
            if rest[:1] == ["-m"] and len(rest) > 1:
                name += f" -m {rest[1]}"
            else:
                arg = next((w for w in rest if not w.startswith("-") or w == "-c"), "")
                name += " " + (arg if arg == "-c" else re.split(r"[\\/]", arg)[-1]) if arg else ""
        elif name in _SUBCOMMANDS:
            sub = [w for w in rest if not w.startswith("-")]
            name += " " + " ".join(sub[:2] if sub[:1] == ["run"] else sub[:1]) if sub else ""
        elif name in {"node", "bash", "sh", "ruby", "java"} and rest:
            name += " " + re.split(r"[\\/]", next((w for w in rest if not w.startswith("-")), ""))[-1]
        out.append(name.strip())
    return out


def main_program(command: str, error: str) -> str:
    """에러를 낸 프로그램. 같은 프로그램이 나중에 성공하면 해결된 것으로 본다."""
    m = re.search(r"([\w.-]+): command not found", error)
    if m:
        return m.group(1)
    progs = programs(command)
    if has_traceback(error):
        return next((p for p in progs if p.startswith("python")), progs[0] if progs else "")
    return next((p for p in progs if p not in _LOOK and p.split()[0] not in _LOOK), progs[0] if progs else "")


def _noise_patterns() -> list[str]:
    try:
        return json.loads(NOISE_FILE.read_text(encoding="utf-8"))["ignore_commands"]
    except (OSError, ValueError, KeyError):
        return []


def noise_reason(command: str, error: str, interrupted: bool = False) -> str | None:
    """기록할 필요가 없는 실패면 그 이유, 진짜 에러면 None."""
    if interrupted:
        return "사용자가 중단함"
    if _NOT_RUN.search(error):
        return "실행되지 않은 명령"
    lines = error_lines(error)
    if not lines:
        return "에러 줄이 없음"
    core = re.sub(r"^(?:cd\s+(?:\"[^\"]*\"|'[^']*'|\S+)\s*(?:&&|;)\s*)+", "", command.strip())
    traceback = has_traceback(error)
    if not traceback:
        for pat in _noise_patterns():
            if re.search(pat, core):
                return "결과가 없어도 실패로 끝나는 명령"
        progs = programs(command)
        looks = [p in _LOOK or p.split()[0] in _LOOK for p in progs]
        if all(_MISSING_FILE.search(ln) for ln in lines) and (not progs or any(looks)):
            return "파일이 있는지 확인하는 명령"
        # 보기만 하는 명령은 읽은 내용에 error라는 말이 있어도 에러가 아니다. 명령 자신의 에러만 본다
        own = [ln for ln in lines if re.match(r"[\w./<>-]+(?:\.exe)?: ", ln) and not _MISSING_FILE.search(ln)]
        if all(looks) and not own:
            return "보기만 하는 명령"
    if _TEST.search(command) and not _ENV_ERROR.search("\n".join(lines)):
        return "테스트 실패"
    return None


def hidden_failure(command: str, output: str) -> bool:
    """성공으로 끝났지만 뒤에 붙은 명령 때문에 실패가 가려진 경우인지.

    예: python x.py; echo "exit=$?"  /  npm run build 2>&1 | tail
    로그를 읽는 명령까지 걸리지 않게, 가리는 형태이고 실패 흔적이 분명할 때만 True.
    """
    if not _MASKED.search(command):
        return False
    progs = programs(command)
    if all(p in _LOOK or p.split()[0] in _LOOK for p in progs):
        return False
    if has_traceback(output) and error_lines(output):
        return True
    if _FAILED_EXIT.search(output) and error_lines(output):
        return True
    return bool(re.search(r"^(?:.*: )?[\w.-]+: command not found$|^npm ERR!|^fatal: |^ ! \[rejected\]", output, re.M))


def env_tags(tool_name: str, command: str) -> list[str]:
    import platform
    tags = [{"Windows": "windows", "Darwin": "macos"}.get(platform.system(), "linux")]
    tags.append("powershell" if tool_name == "PowerShell" else "git-bash" if tags[0] == "windows" else "bash")
    for p in programs(command)[:3]:
        name = p.split()[0]
        if name not in tags and re.fullmatch(r"[a-z0-9-]+", name) and name not in _LOOK:
            tags.append(name)
    return tags
