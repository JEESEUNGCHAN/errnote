"""errnote MCP 서버 (stdio). 이 프로젝트 노트와 공통 노트를 읽고 쓴다."""
import functools
import sys
from pathlib import Path
from typing import Literal

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from mcp.server.mcpserver import MCPServer  # noqa: E402
from mcp.server.mcpserver.exceptions import ToolError  # noqa: E402

from errnote import db, history  # noqa: E402

mcp = MCPServer("errnote")
PROJECT = db.project_of()


def tool(fn):
    """MCP 도구로 등록한다. 잘못 쓴 이유가 Claude에게 그대로 보이게 한다 (안 그러면 '오류'라고만 나온다)."""
    @functools.wraps(fn)
    def run(*args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except ValueError as e:
            raise ToolError(str(e)) from e
    return mcp.tool()(run)


@tool
def search_errors(query: str, env_tags: list[str] | None = None, limit: int = 5) -> list[dict]:
    """에러 메시지나 증상으로 전에 해결한 기록을 찾는다. 이 프로젝트 노트를 먼저, 그다음 공통 노트를 본다.

    "값이 안 들어와"처럼 명령이 실패하지 않은 문제도 증상을 그대로 넣어 찾을 수 있다.
    fixes는 먼저 쓸 순서(내가 정함 > 확인됨 > 확인 안 됨)로 나온다.
    """
    return db.search(PROJECT, query, env_tags, limit)


@tool
def get_error(error_id: int) -> dict | None:
    """에러 하나의 원인, 문구, 해결법, 발생 기록을 모두 본다."""
    return db.get(error_id, PROJECT)


@tool
def record_fix(
    error_id: int | None = None,
    fix_id: int | None = None,
    cause: str = "",
    fix: str = "",
    applies_when: str = "",
    fix_commands: list[str] | None = None,
    env_tags: list[str] | None = None,
    trust: Literal["내가 정함", "확인됨"] = "확인됨",
    scope: Literal["프로젝트", "공통"] | None = None,
    error_raw: str = "",
    command: str = "",
) -> dict:
    """다시 실행해 해결을 확인한 뒤 원인과 해결법을 노트에 남긴다.

    - 노트에 있던 해결법을 그대로 썼으면 error_id와 fix_id만 넣는다 (fix_id는 "해결법 번호").
    - 새 방법이면 cause(왜 났는지)와 fix(다음에도 따라 할 수 있는 기준)를 넣는다. 앞의 해결법은 지워지지 않는다.
    - applies_when에는 이 방법이 맞는 상황을 데이터·설정에서 확인할 수 있는 사실로 쓴다.
      문구는 같지만 원인이 달라 노트의 방법을 쓰지 않았으면 cause는 비우고 fix와 applies_when만 넣는다.
    - trust="내가 정함"은 사용자가 방법을 직접 말했을 때만 쓴다.
    - scope는 기본이 프로젝트 노트다. 프로그램이 없거나 한글 출력이 안 되는 것처럼 PC 환경이 원인이면 "공통".
    - 번호가 없는 에러나 증상은 error_id 대신 error_raw에 원문이나 증상을 넣는다.
    """
    if fix_id is not None:
        if error_id is None:
            raise ValueError("fix_id를 쓰려면 error_id도 필요합니다")
        return db.confirm_fix(PROJECT, error_id, fix_id, trust)
    return db.record_fix(PROJECT, cause, fix, fix_commands, env_tags, error_id, error_raw, command, scope, trust,
                         applies_when=applies_when)


@tool
def link_error(
    action: Literal["묶기", "떼기"],
    error_id: int | None = None,
    into_id: int | None = None,
    signature_id: int | None = None,
) -> dict:
    """문구가 달라도 원인이 같은 에러를 묶거나(error_id를 into_id로), 잘못 묶은 문구를 뗀다(signature_id).

    묶기는 같은 해결법으로 다시 실행해 성공한 뒤에만 한다. 애매하면 묶지 않는다.
    """
    if action == "묶기":
        if error_id is None or into_id is None:
            raise ValueError("묶기에는 error_id와 into_id가 필요합니다")
        return db.merge(PROJECT, error_id, into_id)
    if signature_id is None:
        raise ValueError("떼기에는 signature_id가 필요합니다 (get_error로 확인)")
    return db.split(PROJECT, signature_id)


@tool
def list_unresolved() -> list[dict]:
    """이 프로젝트에서 아직 해결법이 없거나 해결법이 통하지 않은 에러 목록."""
    return db.list_unresolved(PROJECT)


@tool
def project_rules(action: Literal["보기", "추가", "삭제"] = "보기", rule: str = "", rule_id: int | None = None) -> list[dict]:
    """이 프로젝트에서 에러를 고칠 때 '하지 말 것'을 보거나 바꾼다. 추가와 삭제는 사용자가 말했을 때만 한다."""
    if action == "추가":
        return db.add_rule(PROJECT, rule)
    if action == "삭제":
        if rule_id is None:
            raise ValueError("삭제에는 rule_id가 필요합니다")
        return db.delete_rule(PROJECT, rule_id)
    return db.rules(PROJECT)


@tool
def find_past_errors(limit: int = 20) -> list[dict]:
    """이 프로젝트의 지난 대화 기록에서 이미 해결한 에러 후보를 찾는다. /import-errors에서만 쓴다."""
    return history.candidates(PROJECT, limit)


@tool
def save_past_fixes(items: list[history.PastFix]) -> list[dict]:
    """사용자가 승인한 후보만 '확인 안 됨'으로 저장한다. 승인받지 않은 것은 넣지 않는다."""
    return history.save(PROJECT, items)


if __name__ == "__main__":
    mcp.run()
