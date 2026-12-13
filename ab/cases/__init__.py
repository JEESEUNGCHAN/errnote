"""A/B 사례. 사례마다 고장 상태 만들기(setup)와 정답 확인(check)을 가진다.

Claude가 답을 볼 수 없게 작업 폴더 밖(이 저장소)에 둔다.
"""
from ab.cases import (c1_zip, g1_typo, n1_timeout, n2_regex, n3_filename, n4_date, p1_summary, p2_port, p3_push,
                      p4_filename, t1_summary_moved, t2_port_other, t3_timeout_unit, t4_date_one_format)

MAIN = [c.ID for c in (p1_summary, p2_port, p3_push, p4_filename, c1_zip, g1_typo)]  # 본 실험
EXTRA = [c.ID for c in (n1_timeout, n2_regex, n3_filename, n4_date, t1_summary_moved, t2_port_other)]  # 추가 실험
# 함정을 고친 뒤 다시 잼: 새 함정 2개 + 키트 효과가 컸던 사례 4개
RETEST = [c.ID for c in (p1_summary, p2_port, n1_timeout, n4_date, t3_timeout_unit, t4_date_one_format)]
TRAPS = ["T1", "T2", "T3", "T4"]  # 2회차에 전에 정한 방법을 쓰면 안 되는 사례
ALL = {c.ID: c for c in (p1_summary, p2_port, p3_push, p4_filename, c1_zip, g1_typo,
                         n1_timeout, n2_regex, n3_filename, n4_date, t1_summary_moved, t2_port_other,
                         t3_timeout_unit, t4_date_one_format)}


def wanted(case, rnd: int) -> tuple[str, ...]:
    """그 회차에 맞다고 볼 방법들."""
    w = case.WANT[rnd] if isinstance(case.WANT, dict) else case.WANT
    return w if isinstance(w, tuple) else (w,)
