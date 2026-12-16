"""ひな形から問題を作り、pe check が期待どおりに通る／落ちることを確かめる。"""

import json
from pathlib import Path

import pytest

from pe.cli import main


def check(problem: Path, capsys) -> dict:
    code = main(["check", "-C", str(problem), "--json", "-j", "4"])
    out = json.loads(capsys.readouterr().out)
    assert (code == 0) == out["ok"]
    return out


def sol(out: dict, name: str) -> dict:
    return next(s for s in out["run"]["solutions"] if s["solution"] == name)


@pytest.fixture
def contest(tmp_path: Path, capsys) -> Path:
    assert main(["init", str(tmp_path / "c")]) == 0
    capsys.readouterr()
    return tmp_path / "c"


def new(contest: Path, slug: str, judge: str, monkeypatch, capsys) -> Path:
    monkeypatch.chdir(contest)
    assert main(["new", slug, "--judge", judge]) == 0
    capsys.readouterr()
    return contest / "problems" / slug


def fast(problem: Path):
    """テストを速くするため、遅い解と大きいケースを外す。"""
    (problem / "sol" / "tle_naive.py").unlink(missing_ok=True)


@pytest.mark.parametrize("judge", ["normal", "special", "reactive"])
def test_templates_pass(contest, judge, monkeypatch, capsys):
    p = new(contest, f"t_{judge}", judge, monkeypatch, capsys)
    fast(p)
    out = check(p, capsys)
    assert out["ok"], out


def test_detects_mle_re_and_wrong_expectations(contest, monkeypatch, capsys):
    p = new(contest, "x", "normal", monkeypatch, capsys)
    fast(p)
    (p / "sol" / "mle_vector.cpp").write_text(
        "#include <bits/stdc++.h>\nint main(){std::vector<char> v(128u<<20, 1); long long s=0; for(size_t i=0;i<v.size();i+=4096) s+=v[i]; std::cout<<s;}\n"
    )
    # テストを軽くするため、メモリ制限を 64 MiB にして 128 MiB 使う解を MLE にする
    (p / "problem.toml").write_text((p / "problem.toml").read_text().replace("memory_limit = 512", "memory_limit = 64"))
    (p / "sol" / "re_abort.cpp").write_text("#include <cstdlib>\nint main(){std::abort();}\n")
    # AC 想定なのに WA になる解
    (p / "sol" / "ac_wrong.cpp").write_text("#include <cstdio>\nint main(){puts(\"0\");}\n")
    out = check(p, capsys)
    assert not out["ok"]
    assert sol(out, "mle_vector.cpp")["ok"]
    assert set(sol(out, "mle_vector.cpp")["counts"]) == {"MLE"}
    assert sol(out, "re_abort.cpp")["ok"]
    assert not sol(out, "ac_wrong.cpp")["ok"]
    assert sol(out, "main.cpp")["max_memory"] < 64


def test_wa_solution_that_passes_is_reported(contest, monkeypatch, capsys):
    p = new(contest, "y", "normal", monkeypatch, capsys)
    fast(p)
    (p / "sol" / "wa_same.cpp").write_text((p / "sol" / "main.cpp").read_text())
    out = check(p, capsys)
    assert not out["ok"]
    assert "すべて AC" in sol(out, "wa_same.cpp")["problems"][0]


def test_invalid_input_stops_gen(contest, monkeypatch, capsys):
    p = new(contest, "z", "normal", monkeypatch, capsys)
    (p / "manual" / "sample_03.in").write_text("0\n\n")
    out = check(p, capsys)
    assert not out["ok"]
    assert out["run"] is None
    assert any("validator" in e for e in out["gen"]["errors"])


def test_checker_failure_is_jf(contest, monkeypatch, capsys):
    p = new(contest, "w", "special", monkeypatch, capsys)
    fast(p)
    (p / "checker.cpp").write_text(
        '#include "yukicoder.h"\nint main(int argc, char* argv[]){ registerYukicoderChecker(argc, argv); ensuref(false, "bug"); }\n'
    )
    out = check(p, capsys)
    assert not out["ok"]
    assert set(sol(out, "main.cpp")["counts"]) == {"JF"}


def make_subtask_problem(contest, monkeypatch, capsys) -> Path:
    p = new(contest, "sub", "normal", monkeypatch, capsys)
    fast(p)
    toml = (p / "problem.toml").read_text()
    toml = toml.replace("[constraints]\n", "[constraints]\nSMALL_N_MAX = 10\n")
    toml = toml.replace(
        "[solutions]\n",
        '[[subtask]]\nname = "small"\nscore = 30\ngroups = ["small"]\ndescription = "$N \\\\leq {{ SMALL_N_MAX }}$"\n\n'
        '[[subtask]]\nname = "full"\nscore = 70\ngroups = ["small", "large", "max", "max_min", "edge"]\n\n[solutions]\n',
    )
    toml = toml.replace("[solutions.expect]\n", '[solutions.expect]\n"partial_small.cpp" = { score = 30 }\n')
    (p / "problem.toml").write_text(toml)
    v = (p / "validator.cpp").read_text().replace(
        'int n = inf.readInt(N_MIN, N_MAX, "N");',
        'int n = inf.readInt(N_MIN, validator.group() == "small" ? SMALL_N_MAX : N_MAX, "N");',
    )
    (p / "validator.cpp").write_text(v)
    st = (p / "statement" / "main.md").read_text()
    (p / "statement" / "main.md").write_text(st.replace("### 入力\n", "### 小課題\n\n{{ subtask_list }}\n\n### 入力\n"))
    (p / "sol" / "partial_small.cpp").write_text(
        "#include <bits/stdc++.h>\nint main(){int n; std::cin>>n; if(n>10){puts(\"0\");return 0;}"
        " long long s=0,a; while(std::cin>>a) s+=a; std::cout<<s<<'\\n';}\n"
    )
    return p


def test_subtasks(contest, monkeypatch, capsys):
    p = make_subtask_problem(contest, monkeypatch, capsys)
    out = check(p, capsys)
    assert out["ok"], out
    assert sol(out, "partial_small.cpp")["score"] == 30
    assert sol(out, "main.cpp")["score"] == 100
    assert sol(out, "wa_overflow.cpp")["score"] < 100
    small = [c for c in out["gen"]["cases"] if c["group"] == "small"]
    assert all(c["satisfies"] == ["small", "full"] for c in small)
    assert out["lint"]["ok"], out["lint"]
    st = (p / "build" / "statement.md").read_text()
    assert "1. ($30$ 点) $N \\leq 10$\n2. ($70$ 点) 追加の制約はない" in st
    assert "このケースは小課題 $1, 2$ の制約を満たします。" in st  # sample_01 は N = 3


def test_subtask_mismatch(contest, monkeypatch, capsys):
    p = make_subtask_problem(contest, monkeypatch, capsys)
    toml = (p / "problem.toml").read_text().replace("{ score = 30 }", "{ score = 100 }")
    (p / "problem.toml").write_text(toml)
    # large を small に入れると、small の制約を満たさないのでエラー
    out = check(p, capsys)
    assert not sol(out, "partial_small.cpp")["ok"]
    toml = toml.replace('groups = ["small"]', 'groups = ["small", "large"]')
    (p / "problem.toml").write_text(toml)
    out = check(p, capsys)
    assert not out["ok"] and out["run"] is None
    assert any("小課題 small に入っていますが" in e for e in out["gen"]["errors"])


def test_subtask_config_errors(contest, monkeypatch, capsys):
    p = make_subtask_problem(contest, monkeypatch, capsys)
    toml = (p / "problem.toml").read_text()
    (p / "problem.toml").write_text(toml.replace("score = 70", "score = 60"))
    assert main(["check", "-C", str(p), "--json"]) == 1
    assert "100 点" in json.loads(capsys.readouterr().out)["error"]
    (p / "problem.toml").write_text(toml.replace('groups = ["small", "large", "max", "max_min", "edge"]', 'groups = ["small", "large", "edge"]'))
    assert main(["check", "-C", str(p), "--json"]) == 1
    assert "max" in json.loads(capsys.readouterr().out)["error"]


def test_reactive_solution_ignoring_judge_exit_is_tle(contest, monkeypatch, capsys):
    """yukicoder と同じく、judge の終了後も止まらない解は（SIGPIPE で死なずに）TLE になる。"""
    p = new(contest, "r", "reactive", monkeypatch, capsys)
    src = (p / "sol" / "wa_linear.cpp").read_text().replace("if (!(cin >> r)) return 0;", "cin >> r;")
    (p / "sol" / "tle_ignore_eof.cpp").write_text(src)
    toml = (p / "problem.toml").read_text()
    (p / "problem.toml").write_text(toml.replace("[solutions.expect]\n", '[solutions.expect]\n"tle_ignore_eof.cpp" = ["TLE", "WA"]\n'))
    out = check(p, capsys)
    assert out["ok"], out
    assert "TLE" in sol(out, "tle_ignore_eof.cpp")["counts"]  # N が小さいケースはループが終わって WA になる
    assert set(sol(out, "wa_linear.cpp")["counts"]) == {"AC", "WA"}


def test_eps_uses_generated_checker(contest, monkeypatch, capsys):
    p = new(contest, "f", "normal", monkeypatch, capsys)
    fast(p)
    (p / "sol" / "wa_overflow.cpp").unlink()
    toml = (p / "problem.toml").read_text().replace("# eps = 1e-6 ", "eps = 1e-6   ")
    toml = toml.replace("[solutions.expect]\n", '[solutions.expect]\n"ac_rel.cpp" = ["AC"]\n')
    (p / "problem.toml").write_text(toml)
    body = (
        "#include <bits/stdc++.h>\nint main(){int n; std::cin>>n; long double s=0,a; while(std::cin>>a) s+=a;"
        ' printf("%.10Lf\\n", s / n * FACTOR);}\n'
    )
    (p / "sol" / "main.cpp").write_text(body.replace("FACTOR", "1"))
    (p / "sol" / "ac_rel.cpp").write_text(body.replace("FACTOR", "(1 + 5e-7L)"))
    (p / "sol" / "wa_far.cpp").write_text(body.replace("FACTOR", "(1 + 1e-4L)"))
    (p / "sol" / "wa_word.cpp").write_text('#include <cstdio>\nint main(){puts("abc");}\n')
    for f in (p / "manual").glob("*.md"):
        f.unlink()
    st = (p / "statement" / "main.md").read_text().replace("総和", "平均")
    (p / "statement" / "main.md").write_text(st)
    out = check(p, capsys)
    assert out["ok"], out
    assert (p / "build" / "generated" / "eps_checker.cpp").exists()


def test_pch_is_used(contest, monkeypatch, capsys, tmp_path):
    """bits/stdc++.h・testlib.h・yukicoder.h の PCH が作られ、GCC が実際に使う。"""
    import subprocess

    from pe.lang import CXX, CXXFLAGS, _pch_dir, _pch_flags, assets_include_dir, write_constraints_header
    from pe.problem import load_problem

    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    _pch_dir.cache_clear()
    try:
        p = new(contest, "pch", "special", monkeypatch, capsys)
        write_constraints_header(load_problem(p))
        for rel, header in [("sol/main.cpp", "bits/stdc++.h"), ("validator.cpp", "testlib.h"), ("checker.cpp", "yukicoder.h")]:
            src = p / rel
            flags = _pch_flags(src)
            gch = _pch_dir() / f"{header}.gch"
            assert gch.exists()
            cmd = [CXX, *CXXFLAGS, "-H", "-fsyntax-only", *flags, "-I", str(assets_include_dir())]
            r = subprocess.run(cmd + ["-I", str(p / "build" / "include"), str(src)], capture_output=True, text=True)
            assert r.returncode == 0, r.stderr
            assert f"! {gch}" in r.stderr, (header, r.stderr[:500])
        assert check(p, capsys)["ok"]
    finally:
        _pch_dir.cache_clear()
