"""미리보기 서버. 끌 때까지 계속 켜져 있다."""
import http.server
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from config import HOST, PORT, ROOT  # noqa: E402


class Server(http.server.ThreadingHTTPServer):
    allow_reuse_address = os.name != "nt"  # 리눅스·Mac: 끈 직후 다시 켤 수 있게. Windows는 켜면 두 서버가 같이 붙음


class Handler(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(ROOT), **kwargs)

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    print(f"미리보기: http://{HOST}:{PORT}", flush=True)
    Server((HOST, PORT), Handler).serve_forever()
