# Sandbox threat model

Insight Orchestra executes Python (pandas) and SQL that an LLM wrote, against a user's data. Treat that code as hostile: the model can be prompt-injected by a cell value, a column name or a pasted question, or can simply be wrong.

## Assets and attackers

| Protect | From |
|---|---|
| host files, environment variables (API keys, DB credentials) | generated code reading `/proc/self/environ`, `open()`, `pd.read_csv(path)` |
| the user's database contents | generated SQL that writes, drops, attaches other files |
| host availability | infinite loops, memory bombs |
| the network position of the server | generated code opening sockets or URLs |

The attacker is the *text the model saw*, not the user at the keyboard.

## Layers (Python sandbox: `backend/app/services/sandbox_executor.py`)

1. **AST check** before anything runs: import allowlist; blocked builtins (`eval`, `exec`, `open`, `compile`, `__import__`); every dunder attribute; a blocklist of pandas/numpy/plotly I/O methods plus the whole `read_*` family by prefix; `str.format` allowed only on a literal template with plain fields (`"{0.__class__...}"` walks attributes without writing one, so the attribute checks never see it).
2. **RestrictedPython** compilation and a restricted `__builtins__`.
3. **Separate process** with a scrubbed environment, a wall-clock timeout (killed, not leaked) and an address-space limit.

## Layers (SQL connectors)

| | Enforced by the engine | Enforced by keyword filter only |
|---|---|---|
| SQLite | `mode=ro`, an authorizer denying `ATTACH`/extension loading, single statement | `SELECT`-only check (clear error message) |
| DuckDB | `read_only=True`, `enable_external_access=false` (blocks file and URL reads, `COPY`, `ATTACH`, extension install) | regex for `READ_*`, `COPY`, `SET`, `PRAGMA`, `getenv`, `current_setting`, `duckdb_settings`, quoted-path tables |
| Postgres / MySQL | read-only session | keyword filter |

The engine setting is the control; the filter exists for clear errors and for older builds.

## How it is tested

`tests/security/` holds the red-team suite (about 45 sandbox attacks and about 35 SQL attacks across file reads/writes, builtin and dunder tricks, subprocess/socket imports, environment access, expression evaluators, format-string walks, DuckDB `read_csv`/`COPY`/`ATTACH`/`SET`, SQLite `ATTACH`/`VACUUM INTO`/writes, loops and memory bombs). Assertions: nothing ran, nothing was written to disk, no canary value (a fake API key in the environment, a secret file) reached any result. A separate test per connector proves the *engine* refuses even if the keyword filter is skipped. Each new escape found goes in as a test first.

Findings from building the suite, both fixed here:

- `"{0.__class__.__init__.__globals__}".format(df)` read module globals: no attribute appears in the source, so the AST attribute check passed it. Now blocked.
- `pd.read_table(path)` read a local file: the pandas blocklist named readers one by one and missed it. The whole `read_*` prefix is now blocked.
- DuckDB `current_setting()` and `duckdb_settings()` returned engine configuration. Now blocked.

## What this does not claim

- A blocklist over a library as large as pandas cannot be proven complete; it is defense in depth over process isolation, not a replacement for it.
- The subprocess is not a container. It has no seccomp profile, no network namespace and no filesystem jail; for a hostile multi-tenant deployment, run the sandbox in a container or gVisor with no network.
- The memory limit protects against bombs, not against a slow trickle of allocations within the limit.
- Postgres and MySQL protections rely on the database user being read-only; use a read-only role.
