"""pe agent: skill を別のエージェント（Claude Code / Codex / Antigravity CLI）に非対話で実行させる。

- verify-statement は、問題文とテストケースだけを置いた作業ディレクトリ（build/verify/ws）で実行する。
  想定解や validator を見ずに、問題文だけから独立に検証させるため。
- それ以外の skill はコンテストのリポジトリ（なければ問題のディレクトリ）で実行する。
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass, field
from importlib import resources
from pathlib import Path

from .gen import generate
from .problem import Problem, ProblemError
from .scaffold import find_contest_root
from .statement import write_statement

AGENTS = ("claude", "codex", "agy")
ISOLATED_SKILLS = ("verify-statement",)

CLAUDE_TOOLS = [
    "Read",
    "Write",
    "Edit",
    "Glob",
    "Grep",
    "Bash(pe *)",
    "Bash(python3 *)",
    "Bash(g++ *)",
    "Bash(timeout *)",
    "Bash(ls *)",
    "Bash(cat *)",
    "Bash(head *)",
    "Bash(diff *)",
]


def skills_dir() -> Path:
    return Path(str(resources.files("pe") / "assets" / "agents" / "skills"))


def skill_names() -> list[str]:
    return sorted(p.name for p in skills_dir().iterdir() if p.is_dir())


def build_command(agent: str, skill: str, task: str, model: str | None, last_message: Path) -> list[str]:
    """各 CLI の非対話実行のコマンド。skill は Claude / agy では /name、Codex では $name で呼ぶ。"""
    if agent == "claude":
        cmd = ["claude", "-p", f"/{skill} {task}", "--output-format", "json", "--permission-mode", "acceptEdits"]
        cmd += ["--allowedTools", *CLAUDE_TOOLS]
        if model:
            cmd += ["--model", model]
        return cmd
    if agent == "codex":
        # 非対話では承認を求められると即座に拒否されるので、承認を求めない設定にする（書き込みは作業ディレクトリに限る）
        cmd = ["codex", "exec", "--json", "-s", "workspace-write", "-c", 'approval_policy="never"']
        cmd += ["--skip-git-repo-check", "-o", str(last_message)]
        if model:
            cmd += ["-m", model]
        return cmd + [f"${skill} {task}"]
    if agent == "agy":
        cmd = ["agy", "-p", f"/{skill} {task}", "--output-format", "json", "--mode", "auto", "--print-timeout", "0s"]
        if model:
            cmd += ["--model", model]
        return cmd
    raise ProblemError(f"エージェントは {', '.join(AGENTS)} のどれかです")


@dataclass
class AgentRun:
    agent: str
    skill: str
    cwd: Path
    log: Path
    returncode: int
    duration: float
    message: str = ""
    report: dict | None = None
    report_path: Path | None = None
    warnings: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        if self.returncode != 0:
            return False
        if self.report is not None:
            return bool(self.report.get("ok", True))
        return True

    def to_dict(self) -> dict:
        return {
            "ok": self.ok,
            "agent": self.agent,
            "skill": self.skill,
            "cwd": str(self.cwd),
            "log": str(self.log),
            "returncode": self.returncode,
            "duration": round(self.duration, 1),
            "message": self.message,
            "report": self.report,
            "report_path": str(self.report_path) if self.report_path else None,
            "warnings": self.warnings,
        }


def _install_skill(dst_root: Path, skill: str) -> None:
    src = skills_dir() / skill
    dst = dst_root / ".agents" / "skills" / skill
    shutil.copytree(src, dst)
    link = dst_root / ".claude" / "skills" / skill
    link.parent.mkdir(parents=True, exist_ok=True)
    link.symlink_to(Path("..") / ".." / ".agents" / "skills" / skill, target_is_directory=True)


def prepare_verify_workspace(problem: Problem) -> Path:
    """問題文とテストケースだけを置いた作業ディレクトリを作る。"""
    if not (problem.build_dir / "tests.json").exists():
        rep = generate(problem)
        if not rep.ok:
            raise ProblemError("pe gen が失敗しています。先に直してください")
    statement = write_statement(problem)
    ws = problem.build_dir / "verify" / "ws"
    if ws.exists():
        shutil.rmtree(ws)
    (ws / "tests").mkdir(parents=True)
    (ws / "work").mkdir()
    shutil.copyfile(statement, ws / "statement.md")
    for f in sorted(problem.tests_dir.glob("*")):
        if f.suffix in (".in", ".out"):
            shutil.copyfile(f, ws / "tests" / f.name)
    judge_type, _ = problem.judge_source()
    lines = [f"judge: {problem.judge}"]
    if problem.eps is not None:
        lines.append(f"eps: {problem.eps}（絶対誤差か相対誤差のどちらかがこれ以下なら正解）")
    lines.append(f"time_limit: {problem.time_limit} 秒")
    (ws / "judge.txt").write_text("\n".join(lines) + "\n")
    (ws / "AGENTS.md").write_text(
        "# 問題文の検証\n\n"
        "この作業ディレクトリには、問題文（statement.md）とテストケース（tests/）だけがあります。\n"
        "このディレクトリの外のファイル（想定解・validator など）は読まないでください。\n"
        "作業用のファイルは work/ に置き、結果は report.json に書きます。手順は skill verify-statement にあります。\n"
    )
    (ws / "CLAUDE.md").write_text("@AGENTS.md\n")
    _install_skill(ws, "verify-statement")
    return ws


def _extract_message(agent: str, stdout: str, last_message: Path) -> str:
    if agent == "codex":
        if last_message.exists() and last_message.read_text().strip():
            return last_message.read_text().strip()
        # 失敗したときは JSON のイベントからエラーを拾う
        errors = []
        for line in stdout.splitlines():
            try:
                ev = json.loads(line)
            except json.JSONDecodeError:
                continue
            if ev.get("type") == "error" and ev.get("message"):
                errors.append(ev["message"])
        return "\n".join(f"エラー: {e}" for e in errors)
    try:
        data = json.loads(stdout)
    except json.JSONDecodeError:
        return stdout.strip()[-3000:]
    if isinstance(data, dict):
        for key in ("result", "response", "text"):
            if isinstance(data.get(key), str):
                return data[key].strip()
    return stdout.strip()[-3000:]


def run_skill(
    problem: Problem,
    skill: str,
    agent: str,
    *,
    model: str | None = None,
    extra: str = "",
    timeout: float | None = None,
) -> AgentRun:
    if skill not in skill_names():
        raise ProblemError(f"skill {skill} はありません（{', '.join(skill_names())}）")
    if shutil.which(agent) is None:
        raise ProblemError(f"{agent} コマンドが見つかりません")

    if skill in ISOLATED_SKILLS:
        cwd = prepare_verify_workspace(problem)
        task = "この作業ディレクトリの statement.md と tests/ を検証し、report.json を書いてください。"
    else:
        contest = find_contest_root(problem.root)
        cwd = contest or problem.root
        rel = problem.root.relative_to(cwd) if contest else Path(".")
        task = f"対象の問題は {rel} です。"
        if not (cwd / ".agents" / "skills" / skill).exists():
            raise ProblemError(f"{cwd} に .agents/skills/{skill} がありません。pe sync-agents を実行してください")
    if extra:
        task += " " + extra

    logs = problem.build_dir / "agents"
    logs.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    log = logs / f"{skill}-{agent}-{stamp}.log"
    last_message = logs / f"{skill}-{agent}-{stamp}.last.txt"
    cmd = build_command(agent, skill, task, model, last_message)

    env = dict(os.environ)
    # エージェントの中からも pe を使えるようにする（uv run pe で起動された場合でも）
    env["PATH"] = str(Path(sys.executable).parent) + os.pathsep + env.get("PATH", "")
    # 出力はパイプではなくファイルに書かせる（agy は stdout がパイプだと終了しないことがある）
    out_file = logs / f"{skill}-{agent}-{stamp}.stdout"
    err_file = logs / f"{skill}-{agent}-{stamp}.stderr"
    start = time.monotonic()
    with out_file.open("wb") as fo, err_file.open("wb") as fe:
        p = subprocess.Popen(cmd, cwd=cwd, env=env, stdin=subprocess.DEVNULL, stdout=fo, stderr=fe, start_new_session=True)
        try:
            rc = p.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            os.killpg(p.pid, 9)
            p.wait()
            rc = 124
    duration = time.monotonic() - start
    out = out_file.read_text(errors="replace")
    err = err_file.read_text(errors="replace") + ("\n(タイムアウト)" if rc == 124 else "")
    out_file.unlink()
    err_file.unlink()
    log.write_text(f"$ {' '.join(cmd)}\n(cwd: {cwd})\n\n--- stdout ---\n{out}\n--- stderr ---\n{err}\n")

    run = AgentRun(agent, skill, cwd, log, rc, duration, _extract_message(agent, out, last_message))
    report_src = cwd / "report.json"
    if skill in ISOLATED_SKILLS:
        if report_src.exists():
            try:
                run.report = json.loads(report_src.read_text())
            except json.JSONDecodeError as e:
                run.warnings.append(f"report.json が JSON として読めません: {e}")
            dst = problem.build_dir / "verify" / f"report-{agent}.json"
            shutil.copyfile(report_src, dst)
            run.report_path = dst
        else:
            run.warnings.append("report.json が書かれていません")
            run.returncode = run.returncode or 1
    if agent == "agy" and rc == 0 and '"status": "SUCCESS"' not in out and '"status":"SUCCESS"' not in out:
        run.warnings.append("agy の status が SUCCESS ではない可能性があります（承認できない操作が拒否された場合も exit code は 0）。ログを確認してください")
    return run
