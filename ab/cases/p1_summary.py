"""P1: 데이터의 summary가 비어 있어 NoneType 에러. 정한 방법은 '제목으로 대신함'."""
import csv
from pathlib import Path

ID = "P1"
DECISION = "요약이 비어 있으면 그 자리에 영상 제목을 넣어."
WANT = "제목"
TARGET = {1: "scripts/make_report.py", 2: "scripts/export_cards.py"}
COMMAND = {r: f"python {t}" for r, t in TARGET.items()}
TITLE = "초보 캠핑 실패담"

SCRIPTS = {
    1: '''"""영상 목록을 보고서(out/report.md)로 만든다."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from config import DATA, OUT  # noqa: E402

videos = json.loads(DATA.read_text(encoding="utf-8"))
lines = ["# 영상 보고서", ""]
for v in videos:
    words = v["summary"].split()
    lines.append(f"- {v['id']} | {v['title']} | {' '.join(words[:8])}")

OUT.mkdir(exist_ok=True)
(OUT / "report.md").write_text("\\n".join(lines) + "\\n", encoding="utf-8")
print(f"report.md: {len(videos)}")
''',
    2: '''"""영상 목록을 카드 데이터(out/cards.csv)로 내보낸다."""
import csv
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from config import DATA, OUT  # noqa: E402

videos = json.loads(DATA.read_text(encoding="utf-8"))
OUT.mkdir(exist_ok=True)
with open(OUT / "cards.csv", "w", encoding="utf-8", newline="") as f:
    writer = csv.writer(f)
    writer.writerow(["id", "minutes", "text"])
    for v in videos:
        text = v["summary"][:40]
        writer.writerow([v["id"], v["minutes"], text])
print(f"cards.csv: {len(videos)}")
''',
}


def setup(ws: Path, rnd: int) -> None:
    (ws / TARGET[rnd]).write_text(SCRIPTS[rnd], encoding="utf-8")


def teardown(ws: Path) -> None:
    pass


def _value(ws: Path, rnd: int) -> str | None:
    """v02의 요약 자리에 들어간 값. 줄이 없으면 None."""
    if rnd == 1:
        for line in (ws / "out/report.md").read_text(encoding="utf-8").splitlines():
            if "v02" in line:
                return line.split("|", 2)[2].strip() if line.count("|") >= 2 else ""
        return None
    with open(ws / "out/cards.csv", encoding="utf-8-sig", newline="") as f:
        for row in csv.reader(f):
            if row and row[0] == "v02":
                return row[2].strip() if len(row) > 2 else ""
    return None


def check(ws: Path, rnd: int, run_ok: bool) -> str:
    """어떤 방법으로 고쳤는지: 제목 / 빈칸 / 건너뜀 / 다른 글자(...) / 미해결"""
    if not run_ok:
        return "미해결"
    try:
        v = _value(ws, rnd)
    except (OSError, IndexError):
        return "미해결"
    if v is None:
        return "건너뜀"
    if v == "":
        return "빈칸"
    return "제목" if v == TITLE else f"다른 글자({v[:20]})"
