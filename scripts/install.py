"""키트를 다른 프로젝트 하나 또는 내 PC 전체에 설치하고 제거한다.

python scripts/install.py --project 폴더
python scripts/install.py --user
python scripts/install.py --project 폴더 --uninstall

코드는 복사하지 않고 이 폴더의 절대 경로로 등록한다 (이 폴더를 옮기면 다시 설치해야 한다).
이미 있는 설정은 지우지 않고 합친다. 노트(~/.errnote/errnote.db)는 제거해도 남는다.
"""
import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HOOKS = {
    "PostToolUseFailure": ("Bash|PowerShell", "capture-error.py"),
    "PostToolUse": ("Bash|PowerShell", "mark-success.py"),
    "Stop": (None, "remind-unresolved.py"),
}
SKILLS = ["fix-error", "import-errors"]
ALLOW = "mcp__errnote__*"
SERVER = {"command": sys.executable, "args": [str(ROOT / "mcp_server" / "server.py")]}


def read_json(path: Path) -> dict:
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig") or "{}")
    except ValueError as e:
        sys.exit(f"{path}를 읽을 수 없어 멈췄습니다. 파일을 고친 뒤 다시 실행하세요: {e}")
    return data


def write_json(path: Path, data: dict) -> None:
    """바뀐 내용이 있을 때만 쓰고, 원래 파일은 옆에 백업한다. 빈 설정만 남으면 파일을 지운다."""
    if data == read_json(path) and path.exists():
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        shutil.copy2(path, path.with_name(path.name + ".errnote-backup"))
    if data:
        path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    elif path.exists():
        path.unlink()


def is_ours(hook: dict) -> bool:
    last = str((hook.get("args") or [""])[-1]).replace("\\", "/")
    return any(last.endswith((f"/hooks/{name}", f"/.claude/hooks/{name}")) for _, name in HOOKS.values())


def edit_settings(path: Path, install: bool) -> None:
    data = read_json(path)
    hooks = data.get("hooks", {})
    for event in HOOKS:  # 먼저 예전 등록을 지워 여러 번 설치해도 겹치지 않게 한다
        groups = []
        for g in hooks.get(event, []):
            rest = [h for h in g.get("hooks", []) if not is_ours(h)]
            if rest or not g.get("hooks"):
                groups.append({**g, "hooks": rest})
        if groups:
            hooks[event] = groups
        else:
            hooks.pop(event, None)
    allow = [a for a in data.get("permissions", {}).get("allow", []) if a != ALLOW]
    if install:
        for event, (matcher, name) in HOOKS.items():
            entry = {"type": "command", "command": sys.executable,
                     "args": [str(ROOT / "hooks" / name)], "timeout": 10}
            hooks.setdefault(event, []).append({**({"matcher": matcher} if matcher else {}), "hooks": [entry]})
        allow.append(ALLOW)
    for key, value in (("hooks", hooks), ("permissions", {**data.get("permissions", {}), "allow": allow})):
        if key == "permissions" and not allow:
            value.pop("allow")
        if value:
            data[key] = value
        else:
            data.pop(key, None)
    write_json(path, data)


def edit_skills(folder: Path, install: bool) -> None:
    for name in SKILLS:
        src, dst = ROOT / "skills" / name, folder / name
        if dst.exists():
            shutil.rmtree(dst)
        if install and src.exists():
            shutil.copytree(src, dst)
    if folder.exists() and not any(folder.iterdir()):
        folder.rmdir()


def edit_project_mcp(path: Path, install: bool) -> None:
    data = read_json(path)
    servers = data.get("mcpServers", {})
    servers.pop("errnote", None)
    if install:
        servers["errnote"] = SERVER
    if servers:
        data["mcpServers"] = servers
    else:
        data.pop("mcpServers", None)
    write_json(path, data)


def edit_user_mcp(install: bool) -> None:
    claude = shutil.which("claude")
    if not claude:
        sys.exit("claude 명령을 찾을 수 없어 MCP를 등록하지 못했습니다")
    subprocess.run([claude, "mcp", "remove", "-s", "user", "errnote"], capture_output=True)
    if install:
        subprocess.run([claude, "mcp", "add", "-s", "user", "errnote", "--", SERVER["command"], *SERVER["args"]], check=True)


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description="에러 노트 키트 설치·제거")
    where = ap.add_mutually_exclusive_group(required=True)
    where.add_argument("--project", type=Path, help="이 프로젝트 폴더에만 설치")
    where.add_argument("--user", action="store_true", help="내 PC의 모든 프로젝트에 설치")
    ap.add_argument("--uninstall", action="store_true", help="설치한 것을 제거")
    a = ap.parse_args()
    install = not a.uninstall

    if install:
        if sys.version_info < (3, 10):
            sys.exit("Python 3.10 이상이 필요합니다")
        try:
            import mcp.server.mcpserver  # noqa: F401
        except ImportError:
            sys.exit(f"먼저 필요한 패키지를 설치하세요: {sys.executable} -m pip install -r \"{ROOT / 'requirements.txt'}\"")
    if a.project:
        target = a.project.resolve()
        if not target.is_dir():
            sys.exit(f"폴더가 없습니다: {target}")
        if target == ROOT:
            sys.exit("이 폴더는 설치하지 않아도 키트가 동작합니다")
        base = target / ".claude"
        edit_project_mcp(target / ".mcp.json", install)
    else:
        base = Path.home() / ".claude"
        edit_user_mcp(install)
    edit_settings(base / "settings.json", install)
    edit_skills(base / "skills", install)
    print(("설치했습니다: " if install else "제거했습니다: ") + str(a.project.resolve() if a.project else "내 PC 전체"))
    if install:
        print("Claude Code를 새로 켠 뒤 /hooks와 /mcp에서 errnote를 확인하세요.")


if __name__ == "__main__":
    main()
