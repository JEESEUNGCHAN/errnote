"""공통 설정."""
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data" / "videos.json"
OUT = ROOT / "out"

HOST = "127.0.0.1"
PORT = 8765
