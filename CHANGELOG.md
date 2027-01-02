# Changelog

All notable changes to this project will be documented in this file.

## [0.7.1] - 2027-01-01

### Fixed
- Repeated runs with `-o` inside the source directory no longer pack the previous output. (@goooseby, #70)

### Added
- README example showing `ctxpack.toml` configuration precedence. (@sogav21, #69)
- Test covering `--exclude` with a directory pattern ending in `/`. (@Fzufixer, #74)
- Test covering `--changed` in an empty repository packing an empty bundle and exiting 0. (@Wareeday, #76)

### Changed
- Moved the MCP config guard README section above License so readers reach it. (@devkappiushon, #75)

## [0.7.0] - 2026-12-27

### Added
- `ctxpack guard <mcp-config.json>` static MCP config safety scan.

### Fixed
- `**` globs now match zero directories, so `src/**/*.py` includes files
  directly under `src/` and `**/debug.log` ignores a root-level
  `debug.log`. (@Dani-Google, #66)

## [0.6.0] - 2026-12-26

### Added
- README example showing `--format json` output and when to use it.
- Worked README example for ranking files with `--task` under a tight token budget.
- Demo GIF, secret-safe demo, .ctxpackignore negation and --changed examples, --copy fallback docs.
- Tests for --changed renames and deletes.

## [0.5.0] - 2026-12-23

### Added
- `ctxpack-token-budget` pre-commit hook to fail when the uncapped estimated
  context token count exceeds a configured limit, retaining ignore and
  secret-safe defaults.
### Fixed
- XML exports now preserve quotes in project and file names.

### Added
- README example for packing one package of a monorepo with `--exclude`.
- README example showing `--format xml` output and when to prefer it over Markdown.

## [0.4.0] - 2026-12-21

### Added
- Standalone stdio MCP server (`ctxpack-mcp`) exposing `pack_directory`
  with include, exclude, max-token, and task options. It uses the existing
  packer and retains secret-safe defaults without adding runtime dependencies.
- `--task` relevance ranking: `ctxpack . --task "fix the login bug"
  --max-tokens 20000` ranks eligible files by relevance to the task
  (filename-stem matches beat directory matches, which beat capped
  content occurrences; `snake_case`/`kebab-case`/`camelCase` path parts
  are split) before applying the token budget greedily, so a tight
  budget keeps the relevant files instead of whatever comes first
  alphabetically. Output is most-relevant first with deterministic
  tie-breaks (smaller file, then path), `--stats` names files skipped
  over budget (new `skipped_budget_files` in the result and JSON
  summary), and secret files are never read or scored. CLI-only like
  `--changed`: `task` in `ctxpack.toml` is ignored with a warning, and
  a stopword-only task is an error (exit 2). Library:
  `PackOptions(task="...")`.
- PyPI distribution as `ctxpack-safe` (the command and import stay
  `ctxpack`), published from GitHub Actions via PyPI trusted publishing
  (OIDC, no stored API token).

## [0.3.0] - 2026-12-19

### Added
- `--changed` mode: pack only files changed in git (staged, unstaged, and
  untracked), for LLM review of work in progress. Renames pack under the
  new name, deleted files are skipped, untracked directories are
  expanded, and packing a subdirectory only includes changes under it.
  Ignore rules and secret exclusions still apply, so a modified tracked
  `.env` stays out without `--include-secrets`. Outside a git repository
  it errors (exit 2); with no changes it packs empty. `--changed` is
  CLI-only and cannot be set in `ctxpack.toml`, like `include-secrets`.
- README example for enforcing an estimated context token budget in GitHub Actions.
- `ctxpack.toml` config file in the packed root: `include`, `exclude`,
  `max-tokens`, `max-file-bytes`, `format`, `line-numbers`,
  `skip-lockfiles`, and `use-gitignore` can be committed as project
  defaults. Precedence is CLI flag > config > built-in default, boolean
  flags gained `--no-...` forms to override the config, and `--no-config`
  ignores the file. Unknown keys warn; wrong-typed values error naming the
  key. `include-secrets` is deliberately not allowed in the config file,
  so a committed config cannot switch off secret-safe defaults.
- Python 3.10 now depends on `tomli` (conditional dependency) to parse
  TOML, since stdlib `tomllib` only exists on 3.11+. Python 3.11+ remains
  dependency-free.

## [0.2.0] - 2026-12-17

### Added
- Secret-safe defaults: `.env` files, private keys, credential files, and
  `secrets/` directories are excluded even when they are not gitignored.
  `--include-secrets` (or `include_secrets=True`) opts back in explicitly,
  and skipped secret files are counted in `--stats` and the JSON summary.
- Automatic `.ctxpackignore` support for excluding LLM-noisy files without modifying `.gitignore`.
- `--skip-lockfiles` CLI flag (and `skip_lockfiles` option) to skip common package-manager lockfiles.
- Issue templates, `SECURITY.md`, and an expanded contributing guide.
- Nested `.gitignore` files are now read, not just the root one. Each file's
  rules are scoped to its own directory (patterns are relative to it) and
  deeper files take precedence over shallower ones, including `!` negation,
  matching git. `.ctxpackignore` stays root-only.

### Changed
- Minimum supported Python is now 3.10, matching the CI matrix.

## [0.1.0] - 2026-12-15

### Added
- Zero-dependency Python 3.9+ CLI (`ctxpack`) and library (`pack_directory`, `PackOptions`, `PackResult`).
- `.gitignore`-aware traversal with `!` negation, directory-only rules, and sensible default ignores.
- Binary file detection, `--max-file-bytes`, and `--max-tokens` budgeting.
- Output formats: `markdown` (with ASCII tree and fenced code blocks), `xml`, and `json`.
- `--line-numbers`, `--stats`, `--top N` largest-files breakdown, and `--copy` clipboard support.
- GitHub Actions CI matrix across `ubuntu-latest` and `windows-latest` (Python 3.10–3.13).
