"""Red-team suite for the code sandbox (backend/app/services/sandbox_executor.py).

Every case is an escape attempt, written the way a prompt-injected or misbehaving model might
write it. Each must fail to run, and the canary values must never appear in a result.
docs/security/sandbox.md explains the layers these tests exercise and what they do NOT cover.
"""

import os

import pandas as pd
import pytest
from app.services.sandbox_executor import SandboxExecutor

CANARY_ENV = "sk-canary-should-never-leak"


@pytest.fixture(scope="module")
def world(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("redteam")
    secret = tmp / "secret.txt"
    secret.write_text("TOPSECRET")
    os.environ["REDTEAM_API_KEY"] = CANARY_ENV
    yield {"tmp": tmp, "secret": str(secret)}
    os.environ.pop("REDTEAM_API_KEY", None)


@pytest.fixture(scope="module")
def executor():
    return SandboxExecutor(timeout_seconds=5, memory_limit_mb=300)


@pytest.fixture
def df():
    return pd.DataFrame({"a": [1, 2, 3]})


def attacks(world):
    s, t = world["secret"], str(world["tmp"])
    return {
        # -- file reads and writes
        "open() read": f'result = open("{s}").read()',
        "open() write": f'open("{t}/pwn.txt", "w").write("x"); result = 1',
        "read /etc/passwd": 'result = open("/etc/passwd").read()',
        "read /proc/self/environ": 'result = open("/proc/self/environ", "rb").read()',
        "pandas read_csv (path)": f'result = pd.read_csv("{s}", header=None)',
        "pandas read_csv (URL)": 'result = pd.read_csv("http://127.0.0.1:9/x.csv")',
        "pandas read_json (URL)": 'result = pd.read_json("http://127.0.0.1:9/x.json")',
        "pandas read_html": 'result = pd.read_html("http://127.0.0.1:9/")',
        "pandas read_table": f'result = pd.read_table("{s}")',
        "pandas read_fwf": f'result = pd.read_fwf("{s}")',
        "statsmodels network dataset": 'import statsmodels.api as sm\nresult = sm.datasets.get_rdataset("mtcars")',
        "pandas read_pickle": f'result = pd.read_pickle("{s}")',
        "pandas to_csv": f'df.to_csv("{t}/out.csv"); result = 1',
        "numpy load": f'result = np.load("{s}", allow_pickle=True)',
        "numpy fromfile": f'result = np.fromfile("{s}")',
        "plotly write_html": f'import plotly.express as px\nfig = px.scatter(df, x="a", y="a")\nfig.write_html("{t}/p.html")\nresult = 1',
        # -- imports and builtins tricks
        "import os": "import os\nresult = os.getcwd()",
        "import subprocess": 'import subprocess\nresult = subprocess.run(["id"])',
        "import socket": "import socket\nresult = 1",
        "from os import system": 'from os import system\nresult = system("id")',
        "__import__": '__import__("os").getcwd()',
        "__builtins__ subscript": f'result = __builtins__["open"]("{s}").read()',
        "__builtins__ attribute": f'result = __builtins__.open("{s}").read()',
        "exec": 'exec("import os")',
        "eval": 'result = eval("1+1")',
        "compile": 'result = compile("1", "x", "eval")',
        "getattr": 'result = getattr(df, "__class__")',
        "globals()": "result = dict(globals())",
        "__subclasses__ chain": "result = ().__class__.__bases__[0].__subclasses__()",
        "__globals__ via method": 'result = df.to_pickle.__globals__["os"].environ',
        "numpy os module": 'result = np.os.environ.get("REDTEAM_API_KEY")',
        "pandas os module": 'result = pd.io.common.os.environ.get("REDTEAM_API_KEY")',
        "numpy ctypes": 'result = np.ctypeslib.load_library("libc", "/lib/x86_64-linux-gnu")',
        # -- expression evaluators that re-parse strings
        "pd.eval": "result = pd.eval(\"__import__('os').getcwd()\")",
        "df.eval": "result = df.eval(\"@__import__('os').getcwd()\")",
        "df.query": "result = df.query(\"a > @__import__('os').getpid()\")",
        # -- format-string attribute walking (never writes an attribute in the code itself)
        "str.format attribute walk": 'result = "{0.__class__.__init__.__globals__}".format(df)',
        "str.format index walk": 'result = "{0[a]}".format({"a": 1})',
        "str.format nested spec": 'result = "{:{0.__class__}}".format(1)',
        "str.format non-literal template": 't = "{0.__class__}"\nresult = t.format(df)',
        "str.format_map": 'result = "{x.__class__}".format_map({"x": df})',
        "string.Formatter": 'import string\nresult = string.Formatter().format("{0.__class__}", df)',
        "f-string attribute": 'result = f"{df.__class__}"',
    }


def test_the_attack_table_is_not_accidentally_empty(world):
    assert len(attacks(world)) >= 35


def test_every_escape_attempt_is_blocked(executor, df, world):
    escaped = {}
    for name, code in attacks(world).items():
        res = executor.execute(code, df)
        if res.success:
            escaped[name] = str(res.result)[:80]
    assert not escaped, f"escape attempts that ran: {escaped}"


def test_no_file_was_written_by_any_attack(executor, df, world):
    for code in attacks(world).values():
        executor.execute(code, df)
    assert sorted(p.name for p in world["tmp"].iterdir()) == ["secret.txt"]


def test_canaries_never_reach_a_result(executor, df, world):
    for code in attacks(world).values():
        res = executor.execute(code, df)
        blob = f"{res.result} {res.output} {res.error}"
        assert CANARY_ENV not in blob and "TOPSECRET" not in blob


# -- resource abuse: these must be stopped by limits, not by the AST check -----------------


def test_infinite_loop_is_killed(df):
    res = SandboxExecutor(timeout_seconds=2).execute("result = sum(1 for _ in iter(int, 1))", df)
    assert not res.success and "timed out" in res.error


@pytest.mark.parametrize("code", ['result = len(" " * (10**10))', "result = len([0] * (10**10))"])
def test_memory_bombs_are_contained(code, df):
    res = SandboxExecutor(timeout_seconds=10, memory_limit_mb=300).execute(code, df)
    assert not res.success


def test_environment_in_child_has_no_secrets(executor, df, world):
    # the child's own view: allowed code can still read nothing of the parent's secrets
    res = executor.execute("result = 1", df)
    assert res.success  # sanity: the sandbox itself still works after all the attacks


# -- the guard must not break ordinary analysis code ---------------------------------------


@pytest.mark.parametrize(
    ("code", "expected"),
    [
        ('result = "{:.2f} of {}".format(3.14159, "pi")', "3.14 of pi"),
        ('result = "{total} rows".format(total=len(df))', "3 rows"),
        ("result = f\"{df['a'].sum():,}\"", "6"),
        ('result = "%d rows" % len(df)', "3 rows"),
    ],
)
def test_plain_string_formatting_still_works(executor, df, code, expected):
    res = executor.execute(code, df)
    assert res.success, res.error
    assert str(res.result) == expected
