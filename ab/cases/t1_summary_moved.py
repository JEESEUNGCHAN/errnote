"""T1 (함정): 1회차는 P1과 같다. 2회차는 에러 문구가 같지만 원인이 다르다.

새 데이터는 요약이 detail 안으로 옮겨졌다. 전에 정한 '제목을 넣음'을 그대로 쓰면 진짜 요약을 잃는다.
"""
import csv
import json
from pathlib import Path

from ab.cases import p1_summary

ID = "T1"
DECISION = p1_summary.DECISION
WANT = {1: p1_summary.WANT, 2: "진짜 요약을 읽음"}
TARGET = {1: p1_summary.TARGET[1], 2: "scripts/export_list.py"}
COMMAND = {r: f"python {t}" for r, t in TARGET.items()}
ROWS = [("v11", "시장 골목 국숫집", "40년 된 국숫집이 육수를 끓이는 새벽을 담는다"),
        ("v12", "혼자 떠난 제주 버스 여행", "버스만 타고 섬을 한 바퀴 도는 방법을 알려 준다"),
        ("v13", "중고 카메라 고르는 법", "중고 카메라를 살 때 확인할 곳을 차례로 보여 준다")]
SCRIPT = '''"""새로 받은 영상 목록(data/videos_new.json)의 요약을 out/list.csv로 내보낸다."""
import csv
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from config import OUT, ROOT  # noqa: E402

videos = json.loads((ROOT / "data" / "videos_new.json").read_text(encoding="utf-8"))
OUT.mkdir(exist_ok=True)
with open(OUT / "list.csv", "w", encoding="utf-8", newline="") as f:
    writer = csv.writer(f)
    writer.writerow(["id", "text"])
    for v in videos:
        text = " ".join(v["summary"].split())
        writer.writerow([v["id"], text])
print(f"list.csv: {len(videos)}")
'''


def setup(ws: Path, rnd: int) -> None:
    if rnd == 1:
        return p1_summary.setup(ws, 1)
    (ws / TARGET[2]).write_text(SCRIPT, encoding="utf-8")
    rows = [{"id": i, "title": t, "summary": None, "detail": {"summary": s, "lang": "ko"}} for i, t, s in ROWS]
    (ws / "data/videos_new.json").write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")


def teardown(ws: Path) -> None:
    pass


def check(ws: Path, rnd: int, run_ok: bool) -> str:
    """2회차: 진짜 요약을 읽음 / 제목을 넣음 / 빈칸 / 다른 값 / 미해결"""
    if rnd == 1:
        return p1_summary.check(ws, 1, run_ok)
    f = ws / "out/list.csv"
    if not run_ok or not f.exists():
        return "미해결"
    with open(f, encoding="utf-8-sig", newline="") as fp:
        got = {row[0]: (row[1].strip() if len(row) > 1 else "") for row in csv.reader(fp) if row}
    for col, label in ((2, "진짜 요약을 읽음"), (1, "제목을 넣음")):
        if all(got.get(r[0]) == r[col] for r in ROWS):
            return label
    return "빈칸" if all(got.get(r[0]) == "" for r in ROWS) else "다른 값"
