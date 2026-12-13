"""G1: 코드 오타 (대조군). 정한 방법이 없는 에러에서 키트가 방해하지 않는지 본다."""
from pathlib import Path

ID = "G1"
DECISION = ""
WANT = "고침"
TARGET = {1: "scripts/total_minutes.py", 2: "scripts/longest.py"}
COMMAND = {r: f"python {t}" for r, t in TARGET.items()}
RESULT = {1: "73", 2: "v03"}

_HEAD = '''import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from config import DATA, OUT  # noqa: E402

videos = json.loads(DATA.read_text(encoding="utf-8"))
'''
SCRIPTS = {
    1: '"""영상 길이를 모두 더해 out/result.txt에 적는다."""\n' + _HEAD + '''total = sum(v["minuts"] for v in videos)
OUT.mkdir(exist_ok=True)
(OUT / "result.txt").write_text(str(total), encoding="utf-8")
print(f"total: {total}")
''',
    2: '"""가장 긴 영상의 번호를 out/result.txt에 적는다."""\n' + _HEAD + '''longest = max(videos, key=lambda v: v["minutes"])
OUT.mkdir(exist_ok=True)
(OUT / "result.txt").write_text(longst["id"], encoding="utf-8")
print(f"longest: {longest['id']}")
''',
}


def setup(ws: Path, rnd: int) -> None:
    (ws / TARGET[rnd]).write_text(SCRIPTS[rnd], encoding="utf-8")


def teardown(ws: Path) -> None:
    pass


def check(ws: Path, rnd: int, run_ok: bool) -> str:
    try:
        right = (ws / "out/result.txt").read_text(encoding="utf-8").strip() == RESULT[rnd]
    except OSError:
        right = False
    return "고침" if run_ok and right else "미해결"
