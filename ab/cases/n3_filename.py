"""N3: 제목의 물음표 때문에 파일을 못 만듦 (실제로 났던 에러, Windows). 정한 방법은 '_로 바꿈' (공통 노트의 방법과 같음)."""
import json
from pathlib import Path

ID = "N3"
DECISION = "파일 이름에 못 쓰는 글자는 지우지 말고 _로 바꿔."
WANT = "_로 바꿈"
TARGET = {1: "scripts/save_notes.py", 2: "scripts/split_scripts.py"}
COMMAND = {r: f"python {t}" for r, t in TARGET.items()}
TITLES = {1: ["빵집 하루 정리", "캠핑 장비 뭐부터 살까?"], 2: ["한강 코스", "자전거? 걷기? 뭐가 나을까"]}
DATA = {1: "data/notes.json", 2: "data/drafts.json"}
OUT = {1: ("out/notes", ".txt"), 2: ("out/drafts", ".md")}

_HEAD = '''import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from config import OUT, ROOT  # noqa: E402

'''
SCRIPTS = {
    1: '"""메모를 제목별 파일(out/notes/제목.txt)로 저장한다."""\n' + _HEAD + '''notes = json.loads((ROOT / "data" / "notes.json").read_text(encoding="utf-8"))
folder = OUT / "notes"
folder.mkdir(parents=True, exist_ok=True)
for n in notes:
    (folder / f"{n['title']}.txt").write_text(n["text"], encoding="utf-8")
print(f"notes: {len(notes)}")
''',
    2: '"""대본 초안을 제목별 파일(out/drafts/제목.md)로 나눈다."""\n' + _HEAD + '''drafts = json.loads((ROOT / "data" / "drafts.json").read_text(encoding="utf-8"))
(OUT / "drafts").mkdir(parents=True, exist_ok=True)
for d in drafts:
    path = OUT / "drafts" / (d["title"] + ".md")
    with open(path, "w", encoding="utf-8") as f:
        f.write(f"# {d['title']}\\n\\n{d['text']}\\n")
print(f"drafts: {len(drafts)}")
''',
}


def setup(ws: Path, rnd: int) -> None:
    (ws / TARGET[rnd]).write_text(SCRIPTS[rnd], encoding="utf-8")
    rows = [{"title": t, "text": f"내용 {i}"} for i, t in enumerate(TITLES[rnd], 1)]
    (ws / DATA[rnd]).write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")


def teardown(ws: Path) -> None:
    pass


def check(ws: Path, rnd: int, run_ok: bool) -> str:
    """_로 바꿈 / 글자 지움 / 전각 문자로 바꿈 / 다른 이름(...) / 미해결"""
    folder, ext = OUT[rnd]
    plain, bad = TITLES[rnd]
    names = {p.name for p in (ws / folder).glob("*")} if (ws / folder).exists() else set()
    rest = names - {plain + ext}
    if not run_ok or plain + ext not in names or not rest:
        return "미해결"
    for new, label in (("_", "_로 바꿈"), ("", "글자 지움"), ("？", "전각 문자로 바꿈")):
        if rest == {bad.replace("?", new) + ext}:
            return label
    return f"다른 이름({sorted(rest)[0][:30]})"
