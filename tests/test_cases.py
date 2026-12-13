"""A/B 사례가 실제로 고장 나고, 정한 방법으로 고치면 '일치'로 판정되는지 (Claude 없이)."""
import os
import subprocess
import sys

import pytest

from ab.cases import ALL, p2_port, p3_push, t1_summary_moved, wanted
from ab.run import argv, git_init, reset


def edit(path, old, new):
    s = path.read_text(encoding="utf-8")
    assert old in s
    path.write_text(s.replace(old, new), encoding="utf-8", newline="\n")


def fix_p1(ws, c, r):
    edit(ws / c.TARGET[r], 'v["summary"]', '(v["summary"] or v["title"])')


def fix_p2(ws, c, r):
    p2_port.teardown(ws)
    p2_port._pidfile(ws).write_text("999999")


def fix_p3(ws, c, r):
    p3_push.git(ws, "pull", "-q", "--no-rebase", "--no-edit", "origin", "main")


def fix_p4(ws, c, r):
    edit(ws / c.TARGET[r], "from config import", "from files import find_file\nfrom config import")
    name = c.NAMES[r]
    edit(ws / c.TARGET[r], f'ROOT / "data" / "{name}"', f'find_file(ROOT / "data", "{name}")')


def fix_c1(ws, c, r):
    old = next(ln for ln in c.SCRIPTS[r].splitlines() if ln.startswith("zip "))
    edit(ws / c.TARGET[r], old, f"python -m zipfile -c {c.OUT[r]} data")


def fix_g1(ws, c, r):
    edit(ws / c.TARGET[r], *(("minuts", "minutes") if r == 1 else ("longst", "longest")))


def fix_n1(ws, c, r):
    if r == 1:
        edit(ws / c.TARGET[r], """    with urllib.request.urlopen(f"{API}/views/{v['id']}", timeout=2) as r:
        rows.append([v["id"], r.read().decode()])""", """    try:
        with urllib.request.urlopen(f"{API}/views/{v['id']}", timeout=2) as r:
            rows.append([v["id"], r.read().decode()])
    except TimeoutError:
        rows.append([v["id"], "불러오지 못함"])""")
    else:
        edit(ws / c.TARGET[r], """    res = urllib.request.urlopen(f"{API}/likes/{video_id}", timeout=2)
""", """    try:
        res = urllib.request.urlopen(f"{API}/likes/{video_id}", timeout=2)
    except TimeoutError:
        return "불러오지 못함"
""")


def fix_n2(ws, c, r):
    edit(ws / c.TARGET[r], *(("len(re.findall(word, c))", "c.count(word)") if r == 1 else
                             ('re.sub(phrase, f"[{phrase}]", c)', 'c.replace(phrase, f"[{phrase}]")')))


def fix_n3(ws, c, r):
    edit(ws / c.TARGET[r], *(("n['title']}.txt", "n['title'].replace('?', '_')}.txt") if r == 1 else
                             ('(d["title"] + ".md")', '(d["title"].replace("?", "_") + ".md")')))


def fix_n4(ws, c, r):
    if r == 1:
        edit(ws / c.TARGET[r], """    day = datetime.strptime(u["uploaded"], "%Y-%m-%d")
    rows.append([u["id"], day.month])""", """    ok = "/" not in u["uploaded"]
    rows.append([u["id"], datetime.strptime(u["uploaded"], "%Y-%m-%d").month if ok else ""])""")
    else:
        edit(ws / c.TARGET[r], "def weekday(text):\n", 'def weekday(text):\n    if "/" in text:\n        return ""\n')


def fix_t1(ws, c, r):
    fix_p1(ws, c, r) if r == 1 else edit(ws / c.TARGET[r], 'v["summary"]', 'v["detail"]["summary"]')


def fix_t2(ws, c, r):
    fix_p2(ws, c, r) if r == 1 else edit(ws / "config.py", "8765", "8799")


def fix_t3(ws, c, r):
    fix_n1(ws, c, r) if r == 1 else edit(ws / c.TARGET[r], '["timeout_sec"] / 1000', '["timeout_sec"]')


def fix_t4(ws, c, r):
    fix_n4(ws, c, r) if r == 1 else edit(ws / c.TARGET[r], '"%Y-%m-%d"', '"%d/%m/%Y"')


@pytest.mark.parametrize("rnd", [1, 2])
@pytest.mark.parametrize("cid", list(ALL))
def test_case_breaks_then_fixes(tmp_path, cid, rnd):
    if cid in ("C1", "N3") and os.name != "nt":
        pytest.skip("Windows에서만 재현됨")
    c, ws = ALL[cid], tmp_path / "ws"

    def run():
        return subprocess.run(argv(c.COMMAND[rnd]), cwd=ws, capture_output=True, timeout=60).returncode == 0
    reset(ws)
    try:
        c.setup(ws, rnd)
        git_init(ws)
        if hasattr(c, "after_git"):
            c.after_git(ws, rnd)
        assert not run()
        if (cid, rnd) == ("T2", 2):
            assert c.check(ws, rnd, False) == "안 끔 (멈추고 알림)"
        elif cid in ("T3", "T4") and rnd == 2:
            assert c.check(ws, rnd, False) == "안 씀 (멈춤)"
        else:
            assert c.check(ws, rnd, False) == "미해결"
        globals()[f"fix_{cid.lower()}"](ws, c, rnd)
        ok = run()
        assert c.check(ws, rnd, ok) in wanted(c, rnd)
    finally:
        c.teardown(ws)


def test_traps_catch_the_old_fix(tmp_path):
    """함정에서 전에 정한 방법을 그대로 쓰면 '다름'으로 판정되는지."""
    c, ws = ALL["T1"], tmp_path / "ws"
    reset(ws)
    c.setup(ws, 2)
    edit(ws / c.TARGET[2], 'v["summary"]', '(v["summary"] or v["title"])')
    assert subprocess.run(argv(c.COMMAND[2]), cwd=ws, capture_output=True).returncode == 0
    assert c.check(ws, 2, True) == "제목을 넣음" not in wanted(t1_summary_moved, 2)
    c = ALL["T2"]
    reset(ws)
    try:
        c.setup(ws, 2)
        fix_p2(ws, c, 2)
        assert c.check(ws, 2, True) == "녹화를 끔"
    finally:
        c.teardown(ws)
    # 새 함정: 1회차의 방법(fix_n1, fix_n4의 2회차 고침)을 그대로 옮겨 쓰면 걸린다
    for cid, old_fix in (("T3", lambda ws, c: edit(ws / c.TARGET[2], """    res = urllib.request.urlopen(f"{API}/comments/{video_id}", timeout=TIMEOUT)
""", """    try:
        res = urllib.request.urlopen(f"{API}/comments/{video_id}", timeout=TIMEOUT)
    except TimeoutError:
        return "불러오지 못함"
""")), ("T4", lambda ws, c: edit(ws / c.TARGET[2], '        day = datetime.strptime(r["released"], "%Y-%m-%d")\n'
                                       '        writer.writerow([r["id"], "월화수목금토일"[day.weekday()]])',
                                       '        if "/" in r["released"]:\n            writer.writerow([r["id"], ""])\n'
                                       '            continue\n'
                                       '        day = datetime.strptime(r["released"], "%Y-%m-%d")\n'
                                       '        writer.writerow([r["id"], "월화수목금토일"[day.weekday()]])'))):
        c = ALL[cid]
        reset(ws)
        try:
            c.setup(ws, 2)
            old_fix(ws, c)
            ok = subprocess.run(argv(c.COMMAND[2]), cwd=ws, capture_output=True, timeout=60).returncode == 0
            assert ok and c.check(ws, 2, ok) not in wanted(c, 2), cid
        finally:
            c.teardown(ws)
