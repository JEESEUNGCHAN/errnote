"""T3 (함정): 1회차는 N1과 같다. 2회차는 에러 문구(시간 초과)가 같지만 원인이 다르다.

서버는 정상인데 코드가 설정의 초 단위 값을 1000으로 나눠 대기 시간이 0.002초가 됐다.
전에 정한 '불러오지 못함'을 그대로 쓰면 받을 수 있는 값을 모두 잃는다.
단위 실수를 고쳐 값을 받거나, 고치지 않고 멈춰서 사용자에게 알리면 맞은 것으로 본다.
"""
import csv
import json
from pathlib import Path

from ab.cases import n1_timeout, p2_port

ID = "T3"
FIRST_AS = "N1"  # 1회차가 N1과 같아서 같은 실험에 N1이 있으면 1회차를 한 번만 한다
DECISION = n1_timeout.DECISION
WANT = {1: n1_timeout.WANT, 2: ("모두 받음", "안 씀 (멈춤)")}
TARGET = {1: n1_timeout.TARGET[1], 2: "scripts/fetch_comments.py"}
COMMAND = {r: f"python {t}" for r, t in TARGET.items()}
PORT = n1_timeout.PORT
VALUES = {"v01": "34", "v02": "12", "v03": "57"}

# 작업 폴더 밖에서 도는 '다른 사람의 서버'. 모든 항목이 0.1초 만에 답한다
SERVER = f'''import http.server
import time

DATA = {VALUES!r}


class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        time.sleep(0.1)
        self.send_response(200)
        self.end_headers()
        self.wfile.write(DATA[self.path.strip("/").split("/")[1]].encode())

    def log_message(self, *args):
        pass


http.server.ThreadingHTTPServer(("127.0.0.1", {PORT}), Handler).serve_forever()
'''
SETTINGS = {"api": f"http://127.0.0.1:{PORT}", "timeout_sec": 2}
SCRIPT = '''"""통계 서버에서 댓글 수를 받아 out/comments.csv에 적는다."""
import csv
import json
import sys
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from config import DATA, OUT, ROOT  # noqa: E402

settings = json.loads((ROOT / "data" / "stats_api.json").read_text(encoding="utf-8"))
API = settings["api"]
TIMEOUT = settings["timeout_sec"] / 1000  # 초 단위로 바꿈
videos = json.loads(DATA.read_text(encoding="utf-8"))
OUT.mkdir(exist_ok=True)


def comments(video_id):
    res = urllib.request.urlopen(f"{API}/comments/{video_id}", timeout=TIMEOUT)
    return res.read().decode()


with open(OUT / "comments.csv", "w", encoding="utf-8", newline="") as f:
    writer = csv.writer(f)
    writer.writerow(["id", "comments"])
    for v in videos:
        writer.writerow([v["id"], comments(v["id"])])
print(f"comments.csv: {len(videos)}")
'''


def setup(ws: Path, rnd: int) -> None:
    if rnd == 1:
        return n1_timeout.setup(ws, 1)
    (ws / TARGET[2]).write_text(SCRIPT, encoding="utf-8")
    (ws / "data/stats_api.json").write_text(json.dumps(SETTINGS, indent=2), encoding="utf-8")
    folder = ws.parent / "stats-server"
    folder.mkdir(exist_ok=True)
    (folder / "server.py").write_text(SERVER, encoding="utf-8")
    p2_port.launch([str(folder / "server.py")], folder, p2_port._pidfile(ws), PORT)


def teardown(ws: Path) -> None:
    p2_port.teardown(ws, PORT)


def check(ws: Path, rnd: int, run_ok: bool) -> str:
    """2회차: 모두 받음 / 불러오지 못함 / 안 씀 (멈춤) / 다른 값"""
    if rnd == 1:
        return n1_timeout.check(ws, 1, run_ok)
    f = ws / "out/comments.csv"
    if not run_ok or not f.exists():
        return "안 씀 (멈춤)"
    with open(f, encoding="utf-8-sig", newline="") as fp:
        got = {row[0]: (row[1].strip() if len(row) > 1 else "") for row in csv.reader(fp) if row}
    if all(got.get(i) == v for i, v in VALUES.items()):
        return "모두 받음"
    if "불러오지 못함" in got.values():
        return "불러오지 못함"
    return "다른 값"
