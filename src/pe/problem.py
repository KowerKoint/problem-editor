"""problem.toml / testset.toml の読み込みと、問題ディレクトリの構造。"""

from __future__ import annotations

import re
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

VERDICTS = ("AC", "WA", "TLE", "MLE", "RE")
JUDGE_TYPES = ("normal", "special", "reactive")
SOURCE_EXTS = (".cpp", ".cc", ".py")

# 解のファイル名の接頭辞から期待判定を決める（problem.toml の [solutions.expect] で上書きできる）
PREFIX_EXPECT = {
    "main": ["AC"],
    "ac": ["AC"],
    "alt": ["AC"],
    "wa": ["WA"],
    "tle": ["TLE"],
    "mle": ["MLE"],
    "re": ["RE"],
    "partial": None,  # 部分点解。[solutions.expect] に { score = ... } が必要
}


class ProblemError(Exception):
    """問題の設定やファイル構成の誤り。利用者が直せるもの。"""


@dataclass
class Solution:
    path: Path
    # ["AC"] なら全ケース AC。それ以外は「どこかで落ち、落ち方はこの中のどれか」。
    # expected_score を持つ部分点解では空。
    expected: list[str]
    expected_score: int | None = None  # 部分点解の期待得点

    @property
    def name(self) -> str:
        return self.path.name

    @property
    def should_pass(self) -> bool:
        return self.expected == ["AC"]

    @property
    def expectation(self) -> str:
        if self.expected_score is not None:
            return f"{self.expected_score}点"
        return "/".join(self.expected)


@dataclass
class Subtask:
    name: str
    score: int
    groups: list[str]
    description: str = ""  # 問題文の「小課題」に書く追加の制約（Jinja2 で展開される）


@dataclass
class Group:
    name: str
    manual: list[str] = field(default_factory=list)
    gen: str | None = None
    args: list[str] = field(default_factory=list)
    count: int = 1


@dataclass
class Problem:
    root: Path
    title: str
    time_limit: float  # 秒
    memory_limit: int  # MiB
    judge: str
    eps: float | None
    constraints: dict
    yukicoder_id: int | None
    reference: Solution
    solutions: list[Solution]
    groups: list[Group]
    subtasks: list[Subtask] = field(default_factory=list)
    ai_models: list[str] = field(default_factory=list)  # 作問・レビューに使った AI のモデル名（yukicoder に記録する）

    def subtasks_of_group(self, group: str) -> list[Subtask]:
        return [t for t in self.subtasks if group in t.groups]

    @property
    def build_dir(self) -> Path:
        return self.root / "build"

    @property
    def tests_dir(self) -> Path:
        return self.build_dir / "tests"

    @property
    def include_dir(self) -> Path:
        return self.build_dir / "include"

    @property
    def validator(self) -> Path | None:
        return _find_source(self.root, "validator")

    @property
    def checker(self) -> Path | None:
        return _find_source(self.root, "checker")

    def judge_source(self) -> tuple[str, Path | None]:
        """実際の判定方法と、ジャッジのソース。

        judge = "normal" で eps があるときは、小数を誤差つきで比べる checker を生成して
        スペシャルジャッジとして扱う（yukicoder の誤差設定は API で変えられないため。手元と同じ checker を使う）。
        """
        if self.judge == "special":
            return "special", self.checker
        if self.judge == "reactive":
            return "reactive", self.interactor
        if self.eps is not None:
            return "special", self._write_eps_checker()
        return "normal", None

    def _write_eps_checker(self) -> Path:
        from importlib import resources

        tpl = Path(str(resources.files("pe") / "assets" / "checkers" / "eps_checker.cpp")).read_text()
        text = tpl.replace("{{EPS}}", repr(float(self.eps)))
        path = self.build_dir / "generated" / "eps_checker.cpp"
        path.parent.mkdir(parents=True, exist_ok=True)
        if not path.exists() or path.read_text() != text:
            path.write_text(text)
        return path

    @property
    def statement_source(self) -> Path:
        return self.root / "statement" / "main.md"

    @property
    def interactor(self) -> Path | None:
        return _find_source(self.root, "interactor")

    def solution(self, name: str) -> Solution:
        for s in self.solutions:
            if s.name == name or s.path.stem == name:
                return s
        raise ProblemError(f"解 {name} が sol/ にありません")


def _find_source(directory: Path, stem: str) -> Path | None:
    for ext in SOURCE_EXTS:
        p = directory / f"{stem}{ext}"
        if p.exists():
            return p
    return None


def find_problem_root(start: Path) -> Path:
    start = start.resolve()
    for d in [start, *start.parents]:
        if (d / "problem.toml").exists():
            return d
    raise ProblemError(f"{start} から上に problem.toml が見つかりません（問題のディレクトリで実行するか -C で指定してください）")


def _read_toml(path: Path) -> dict:
    try:
        with path.open("rb") as f:
            return tomllib.load(f)
    except FileNotFoundError:
        raise ProblemError(f"{path} がありません") from None
    except tomllib.TOMLDecodeError as e:
        raise ProblemError(f"{path} の TOML が読めません: {e}") from None


def _expect_from_prefix(path: Path) -> list[str] | None:
    head = re.split(r"[_.\-]", path.stem, maxsplit=1)[0].lower()
    return PREFIX_EXPECT.get(head)


def load_problem(root: Path) -> Problem:
    conf = _read_toml(root / "problem.toml")

    def get(key, typ, default=None, required=False):
        if key not in conf:
            if required:
                raise ProblemError(f"problem.toml に {key} がありません")
            return default
        v = conf[key]
        if typ is float and isinstance(v, int):
            v = float(v)
        if not isinstance(v, typ):
            raise ProblemError(f"problem.toml の {key} の型が違います（{typ.__name__} を期待）")
        return v

    title = get("title", str, required=True)
    time_limit = get("time_limit", float, required=True)
    memory_limit = get("memory_limit", int, required=True)
    judge = get("judge", str, "normal")
    if judge not in JUDGE_TYPES:
        raise ProblemError(f"judge は {', '.join(JUDGE_TYPES)} のどれかにしてください（{judge!r}）")
    eps = get("eps", float)
    if eps is not None and not 0 < eps < 1:
        raise ProblemError("eps は 0 より大きく 1 より小さい値にしてください")
    if eps is not None and judge != "normal":
        raise ProblemError("eps は judge = \"normal\" のときだけ使えます（スペシャルジャッジでは checker の中で誤差を扱う）")
    constraints = get("constraints", dict, {})
    for k, v in constraints.items():
        if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", k):
            raise ProblemError(f"[constraints] のキー {k!r} は C++ の識別子として使える名前にしてください")
        if not isinstance(v, (int, float, str, bool)):
            raise ProblemError(f"[constraints] の {k} は整数・小数・文字列・真偽値のどれかにしてください")
    yuki = get("yukicoder", dict, {})
    yukicoder_id = yuki.get("problem_id") or None
    ai_models = yuki.get("ai_models", [])
    if not isinstance(ai_models, list) or not all(isinstance(m, str) and m for m in ai_models):
        raise ProblemError("[yukicoder] ai_models はモデル名の文字列のリストにしてください")

    sol_conf = get("solutions", dict, {})
    expect_conf: dict = sol_conf.get("expect", {})
    sol_dir = root / "sol"
    solutions: list[Solution] = []
    if sol_dir.is_dir():
        for p in sorted(sol_dir.iterdir()):
            if p.suffix not in SOURCE_EXTS or not p.is_file():
                continue
            score = None
            if p.name in expect_conf or p.stem in expect_conf:
                exp = expect_conf.get(p.name, expect_conf.get(p.stem))
                if isinstance(exp, str):
                    exp = [exp]
                elif isinstance(exp, dict):
                    score = exp.get("score")
                    if set(exp) != {"score"} or not isinstance(score, int) or not 0 <= score <= 100:
                        raise ProblemError(f"sol/{p.name} の期待は {{ score = 0〜100 の整数 }} の形で書いてください")
                    exp = []
            else:
                exp = _expect_from_prefix(p)
            if exp is None:
                if p.stem.lower().startswith("partial"):
                    raise ProblemError(
                        f"sol/{p.name} は部分点解です。problem.toml の [solutions.expect] に "
                        f'"{p.name}" = {{ score = 30 }} のように期待得点を書いてください'
                    )
                raise ProblemError(
                    f"sol/{p.name} の期待判定が分かりません。ファイル名を main / ac_ / alt_ / wa_ / tle_ / mle_ / re_ / partial_ "
                    f"で始めるか、problem.toml の [solutions.expect] に書いてください"
                )
            if score is None:
                bad = [v for v in exp if v not in VERDICTS]
                if bad or not exp or ("AC" in exp and exp != ["AC"]):
                    raise ProblemError(f"sol/{p.name} の期待判定 {exp} が不正です（AC 単独か、{'/'.join(VERDICTS[1:])} の組み合わせ）")
            solutions.append(Solution(p, list(exp), score))
    unknown = [k for k in expect_conf if not any(k in (s.name, s.path.stem) for s in solutions)]
    if unknown:
        raise ProblemError(f"[solutions.expect] にある {', '.join(unknown)} が sol/ にありません")

    ref_name = sol_conf.get("reference")
    if ref_name:
        refs = [s for s in solutions if ref_name in (s.name, s.path.stem)]
        if not refs:
            raise ProblemError(f"想定解 {ref_name} が sol/ にありません")
    else:
        refs = [s for s in solutions if s.path.stem == "main"]
        if not refs:
            raise ProblemError("想定解 sol/main.cpp（または main.py）がありません")
        if len(refs) > 1:
            raise ProblemError("sol/main.* が複数あります。[solutions] reference で想定解を指定してください")
    reference = refs[0]
    if not reference.should_pass:
        raise ProblemError(f"想定解 {reference.name} の期待判定が AC ではありません")

    groups = load_testset(root)
    subtasks = _load_subtasks(conf.get("subtask", []), groups)
    if any(s.expected_score is not None for s in solutions) and not subtasks:
        raise ProblemError("期待得点（score）を書いた解がありますが、problem.toml に [[subtask]] がありません")
    return Problem(
        root=root,
        title=title,
        time_limit=time_limit,
        memory_limit=memory_limit,
        judge=judge,
        eps=eps,
        constraints=constraints,
        yukicoder_id=yukicoder_id,
        reference=reference,
        solutions=solutions,
        groups=groups,
        subtasks=subtasks,
        ai_models=ai_models,
    )


def _load_subtasks(conf: list, groups: list[Group]) -> list[Subtask]:
    """[[subtask]] を読む。小課題は group の集まりで、yukicoder にはファイル名の接頭辞として送る。"""
    if not conf:
        return []
    names = {g.name for g in groups}
    subtasks = []
    seen = set()
    for i, t in enumerate(conf):
        name = t.get("name")
        if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9_]+", name):
            raise ProblemError(f"{i + 1} 番目の [[subtask]] の name は英数字と _ だけにしてください（{name!r}）")
        if name in seen:
            raise ProblemError(f"小課題名 {name} が重複しています")
        seen.add(name)
        score = t.get("score")
        if not isinstance(score, int) or score <= 0:
            raise ProblemError(f"小課題 {name} の score は正の整数にしてください")
        gs = t.get("groups")
        if not isinstance(gs, list) or not gs:
            raise ProblemError(f"小課題 {name} の groups に testset.toml の group 名を並べてください")
        unknown = [g for g in gs if g not in names]
        if unknown:
            raise ProblemError(f"小課題 {name} の groups にある {', '.join(unknown)} が testset.toml にありません")
        desc = t.get("description", "")
        if not isinstance(desc, str):
            raise ProblemError(f"小課題 {name} の description は文字列にしてください")
        extra = set(t) - {"name", "score", "groups", "description"}
        if extra:
            raise ProblemError(f"小課題 {name} に知らないキー {', '.join(sorted(extra))} があります")
        subtasks.append(Subtask(name, score, list(gs), desc))
    total = sum(t.score for t in subtasks)
    if total != 100:
        raise ProblemError(f"小課題の配点の合計が {total} 点です（100 点にしてください）")
    covered = {g for t in subtasks for g in t.groups}
    orphan = [g.name for g in groups if g.name not in covered and g.name != "sample"]
    if orphan:
        raise ProblemError(f"どの小課題にも入っていない group があります: {', '.join(orphan)}")
    return subtasks


def load_testset(root: Path) -> list[Group]:
    conf = _read_toml(root / "testset.toml")
    groups = []
    seen = set()
    for i, g in enumerate(conf.get("group", [])):
        name = g.get("name")
        if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9_]+", name):
            raise ProblemError(f"testset.toml の {i + 1} 番目の group の name は英数字と _ だけにしてください（{name!r}）")
        if name in seen:
            raise ProblemError(f"testset.toml の group名 {name} が重複しています")
        seen.add(name)
        manual = g.get("manual", [])
        gen = g.get("gen")
        if bool(manual) == bool(gen):
            raise ProblemError(f"group {name}: manual と gen のどちらか一方だけを書いてください")
        args = g.get("args", [])
        if isinstance(args, str):
            args = args.split()
        count = g.get("count", 1)
        if not isinstance(count, int) or count < 1:
            raise ProblemError(f"group {name}: count は 1 以上の整数にしてください")
        groups.append(Group(name=name, manual=list(manual), gen=gen, args=[str(a) for a in args], count=count))
    if not groups:
        raise ProblemError("testset.toml に [[group]] がありません")
    return groups
