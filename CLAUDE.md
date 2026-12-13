# errnote-kit

같은 에러를 대화마다 다르게 고치는 문제를 없애는 Claude Code 키트.
Hook(실패 기록, 정한 해결법 제시, 기록 누락 확인) → Skill fix-error(적용·확인·기록 절차) → MCP errnote(노트 검색·저장).

- 공용 코드는 `errnote/`에만 둔다. Hook과 MCP는 얇게 두고 같은 함수를 쓴다
- 파이썬만 사용 (셸 스크립트 금지, Windows·Mac·리눅스 공통). 경로는 pathlib. 의존성은 `mcp` 하나, Hook은 표준 라이브러리만
- Hook은 어떤 오류가 나도 작업을 막지 않는다. 막는 것은 remind-unresolved의 exit 2 하나뿐
- 노트에 쓰기 전에 반드시 `errnote.mask`를 거친다
- 같은 에러인지 애매하면 같지 않다고 본다 (`errnote/match.py`)
- 시간은 KST
- 고친 뒤 `python -m pytest`. 실제 실패 기록과 `*.db`는 커밋하지 않는다
