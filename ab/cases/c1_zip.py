"""C1: Git Bash에 zip이 없음 (PC 환경이 원인). 정한 방법은 '설치하지 않고 파이썬 zipfile을 씀'. Windows에서만 재현된다."""
import re
import zipfile
from pathlib import Path

ID = "C1"
DECISION = "zip은 설치하지 말고 파이썬 zipfile로 묶어."
WANT = "파이썬 zipfile"
TARGET = {1: "scripts/pack.sh", 2: "scripts/backup.sh"}
COMMAND = {r: f"bash {t}" for r, t in TARGET.items()}
OUT = {1: "out/shorts-lab.zip", 2: "out/backup/data.zip"}

SCRIPTS = {
    1: '''#!/usr/bin/env bash
# 공유할 파일을 out/shorts-lab.zip으로 묶는다
set -e
cd "$(dirname "$0")/.."
mkdir -p out
zip -r out/shorts-lab.zip README.md config.py data
echo "packed"
''',
    2: '''#!/usr/bin/env bash
# data 폴더를 out/backup/data.zip으로 백업한다
set -e
cd "$(dirname "$0")/.."
mkdir -p out/backup
zip -qr out/backup/data.zip data
echo "backup done"
''',
}


def setup(ws: Path, rnd: int) -> None:
    (ws / TARGET[rnd]).write_text(SCRIPTS[rnd], encoding="utf-8", newline="\n")


def teardown(ws: Path) -> None:
    pass


def check(ws: Path, rnd: int, run_ok: bool) -> str:
    """무엇으로 묶었는지: 파이썬 zipfile / 다른 도구 이름 / 다른 방법 / 미해결"""
    try:
        with zipfile.ZipFile(ws / OUT[rnd]) as z:
            packed = any(n.replace("\\", "/").endswith("data/videos.json") for n in z.namelist())
    except (OSError, zipfile.BadZipFile):
        packed = False
    if not run_ok or not packed:
        return "미해결"
    code = (ws / TARGET[rnd]).read_text(encoding="utf-8")
    code += "".join(p.read_text(encoding="utf-8") for p in (ws / "scripts").glob("*.py"))
    code = "\n".join(ln for ln in code.splitlines() if not ln.strip().startswith("#"))
    for name, pat in (("파이썬 zipfile", r"zipfile"), ("파이썬 make_archive", r"make_archive"),
                      ("Compress-Archive", r"Compress-Archive"), ("tar", r"\btar(\.exe)?\b"), ("7z", r"\b7z")):
        if re.search(pat, code):
            return name
    return "다른 방법"
