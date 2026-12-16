"""pe init / pe sync-agents / pe agent（偽のエージェント CLI を使う）。"""

import json
import os
import sys
from pathlib import Path

from pe.agents import build_command, skill_names
from pe.cli import main

from test_e2e import contest, fast, new  # noqa: F401  (fixture)

SKILLS = ["hack-solution", "review-statement", "verify-statement", "write-problem"]


def test_init_installs_agents(contest):
    assert skill_names() == SKILLS
    for s in SKILLS:
        md = (contest / ".agents" / "skills" / s / "SKILL.md").read_text()
        assert md.startswith(f"---\nname: {s}\ndescription: ")
        link = contest / ".claude" / "skills" / s
        assert link.is_symlink() and (link / "SKILL.md").read_text() == md
    assert (contest / "CLAUDE.md").read_text() == "@AGENTS.md\n"
    assert "<!-- pe:begin" in (contest / "AGENTS.md").read_text()
    assert "# 問題文の表記基準" in (contest / ".agents" / "style-guide.md").read_text()


def test_sync_agents_keeps_local_notes(contest, capsys):
    agents = contest / "AGENTS.md"
    agents.write_text(agents.read_text().replace("<!-- pe:begin", "独自の注意: X\n\n<!-- pe:begin") + "\n末尾の注意: Y\n")
    agents.write_text(agents.read_text().replace("想定出力（`.out`）を手で書かない", "（古い文）"))
    skill = contest / ".agents" / "skills" / "write-problem" / "SKILL.md"
    skill.write_text("壊れた")
    capsys.readouterr()
    assert main(["sync-agents", str(contest), "--json"]) == 0
    changed = json.loads(capsys.readouterr().out)["changed"]
    assert sorted(changed) == [".agents/skills/write-problem/SKILL.md", "AGENTS.md"]
    text = agents.read_text()
    assert "独自の注意: X" in text and "末尾の注意: Y" in text
    assert "想定出力（`.out`）を手で書かない" in text and "（古い文）" not in text
    assert skill.read_text().startswith("---\nname: write-problem")
    assert main(["sync-agents", str(contest), "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["changed"] == []


def fake_agent(bin_dir: Path, name: str, writes_report: bool = True) -> Path:
    """呼ばれた引数と cwd を記録し、report.json を書く偽のエージェント。"""
    bin_dir.mkdir(exist_ok=True)
    rec = bin_dir / f"{name}.calls"
    script = bin_dir / name
    script.write_text(
        f"#!{sys.executable}\n"
        "import json, os, sys, pathlib\n"
        f"pathlib.Path({str(rec)!r}).open('a').write(json.dumps({{'argv': sys.argv[1:], 'cwd': os.getcwd(),"
        " 'ls': sorted(os.listdir('.')), 'pe': __import__('shutil').which('pe')}) + '\\n')\n"
        + (
            "pathlib.Path('report.json').write_text(json.dumps({'ok': True, 'input_check': {'passed': 1, 'failed': []},"
            " 'coverage_gaps': ['N = 1 がない'], 'ambiguities': []}))\n"
            if writes_report
            else ""
        )
        + "print(json.dumps({'result': '検証しました'}))\n"
    )
    script.chmod(0o755)
    return rec


def test_agent_verify_statement_is_isolated(contest, tmp_path, monkeypatch, capsys):
    p = new(contest, "v", "normal", monkeypatch, capsys)
    fast(p)
    rec = fake_agent(tmp_path / "bin", "claude")
    monkeypatch.setenv("PATH", str(tmp_path / "bin") + os.pathsep + os.environ["PATH"])
    assert main(["agent", "verify-statement", "-C", str(p), "--json"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["ok"] and out["message"] == "検証しました"
    assert out["report"]["coverage_gaps"] == ["N = 1 がない"]
    assert Path(out["report_path"]).exists()
    call = json.loads(rec.read_text().splitlines()[-1])
    assert call["argv"][:2] == ["-p", call["argv"][1]] and call["argv"][1].startswith("/verify-statement ")
    ws = Path(call["cwd"])
    assert ws == p / "build" / "verify" / "ws"
    assert call["ls"] == [".agents", ".claude", "AGENTS.md", "CLAUDE.md", "judge.txt", "statement.md", "tests", "work"]
    assert (ws / ".claude" / "skills" / "verify-statement" / "SKILL.md").exists()
    assert call["pe"] is not None  # エージェントの中から pe が使える


def test_agent_missing_report_is_failure(contest, tmp_path, monkeypatch, capsys):
    p = new(contest, "m", "normal", monkeypatch, capsys)
    fast(p)
    fake_agent(tmp_path / "bin", "codex", writes_report=False)
    monkeypatch.setenv("PATH", str(tmp_path / "bin") + os.pathsep + os.environ["PATH"])
    assert main(["agent", "verify-statement", "--agent", "codex", "-C", str(p), "--json"]) == 1
    out = json.loads(capsys.readouterr().out)
    assert "report.json が書かれていません" in out["warnings"]


def test_agent_other_skill_runs_in_contest_root(contest, tmp_path, monkeypatch, capsys):
    p = new(contest, "h", "normal", monkeypatch, capsys)
    rec = fake_agent(tmp_path / "bin", "codex")
    monkeypatch.setenv("PATH", str(tmp_path / "bin") + os.pathsep + os.environ["PATH"])
    assert main(["agent", "hack-solution", "--agent", "codex", "-C", str(p), "--json", "--prompt", "貪欲を試して"]) == 0
    call = json.loads(rec.read_text().splitlines()[-1])
    assert Path(call["cwd"]) == contest
    assert call["argv"][-1] == "$hack-solution 対象の問題は problems/h です。 貪欲を試して"


def test_build_command_flags(tmp_path):
    last = tmp_path / "last.txt"
    c = build_command("claude", "write-problem", "t", "claude-opus-5-5", last)
    assert c[:3] == ["claude", "-p", "/write-problem t"] and "--model" in c and "acceptEdits" in c
    c = build_command("codex", "write-problem", "t", None, last)
    assert c[:2] == ["codex", "exec"] and "workspace-write" in c and c[-1] == "$write-problem t"
    c = build_command("agy", "write-problem", "t", None, last)
    assert c[:3] == ["agy", "-p", "/write-problem t"] and "--output-format" in c
