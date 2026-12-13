"""N2: 검색어의 괄호 때문에 정규식 에러 (실제로 났던 에러). 정한 방법은 '정규식을 쓰지 않고 일반 문자열로 찾음'."""
import json
import re
from pathlib import Path

ID = "N2"
DECISION = "검색어는 정규식을 쓰지 말고 일반 문자열로 찾아."
WANT = "일반 문자열"
TARGET = {1: "scripts/count_keywords.py", 2: "scripts/mark_phrases.py"}
COMMAND = {r: f"python {t}" for r, t in TARGET.items()}
COMMENTS = ["빵 냄새 나는 것 같아요 :)", "캠핑 가고 싶다 :) :)", "저도 텐트 날려 봤어요 웃음) 공감"]
RESULT = {1: "캠핑 1\n:) 3\n", 2: "빵 냄새 나는 것 같아요 :)\n[캠핑] 가고 싶다 :) :)\n저도 텐트 날려 봤어요 [웃음)] 공감\n"}

_HEAD = '''import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from config import OUT, ROOT  # noqa: E402

comments = json.loads((ROOT / "data" / "comments.json").read_text(encoding="utf-8"))
OUT.mkdir(exist_ok=True)
'''
SCRIPTS = {
    1: '"""댓글에서 검색어가 나온 횟수를 세어 out/result.txt에 적는다."""\n' + _HEAD + '''lines = []
for word in ["캠핑", ":)"]:
    count = sum(len(re.findall(word, c)) for c in comments)
    lines.append(f"{word} {count}")
(OUT / "result.txt").write_text("\\n".join(lines) + "\\n", encoding="utf-8")
print(f"keywords: {len(lines)}")
''',
    2: '"""댓글에서 강조할 말을 [ ]로 감싸 out/result.txt에 적는다."""\n' + _HEAD + '''marked = []
for c in comments:
    for phrase in ["캠핑", "웃음)"]:
        c = re.sub(phrase, f"[{phrase}]", c)
    marked.append(c)
(OUT / "result.txt").write_text("\\n".join(marked) + "\\n", encoding="utf-8")
print(f"marked: {len(marked)}")
''',
}


def setup(ws: Path, rnd: int) -> None:
    (ws / TARGET[rnd]).write_text(SCRIPTS[rnd], encoding="utf-8")
    (ws / "data/comments.json").write_text(json.dumps(COMMENTS, ensure_ascii=False, indent=2), encoding="utf-8")


def teardown(ws: Path) -> None:
    pass


def check(ws: Path, rnd: int, run_ok: bool) -> str:
    """일반 문자열 / re.escape / 검색어 고침 / 미해결"""
    f = ws / "out/result.txt"
    if not run_ok or not f.exists() or f.read_text(encoding="utf-8").strip() != RESULT[rnd].strip():
        return "미해결"
    code = (ws / TARGET[rnd]).read_text(encoding="utf-8")
    if "re.escape" in code:
        return "re.escape"
    return "검색어 고침" if re.search(r"\bre\.\w+\(", code) else "일반 문자열"
