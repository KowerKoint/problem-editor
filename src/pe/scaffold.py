"""pe init / pe new: コンテストと問題のひな形を作る。"""

from __future__ import annotations

import re
import shutil
from importlib import resources
from pathlib import Path

from .problem import JUDGE_TYPES, ProblemError

CONTEST_FILE = "contest.toml"


def _assets() -> Path:
    return Path(str(resources.files("pe") / "assets"))


def find_contest_root(start: Path) -> Path | None:
    start = start.resolve()
    for d in [start, *start.parents]:
        if (d / CONTEST_FILE).exists():
            return d
    return None


def _copy_tree(src: Path, dst: Path, subst: dict[str, str]) -> list[Path]:
    created = []
    for p in sorted(src.rglob("*")):
        if p.is_dir():
            continue
        q = dst / p.relative_to(src)
        q.parent.mkdir(parents=True, exist_ok=True)
        if p.suffix in (".toml", ".md", ".cpp", ".py", ".in"):
            text = p.read_text()
            for k, v in subst.items():
                text = text.replace("{{" + k + "}}", v)
            q.write_text(text)
        else:
            shutil.copyfile(p, q)
        created.append(q)
    return created


def new_problem(slug: str, judge: str, cwd: Path, title: str | None = None) -> Path:
    if not re.fullmatch(r"[a-z0-9][a-z0-9_]*", slug):
        raise ProblemError("問題名（slug）は英小文字・数字・_ だけにしてください")
    if judge not in JUDGE_TYPES:
        raise ProblemError(f"judge は {', '.join(JUDGE_TYPES)} のどれかです")
    contest = find_contest_root(cwd)
    base = contest / "problems" if contest else cwd
    dst = base / slug
    if dst.exists():
        raise ProblemError(f"{dst} はすでにあります")
    subst = {"TITLE": title or slug, "JUDGE": judge}
    tpl = _assets() / "templates"
    if judge == "reactive":
        _copy_tree(tpl / "reactive", dst, subst)
    else:
        _copy_tree(tpl / "normal", dst, subst)
        if judge == "special":
            _copy_tree(tpl / "special", dst, subst)
    (dst / ".gitignore").write_text("build/\n")
    return dst


def init_contest(directory: Path, name: str) -> list[Path]:
    """コンテスト用リポジトリの初期化。既存のファイルは上書きしない（AGENTS.md と skills は sync_agents が更新する）。"""
    directory.mkdir(parents=True, exist_ok=True)
    created = []
    src = _assets() / "contest"
    for p in sorted(src.rglob("*")):
        if p.is_dir():
            continue
        rel = p.relative_to(src)
        rel = Path(str(rel).replace("dot_", "."))
        q = directory / rel
        if q.exists():
            continue
        q.parent.mkdir(parents=True, exist_ok=True)
        q.write_text(p.read_text().replace("{{NAME}}", name))
        created.append(q)
    (directory / "problems").mkdir(exist_ok=True)
    created += sync_agents(directory, name)
    return created


BEGIN = "<!-- pe:begin"
END = "<!-- pe:end -->"


def sync_agents(root: Path, name: str | None = None) -> list[Path]:
    """AGENTS.md の管理区間、CLAUDE.md、.agents/skills、.agents/style-guide.md、.claude/skills を最新にする。

    - skills と style-guide.md は problem-editor の版で置き換える（コンテスト側で直したいことは AGENTS.md の管理区間の外に書く）
    - AGENTS.md は <!-- pe:begin ... --> から <!-- pe:end --> までだけを置き換える
    - .claude/skills/<name> は .agents/skills/<name> への相対 symlink（Claude Code 用）
    """
    src = _assets() / "agents"
    changed: list[Path] = []
    name = name or root.name

    def write(path: Path, text: str):
        if not path.exists() or path.read_text() != text:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
            changed.append(path)

    template = (src / "AGENTS.md").read_text().replace("{{NAME}}", name)
    agents_md = root / "AGENTS.md"
    if not agents_md.exists():
        write(agents_md, template)
    else:
        cur = agents_md.read_text()
        new_block = template[template.index(BEGIN) : template.index(END) + len(END)]
        if BEGIN in cur and END in cur:
            write(agents_md, cur[: cur.index(BEGIN)] + new_block + cur[cur.index(END) + len(END) :])
        else:
            write(agents_md, cur.rstrip("\n") + "\n\n" + new_block + "\n")
    claude_md = root / "CLAUDE.md"
    if not claude_md.exists():
        write(claude_md, "@AGENTS.md\n")

    write(root / ".agents" / "style-guide.md", (src / "style-guide.md").read_text())
    skills_dst = root / ".agents" / "skills"
    for skill in sorted((src / "skills").iterdir()):
        if not skill.is_dir():
            continue
        for f in sorted(skill.rglob("*")):
            if f.is_file():
                write(skills_dst / skill.name / f.relative_to(skill), f.read_text())
        link = root / ".claude" / "skills" / skill.name
        target = Path("..") / ".." / ".agents" / "skills" / skill.name
        if link.is_symlink() and Path(link.readlink()) == target:
            continue
        if link.exists() or link.is_symlink():
            if link.is_dir() and not link.is_symlink():
                shutil.rmtree(link)
            else:
                link.unlink()
        link.parent.mkdir(parents=True, exist_ok=True)
        link.symlink_to(target, target_is_directory=True)
        changed.append(link)
    return changed
