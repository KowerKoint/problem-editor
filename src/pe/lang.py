"""ソースのコンパイルと実行コマンド。"""

from __future__ import annotations

import hashlib
import os
import re
import shutil
import subprocess
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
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


# プリコンパイル済みヘッダ（PCH）にするヘッダ。ソースがこれを最初に include していれば GCC が .gch を使う。
# 使えない場合（先にコードや #define がある、フラグが違う）は GCC が自動で普通のヘッダに戻るので、結果は変わらない。
PCH_HEADERS = {"bits/stdc++.h": "angle", "testlib.h": "assets", "yukicoder.h": "assets"}
_INCLUDE_RE = re.compile(r'^\s*#\s*include\s*[<"]([^>"]+)[>"]', re.M)

_locks_guard = threading.Lock()
_locks: dict[str, threading.Lock] = {}
_failures: dict[Path, str] = {}  # このプロセスの中で失敗したコンパイル（同じものを何度もコンパイルしない）


def _lock(key: str) -> threading.Lock:
    with _locks_guard:
        return _locks.setdefault(key, threading.Lock())


def cache_dir() -> Path:
    return Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache")) / "problem-editor"


@lru_cache(maxsize=None)
def _pch_dir() -> Path:
    """コンパイラ・フラグ・ヘッダの中身ごとの PCH の置き場所。"""
    h = hashlib.sha256()
    cxx = shutil.which(CXX) or CXX
    h.update(os.path.realpath(cxx).encode())
    h.update(subprocess.run([CXX, "-v"], capture_output=True, text=True).stderr.encode())
    h.update(" ".join(CXXFLAGS).encode())
    for hdr in sorted(assets_include_dir().glob("*.h")):
        h.update(hdr.name.encode())
        h.update(hdr.read_bytes())
    return cache_dir() / "pch" / h.hexdigest()[:16]


def _ensure_pch(header: str) -> None:
    out = _pch_dir() / f"{header}.gch"
    with _lock("pch:" + header):
        if out.exists():
            return
        root = out.parent.parent if "/" in header else out.parent
        if not root.exists():
            # 古いコンパイラやヘッダの PCH は消す（1 つあたり 100 MiB 前後ある）
            for old in (cache_dir() / "pch").glob("*"):
                if old != _pch_dir():
                    shutil.rmtree(old, ignore_errors=True)
        out.parent.mkdir(parents=True, exist_ok=True)
        inc = assets_include_dir()
        if PCH_HEADERS[header] == "assets":
            src = inc / header
        else:
            src = _pch_dir() / "src" / header
            src.parent.mkdir(parents=True, exist_ok=True)
            src.write_text(f"#include <{header}>\n")
        tmp = out.with_name(f"{out.name}.{os.getpid()}.tmp")
        r = subprocess.run(
            [CXX, *CXXFLAGS, "-x", "c++-header", "-I", str(inc), "-o", str(tmp), str(src)], capture_output=True, text=True
        )
        if r.returncode != 0:
            tmp.unlink(missing_ok=True)
            return  # PCH が作れなくても普通にコンパイルできるので、エラーにはしない
        os.replace(tmp, out)


def _pch_flags(src: Path) -> list[str]:
    if os.environ.get("PE_NO_PCH"):
        return []
    try:
        includes = _INCLUDE_RE.findall(src.read_text(errors="replace"))
    except OSError:
        return []
    wanted = [h for h in PCH_HEADERS if h in includes]
    if not wanted:
        return []
    # 最初の include の PCH だけが使われる（GCC は 1 つのソースで PCH を 1 つしか使わない）
    first = next((h for h in includes if h in PCH_HEADERS), None)
    if first is None:
        return []
    _ensure_pch(first)
    return ["-I", str(_pch_dir())]


def compile_source(problem: Problem, src: Path) -> list[str]:
    """src をコンパイルし、実行用のコマンドを返す。結果は build/bin にキャッシュする。複数のスレッドから呼んでよい。"""
    if not src.exists():
        raise ProblemError(f"{src} がありません")
    if src.suffix == ".py":
        return [_python(), str(src)]
    if src.suffix not in (".cpp", ".cc"):
        raise ProblemError(f"{src.name}: 対応していない拡張子です")
    if shutil.which(CXX) is None:
        raise ProblemError(f"{CXX} が見つかりません（README の環境構築を参照）")

    with _lock("constraints:" + str(problem.root)):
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
    with _lock("bin:" + str(out)):
        if out.exists():
            return [str(out)]
        if out in _failures:
            raise CompileError(src, _failures[out])
        out.parent.mkdir(parents=True, exist_ok=True)
        for old in out.parent.glob(f"{name}.*"):
            if old != out and old.name.count(".") == 1:
                old.unlink(missing_ok=True)
        tmp = out.with_name(f"{out.name}.{os.getpid()}.tmp")
        cmd = [CXX, *CXXFLAGS, *_pch_flags(src), "-I", str(inc), "-I", str(problem.include_dir), "-o", str(tmp), str(src)]
        r = subprocess.run(cmd, capture_output=True, text=True)
        if r.returncode != 0:
            tmp.unlink(missing_ok=True)
            _failures[out] = r.stderr
            raise CompileError(src, r.stderr)
        os.replace(tmp, out)
    return [str(out)]


def compile_all(problem: Problem, sources: list[Path], jobs: int | None = None) -> None:
    """sources をまとめて並列にコンパイルしておく（結果はキャッシュに入る）。エラーはここでは報告しない。

    失敗は記録されるので、あとで compile_source を呼んだところで同じエラーになる。
    """
    targets = list(dict.fromkeys(s for s in sources if s.suffix in (".cpp", ".cc") and s.exists()))
    if len(targets) <= 1:
        return

    def one(s: Path):
        try:
            compile_source(problem, s)
        except Exception:
            pass

    with ThreadPoolExecutor(max_workers=jobs or os.cpu_count() or 4) as ex:
        list(ex.map(one, targets))
