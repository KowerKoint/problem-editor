"""ソースのコンパイルと実行コマンド。"""

from __future__ import annotations

import hashlib
import shutil
import subprocess
import sys
from importlib import resources
from pathlib import Path

from .problem import Problem, ProblemError

CXX = "g++"
CXXFLAGS = ["-std=gnu++20", "-O2", "-pipe"]


class CompileError(Exception):
    def __init__(self, src: Path, log: str):
        super().__init__(f"{src} のコンパイルに失敗しました")
        self.src = src
        self.log = log


def assets_include_dir() -> Path:
    return Path(str(resources.files("pe") / "assets" / "include"))


def write_constraints_header(problem: Problem) -> Path:
    """[constraints] を C++ のヘッダにして build/include/constraints.h に書く。"""
    lines = [
        "// pe が problem.toml の [constraints] から生成するファイル。手で編集しない。",
        "#pragma once",
    ]
    for k, v in problem.constraints.items():
        if isinstance(v, bool):
            lines.append(f"constexpr bool {k} = {'true' if v else 'false'};")
        elif isinstance(v, int):
            lines.append(f"constexpr long long {k} = {v}LL;")
        elif isinstance(v, float):
            lines.append(f"constexpr double {k} = {v!r};")
        else:
            esc = v.replace("\\", "\\\\").replace('"', '\\"')
            lines.append(f'constexpr const char* {k} = "{esc}";')
    text = "\n".join(lines) + "\n"
    problem.include_dir.mkdir(parents=True, exist_ok=True)
    path = problem.include_dir / "constraints.h"
    if not path.exists() or path.read_text() != text:
        path.write_text(text)
    return path


def _python() -> str:
    return shutil.which("python3") or sys.executable


def compile_source(problem: Problem, src: Path) -> list[str]:
    """src をコンパイルし、実行用のコマンドを返す。結果は build/bin にキャッシュする。"""
    if not src.exists():
        raise ProblemError(f"{src} がありません")
    if src.suffix == ".py":
        return [_python(), str(src)]
    if src.suffix not in (".cpp", ".cc"):
        raise ProblemError(f"{src.name}: 対応していない拡張子です")
    if shutil.which(CXX) is None:
        raise ProblemError(f"{CXX} が見つかりません（README の環境構築を参照）")

    write_constraints_header(problem)
    inc = assets_include_dir()
    h = hashlib.sha256()
    h.update(src.read_bytes())
    h.update(" ".join(CXXFLAGS).encode())
    for d in (inc, problem.include_dir):
        for hdr in sorted(d.glob("*.h")):
            h.update(hdr.name.encode())
            h.update(hdr.read_bytes())
    rel = src.resolve().relative_to(problem.root.resolve())
    name = "__".join(rel.with_suffix("").parts)
    out = problem.build_dir / "bin" / f"{name}.{h.hexdigest()[:12]}"
    if not out.exists():
        out.parent.mkdir(parents=True, exist_ok=True)
        for old in out.parent.glob(f"{name}.*"):
            old.unlink()
        tmp = out.with_suffix(".tmp")
        cmd = [CXX, *CXXFLAGS, "-I", str(inc), "-I", str(problem.include_dir), "-o", str(tmp), str(src)]
        r = subprocess.run(cmd, capture_output=True, text=True)
        if r.returncode != 0:
            raise CompileError(src, r.stderr)
        tmp.rename(out)
    return [str(out)]
