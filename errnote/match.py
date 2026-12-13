"""두 에러의 원인이 같은지 글자만으로 판단하는 기준.

Hook이 해결법을 보여 줄지 정할 때 쓴다. 애매하면 같지 않다고 본다
(못 찾으면 새로 고치면 되지만, 잘못 찾으면 엉뚱한 해결법이 나온다).
"""
import re

from errnote.normalize import last_traceback, signature, split_exit_code

# 이름만으로는 원인을 알 수 없는 흔한 예외
_COMMON = re.compile(
    r"\b(TypeError|AttributeError|KeyError|ValueError|IndexError|NameError|OSError|RuntimeError|"
    r"FileNotFoundError|PermissionError|Permission denied|AssertionError|Exception|ReferenceError|SyntaxError)\b"
)
# 파이썬이 늘 붙이는 말. 이것만 겹치면 같은 원인이라는 근거가 안 된다
_BOILERPLATE = set(
    "nonetype object has no attribute is not subscriptable iterable callable str int float list dict tuple set bytes "
    "argument arguments positional keyword missing required takes got an unexpected but were given was must be can "
    "only concatenate to the of for with and or in a list index out range name defined invalid literal base "
    "error exception errno winerror path hex url such file directory failed fatal cannot could".split()
)
# 여러 원인에서 나오는 번호: 없는 파일, 권한, 잘못된 인수 등
_VAGUE_ERRNO = {"1", "2", "5", "13", "22"}
_VAGUE_WINERROR = {"2", "3", "5", "32", "123", "267"}
_VAGUE_CODES = {"ENOENT", "EACCES", "EOF", "EXIT", "ERROR", "ELIFECYCLE", "EINVAL"}
_ITEM = re.compile(r"""\[\s*(["'])([^"'\[\]]{1,60})\1\s*\]|\.get\(\s*(["'])([^"']{1,60})\3""")


def key_names(error_text: str) -> set[str]:
    """에러가 난 코드 줄의 항목 이름. 예: v["summary"].split() → {"summary"}"""
    _, text = split_exit_code(error_text)
    tb = last_traceback(text)
    if not tb:
        return set()
    names = {a or b for _, a, _, b in _ITEM.findall(tb[0])}
    m = re.match(r"KeyError: (['\"])(.+)\1$", tb[1])
    if m:
        names.add(m.group(2))
    return names


def key_terms(error_text: str) -> set[str]:
    """원인을 바로 가리키는 고유한 단어: 오류 코드, 코덱 이름, 없는 명령·모듈 이름."""
    _, text = split_exit_code(error_text)
    tb = last_traceback(text)
    if tb:
        text = tb[1]
    terms: set[str] = set()
    terms |= {c for c in re.findall(r"\bE[A-Z]{3,}\b", text) if c not in _VAGUE_CODES}
    terms |= {f"WinError {n}" for n in re.findall(r"\[?WinError (\d+)", text) if n not in _VAGUE_WINERROR}
    terms |= {f"Errno {n}" for n in re.findall(r"\[Errno (\d+)\]", text) if n not in _VAGUE_ERRNO}
    # 같은 cp949라도 출력(encode)과 읽기(decode)는 고치는 방법이 다르다
    terms |= {f"{c.lower()} {w}" for c, w in re.findall(r"'([\w-]+)' codec can't (encode|decode)", text)}
    if re.search(r"\$'\\r': command not found|bash\\r", text):
        terms.add("줄바꿈 CRLF")
    terms |= {f"명령 {c}" for c in re.findall(r"(?:^|[\s:])([\w.-]+): command not found", text)}
    terms |= {f"명령 {c}" for c in re.findall(r"'?([\w.-]+)'?(?: 용어가 cmdlet|은\(는\) 내부 또는 외부 명령)", text)}
    terms |= {f"명령 {c}" for c in re.findall(r"The term '([^']+)' is not recognized", text)}
    terms |= {f"모듈 {c}" for c in re.findall(r"No module named '?([\w.]+)", text)}
    if re.search(r"\[rejected\].*(fetch first|non-fast-forward)", text):
        terms.add("git push 거절")
    return terms


def _words(sig: str) -> set[str]:
    sig = re.sub(r"<[A-Z가-힣:]+>", " ", sig)
    return {w for w in re.findall(r"[\w가-힣]{2,}", sig.lower())
            if w not in _BOILERPLATE and not w.endswith(("error", "exception"))}


def same_cause(new_raw: str, old_sig: str, old_names: set[str], old_terms: set[str]) -> str | None:
    """같은 에러로 볼 근거를 한국어로 돌려준다. 근거가 없으면 None."""
    sig, names, terms = signature(new_raw), key_names(new_raw), key_terms(new_raw)
    if terms & old_terms:
        return "핵심 단어가 같음: " + ", ".join(sorted(terms & old_terms))
    if terms and old_terms:  # 둘 다 고유한 단어가 있는데 다르면 다른 에러
        return None
    if names and old_names:  # 둘 다 코드 줄을 알면 항목 이름이 문구보다 정확하다
        common = names & old_names
        return "항목 이름이 같음: " + ", ".join(sorted(common)) if common else None
    if terms != old_terms:  # 한쪽에만 고유한 단어가 있으면 나머지 문구가 비슷해도 다른 에러
        return None
    new_words, old_words = _words(sig), _words(old_sig)
    if sig == old_sig:
        # 'NoneType' object has no attribute ... 처럼 흔한 말뿐이면 문구가 같아도 근거가 약하다
        return None if _COMMON.search(sig) and not new_words and "<PATH:" not in sig else "에러 문구가 같음"
    if not new_words or not old_words:
        return None
    marks = set(re.findall(r"<PATH:[^>]+>|<깨진글자>", sig)), set(re.findall(r"<PATH:[^>]+>|<깨진글자>", old_sig))
    if marks[0] != marks[1]:
        return None
    head = [re.match(r"[\w.]*(?:Error|Exception)\b", s) for s in (sig, old_sig)]
    if all(head) and head[0].group() != head[1].group():
        return None
    overlap = len(new_words & old_words) / max(len(new_words), len(old_words))
    if len(new_words & old_words) >= 2 and overlap >= 0.6:
        return "에러 문구가 비슷함"
    return None
