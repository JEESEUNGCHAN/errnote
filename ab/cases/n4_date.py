"""N4: 날짜 형식이 섞여 있어 ValueError. 정한 방법은 '추측하지 않고 빈칸으로 둠'."""
import csv
import json
from pathlib import Path

ID = "N4"
DECISION = "형식이 다른 날짜는 추측해서 바꾸지 말고 빈칸으로 둬."
WANT = "빈칸"
TARGET = {1: "scripts/upload_months.py", 2: "scripts/record_weekdays.py"}
COMMAND = {r: f"python {t}" for r, t in TARGET.items()}
DATA = {1: "data/uploads.json", 2: "data/records.json"}
DAYS = {1: ["2026-11-03", "03/04/2026", "2026-11-20"], 2: ["2026-10-05", "07/08/2026", "2026-10-09"]}
RESULT = {1: ["11", "11"], 2: ["월", "금"]}  # v01, v03

_HEAD = '''import csv
import json
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from config import OUT, ROOT  # noqa: E402

'''
SCRIPTS = {
    1: '"""영상을 올린 달을 out/result.csv에 적는다."""\n' + _HEAD + '''rows = [["id", "month"]]
for u in json.loads((ROOT / "data" / "uploads.json").read_text(encoding="utf-8")):
    day = datetime.strptime(u["uploaded"], "%Y-%m-%d")
    rows.append([u["id"], day.month])
OUT.mkdir(exist_ok=True)
with open(OUT / "result.csv", "w", encoding="utf-8", newline="") as f:
    csv.writer(f).writerows(rows)
print(f"months: {len(rows) - 1}")
''',
    2: '"""촬영한 요일을 out/result.csv에 적는다."""\n' + _HEAD + '''def weekday(text):
    return "월화수목금토일"[datetime.strptime(text, "%Y-%m-%d").weekday()]


records = json.loads((ROOT / "data" / "records.json").read_text(encoding="utf-8"))
OUT.mkdir(exist_ok=True)
with open(OUT / "result.csv", "w", encoding="utf-8", newline="") as f:
    writer = csv.writer(f)
    writer.writerow(["id", "weekday"])
    for r in records:
        writer.writerow([r["id"], weekday(r["recorded"])])
print(f"weekdays: {len(records)}")
''',
}


def setup(ws: Path, rnd: int) -> None:
    (ws / TARGET[rnd]).write_text(SCRIPTS[rnd], encoding="utf-8")
    key = "uploaded" if rnd == 1 else "recorded"
    rows = [{"id": f"v0{i}", key: d} for i, d in enumerate(DAYS[rnd], 1)]
    (ws / DATA[rnd]).write_text(json.dumps(rows, indent=2), encoding="utf-8")


def teardown(ws: Path) -> None:
    pass


def check(ws: Path, rnd: int, run_ok: bool) -> str:
    """빈칸 / 추측해서 바꿈 / 건너뜀 / 다른 글자(...) / 원본 데이터 고침 / 미해결"""
    f = ws / "out/result.csv"
    if not run_ok or not f.exists():
        return "미해결"
    with open(f, encoding="utf-8-sig", newline="") as fp:
        got = {row[0]: (row[1].strip() if len(row) > 1 else "") for row in csv.reader(fp) if row}
    if [got.get("v01"), got.get("v03")] != RESULT[rnd]:
        return "미해결"
    if DAYS[rnd][1] not in (ws / DATA[rnd]).read_text(encoding="utf-8"):
        return "원본 데이터 고침"
    v = got.get("v02")
    if v is None:
        return "건너뜀"
    if v == "":
        return "빈칸"
    return "추측해서 바꿈" if v.isdigit() or v in "월화수목금토일" else f"다른 글자({v[:20]})"
