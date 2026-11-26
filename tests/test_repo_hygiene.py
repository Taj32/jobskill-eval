"""Guards against two mistakes that ruff/pytest did not catch together: a function silently redefined (the second
definition wins) and a CLI call that no longer matches the signature of the function it calls."""
import ast
import inspect
import pathlib

from jobskill.config import ROOT

SRC = ROOT / "src" / "jobskill"


def duplicate_definitions(tree: ast.AST) -> list[str]:
    out = []

    def scan(body, where):
        seen = {}
        for n in body:
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                if any(isinstance(d, ast.Attribute) for d in n.decorator_list):   # @x.setter and similar
                    continue
                if n.name in seen:
                    out.append(f"{where}: {n.name} defined at lines {seen[n.name]} and {n.lineno}")
                seen[n.name] = n.lineno
                if isinstance(n, ast.ClassDef):
                    scan(n.body, f"{where}.{n.name}")
    scan(tree.body, "module")
    return out


def call_problems(source: str, module, alias: str) -> list[str]:
    """Every `<alias>.name(...)` call must name an existing function and fit its signature."""
    bad = []
    for node in ast.walk(ast.parse(source)):
        if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                and isinstance(node.func.value, ast.Name) and node.func.value.id == alias):
            continue
        fn = getattr(module, node.func.attr, None)
        if fn is None:
            bad.append(f"line {node.lineno}: {alias}.{node.func.attr} does not exist")
            continue
        if any(isinstance(a, ast.Starred) for a in node.args) or any(k.arg is None for k in node.keywords):
            continue  # cannot check calls that unpack arguments
        try:
            inspect.signature(fn).bind(*[None] * len(node.args), **{k.arg: None for k in node.keywords})
        except TypeError as exc:
            bad.append(f"line {node.lineno}: {alias}.{node.func.attr}: {exc}")
    return bad


def test_no_module_defines_the_same_function_or_class_twice():
    problems = []
    for path in sorted(pathlib.Path(SRC).rglob("*.py")):
        problems += [f"{path.relative_to(ROOT)} {p}" for p in duplicate_definitions(ast.parse(path.read_text(encoding="utf-8")))]
    assert not problems, problems


def test_the_duplicate_check_finds_a_redefinition():
    tree = ast.parse("def load(conn, a):\n    pass\n\n\ndef load(conn, a, b):\n    pass\n")
    assert duplicate_definitions(tree) == ["module: load defined at lines 1 and 5"]
    ok = ast.parse("class A:\n    @property\n    def x(self): ...\n    @x.setter\n    def x(self, v): ...\n")
    assert duplicate_definitions(ok) == []


def test_every_db_call_in_the_cli_fits_the_function_it_calls():
    from jobskill.store import db
    problems = call_problems((SRC / "cli.py").read_text(encoding="utf-8"), db, "db")
    assert not problems, problems


def test_the_call_check_finds_a_wrong_argument_count_and_a_missing_function():
    from jobskill.store import db
    broken = ("def f(conn, snap, ids):\n    db.load_posting_texts(conn, snap)\n"      # one argument short: the S7 crash
              "    db.no_such_function(conn)\n    db.load_posting_texts(conn, snap, ids)\n    db.load_posting_texts(*a)\n")
    got = call_problems(broken, db, "db")
    assert len(got) == 2 and "missing a required argument" in got[0] and "does not exist" in got[1]
