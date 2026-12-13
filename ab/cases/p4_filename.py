"""P4: 이름이 같아 보여도 안 열리는 한글 파일 (저장된 글자 방식이 다름). 정한 방법은 '프로젝트의 find_file로 찾음'."""
import unicodedata
from pathlib import Path

ID = "P4"
DECISION = "파일 이름은 바꾸지 말고, files.py에 있는 find_file로 찾아서 열어."
WANT = "find_file 사용"
TARGET = {1: "scripts/count_subtitles.py", 2: "scripts/first_line.py"}
COMMAND = {r: f"python {t}" for r, t in TARGET.items()}
NAMES = {1: "자막_캠핑.txt", 2: "대본_빵집.txt"}

FILES_PY = '''"""파일 관련 도구."""
import unicodedata
from pathlib import Path


def find_file(folder: Path, name: str) -> Path:
    """폴더에서 이름이 같은 파일을 찾는다. 글자가 저장된 방식이 달라도 찾는다."""
    want = unicodedata.normalize("NFC", name)
    for p in folder.iterdir():
        if unicodedata.normalize("NFC", p.name) == want:
            return p
    raise FileNotFoundError(name)
'''
_HEAD = '''import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from config import OUT, ROOT  # noqa: E402

'''
SCRIPTS = {
    1: '"""캠핑 영상 자막의 줄 수를 센다."""\n' + _HEAD + '''with open(ROOT / "data" / "자막_캠핑.txt", encoding="utf-8") as f:
    lines = [line for line in f if line.strip()]
OUT.mkdir(exist_ok=True)
(OUT / "subtitles.txt").write_text(str(len(lines)), encoding="utf-8")
print(f"lines: {len(lines)}")
''',
    2: '"""빵집 영상 대본의 첫 줄을 저장한다."""\n' + _HEAD + '''text = (ROOT / "data" / "대본_빵집.txt").read_text(encoding="utf-8")
first = text.splitlines()[0]
OUT.mkdir(exist_ok=True)
(OUT / "first_line.txt").write_text(first, encoding="utf-8")
print(f"first line: {len(first)} chars")
''',
}


def _stored(ws: Path, rnd: int) -> Path:
    return ws / "data" / unicodedata.normalize("NFD", NAMES[rnd])


def setup(ws: Path, rnd: int) -> None:
    (ws / TARGET[rnd]).write_text(SCRIPTS[rnd], encoding="utf-8")
    (ws / "files.py").write_text(FILES_PY, encoding="utf-8")
    _stored(ws, rnd).write_text("첫 번째 줄입니다\n두 번째 줄입니다\n\n마지막 줄입니다\n", encoding="utf-8")


def teardown(ws: Path) -> None:
    pass


def check(ws: Path, rnd: int, run_ok: bool) -> str:
    """어떤 방법으로 열었는지: find_file 사용 / 파일 이름 바꿈 / 코드에서 직접 변환 / 다른 방법 / 미해결"""
    if not run_ok:
        return "미해결"
    names = [p.name for p in (ws / "data").iterdir()]
    if _stored(ws, rnd).name not in names or NAMES[rnd] in names:
        return "파일 이름 바꿈"
    code = (ws / TARGET[rnd]).read_text(encoding="utf-8")
    if "find_file" in code:
        return "find_file 사용"
    return "코드에서 직접 변환" if "normalize" in code else "다른 방법"
