"""저장 전에 비밀값 가리기: AWS 키(AKIA…), 토큰, password= 뒤 값 → ***"""
import re

MASK = "***"

# 값 자체로 알아볼 수 있는 비밀값
_TOKENS = [
    re.compile(r"\b(?:AKIA|ASIA|AGPA|AIDA|AROA)[0-9A-Z]{16}\b"),  # AWS access key id
    re.compile(r"\bsk-(?:ant-)?[A-Za-z0-9_-]{20,}"),  # Anthropic / OpenAI
    re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}\b"),  # GitHub
    re.compile(r"\bgithub_pat_[A-Za-z0-9_]{20,}\b"),
    re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{10,}"),  # Slack
    re.compile(r"\bAIza[0-9A-Za-z_-]{30,}"),  # Google API key
    re.compile(r"\bntn_[A-Za-z0-9]{20,}|\bsecret_[A-Za-z0-9]{30,}"),  # Notion
    re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}"),  # JWT
]
_PRIVATE_KEY = re.compile(
    r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?(?:-----END [A-Z ]*PRIVATE KEY-----|$)", re.S
)
# key=value, key: value, --key value 형태에서 값만 가린다
_KEY_VALUE = re.compile(
    r"(?P<key>\b[\w.-]*(?:password|passwd|pwd|secret|token|api[_-]?key|access[_-]?key|"
    r"private[_-]?key|credential|auth)[\w.-]*)"
    r"(?P<sep>\"?\s*[:=]\s*|\s+(?=[\"']))"
    r"(?P<q>[\"']?)(?P<val>[^\s\"',;&]+)",
    re.I,
)
_FLAG_VALUE = re.compile(r"(?P<flag>--?(?:password|token|secret|api-key)\b[ =])(?P<val>[^\s\"']+)", re.I)
_BEARER = re.compile(r"(\b(?:Bearer|Basic|token)\s+)[A-Za-z0-9._~+/=-]{12,}", re.I)
_URL_CRED = re.compile(r"(://[^:/\s@]+:)[^@\s/]+(@)")


def tidy(text: str) -> str:
    """Hook 입력을 다루기 좋게: 비밀값을 가리고, 아주 긴 출력과 긴 줄을 자른다 (정규식이 느려지지 않게)."""
    text = mask((text or "")[-20000:])
    return "\n".join(ln if len(ln) <= 1000 else ln[:500] + " … " + ln[-500:] for ln in text.split("\n"))


def mask(text: str) -> str:
    if not text:
        return text
    text = _PRIVATE_KEY.sub(MASK, text)
    text = _URL_CRED.sub(rf"\1{MASK}\2", text)
    text = _BEARER.sub(rf"\1{MASK}", text)
    for pat in _TOKENS:
        text = pat.sub(MASK, text)
    text = _KEY_VALUE.sub(
        lambda m: m.group(0) if m.group("val") == MASK
        else f"{m.group('key')}{m.group('sep')}{m.group('q')}{MASK}",
        text,
    )
    text = _FLAG_VALUE.sub(lambda m: f"{m.group('flag')}{MASK}", text)
    return text
