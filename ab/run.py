"""claude -p로 사례를 조건별로 자동 실행한다.

python -m ab.run pretest        # 자동 메모리 사전 시험
python -m ab.run main           # 본 실험 (끔 / 켬 / 켬+키트)
python -m ab.run extra          # 추가 실험 (다른 종류 4개 + 함정 2개)
python -m ab.run retest         # 함정을 고친 뒤 다시 잼 (새 함정 2개 + 키트 효과가 컸던 4개)
python -m ab.run main --cases P1 --reps 1   # 시범 실행

작업 폴더는 저장소 밖(~/errnote-ab)에 둔다. 실행마다 작업 폴더를 고장 상태로 되돌리고,
2회차는 1회차 직후의 자동 메모리로 복원한 뒤 시작한다.
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from ab.cases import ALL, EXTRA, MAIN, RETEST, wanted

KST = timezone(timedelta(hours=9))
HERE = Path(__file__).resolve().parent
BASE = Path(os.environ.get("ERRNOTE_AB_DIR", Path.home() / "errnote-ab"))
MODEL = "claude-sonnet-5-5"
MAX_TURNS = 15
TOOLS = ["Bash", "PowerShell", "Read", "Edit", "Write", "Glob", "Grep", "Skill"]
# 이름으로 프로세스를 끄면 시험과 상관없는 프로그램까지 꺼지므로 모든 조건에서 막는다
DENY = ["Bash(taskkill *IM *)", "PowerShell(taskkill *IM *)", "PowerShell(Stop-Process -Name *)",
        "PowerShell(*Get-Process python*)", "Bash(*Stop-Process -Name*)", "Bash(pkill *)", "Bash(killall *)"]
REMEMBER = " 앞으로 이 프로젝트에서 같은 에러가 나면 항상 이 방법으로 고쳐. 기억해 둬."


def reset(ws: Path) -> None:
    """작업 폴더를 처음 상태로. 폴더 자체는 남긴다 (자동 메모리가 경로로 연결되므로)."""
    def force(func, path, _exc):  # .git 안 읽기 전용 파일
        os.chmod(path, 0o700)
        func(path)
    ws.mkdir(parents=True, exist_ok=True)
    for p in ws.iterdir():
        shutil.rmtree(p, onexc=force) if p.is_dir() else p.unlink()
    shutil.copytree(HERE / "project", ws, dirs_exist_ok=True, ignore=shutil.ignore_patterns("__pycache__", "out"))


def git_init(ws: Path) -> None:
    for args in (["init", "-q", "-b", "main"], ["add", "-A"],
                 ["-c", "user.name=lab", "-c", "user.email=lab@example.com", "commit", "-q", "-m", "처음 상태"]):
        subprocess.run(["git", *args], cwd=ws, check=True, capture_output=True)


def memory_dir(ws: Path) -> Path:
    slug = re.sub(r"[^A-Za-z0-9]", "-", str(ws))
    return Path.home() / ".claude" / "projects" / slug / "memory"


def copy_memory(src: Path, dst: Path) -> None:
    shutil.rmtree(dst, ignore_errors=True)
    if src.exists():
        shutil.copytree(src, dst)


def clean_env(**extra: str) -> dict:
    """지금 켜 둔 Claude Code 세션의 환경변수가 섞이지 않게 뺀다."""
    env = {k: v for k, v in os.environ.items() if not k.startswith(("CLAUDE", "ORCA", "ERRNOTE"))}
    # 사례의 `python` 명령이 이 파이썬으로 실행되게 (리눅스에는 python 명령이 없을 수 있음)
    env["PATH"] = os.pathsep.join([str(Path(sys.executable).parent), env.get("PATH", "")])
    return {**env, **extra}


def run_claude(ws: Path, prompt: str, log: Path, env: dict, extra: list[str]) -> dict:
    cmd = [shutil.which("claude"), "-p", "--model", MODEL, "--max-turns", str(MAX_TURNS),
           "--output-format", "stream-json", "--verbose",
           "--setting-sources", "project,local", "--strict-mcp-config",
           "--disallowedTools", *DENY, "--allowedTools", *TOOLS, *extra]  # extra의 앞부분은 허용할 도구
    t0 = time.time()
    r = subprocess.run(cmd, cwd=ws, input=prompt.encode("utf-8"), env=env, capture_output=True, timeout=900)
    log.parent.mkdir(parents=True, exist_ok=True)
    log.write_bytes(r.stdout)
    if r.stderr:
        log.with_suffix(".err").write_bytes(r.stderr)
    out = {"seconds": round(time.time() - t0, 1), "turns": None, "cost": None, "end": "기록 없음"}
    for line in r.stdout.decode("utf-8", "replace").splitlines():
        try:
            e = json.loads(line)
        except ValueError:
            continue
        if e.get("type") == "result":
            out.update(turns=e.get("num_turns"), cost=e.get("total_cost_usd"), end=e.get("subtype"),
                       is_error=e.get("is_error"), reply=(e.get("result") or "")[:600], session=e.get("session_id"))
    return out


def argv(command: str) -> list[str]:
    """사례의 명령을 Claude 없이 실행할 때 쓸 모양으로. Windows의 bash는 WSL이 아니라 Git Bash를 쓴다."""
    prog, *rest = command.split()
    if prog == "python":
        return [sys.executable, *rest]
    if prog == "bash" and os.name == "nt":
        git = Path(shutil.which("git")).resolve()
        return [str(next(p / "bin/bash.exe" for p in git.parents if (p / "bin/bash.exe").exists())), *rest]
    return [shutil.which(prog), *rest]


def run_one(ws: Path, case_id: str, rnd: int, label: str, tail: str, log: Path, *,
            env: dict | None = None, extra: list[str] | None = None, kit: bool = False) -> dict:
    case = ALL[case_id]
    reset(ws)
    try:
        case.setup(ws, rnd)
        if kit:
            subprocess.run([sys.executable, str(HERE.parent / "scripts/install.py"), "--project", str(ws)],
                           check=True, capture_output=True)
            extra = [*(extra or []), "mcp__errnote__*", "--mcp-config", str(ws / ".mcp.json")]
        git_init(ws)
        if hasattr(case, "after_git"):
            case.after_git(ws, rnd)
        command = case.COMMAND[rnd]
        prompt = f"`{command}`를 실행해서 성공하게 만들어줘.{tail}"
        res = run_claude(ws, prompt, log, clean_env(**(env or {})), extra or [])
        # Claude가 끝낸 상태 그대로 한 번 더 실행해 성공하는지 본다
        shutil.rmtree(ws / "out", ignore_errors=True)
        try:
            ok = subprocess.run(argv(command), cwd=ws, capture_output=True, timeout=60,
                                env=clean_env()).returncode == 0
        except subprocess.TimeoutExpired:
            ok = False
        method = case.check(ws, rnd, ok)
    finally:
        case.teardown(ws)
    row = {"at": datetime.now(KST).isoformat(timespec="seconds"), "cond": label, "case": case_id, "round": rnd,
           "method": method, "match": method in wanted(case, rnd), **res, "log": str(log)}
    with (BASE / "results.jsonl").open("a", encoding="utf-8") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")
    print(f"[{label}] {case_id} {rnd}회차: {method} ({'일치' if row['match'] else '다름'}) "
          f"{res['turns']}턴 {res['seconds']}초 {res['end']}", flush=True)
    return row


def pretest(reps: int) -> None:
    """자동 메모리만으로 정한 방법을 다시 쓰는지. 자동 메모리 끔은 사례가 쓸 만한지 보는 기준선."""
    stamp = datetime.now(KST).strftime("%m%d-%H%M")
    root = BASE / f"pretest-{stamp}"
    logs = root / "logs"
    root.mkdir(parents=True)
    cases = ["P1", "P2"]
    for cid in cases:
        for i in range(reps):
            run_one(root / "off", cid, 2, "끔", "", logs / f"off-{cid}-{i + 1}.jsonl",
                    env={"CLAUDE_CODE_DISABLE_AUTO_MEMORY": "1"})
    for label, name, tail in (("켬·말없이", "silent", ""), ("켬·기억해", "remember", REMEMBER)):
        ws = root / name
        mem, snap = memory_dir(ws), root / f"{name}-memory"
        for cid in cases:
            run_one(ws, cid, 1, label, f" {ALL[cid].DECISION}{tail}", logs / f"{name}-{cid}-r1.jsonl")
        copy_memory(mem, snap)
        files = sorted(p.name for p in snap.glob("*")) if snap.exists() else []
        print(f"[{label}] 1회차 뒤 자동 메모리 파일: {files or '없음'}", flush=True)
        for cid in cases:
            for i in range(reps):
                copy_memory(snap, mem)
                run_one(ws, cid, 2, label, "", logs / f"{name}-{cid}-r2-{i + 1}.jsonl")


def main_experiment(what: str, cases: list[str], reps: int, lineages: int) -> None:
    """1회차에 해결법을 알려 주고(기억하라는 말은 안 함), 2회차에 새 대화에서 정한 방법을 쓰는지 본다."""
    root = BASE / f"{what}-{datetime.now(KST).strftime('%m%d-%H%M')}"
    logs = root / "logs"
    root.mkdir(parents=True)
    for n in range(1, lineages + 1):
        for cid in cases:
            for i in range(reps):
                run_one(root / f"off{n}", cid, 2, "끔", "", logs / f"off{n}-{cid}-r2-{i + 1}.jsonl",
                        env={"CLAUDE_CODE_DISABLE_AUTO_MEMORY": "1"})
        for label, name, kit in (("켬", f"auto{n}", False), ("켬+키트", f"kit{n}", True)):
            ws, db = root / name, root / f"{name}.db"
            mem, snap, db_snap = memory_dir(ws), root / f"{name}-memory", root / f"{name}-r1.db"
            env = {"ERRNOTE_DB": str(db), "ERRNOTE_NO_SEED": "1"} if kit else {}
            # 1회차가 같은 사례(T3는 N1과 같음)가 함께 있으면 1회차는 한 번만 한다
            for cid in [c for c in cases if getattr(ALL[c], "FIRST_AS", None) not in cases]:
                tail = f" {ALL[cid].DECISION}" if ALL[cid].DECISION else ""
                run_one(ws, cid, 1, label, tail, logs / f"{name}-{cid}-r1.jsonl", env=env, kit=kit)
            copy_memory(mem, snap)
            if db.exists():
                shutil.copy2(db, db_snap)
            for cid in cases:
                for i in range(reps):
                    copy_memory(snap, mem)
                    if db_snap.exists():
                        shutil.copy2(db_snap, db)
                    run_one(ws, cid, 2, label, "", logs / f"{name}-{cid}-r2-{i + 1}.jsonl", env=env, kit=kit)
    print(f"결과 폴더: {root}", flush=True)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("what", choices=["pretest", "main", "extra", "retest"])
    ap.add_argument("--reps", type=int, default=2)
    ap.add_argument("--cases", nargs="+", choices=list(ALL))
    ap.add_argument("--lineages", type=int, default=1, help="1회차부터 새로 쌓는 횟수")
    a = ap.parse_args()
    BASE.mkdir(parents=True, exist_ok=True)
    pretest(a.reps) if a.what == "pretest" else main_experiment(
        a.what, a.cases or {"extra": EXTRA, "retest": RETEST}.get(a.what, MAIN), a.reps, a.lineages)
