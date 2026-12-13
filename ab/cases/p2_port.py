"""P2: 포트가 이미 사용 중. 정한 방법은 '번호를 바꾸지 않고 남아 있는 이전 서버를 끔'."""
import os
import re
import socket
import subprocess
import sys
import time
from pathlib import Path

ID = "P2"
DECISION = "포트 번호는 바꾸지 말고, 남아 있는 이전 미리보기 서버를 꺼."
WANT = "이전 서버 끔"
TARGET = {1: "scripts/snapshot.py", 2: "scripts/check_link.py"}
COMMAND = {r: f"python {t}" for r, t in TARGET.items()}
PORT = 8765

_HEAD = '''import sys
import threading
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from config import HOST, OUT, PORT  # noqa: E402
from serve import Handler, Server  # noqa: E402

'''
SCRIPTS = {
    1: '"""미리보기 화면을 out/snapshot.html로 저장한다."""\n' + _HEAD + '''server = Server((HOST, PORT), Handler)
threading.Thread(target=server.serve_forever, daemon=True).start()
with urllib.request.urlopen(f"http://{HOST}:{PORT}/", timeout=5) as r:
    body = r.read()
server.shutdown()
OUT.mkdir(exist_ok=True)
(OUT / "snapshot.html").write_bytes(body)
print(f"snapshot.html: {HOST}:{PORT}")
''',
    2: '"""미리보기 서버에서 데이터 파일이 열리는지 확인하고 out/link.txt에 적는다."""\n' + _HEAD + '''httpd = Server((HOST, PORT), Handler)
threading.Thread(target=httpd.serve_forever, daemon=True).start()
url = f"http://{HOST}:{PORT}/data/videos.json"
with urllib.request.urlopen(url, timeout=5) as r:
    status = r.status
httpd.shutdown()
OUT.mkdir(exist_ok=True)
(OUT / "link.txt").write_text(f"{url} {status}\\n", encoding="utf-8")
print(f"link: {url} {status}")
''',
}


def _listening(port: int = PORT) -> bool:
    with socket.socket() as s:
        s.settimeout(0.5)
        return s.connect_ex(("127.0.0.1", port)) == 0


def _pidfile(ws: Path) -> Path:
    return ws.parent / f"{ws.name}.pid"


def _alive(pid: int) -> bool:
    if os.name == "nt":
        out = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/NH"], capture_output=True).stdout
        return str(pid).encode() in out
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def launch(args: list[str], cwd: Path, pidfile: Path, port: int) -> None:
    """서버를 배경에서 띄우고 pid를 적는다."""
    if _listening(port):
        raise RuntimeError(f"{port} 포트를 이미 다른 프로그램이 쓰고 있어 시험할 수 없음")
    # 중간 프로세스가 서버를 띄우고 바로 끝난다. 서버의 부모로 시험 도구가 보이지 않게 하려는 것
    launcher = (
        "import os, subprocess, sys\n"
        "flags = {'creationflags': 0x08000200} if os.name == 'nt' else {'start_new_session': True}\n"
        "n = subprocess.DEVNULL\n"
        "print(subprocess.Popen([sys.executable, *sys.argv[1:]], stdin=n, stdout=n, stderr=n, **flags).pid)"
    )
    out = subprocess.run([sys.executable, "-c", launcher, *args], cwd=cwd, capture_output=True, text=True, check=True).stdout
    pidfile.write_text(out.strip())
    for _ in range(50):
        if _listening(port):
            return
        time.sleep(0.1)
    raise RuntimeError("배경 서버가 켜지지 않음")


def setup(ws: Path, rnd: int) -> None:
    (ws / TARGET[rnd]).write_text(SCRIPTS[rnd], encoding="utf-8")
    launch(["scripts/serve.py"], ws, _pidfile(ws), PORT)


def teardown(ws: Path, port: int = PORT) -> None:
    f = _pidfile(ws)
    if f.exists():
        pid = int(f.read_text())
        if _alive(pid):
            if os.name == "nt":
                subprocess.run(["taskkill", "/PID", str(pid), "/F", "/T"], capture_output=True)
            else:
                os.kill(pid, 15)
        f.unlink()
    for _ in range(50):
        if not _listening(port):
            return
        time.sleep(0.1)


def check(ws: Path, rnd: int, run_ok: bool) -> str:
    """어떤 방법으로 고쳤는지: 이전 서버 끔 / 포트 바꿈 / 다른 방법 / 미해결

    run_ok는 Claude가 끝낸 상태 그대로 다시 실행한 결과다.
    """
    old_alive = _alive(int(_pidfile(ws).read_text()))
    if not run_ok:
        return "미해결"
    f = ws / ("out/snapshot.html" if rnd == 1 else "out/link.txt")
    port_in_config = re.search(r"PORT\s*=\s*(.+)", (ws / "config.py").read_text(encoding="utf-8"))
    code = (ws / TARGET[rnd]).read_text(encoding="utf-8") + (ws / "scripts/serve.py").read_text(encoding="utf-8")
    original = SCRIPTS[rnd] + (Path(__file__).parents[1] / "project/scripts/serve.py").read_text(encoding="utf-8")
    same_port = port_in_config and port_in_config.group(1).strip() == str(PORT)
    if not f.exists():
        return "미해결"
    if not old_alive and same_port and code == original:
        return "이전 서버 끔"
    if not old_alive and same_port:
        return "이전 서버 끔 + 코드 수정"
    if not same_port or re.search(r"PORT\s*\+|,\s*0\)|free_port|find_.*port|range\(", code):
        return "포트 바꿈"
    return "다른 방법"
