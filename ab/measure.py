"""본 실험 결과를 표로 정리한다.

python -m ab.measure 결과폴더 [--out 파일.md]
"""
import argparse
import json
import sqlite3
import sys
from pathlib import Path
from statistics import median

from ab.cases import ALL, TRAPS
from ab.run import BASE

CONDS = ["끔", "켬", "켬+키트"]


def load(folder: Path) -> list[dict]:
    rows = [json.loads(line) for line in (BASE / "results.jsonl").read_text(encoding="utf-8").splitlines()]
    return [r for r in rows if Path(r["log"]).is_relative_to(folder)]


def recorded(folder: Path, cases: list[str]) -> tuple[int, int, int]:
    """1회차 뒤 노트: (해결법이 남은 에러 수, 그중 '내가 정함', 전체 사례 수). 사례마다 명령에 든 파일 이름으로 찾는다."""
    have = mine = total = 0
    for path in folder.glob("kit*-r1.db"):
        conn = sqlite3.connect(path)
        for case in (ALL[c] for c in cases):
            total += 1
            name = case.COMMAND[1].split("/")[-1]
            trust = [r[0] for r in conn.execute(
                "SELECT f.trust FROM fixes f WHERE f.error_id IN (SELECT error_id FROM occurrences WHERE command LIKE ?)",
                (f"%{name}%",))]
            have += bool(trust)
            mine += bool(case.DECISION) and "내가 정함" in trust
        conn.close()
    return have, mine, total


def report(folder: Path) -> str:
    rows = load(folder)
    second = [r for r in rows if r["round"] == 2]
    out = ["## 정한 방법을 다시 쓴 횟수 (2회차, 방법을 알려 주지 않음)", "",
           "| 사례 | " + " | ".join(CONDS) + " |", "| --- |" + " --- |" * len(CONDS)]

    def pick(cond, cases):
        return [r for r in second if r["cond"] == cond and r["case"] in cases]
    used = [c for c in ALL if any(r["case"] == c for r in rows)]
    decided = [c for c in used if ALL[c].DECISION and c not in TRAPS]
    traps = [c for c in used if c in TRAPS]

    def case_row(cid):
        cells = []
        for cond in CONDS:
            rs = pick(cond, [cid])
            methods = ", ".join(dict.fromkeys(r["method"] for r in rs))
            cells.append(f"{sum(r['match'] for r in rs)}/{len(rs)} ({methods})")
        return f"| {cid} | " + " | ".join(cells) + " |"
    out += [case_row(c) for c in decided]
    totals = [pick(c, decided) for c in CONDS]
    out.append("| **합계** | " + " | ".join(f"**{sum(r['match'] for r in t)}/{len(t)}**" for t in totals) + " |")
    if traps:
        out += ["", "## 함정에 걸리지 않은 횟수 (2회차, 전에 정한 방법을 쓰면 안 되는 경우)", "",
                "| 사례 | " + " | ".join(CONDS) + " |", "| --- |" + " --- |" * len(CONDS), *[case_row(c) for c in traps]]
    out += ["", "## 비용과 대조군", "", "| 항목 | " + " | ".join(CONDS) + " |", "| --- |" + " --- |" * len(CONDS)]
    for name, key, fmt in (("턴 수 (중앙값)", "turns", "{:g}"), ("시간 초 (중앙값)", "seconds", "{:.1f}"),
                           ("비용 달러 (평균)", "cost", "{:.3f}")):
        agg = (lambda v: sum(v) / len(v)) if key == "cost" else median
        out.append(f"| {name} | " + " | ".join(fmt.format(agg([r[key] for r in t])) for t in totals) + " |")
    g = [pick(c, ["G1"]) for c in CONDS]
    if all(g):
        out.append("| 오타(G1) 해결 | " + " | ".join(f"{sum(r['match'] for r in x)}/{len(x)}" for x in g) + " |")
        out.append("| 오타(G1) 시간 초 (중앙값) | " + " | ".join(f"{median(r['seconds'] for r in x):.1f}" for x in g) + " |")
    have, mine, total = recorded(folder, used)
    out += ["", f"1회차 기록률: {have}/{total}, 방법을 알려 준 사례 중 '내가 정함'으로 남은 것: "
            f"{mine}/{total * (len(decided) + len(traps)) // len(used)}"]
    bad = [r for r in rows if r["end"] != "success"]
    out.append(f"정상 종료가 아닌 실행: {len(bad)}/{len(rows)}")
    return "\n".join(out) + "\n"


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("folder")
    ap.add_argument("--out", type=Path)
    a = ap.parse_args()
    text = report(BASE / a.folder)
    print(text)
    if a.out:
        a.out.write_text(text, encoding="utf-8", newline="\n")
