"""Command-line interface for ctxpack."""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Sequence

from ctxpack import __version__
from ctxpack.config import ConfigError, load_config
from ctxpack.gitfiles import GitError, changed_files
from ctxpack.packer import PackOptions, TaskError, pack_directory


def build_parser() -> argparse.ArgumentParser:
    """Create the CLI argument parser for ctxpack."""
    parser = argparse.ArgumentParser(
        prog="ctxpack",
        description="Pack a codebase into clean, token-budgeted Markdown, XML, or JSON context for LLMs.",
    )
    parser.add_argument(
        "path",
        nargs="?",
        default=".",
        help="Target directory to pack (default: current directory).",
    )
    parser.add_argument(
        "-o",
        "--output",
        default="-",
        help="Output file path, or '-' for stdout (default: '-').",
    )
    parser.add_argument(
        "-f",
        "--format",
        choices=("markdown", "xml", "json"),
        default=None,
        help="Output format (default: markdown, or ctxpack.toml 'format').",
    )
    parser.add_argument(
        "-i",
        "--include",
        action="append",
        default=None,
        metavar="GLOB",
        help="Only include files matching this glob pattern (repeatable).",
    )
    parser.add_argument(
        "-e",
        "--exclude",
        action="append",
        default=None,
        metavar="PATTERN",
        help="Exclude files matching this gitignore-style pattern (repeatable).",
    )
    parser.add_argument(
        "--max-tokens",
        type=int,
        default=None,
        help="Maximum estimated token budget across included files.",
    )
    parser.add_argument(
        "--max-file-bytes",
        type=int,
        default=None,
        help="Skip files larger than this many bytes (default: 262144).",
    )
    parser.add_argument(
        "-n",
        "--line-numbers",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="Prepend line numbers to file contents (Markdown and XML). "
        "Use --no-line-numbers to override ctxpack.toml.",
    )
    parser.add_argument(
        "--gitignore",
        action=argparse.BooleanOptionalAction,
        default=None,
        dest="use_gitignore",
        help="Read rules from .gitignore files (the default). "
        "Use --no-gitignore to disable, overriding ctxpack.toml.",
    )
    parser.add_argument(
        "--skip-lockfiles",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="Skip common package-manager lockfiles (package-lock.json, poetry.lock, etc.). "
        "Use --no-skip-lockfiles to override ctxpack.toml.",
    )
    parser.add_argument(
        "--no-config",
        action="store_true",
        help="Ignore ctxpack.toml in the packed directory.",
    )
    parser.add_argument(
        "--changed",
        action="store_true",
        help="Only pack files changed in git (staged, unstaged, and "
        "untracked). Ignore rules and secret exclusions still apply. "
        "CLI-only: cannot be set in ctxpack.toml.",
    )
    parser.add_argument(
        "--task",
        default=None,
        metavar="TEXT",
        help="Rank files by relevance to this task description before "
        "applying --max-tokens, most relevant first (e.g. --task "
        '"fix the login bug"). CLI-only: cannot be set in ctxpack.toml.',
    )
    parser.add_argument(
        "--include-secrets",
        action="store_true",
        help="Include files that look like credentials (.env, private keys, etc.). "
        "Excluded by default; use with care.",
    )
    parser.add_argument(
        "--stats",
        action="store_true",
        help="Print packing summary statistics to stderr.",
    )
    parser.add_argument(
        "--top",
        type=int,
        default=0,
        metavar="N",
        help="Print the top N largest files by estimated tokens to stderr.",
    )
    parser.add_argument(
        "-c",
        "--copy",
        action="store_true",
        help="Copy the packed output to the system clipboard.",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {__version__}",
    )
    return parser


def _copy_to_clipboard(text: str) -> bool:
    """Copy text to the system clipboard using platform utilities."""
    if sys.platform == "win32":
        candidates = [["clip"]]
    elif sys.platform == "darwin":
        candidates = [["pbcopy"]]
    else:
        candidates = [
            ["wl-copy"],
            ["xclip", "-selection", "clipboard"],
            ["xsel", "--clipboard", "--input"],
        ]

    for cmd in candidates:
        if shutil.which(cmd[0]):
            try:
                subprocess.run(cmd, input=text.encode("utf-8"), check=True)
                return True
            except subprocess.SubprocessError:
                return False
    return False


def main(argv: Sequence[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv[:1] == ["guard"]:
        from ctxpack.guard import scan_file
        if len(argv) != 2:
            print("usage: ctxpack guard <mcp-config.json>", file=sys.stderr); return 2
        try:
            findings = scan_file(argv[1])
        except (OSError, ValueError) as exc:
            print(f"ctxpack guard: {exc}", file=sys.stderr); return 2
        for f in findings: print(f"warning: {f}")
        print(f"ctxpack guard: {len(findings)} finding(s)" if findings else "ctxpack guard: no risky patterns found")
        return 1 if findings else 0
    """CLI entrypoint returning process exit code."""
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.max_tokens is not None and args.max_tokens < 0:
        parser.error("--max-tokens must be non-negative")
    if args.max_file_bytes is not None and args.max_file_bytes < 0:
        parser.error("--max-file-bytes must be non-negative")
    if args.top < 0:
        parser.error("--top must be non-negative")

    # Precedence: CLI flag > ctxpack.toml > built-in default. CLI options
    # that can come from the config file default to None when not passed,
    # which is how "not passed" is told apart from "passed the default".
    config_values = {}
    if not args.no_config:
        try:
            config = load_config(args.path)
        except ConfigError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 2
        config_values = config.values
        for warning in config.warnings:
            print(f"ctxpack: warning: {warning}", file=sys.stderr)

    def pick(cli_value, option_name, default):
        if cli_value is not None:
            return cli_value
        return config_values.get(option_name, default)

    only_files = None
    if args.changed:
        try:
            changed = changed_files(args.path)
        except GitError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 2
        only_files = frozenset(changed)
        if not changed:
            print(
                "ctxpack: no changed files; pack is empty",
                file=sys.stderr,
            )

    options = PackOptions(
        output_format=pick(args.format, "output_format", "markdown"),
        include=tuple(pick(args.include, "include", ())),
        exclude=tuple(pick(args.exclude, "exclude", ())),
        use_gitignore=pick(args.use_gitignore, "use_gitignore", True),
        skip_lockfiles=pick(args.skip_lockfiles, "skip_lockfiles", False),
        include_secrets=args.include_secrets,
        max_file_bytes=pick(args.max_file_bytes, "max_file_bytes", 256 * 1024),
        max_tokens=pick(args.max_tokens, "max_tokens", None),
        line_numbers=pick(args.line_numbers, "line_numbers", False),
        only_files=only_files,
        task=args.task,
    )

    if args.include_secrets:
        print(
            "ctxpack: warning: --include-secrets is on; credential files "
            "(.env, private keys, etc.) may be included in the output",
            file=sys.stderr,
        )

    try:
        result = pack_directory(args.path, options=options)
    except (NotADirectoryError, TaskError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    rendered = result.format(
        output_format=options.output_format,
        line_numbers=options.line_numbers,
    )

    if args.output == "-":
        sys.stdout.write(rendered)
    else:
        out_path = Path(args.output)
        out_path.write_text(rendered, encoding="utf-8")

    if args.copy:
        if _copy_to_clipboard(rendered):
            print("ctxpack: copied output to clipboard", file=sys.stderr)
        else:
            print("ctxpack: warning: no clipboard utility found", file=sys.stderr)

    if args.stats or args.output != "-":
        print(
            f"ctxpack: {len(result.files)} files, ~{result.total_tokens} tokens "
            f"(skipped: {result.skipped_binary} binary, "
            f"{result.skipped_too_large} too large, "
            f"{result.skipped_budget} over budget, "
            f"{result.skipped_secrets} secret)",
            file=sys.stderr,
        )
        if result.skipped_budget_files:
            print("ctxpack: skipped over budget:", file=sys.stderr)
            for path in result.skipped_budget_files:
                print(f"  {path}", file=sys.stderr)

    if args.top > 0 and result.files:
        top_files = sorted(result.files, key=lambda f: f.estimated_tokens, reverse=True)[: args.top]
        print(f"ctxpack: top {len(top_files)} files by tokens:", file=sys.stderr)
        for item in top_files:
            print(f"  ~{item.estimated_tokens:>6} tokens  {item.path}", file=sys.stderr)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
