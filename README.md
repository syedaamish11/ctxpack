# ctxpack

[![CI](https://github.com/syedaamish11/ctxpack/actions/workflows/ci.yml/badge.svg)](https://github.com/syedaamish11/ctxpack/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![PyPI](https://img.shields.io/pypi/v/ctxpack-safe.svg)](https://pypi.org/project/ctxpack-safe/)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue.svg)](pyproject.toml)
[![syedaamish11/ctxpack MCP server](https://glama.ai/mcp/servers/syedaamish11/ctxpack/badges/score.svg)](https://glama.ai/mcp/servers/syedaamish11/ctxpack)

![ctxpack demo](docs/demo.gif)

Pack any codebase or directory into clean, token-budgeted **Markdown**, **XML**, or **JSON** context for LLMs — with secret-safe defaults and no runtime dependencies on Python 3.11+.

🌐 [ctxpack.app](https://ctxpack.app) · [![Open in GitHub Codespaces](https://github.com/codespaces/badge.svg)](https://codespaces.new/syedaamish11/ctxpack)

## Why ctxpack?

- **Secret-safe by default**: `.env` files, private keys, credential files and `secrets/` directories are excluded even if they are not in your `.gitignore`, so you don't paste credentials into an LLM by accident. `--include-secrets` opts back in, explicitly.
- **(Almost) zero dependencies**: Pure standard library on Python 3.11+. On Python 3.10 the only dependency is `tomli`, used to read `ctxpack.toml` (the stdlib `tomllib` arrived in 3.11).
- **Library + CLI**: Use `ctxpack` from the terminal, or import `pack_directory` in your own Python tools and agents.
- **Token budgeting**: Cap output with `--max-tokens`, and use `--stats` / `--top N` to see exactly which files are eating your budget.
- **Changed-files mode**: `ctxpack . --changed` packs only files changed in git (staged, unstaged, and untracked) — handy for asking an LLM to review your work in progress.
- **Task ranking**: `ctxpack . --task "fix the login bug" --max-tokens 20000` ranks files by relevance to your task before applying the budget, so a tight budget keeps the files that matter instead of whatever comes first alphabetically.
- **Ignore-aware**: Respects `.gitignore` (including nested ones, each scoped to its directory like git) and `.ctxpackignore` (including `!` negation), skips build/cache directories, binary files, oversized files, and optionally lockfiles (`--skip-lockfiles`).

## Example

```bash
$ ctxpack . --stats --top 3 -o context.md
ctxpack: 13 files, ~9537 tokens (skipped: 0 binary, 0 too large, 0 over budget, 0 secret)
ctxpack: top 3 files by tokens:
  ~  2489 tokens  src/ctxpack/packer.py
  ~  2251 tokens  tests/test_ctxpack.py
  ~  1610 tokens  src/ctxpack/cli.py
```

When you write the pack inside the source directory, ctxpack skips the
output file so repeated runs don't include the previous pack.

The packed Markdown starts with a summary and directory tree, then each
file in a fenced code block with its language detected:

````markdown
# Context: ctxpack

- Files: 13
- Estimated tokens: ~9537

## Directory Tree

```text
ctxpack/
|-- src/
|   `-- ctxpack/
|       |-- cli.py
|       `-- packer.py
`-- README.md
```
````

## Installation

```bash
pip install ctxpack-safe
```

The PyPI distribution is named `ctxpack-safe` (plain `ctxpack` was already
taken); the installed command and Python import are still `ctxpack`.

Or install straight from git:

```bash
pip install git+https://github.com/syedaamish11/ctxpack.git
```

Or install from a local clone:

```bash
pip install .
```

Or run directly without installing:

```bash
python -m ctxpack /path/to/repo --stats
```

## Reading statistics

For a small example, create two input files and run ctxpack with statistics
and a top-file list:

```bash
mkdir stats-demo
printf '# Demo\n' > stats-demo/README.md
printf 'print("hello")\n' > stats-demo/hello.py
ctxpack stats-demo --stats --top 2 -o context.md
```

The command prints these lines to stderr:

```text
ctxpack: 2 files, ~6 tokens (skipped: 0 binary, 0 too large, 0 over budget, 0 secret)
ctxpack: top 2 files by tokens:
  ~     4 tokens  hello.py
  ~     2 tokens  README.md
```

The first line gives the number of packed files, the estimated total tokens,
and counts for each listed reason a file was skipped. The next line introduces
the ranking requested by `--top 2`. Each row shows a file's estimated tokens
and its path relative to the input directory, with the largest estimate first.
The packed context goes to `context.md`.

## Quick Start

Pack the current directory into Markdown on stdout:

```bash
ctxpack .
```

Pack only Python files into `context.md` with line numbers and a 30,000-token budget:

```bash
ctxpack . -i "*.py" --line-numbers --max-tokens 30000 -o context.md
```

To pack one package from a monorepo, exclude its sibling using a glob
relative to the directory you pack. Try this in an empty directory:

```bash
mkdir -p packages/api/src packages/web/src
printf '%s\n' 'PORT = 8080' > packages/api/src/settings.py
printf '%s\n' 'export const port = 3000;' > packages/web/src/settings.js
ctxpack . --exclude 'packages/web/**'
```

The pack contains only `packages/api/src/settings.py`. Quote the glob
so your shell passes it to ctxpack instead of expanding it.

Re-include one file from an ignored folder in `.ctxpackignore` using `!` negation:

```bash
mkdir -p ignore-demo/docs
printf 'docs/*\n!docs/keep.md\n' > ignore-demo/.ctxpackignore
printf '# Keep me\n' > ignore-demo/docs/keep.md
printf '# Skip me\n' > ignore-demo/docs/notes.md
printf "print('ok')\n" > ignore-demo/app.py
ctxpack ignore-demo --stats -o pack.md
```

Use `docs/*` rather than `docs/` so ctxpack enters `docs/` to match `!docs/keep.md`:

```text
ctxpack: 3 files, ~12 tokens (skipped: 0 binary, 0 too large, 0 over budget, 0 secret)
```

`pack.md` keeps `.ctxpackignore`, `app.py`, and `docs/keep.md` while leaving out `docs/notes.md`. Because `.ctxpackignore` rules run after `.gitignore`, a `!` rule here can also bring back non-secret files ignored by `.gitignore` (unless `.gitignore` ignored their parent directory itself), though secret defaults still stay excluded.

Copy the packed output directly to your clipboard and inspect the top 5 largest files by tokens:

```bash
ctxpack . --copy --top 5
```

If no clipboard utility is available, `--copy` warns on stderr and exits
with status 0 if packing succeeds. The pack still goes to stdout or the
file specified by `-o`. Using `stats-demo` from the example above:

```bash
ctxpack stats-demo --copy > context.md
```

The warning is:

```text
ctxpack: warning: no clipboard utility found
```

The warning stays out of `context.md`. To save the pack without requesting
clipboard access, run `ctxpack stats-demo -o context.md`.

Export structured JSON or XML:

```bash
ctxpack . --format json -o context.json
ctxpack . --format xml -o context.xml
```

XML readers recover the original root and file names, including embedded quotes and ampersands.
Use Markdown to read the pack yourself. Choose XML when a script needs
to select files by path or language without parsing Markdown fences.
Try this in an empty directory:

```bash
mkdir demo
printf '%s' 'Tea & cake' > demo/menu.md
printf '%s' 'price = 5' > demo/price.py
ctxpack demo --format xml
```

Each `<file>` has its own token estimate. The ampersand in `menu.md`
appears as `&amp;` in the output:

```xml
<context root="demo" files="2" estimated_tokens="6">
  <tree>
demo/
|-- menu.md
`-- price.py
  </tree>
  <files>
    <file path="menu.md" language="markdown" estimated_tokens="3">
Tea &amp; cake
    </file>
    <file path="price.py" language="python" estimated_tokens="3">
price = 5
    </file>
  </files>
</context>
```

Choose JSON when another tool needs structured data, for example to check the
token estimate or index the packed files. Read the totals from `summary` and
iterate over `files` for paths, metadata, and contents.

```bash
mkdir demo-json
printf '%s\n' 'print("Hello, ctxpack!")' > demo-json/hello.py
ctxpack demo-json --format json
```

```json
{
  "root": "demo-json",
  "summary": {
    "files": 1,
    "total_bytes": 25,
    "estimated_tokens": 7,
    "skipped_binary": 0,
    "skipped_too_large": 0,
    "skipped_budget": 0,
    "skipped_budget_files": [],
    "skipped_secrets": 0
  },
  "tree": "demo-json/\n`-- hello.py",
  "files": [
    {
      "path": "hello.py",
      "language": "python",
      "size_bytes": 25,
      "estimated_tokens": 7,
      "content": "print(\"Hello, ctxpack!\")\n"
    }
  ]
}
```

Pack only the files you've changed in git — staged, unstaged, and
untracked — for example to get an LLM review of your work in progress:

```bash
ctxpack . --changed -o review.md
```

`--changed` composes with everything else (`--include`, `--exclude`,
`--max-tokens`, formats), and ignore rules and secret exclusions still
apply: a modified tracked `.env` stays out unless you also pass
`--include-secrets` that run. Packing a subdirectory only includes
changes under it. Outside a git repository it errors clearly instead of
packing everything, and with no changes it produces an empty pack. It is
deliberately CLI-only — `changed` cannot be set in `ctxpack.toml`, so a
committed config can't silently narrow everyone's packs.

### Worked example: pack only changed files

Run this sequence in an empty directory. It commits two files, modifies one file, and adds one untracked file.

```bash
mkdir changed-demo
cd changed-demo
git init
git config user.name "Demo User"
git config user.email "demo@example.com"
printf '# Demo\n' > README.md
printf 'print("hello")\n' > app.py
git add README.md app.py
git commit -m "Add demo files"
printf 'print("changed")\n' > app.py
printf '# Notes\n' > notes.md
ctxpack . --changed --stats -o review.md
```

The command prints this line to stderr:

```text
ctxpack: 2 files, ~7 tokens (skipped: 0 binary, 0 too large, 0 over budget, 0 secret)
```

`review.md` contains `app.py` and `notes.md`. It does not contain the unchanged `README.md`.

Rank files by relevance to a task, so the token budget is spent on the
files the task is about:

```bash
ctxpack . --task "fix the login bug" --max-tokens 20000 -o context.md
```

Keywords are extracted from the task (stopwords like "fix" and "bug" are
dropped) and matched against file paths first — filename beats
directory, with `snake_case`, `kebab-case`, and `camelCase` all split —
then against file contents, with occurrences capped per keyword so one
huge file can't dominate. Output is most-relevant first, ties break
deterministically (smaller file, then path), and `--stats` names the
files skipped over budget (also `skipped_budget_files` in the JSON
summary). Secret files are never read or scored. `--task` composes with
`--changed` and everything else, and is CLI-only like `--changed`: a
task is a per-run choice, so `task` cannot be set in `ctxpack.toml`. A
task with no usable keywords (e.g. `--task "fix the bug"`) is an error.

### Worked example: keep the file that matches the task

From an empty directory, with `ctxpack` installed:

```bash
mkdir demo
printf 'def refresh_session():\n    return "active"\n' > demo/z_session.py
printf 'theme = "blue"\nlayout = "compact"\n' > demo/a_theme.py
printf 'items = ["notebook", "pen", "ruler"]\n' > demo/b_inventory.py
ctxpack demo --task "refresh session" --max-tokens 12 --stats -o context.md
```

The stats are:

```text
ctxpack: 1 files, ~11 tokens (skipped: 0 binary, 0 too large, 2 over budget, 0 secret)
ctxpack: skipped over budget:
  a_theme.py
  b_inventory.py
```

`context.md` contains only `z_session.py`. Ranking puts the file with
`session` in its name first, even though it comes last alphabetically.
The remaining one estimated token cannot fit either of the other files.


## Enforce a token budget in CI

To catch context growth in pull requests, save this example as
`.github/workflows/context-budget.yml` in your repository. Set
`CONTEXT_TOKEN_BUDGET` to the estimated token limit you want to enforce.

```yaml
name: Context budget

on:
  pull_request:

permissions:
  contents: read

jobs:
  context-budget:
    runs-on: ubuntu-latest
    env:
      CONTEXT_TOKEN_BUDGET: "30000"
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: "3.12"
      - name: Install ctxpack
        run: python -m pip install ctxpack-safe
      - name: Check context budget
        shell: bash
        run: |
          ctxpack . --no-config --format json -o "$RUNNER_TEMP/ctxpack.json"
          python - <<'PY'
          import json
          import os
          from pathlib import Path

          budget = int(os.environ["CONTEXT_TOKEN_BUDGET"])
          if budget < 0:
              raise SystemExit("CONTEXT_TOKEN_BUDGET must be non-negative")

          report = Path(os.environ["RUNNER_TEMP"]) / "ctxpack.json"
          summary = json.loads(report.read_text(encoding="utf-8"))["summary"]
          tokens = summary["estimated_tokens"]
          print(f"Estimated context tokens: {tokens} / {budget}")
          if tokens > budget:
              raise SystemExit("Context token budget exceeded")
          PY
```

A pack at or below the budget passes; a larger pack fails. The workflow measures
an uncapped pack because `--max-tokens` skips files that would exceed its limit.
`--no-config` also prevents a committed `max-tokens` setting from silently
truncating the pack. The usual ignore and secret exclusions still apply. To
restrict what CI measures, use `.ctxpackignore` or explicit `--include` and
`--exclude` flags. The temporary JSON contains packed file contents, so the
workflow reports only the estimated total and does not upload the file.

## Check a token budget with pre-commit

Add the hook to `.pre-commit-config.yaml` to check the whole repository on
each commit:

```yaml
repos:
  - repo: https://github.com/syedaamish11/ctxpack
    rev: main  # Pin to a release tag for reproducible hook versions.
    hooks:
      - id: ctxpack-token-budget
        args: [--max-tokens, "30000"]
```

Install and run pre-commit as usual. The hook checks the uncapped estimated
token count and fails if it exceeds `--max-tokens`; it does not use a
`max-tokens` value from `ctxpack.toml`. It checks the full working tree, honors
ignore rules and secret-safe exclusions, and does not print packed file
contents.

## Configuration

Commit a `ctxpack.toml` in the root of the directory you pack to set
project defaults, so nobody has to remember the right flags:

```toml
include = ["src/**/*.py"]
exclude = ["tests/fixtures/**"]
max-tokens = 50000
max-file-bytes = 262144
format = "markdown"
line-numbers = false
skip-lockfiles = true
use-gitignore = true
```

All keys are optional. Precedence is **CLI flag > `ctxpack.toml` >
built-in default**, and boolean flags can force a config `true` back off
(`--no-skip-lockfiles`, `--no-line-numbers`, `--no-gitignore`). Pass
`--no-config` to ignore the file entirely.

In a scratch directory where `ctxpack-config-demo` does not already exist, run
these commands to print JSON from `ctxpack.toml`, XML from `--format xml`, and
Markdown from the built-in default when using `--no-config`.

```bash
mkdir ctxpack-config-demo &&
  printf 'format = "json"\n' > ctxpack-config-demo/ctxpack.toml &&
  printf 'Sample note.\n' > ctxpack-config-demo/note.txt &&
  ctxpack ctxpack-config-demo &&
  ctxpack ctxpack-config-demo --format xml &&
  ctxpack ctxpack-config-demo --no-config
```

Unknown keys warn on stderr instead of failing; a value of the wrong type
is an error naming the key. Three keys are deliberately unsupported:
`include-secrets`, `changed`, and `task` cannot be set in the config
file, so a committed config can never silently switch off the
secret-safe default or narrow every pack to changed files for everyone
who clones the repo, and a task description stays a per-run choice. All
three stay explicit per-run choices via `--include-secrets`,
`--changed`, and `--task`.

## Safety

Packed output is usually pasted into an LLM, so ctxpack excludes files
that commonly contain credentials by default:

- `.env` and `.env.*` (templates like `.env.example` are still included)
- Private keys and certificates: `*.pem`, `*.key`, `*.p12`, `*.pfx`, `id_rsa*`, `id_ed25519*`, and similar
- Credential files: `credentials.json`, `service-account*.json`, `.npmrc`, `.pypirc`, `.netrc`
- `secrets/` and `.secrets/` directories

These exclusions cannot be undone by `.gitignore` negation or `--include`
globs. If you really need them in the output, pass `--include-secrets`
(or `include_secrets=True` in the Python API); the CLI prints a warning
when you do. Skipped secret files are counted in `--stats` and in the
JSON summary as `skipped_secrets`.

This is a safety net, not a guarantee: always glance at packed output
before sharing it, especially from repositories you don't control.

Try the default exclusions in an empty directory:

```bash
mkdir safety-demo
printf "def greet():\n    return 'hi'\n" > safety-demo/app.py
printf 'DEMO_TOKEN=example-placeholder-not-real\n' > safety-demo/.env
printf 'DEMO_TOKEN=your-token-here\n' > safety-demo/.env.example
ctxpack safety-demo --stats -o safety.md
```

`.env` is excluded as a secret while `.env.example` and `app.py` are packed into
`safety.md`:

```text
ctxpack: 2 files, ~15 tokens (skipped: 0 binary, 0 too large, 0 over budget, 1 secret)
```

## Python API

Try this in an empty directory:

```python
from pathlib import Path
from ctxpack import PackOptions, pack_directory

root = Path("api-demo")
root.mkdir(exist_ok=True)
(root / "app.py").write_text("def greet():\n    return 'hi'\n", encoding="utf-8")
(root / ".env").write_text("API_KEY=secret\n", encoding="utf-8")

result = pack_directory(
    root,
    PackOptions(include=("*.py", "*.md"), max_tokens=20000),
)
print(result.render_tree())
print("Files:", [f.path for f in result.files])
print("Estimated tokens:", result.total_tokens)
print(f"Skipped {result.skipped_secrets} secret file(s)")
```

The script prints:

```text
api-demo/
`-- app.py
Files: ['app.py']
Estimated tokens: 8
Skipped 1 secret file(s)
```

Useful `PackResult` fields and methods:

- `result.files`: list of `PackedFile` objects (`path`, `language`, `size_bytes`, `estimated_tokens`, `content`).
- `result.total_tokens` / `result.total_bytes`: estimated token count and raw byte size across `result.files`.
- `result.skipped_secrets`, `result.skipped_binary`, `result.skipped_too_large`, `result.skipped_budget`: counts of excluded files by reason, plus `result.skipped_budget_files` for paths dropped by the token budget.
- `result.render_tree()` and `result.format("markdown", line_numbers=True)`: render the ASCII directory tree or formatted pack output (`"markdown"`, `"xml"`, or `"json"`).

## MCP server

`ctxpack-mcp` exposes the existing packer as an MCP `pack_directory` tool
over stdio. It uses only the standard library, so no additional dependency
is needed; install `ctxpack-safe` in the environment used by your MCP client.
The tool accepts a required `root` directory and optional `include`, `exclude`,
`max_tokens`, and `task` arguments. Secret-safe exclusions remain enabled and
cannot be disabled through the tool.

For Claude Desktop, add this to its `claude_desktop_config.json`, replacing
the path with the directory where `ctxpack-safe` is installed:

```json
{
  "mcpServers": {
    "ctxpack": {
      "command": "/path/to/ctxpack-mcp"
    }
  }
}
```

For Cursor, add the following server entry to `.cursor/mcp.json` in your
workspace (or Cursor's global MCP configuration):

```json
{
  "mcpServers": {
    "ctxpack": {
      "command": "ctxpack-mcp"
    }
  }
}
```

For [Copilot in VS Code](https://code.visualstudio.com/docs/agents/reference/mcp-configuration#_portable-configuration),
add the `ctxpack` server to `.mcp.json` at the workspace root. Make sure
`ctxpack-mcp` is on `PATH` where Copilot runs.

```json
{
  "mcpServers": {
    "ctxpack": {
      "type": "stdio",
      "command": "ctxpack-mcp",
      "args": [],
      "tools": ["pack_directory"]
    }
  }
}
```

The command can also be started directly with `python -m ctxpack.mcp`.
Because the tool reads files accessible to the process, only connect it to
trusted clients and review the packed output before sharing it.

## MCP config guard

`ctxpack guard mcp.json` statically flags risky MCP server config patterns (shell launch, plaintext env secrets, broad filesystem access, plain-http remotes). Secret values are never printed. It is a review aid, not a runtime proxy or guarantee.

## Development

Run the test suite:

```bash
PYTHONPATH=src python -m unittest discover -s tests -v
```

Contributions are welcome — see [CONTRIBUTING.md](CONTRIBUTING.md).
Found a security issue? Please follow [SECURITY.md](SECURITY.md) instead
of opening a public issue.

## License

MIT — see [LICENSE](LICENSE).
