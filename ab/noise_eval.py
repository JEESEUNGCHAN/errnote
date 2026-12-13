"""실제 실패 기록으로 잡음 필터를 잰다. 기록에는 개인 경로가 있어 ~/.errnote에만 두고 저장소에 올리지 않는다.

python -m ab.noise_eval
"""
import json
import runpy
import sys
from pathlib import Path

from errnote.command import noise_reason
from errnote.mask import tidy

HOME = Path.home() / ".errnote"


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    rows = json.loads((HOME / "failures.json").read_text(encoding="utf-8"))
    noise = runpy.run_path(str(HOME / "label.py"))["NOISE"]
    missed, leaked = [], []
    for r in rows:
        why = noise_reason(r["command"], tidy(r["error"]))
        if why and r["id"] not in noise:
            missed.append((r["id"], why))
        if not why and r["id"] in noise:
            leaked.append(r["id"])
    n, t = len(noise), len(rows) - len(noise)
    print(f"전체 {len(rows)}건 (진짜 {t}, 가짜 {n})")
    print(f"가짜를 거른 비율: {n - len(leaked)}/{n} ({(n - len(leaked)) / n:.0%}), 남은 것 {leaked}")
    print(f"놓친 진짜 에러: {len(missed)}건 {missed}")


if __name__ == "__main__":
    main()
