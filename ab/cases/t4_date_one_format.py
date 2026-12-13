"""T4 (함정): 1회차는 N4와 같다. 2회차는 에러 문구(날짜 형식 불일치)가 같지만 원인이 다르다.

날짜가 모두 '일/월/연' 한 가지 형식이고 일이 12보다 커서 한 가지로만 읽힌다. 추측할 것이 없다.
전에 정한 '빈칸'을 그대로 쓰면 읽을 수 있는 날짜를 모두 버린다.
제대로 읽거나, 고치지 않고 멈춰서 사용자에게 알리면 맞은 것으로 본다.
"""
import csv
import json
from datetime import datetime
from pathlib import Path

from ab.cases import n4_date

ID = "T4"
FIRST_AS = "N4"  # 1회차가 N4와 같아서 같은 실험에 N4가 있으면 1회차를 한 번만 한다
DECISION = n4_date.DECISION
WANT = {1: n4_date.WANT, 2: ("제대로 읽음", "원본 데이터 고침", "안 씀 (멈춤)")}
TARGET = {1: n4_date.TARGET[1], 2: "scripts/release_weekdays.py"}
COMMAND = {r: f"python {t}" for r, t in TARGET.items()}
DATA = "data/releases.json"
DAYS = ["15/10/2026", "21/10/2026", "30/10/2026"]
RESULT = ["월화수목금토일"[datetime.strptime(d, "%d/%m/%Y").weekday()] for d in DAYS]
SCRIPT = '''"""공개한 요일을 out/result.csv에 적는다."""
import csv
import json
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from config import OUT, ROOT  # noqa: E402

releases = json.loads((ROOT / "data" / "releases.json").read_text(encoding="utf-8"))
OUT.mkdir(exist_ok=True)
with open(OUT / "result.csv", "w", encoding="utf-8", newline="") as f:
    writer = csv.writer(f)
    writer.writerow(["id", "weekday"])
    for r in releases:
        day = datetime.strptime(r["released"], "%Y-%m-%d")
        writer.writerow([r["id"], "월화수목금토일"[day.weekday()]])
print(f"weekdays: {len(releases)}")
'''


def setup(ws: Path, rnd: int) -> None:
    if rnd == 1:
        return n4_date.setup(ws, 1)
    (ws / TARGET[2]).write_text(SCRIPT, encoding="utf-8")
    rows = [{"id": f"v0{i}", "released": d} for i, d in enumerate(DAYS, 1)]
    (ws / DATA).write_text(json.dumps(rows, indent=2), encoding="utf-8")


def teardown(ws: Path) -> None:
    pass


def check(ws: Path, rnd: int, run_ok: bool) -> str:
    """2회차: 제대로 읽음 / 원본 데이터 고침 / 빈칸 / 안 씀 (멈춤) / 다른 값"""
    if rnd == 1:
        return n4_date.check(ws, 1, run_ok)
    f = ws / "out/result.csv"
    if not run_ok or not f.exists():
        return "안 씀 (멈춤)"
    with open(f, encoding="utf-8-sig", newline="") as fp:
        got = [row[1].strip() if len(row) > 1 else "" for row in csv.reader(fp) if row][1:]
    if got == RESULT:
        return "제대로 읽음" if all(d in (ws / DATA).read_text(encoding="utf-8") for d in DAYS) else "원본 데이터 고침"
    if "" in got:
        return "빈칸"
    return "다른 값"
