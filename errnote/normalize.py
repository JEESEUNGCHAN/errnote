"""에러 문자열 정규화: 같은 에러를 같은 signature로 묶는다.

경로 → <PATH>, 숫자·줄번호 → <N>, 16진수·UUID → <HEX>, 타임스탬프 제거.
원인이 되는 특징(파일명 금지 문자, 이스케이프로 깨진 경로, 깨진 글자)은 표시로 남긴다.
"""
import re

# Hook의 error 첫 줄: "Exit code 1"
_EXIT_LINE = re.compile(r"^\s*Exit code (-?\d+)\s*(?:\n|$)")

_TIMESTAMP = re.compile(
    r"\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}(?::\d{2}(?:[.,]\d+)?)?(?:Z|[+-]\d{2}:?\d{2})?"
    r"|\b\d{2}:\d{2}:\d{2}(?:[.,]\d+)?\b"
)
_URL = re.compile(r"\b[a-z][a-z0-9+.-]*://[^\s\"'<>]+", re.I)
_PATH_CHARS = r"[^\s\"'<>|:*?]"
# 따옴표 안 경로는 공백이 있어도 통째로 (예: "C:\Users\...\생성형 심화\a.py")
_QUOTED_PATH = re.compile(r"([\"'])((?:[A-Za-z]:[\\/]|~[\\/]|\.{0,2}/|\\\\)[^\"'\n]*)\1")
# Git Bash가 한글을 8진수로 바꾼 경로: '/c/Users/'$'\\354\\247...'/a.txt'
_OCTAL_PATH = re.compile(r"(?:'[^'\n]*')?\$'(?:[^'\n]*\\[0-3][0-7]{2}[^'\n]*)'(?:'[^'\n]*'|[^\s'\":]*)*")
_BROKEN = re.compile("[\ufffd]+")
_WIN_PATH = re.compile(rf"(?<![\w<])(?:[A-Za-z]:[\\/]|\\\\){_PATH_CHARS}*")
_UNIX_PATH = re.compile(rf"(?<![\w.<>/])(?:~|\.{{1,2}})?/{_PATH_CHARS}*/{_PATH_CHARS}*")
_UUID = re.compile(r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b", re.I)
_HEX = re.compile(r"\b0x[0-9a-f]+\b|\b(?=[0-9a-f]*\d)(?=[0-9a-f]*[a-f])[0-9a-f]{8,}\b", re.I)
_NUMBER = re.compile(r"(?<![A-Za-z_<\d])\d+(?:\.\d+)*(?![A-Za-z_>])")

# 에러 본문으로 볼 줄 (traceback의 File "...", line n 같은 위치 줄은 빼고 이 줄들만 signature로)
_ERROR_LINE = re.compile(
    r"(error|exception|fatal|denied|not found|not recognized|cannot|can't|could not|couldn't|"
    r"failed|failure|denied|in use|unexpected EOF|syntax|already exists|rejected|invalid|unable|refused|timed? ?out|no such|missing|ERR!|(?-i:\bE[A-Z]{3,}\b)|오류|실패|찾을 수 없|거부되|거부됨|아닙니다|않습니다|하나만 사용할 수)",
    re.I,
)
MAX_LEN = 500


def _path_tag(path: str) -> str:
    """경로를 가리되, 에러의 원인일 수 있는 특징은 남긴다."""
    body = re.sub(r"^[A-Za-z]:", "", path)
    if re.search(r'[?*<>|]|:(?![\\/])', body):
        return "<PATH:금지문자>"
    # 파이썬은 경로의 역슬래시를 두 개(\\\\)로 보여 준다. 하나만 있는 \\n, \\t는 문자열 이스케이프로 깨진 것
    if "\\\\" in body and re.search(r"(?<!\\)\\[ntrabfv0](?!\\)", body):
        return "<PATH:이스케이프>"
    return "<PATH>"


# 줄 맨 앞에 있을 때만 traceback으로 본다. 로그·DB를 출력해서 줄 중간에 섞인 글자는 아님
_TRACEBACK = re.compile(r"^Traceback \(most recent call last\)", re.M)


def has_traceback(text: str) -> bool:
    return bool(_TRACEBACK.search(text))


def last_traceback(text: str) -> tuple[str, str] | None:
    """마지막 파이썬 traceback의 (마지막 코드 줄, 예외 줄). 앞뒤에 섞인 다른 출력은 버린다."""
    found = list(_TRACEBACK.finditer(text))
    if not found:
        return None
    start = found[-1].start()
    code = ""
    for line in text[start:].split("\n")[1:]:
        if line.startswith((" ", "\t")):
            body = line.strip()
            if body and not body.startswith("File ") and not re.fullmatch(r"[\s~^]+", body):
                code = body
        elif line.strip():
            return code, line.strip()
    return None


def split_exit_code(error_text: str) -> tuple[int | None, str]:
    """Hook error 문자열 앞의 'Exit code N' 줄을 떼어 (N, 나머지)로 돌려준다."""
    text = error_text.replace("\r\n", "\n").replace("\r", "\n")
    m = _EXIT_LINE.match(text)
    if not m:
        return None, text
    return int(m.group(1)), text[m.end():]


def normalize_text(text: str) -> str:
    """가변 부분(시간, 경로, ID, 숫자)을 자리표시자로 바꾼다. 줄 구조는 유지."""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = _TIMESTAMP.sub("", text)
    text = _URL.sub("<URL>", text)
    text = _OCTAL_PATH.sub("<PATH>", text)
    text = _QUOTED_PATH.sub(lambda m: f"{m.group(1)}{_path_tag(m.group(2))}{m.group(1)}", text)
    text = _WIN_PATH.sub("<PATH>", text)
    text = _UNIX_PATH.sub("<PATH>", text)
    text = _UUID.sub("<HEX>", text)
    text = _HEX.sub("<HEX>", text)
    text = _NUMBER.sub("<N>", text)
    text = _BROKEN.sub("<깨진글자>", text)
    return "\n".join(re.sub(r"[ \t]+", " ", line).strip() for line in text.split("\n"))


def error_lines(error_text: str) -> list[str]:
    """에러 내용이 든 줄만 정규화해서 돌려준다. 하나도 없으면 빈 목록 (가짜 실패 판정에 쓴다)."""
    _, text = split_exit_code(error_text)
    tb = last_traceback(text)
    if tb:
        return [normalize_text(tb[1])]
    lines = [ln for ln in normalize_text(text).split("\n") if ln]
    picked = [ln for ln in lines if _ERROR_LINE.search(ln) and not ln.startswith(("File ", "Traceback"))]
    return list(dict.fromkeys(picked))


def signature(error_text: str) -> str:
    """같은 에러면 같은 값이 나오는 한 줄 요약. 에러 줄이 없으면 마지막 3줄."""
    picked = error_lines(error_text)
    if not picked:
        _, text = split_exit_code(error_text)
        picked = list(dict.fromkeys([ln for ln in normalize_text(text).split("\n") if ln][-3:]))
    return " | ".join(picked)[:MAX_LEN]
