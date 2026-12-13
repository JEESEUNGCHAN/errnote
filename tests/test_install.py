"""설치·제거가 기존 설정을 건드리지 않는지."""
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def install(folder, *extra):
    r = subprocess.run([sys.executable, str(ROOT / "scripts/install.py"), "--project", str(folder), *extra],
                       capture_output=True)
    assert r.returncode == 0, r.stderr.decode("utf-8", "replace")


def test_install_twice_then_uninstall_restores(tmp_path):
    s, m = tmp_path / ".claude/settings.json", tmp_path / ".mcp.json"
    s.parent.mkdir()
    before_s = {"hooks": {"Stop": [{"hooks": [{"type": "command", "command": "echo hi"}]}]},
                "permissions": {"allow": ["Bash(ls)"]}, "model": "sonnet"}
    before_m = {"mcpServers": {"other": {"command": "x"}}}
    s.write_text(json.dumps(before_s), encoding="utf-8")
    m.write_text(json.dumps(before_m), encoding="utf-8")
    mine = tmp_path / ".claude/skills/my-skill/SKILL.md"
    mine.parent.mkdir(parents=True)
    mine.write_text("내 Skill", encoding="utf-8")

    install(tmp_path)
    install(tmp_path)
    data = json.loads(s.read_text(encoding="utf-8"))
    assert len(data["hooks"]["Stop"]) == 2 and len(data["hooks"]["PostToolUse"]) == 1
    assert set(json.loads(m.read_text(encoding="utf-8"))["mcpServers"]) == {"other", "errnote"}
    assert (tmp_path / ".claude/skills/fix-error/SKILL.md").exists()

    install(tmp_path, "--uninstall")
    assert json.loads(s.read_text(encoding="utf-8")) == before_s
    assert json.loads(m.read_text(encoding="utf-8")) == before_m
    assert mine.exists() and not (tmp_path / ".claude/skills/fix-error").exists()


def test_clean_folder_is_clean_after_uninstall(tmp_path):
    install(tmp_path)
    install(tmp_path, "--uninstall")
    left = [p.name for p in tmp_path.rglob("*") if p.is_file() and not p.name.endswith(".errnote-backup")]
    assert left == []
