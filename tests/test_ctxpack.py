"""Unit tests for ctxpack."""

from __future__ import annotations

import io
import json
import shutil
import subprocess
import tempfile
import unittest
from xml.etree import ElementTree
from pathlib import Path, PureWindowsPath
from unittest.mock import patch
from xml.etree import ElementTree

from ctxpack import PackOptions, TaskError, load_config, pack_directory
from ctxpack.cli import main
from ctxpack.packer import PackedFile, PackResult


class CtxpackTests(unittest.TestCase):
    """Test suite for directory packing, filtering, formatting, and CLI."""

    def test_respects_gitignore_and_negation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / ".gitignore").write_text("*.log\n!keep.log\nsecret/\n", encoding="utf-8")
            (root / "app.py").write_text("print('hello')\n", encoding="utf-8")
            (root / "debug.log").write_text("noise\n", encoding="utf-8")
            (root / "keep.log").write_text("important\n", encoding="utf-8")
            (root / "secret").mkdir()
            (root / "secret" / "keys.txt").write_text("top-secret\n", encoding="utf-8")

            result = pack_directory(root)
            paths = [f.path for f in result.files]
            self.assertEqual(paths, [".gitignore", "app.py", "keep.log"])

    def test_exclude_directory_with_trailing_slash(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "vendor").mkdir()
            (root / "vendor" / "keep.py").write_text("dependency", encoding="utf-8")
            (root / "app.py").write_text("application", encoding="utf-8")

            result = pack_directory(root, PackOptions(exclude=("vendor/",)))
            self.assertEqual([f.path for f in result.files], ["app.py"])

    def test_respects_nested_gitignore(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / ".gitignore").write_text("*.tmp\n", encoding="utf-8")
            (root / "app.py").write_text("print('hello')\n", encoding="utf-8")
            (root / "a.tmp").write_text("noise\n", encoding="utf-8")
            (root / "d.log").write_text("not covered by the nested file\n", encoding="utf-8")
            sub = root / "sub"
            sub.mkdir()
            (sub / ".gitignore").write_text("*.log\n!keep.tmp\n", encoding="utf-8")
            (sub / "b.log").write_text("noise\n", encoding="utf-8")
            (sub / "keep.tmp").write_text("important\n", encoding="utf-8")
            (sub / "c.tmp").write_text("still ignored by the root file\n", encoding="utf-8")

            result = pack_directory(root)
            paths = [f.path for f in result.files]
            # sub/.gitignore only applies below sub/ (*.log there, not
            # d.log at the root) and re-includes keep.tmp over the root
            # rule; c.tmp stays ignored by the root file.
            self.assertEqual(
                paths,
                [".gitignore", "app.py", "d.log", "sub/.gitignore", "sub/keep.tmp"],
            )

    def test_double_star_glob_matches_zero_directories(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "src" / "sub").mkdir(parents=True)
            (root / "src" / "app.py").write_text("top\n", encoding="utf-8")
            (root / "src" / "sub" / "util.py").write_text("nested\n", encoding="utf-8")
            (root / "README.md").write_text("docs\n", encoding="utf-8")

            result = pack_directory(root, PackOptions(include=("src/**/*.py",)))
            self.assertEqual(
                [f.path for f in result.files],
                ["src/app.py", "src/sub/util.py"],
            )

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / ".gitignore").write_text("**/debug.log\n", encoding="utf-8")
            (root / "app.py").write_text("print('hello')\n", encoding="utf-8")
            (root / "debug.log").write_text("root noise\n", encoding="utf-8")
            (root / "sub").mkdir()
            (root / "sub" / "debug.log").write_text("nested noise\n", encoding="utf-8")

            result = pack_directory(root)
            self.assertEqual(
                [f.path for f in result.files], [".gitignore", "app.py"]
            )

    def test_skips_binary_and_large_files(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "ok.txt").write_text("hello world\n", encoding="utf-8")
            (root / "image.bin").write_bytes(b"\x89PNG\r\n\x1a\n\x00\x00\x00")
            (root / "huge.txt").write_text("x" * 200, encoding="utf-8")

            result = pack_directory(root, PackOptions(max_file_bytes=50))
            self.assertEqual([f.path for f in result.files], ["ok.txt"])
            self.assertEqual(result.skipped_binary, 1)
            self.assertEqual(result.skipped_too_large, 1)

    def test_include_exclude_and_token_budget(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "a.py").write_text("a" * 40, encoding="utf-8")  # ~10 tokens
            (root / "b.py").write_text("b" * 40, encoding="utf-8")  # ~10 tokens
            (root / "c.md").write_text("c" * 40, encoding="utf-8")

            result = pack_directory(
                root,
                PackOptions(include=("*.py",), max_tokens=15),
            )
            self.assertEqual([f.path for f in result.files], ["a.py"])
            self.assertEqual(result.skipped_budget, 1)

    def test_windows_changed_path_and_crlf_content(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "src").mkdir()
            (root / "src" / "main.py").write_bytes(b"x = 1\r\ny = 2\r\n")
            (root / "src" / "other.py").write_bytes(b"z = 3\r\n")

            # Exercise Windows separators even on POSIX CI runners.
            changed = PureWindowsPath(r"src\main.py")
            result = pack_directory(root, PackOptions(only_files=frozenset({changed})))

            self.assertEqual([f.path for f in result.files], ["src/main.py"])
            self.assertEqual(result.files[0].content, "x = 1\r\ny = 2\r\n")
            numbered = result.format("markdown", line_numbers=True)
            self.assertIn("1 | x = 1\n2 | y = 2\n", numbered)

    def test_xml_round_trips_quoted_paths(self) -> None:
        root = Path('a "quoted" project')
        path = 'src/it\'s "a&b".py'
        item = PackedFile(path, "x", size_bytes=1, estimated_tokens=1, language="python")
        result = PackResult(root, files=[item])

        document = ElementTree.fromstring(result.format("xml", line_numbers=False))
        self.assertEqual(document.get("root"), root.name)
        self.assertEqual(document.find("./files/file").get("path"), path)

    def test_formats_markdown_xml_and_json(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "src").mkdir()
            (root / "src" / "main.py").write_text("def hi():\n    return 1\n", encoding="utf-8")

            result = pack_directory(root)

            md = result.format("markdown", line_numbers=True)
            self.assertIn("### `src/main.py`", md)
            self.assertIn("1 | def hi():", md)
            self.assertIn("```python", md)

            xml = result.format("xml", line_numbers=False)
            self.assertIn('<file path="src/main.py" language="python"', xml)
            self.assertIn("return 1", xml)

            parsed = json.loads(result.format("json"))
            self.assertEqual(parsed["summary"]["files"], 1)
            self.assertEqual(parsed["files"][0]["path"], "src/main.py")

    def test_empty_directory_has_a_valid_pack_in_every_format(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            result = pack_directory(Path(tmp))
            self.assertEqual(result.files, [])

            markdown = result.format("markdown")
            self.assertIn("- Files: 0", markdown)
            self.assertIn("(empty)", markdown)
            self.assertNotIn("### `", markdown)

            xml = ElementTree.fromstring(result.format("xml"))
            self.assertEqual(xml.attrib["files"], "0")
            self.assertEqual(xml.findall("./files/file"), [])
            self.assertIsNotNone(xml.find("files"))

            parsed = json.loads(result.format("json"))
            self.assertEqual(parsed["summary"]["files"], 0)
            self.assertEqual(parsed["files"], [])

    def test_cli_writes_output_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "hello.py").write_text("x = 42\n", encoding="utf-8")
            out_file = root / "bundle.md"

            with patch("sys.stderr"):
                code = main([str(root), "-o", str(out_file), "--stats"])

            self.assertEqual(code, 0)
            content = out_file.read_text(encoding="utf-8")
            self.assertIn("hello.py", content)
            self.assertIn("x = 42", content)

    def test_cli_does_not_repack_its_output(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            out = root / "bundle[1].md"
            (root / "docs").mkdir()
            (root / "docs" / out.name).write_text("nested notes", encoding="utf-8")
            (root / "bundle1.md").write_text("other notes", encoding="utf-8")

            code, stderr = self._run_cli(root, out)
            self.assertEqual(code, 0, stderr)
            first = out.read_text(encoding="utf-8")
            self.assertIn("nested notes", first)
            self.assertIn("other notes", first)

            code, stderr = self._run_cli(root, out)
            self.assertEqual(code, 0, stderr)
            self.assertEqual(out.read_text(encoding="utf-8"), first)

    def test_cli_nonexistent_directory_returns_2(self) -> None:
        with patch("sys.stderr"):
            code = main(["/definitely/does/not/exist/ctxpack-test"])
        self.assertEqual(code, 2)

    def test_cli_top_prints_largest_files(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "small.py").write_text("a = 1\n", encoding="utf-8")
            (root / "large.py").write_text("x = 1\n" * 50, encoding="utf-8")
            out_file = root / "bundle.md"
            err = io.StringIO()

            with patch("sys.stderr", err):
                code = main([str(root), "-o", str(out_file), "--top", "1"])

            self.assertEqual(code, 0)
            stderr_text = err.getvalue()
            self.assertIn("top 1 files by tokens", stderr_text)
            self.assertIn("large.py", stderr_text)

    def test_cli_stats_and_top_rank_on_stderr_keep_output_clean(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "small.py").write_text("a = 1\n", encoding="utf-8")
            (root / "large.py").write_text("x = 1\n" * 50, encoding="utf-8")
            out = io.StringIO()
            err = io.StringIO()

            with patch("sys.stdout", out), patch("sys.stderr", err):
                code = main([str(root), "--stats", "--top", "2"])

            self.assertEqual(code, 0)
            stdout_text = out.getvalue()
            stderr_text = err.getvalue()
            self.assertIn("ctxpack: 2 files,", stderr_text)
            self.assertIn("top 2 files by tokens:", stderr_text)
            self.assertLess(
                stderr_text.index("large.py"),
                stderr_text.index("small.py"),
            )
            self.assertIn("# Context:", stdout_text)
            self.assertNotIn("ctxpack: 2 files,", stdout_text)
            self.assertNotIn("top 2 files by tokens:", stdout_text)

    def test_cli_copy_invokes_clipboard_helper(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "hello.py").write_text("x = 1\n", encoding="utf-8")
            out_file = root / "bundle.md"
            err = io.StringIO()

            with patch("ctxpack.cli._copy_to_clipboard", return_value=True) as mock_copy, patch(
                "sys.stderr", err
            ):
                code = main([str(root), "-o", str(out_file), "--copy"])

            self.assertEqual(code, 0)
            mock_copy.assert_called_once()
            self.assertIn("copied output to clipboard", err.getvalue())

    def test_respects_ctxpackignore_and_skip_lockfiles(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / ".ctxpackignore").write_text("*.snap\ndocs/\n", encoding="utf-8")
            (root / "app.py").write_text("print('ok')\n", encoding="utf-8")
            (root / "ui.snap").write_text("snapshot\n", encoding="utf-8")
            (root / "package-lock.json").write_text("{}\n", encoding="utf-8")
            (root / "docs").mkdir()
            (root / "docs" / "guide.md").write_text("# Guide\n", encoding="utf-8")

            result = pack_directory(root, PackOptions(skip_lockfiles=True))
            paths = [f.path for f in result.files]
            self.assertEqual(paths, [".ctxpackignore", "app.py"])


    def test_secrets_excluded_by_default(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "app.py").write_text("print('ok')\n", encoding="utf-8")
            (root / ".env").write_text("API_KEY=super-secret\n", encoding="utf-8")
            (root / ".env.example").write_text("API_KEY=\n", encoding="utf-8")
            (root / "deploy.pem").write_text("-----BEGIN KEY-----\n", encoding="utf-8")
            (root / "secrets").mkdir()
            (root / "secrets" / "prod.txt").write_text("hidden\n", encoding="utf-8")

            result = pack_directory(root)
            paths = [f.path for f in result.files]
            self.assertEqual(paths, [".env.example", "app.py"])
            self.assertEqual(result.skipped_secrets, 3)

    def test_include_secrets_opt_in(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / ".env").write_text("API_KEY=super-secret\n", encoding="utf-8")

            result = pack_directory(root, PackOptions(include_secrets=True))
            self.assertEqual([f.path for f in result.files], [".env"])
            self.assertEqual(result.skipped_secrets, 0)

    def test_gitignore_negation_cannot_reinclude_secret(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / ".gitignore").write_text("!.env\n", encoding="utf-8")
            (root / ".env").write_text("API_KEY=super-secret\n", encoding="utf-8")
            (root / "app.py").write_text("print('ok')\n", encoding="utf-8")

            result = pack_directory(root, PackOptions(include=(".env", "app.py")))
            self.assertEqual([f.path for f in result.files], ["app.py"])
            self.assertEqual(result.skipped_secrets, 1)

    def test_cli_include_secrets_warns_and_stats_count_secrets(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / ".env").write_text("API_KEY=super-secret\n", encoding="utf-8")
            (root / "app.py").write_text("print('ok')\n", encoding="utf-8")
            out_file = root / "bundle.md"
            err = io.StringIO()

            with patch("sys.stderr", err):
                code = main([str(root), "-o", str(out_file), "--stats"])

            self.assertEqual(code, 0)
            self.assertIn("1 secret", err.getvalue())
            self.assertNotIn("super-secret", out_file.read_text(encoding="utf-8"))

            err = io.StringIO()
            with patch("sys.stderr", err):
                code = main(
                    [str(root), "-o", str(out_file), "--include-secrets"]
                )
            self.assertEqual(code, 0)
            self.assertIn("warning: --include-secrets", err.getvalue())


    # --- ctxpack.toml config file (issue #3) ---

    def _run_cli(self, root: Path, out_file: Path, *extra: str):
        """Run the CLI writing to out_file; return (exit code, stderr)."""
        err = io.StringIO()
        with patch("sys.stderr", err):
            code = main([str(root), "-o", str(out_file), *extra])
        return code, err.getvalue()

    def test_config_values_applied_when_no_cli_flags(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            root = base / "proj"
            root.mkdir()
            (root / "ctxpack.toml").write_text(
                'include = ["*.py"]\nformat = "json"\n', encoding="utf-8"
            )
            (root / "app.py").write_text("print('ok')\n", encoding="utf-8")
            (root / "notes.md").write_text("# notes\n", encoding="utf-8")
            out_file = base / "out.json"

            code, _ = self._run_cli(root, out_file)

            self.assertEqual(code, 0)
            parsed = json.loads(out_file.read_text(encoding="utf-8"))
            self.assertEqual([f["path"] for f in parsed["files"]], ["app.py"])

    def test_cli_flags_override_config_scalar_and_list(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            root = base / "proj"
            root.mkdir()
            (root / "ctxpack.toml").write_text(
                'include = ["*.py"]\nformat = "json"\n', encoding="utf-8"
            )
            (root / "app.py").write_text("print('ok')\n", encoding="utf-8")
            (root / "notes.md").write_text("# notes\n", encoding="utf-8")
            out_file = base / "out.md"

            code, _ = self._run_cli(root, out_file, "-f", "markdown", "-i", "*.md")

            self.assertEqual(code, 0)
            content = out_file.read_text(encoding="utf-8")
            self.assertIn("notes.md", content)
            self.assertNotIn("app.py", content)
            self.assertTrue(content.startswith("# Context:"))

    def test_no_skip_lockfiles_overrides_config_true(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            root = base / "proj"
            root.mkdir()
            (root / "ctxpack.toml").write_text(
                "skip-lockfiles = true\n", encoding="utf-8"
            )
            (root / "app.py").write_text("print('ok')\n", encoding="utf-8")
            (root / "package-lock.json").write_text("{}\n", encoding="utf-8")
            out_file = base / "out.md"

            code, _ = self._run_cli(root, out_file)
            self.assertEqual(code, 0)
            self.assertNotIn(
                "package-lock.json", out_file.read_text(encoding="utf-8")
            )

            code, _ = self._run_cli(root, out_file, "--no-skip-lockfiles")
            self.assertEqual(code, 0)
            self.assertIn("package-lock.json", out_file.read_text(encoding="utf-8"))

    def test_config_include_secrets_is_ignored_with_warning(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            root = base / "proj"
            root.mkdir()
            (root / "ctxpack.toml").write_text(
                "include-secrets = true\n", encoding="utf-8"
            )
            (root / ".env").write_text("API_KEY=<redacted>\n", encoding="utf-8")
            (root / "app.py").write_text("print('ok')\n", encoding="utf-8")
            out_file = base / "out.md"

            code, stderr_text = self._run_cli(root, out_file)

            self.assertEqual(code, 0)
            self.assertIn("include-secrets", stderr_text)
            self.assertIn("cannot be set in the config", stderr_text)
            content = out_file.read_text(encoding="utf-8")
            self.assertIn("app.py", content)
            self.assertNotIn("<redacted>", content)

    def test_config_unknown_key_warns_but_succeeds(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            root = base / "proj"
            root.mkdir()
            (root / "ctxpack.toml").write_text(
                'max-tokenz = 100\nformat = "xml"\n', encoding="utf-8"
            )
            (root / "app.py").write_text("print('ok')\n", encoding="utf-8")
            out_file = base / "out.xml"

            code, stderr_text = self._run_cli(root, out_file)

            self.assertEqual(code, 0)
            self.assertIn("unknown key 'max-tokenz'", stderr_text)
            self.assertIn("<file", out_file.read_text(encoding="utf-8"))

    def test_config_malformed_toml_returns_2(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            root = base / "proj"
            root.mkdir()
            (root / "ctxpack.toml").write_text(
                "max-tokens = [unclosed\n", encoding="utf-8"
            )
            (root / "app.py").write_text("print('ok')\n", encoding="utf-8")

            code, stderr_text = self._run_cli(root, base / "out.md")

            self.assertEqual(code, 2)
            self.assertIn("ctxpack.toml", stderr_text)

    def test_config_wrong_type_returns_2_naming_key(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            root = base / "proj"
            root.mkdir()
            (root / "ctxpack.toml").write_text(
                'max-tokens = "lots"\n', encoding="utf-8"
            )
            (root / "app.py").write_text("print('ok')\n", encoding="utf-8")

            code, stderr_text = self._run_cli(root, base / "out.md")

            self.assertEqual(code, 2)
            self.assertIn("'max-tokens'", stderr_text)

    def test_no_config_flag_ignores_config_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            root = base / "proj"
            root.mkdir()
            (root / "ctxpack.toml").write_text(
                'include = ["*.py"]\n', encoding="utf-8"
            )
            (root / "app.py").write_text("print('ok')\n", encoding="utf-8")
            (root / "notes.md").write_text("# notes\n", encoding="utf-8")
            out_file = base / "out.md"

            code, _ = self._run_cli(root, out_file, "--no-config")

            self.assertEqual(code, 0)
            content = out_file.read_text(encoding="utf-8")
            self.assertIn("app.py", content)
            self.assertIn("notes.md", content)

    def test_no_config_file_behaves_as_before(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            root = base / "proj"
            root.mkdir()
            (root / "app.py").write_text("print('ok')\n", encoding="utf-8")
            out_a = base / "a.md"
            out_b = base / "b.md"

            code_a, _ = self._run_cli(root, out_a)
            code_b, _ = self._run_cli(root, out_b, "--no-config")

            self.assertEqual((code_a, code_b), (0, 0))
            self.assertEqual(
                out_a.read_text(encoding="utf-8"),
                out_b.read_text(encoding="utf-8"),
            )
            self.assertEqual(load_config(root).values, {})

    def test_load_config_normalizes_keys(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "ctxpack.toml").write_text(
                'exclude = ["tests/**"]\n'
                "max-tokens = 50000\n"
                "line-numbers = true\n"
                "use-gitignore = false\n",
                encoding="utf-8",
            )

            config = load_config(root)

            self.assertEqual(
                config.values,
                {
                    "exclude": ("tests/**",),
                    "max_tokens": 50000,
                    "line_numbers": True,
                    "use_gitignore": False,
                },
            )
            self.assertEqual(config.warnings, [])


    # --- --changed mode (issue #4) ---

    def _git(self, root: Path, *args: str) -> None:
        subprocess.run(
            ["git", "-C", str(root), *args],
            check=True,
            capture_output=True,
        )

    def _make_repo(self, root: Path) -> None:
        root.mkdir(parents=True)
        self._git(root, "init", "--quiet")
        self._git(root, "config", "user.email", "test@example.com")
        self._git(root, "config", "user.name", "Test User")
        self._git(root, "config", "commit.gpgsign", "false")

    def _commit_all(self, root: Path) -> None:
        self._git(root, "add", "-A")
        self._git(root, "commit", "--quiet", "-m", "initial")

    def _changed_paths(self, base: Path, root: Path, *extra: str):
        """Run CLI --changed as JSON; return (exit code, paths, stderr)."""
        out_file = base / "out.json"
        err = io.StringIO()
        with patch("sys.stderr", err):
            code = main(
                [str(root), "-o", str(out_file), "-f", "json", "--changed", *extra]
            )
        paths = []
        if code == 0:
            parsed = json.loads(out_file.read_text(encoding="utf-8"))
            paths = [f["path"] for f in parsed["files"]]
        return code, paths, err.getvalue()

    @unittest.skipUnless(shutil.which("git"), "git not available")
    def test_changed_packs_staged_unstaged_untracked_not_clean(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            root = base / "repo"
            self._make_repo(root)
            for name in ("clean.py", "staged.py", "unstaged.py"):
                (root / name).write_text("x = 1\n", encoding="utf-8")
            self._commit_all(root)

            (root / "staged.py").write_text("x = 2\n", encoding="utf-8")
            self._git(root, "add", "staged.py")
            (root / "unstaged.py").write_text("x = 3\n", encoding="utf-8")
            (root / "untracked.py").write_text("x = 4\n", encoding="utf-8")

            code, paths, _ = self._changed_paths(base, root)

            self.assertEqual(code, 0)
            self.assertEqual(paths, ["staged.py", "unstaged.py", "untracked.py"])

    @unittest.skipUnless(shutil.which("git"), "git not available")
    def test_changed_skips_deleted_packs_renamed_and_spaces(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            root = base / "repo"
            self._make_repo(root)
            (root / "gone.py").write_text("x = 1\n", encoding="utf-8")
            (root / "old name.py").write_text("x = 2\n", encoding="utf-8")
            (root / "keep.py").write_text("x = 3\n", encoding="utf-8")
            self._commit_all(root)

            (root / "gone.py").unlink()
            self._git(root, "mv", "old name.py", "new name.py")
            (root / "keep.py").write_text("x = 33\n", encoding="utf-8")

            code, paths, _ = self._changed_paths(base, root)

            self.assertEqual(code, 0)
            self.assertEqual(paths, ["keep.py", "new name.py"])

    @unittest.skipUnless(shutil.which("git"), "git not available")
    def test_changed_renamed_file_packs_under_new_name_only(self) -> None:
        # Issue #55, rename side: a staged rename is reported under the
        # new name, the old name never appears, and the packed content
        # is the renamed file content.
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            root = base / "repo"
            self._make_repo(root)
            (root / "before.py").write_text("value = 'renamed'\n", encoding="utf-8")
            (root / "clean.py").write_text("x = 1\n", encoding="utf-8")
            self._commit_all(root)

            self._git(root, "mv", "before.py", "after.py")

            code, paths, _ = self._changed_paths(base, root)

            self.assertEqual(code, 0)
            self.assertEqual(paths, ["after.py"])
            self.assertNotIn("before.py", paths)
            packed = json.loads((base / "out.json").read_text(encoding="utf-8"))
            self.assertIn("renamed", packed["files"][0]["content"])

    @unittest.skipUnless(shutil.which("git"), "git not available")
    def test_changed_rename_into_subdirectory_packs_new_path(self) -> None:
        # Issue #55, rename side: moving a file into a subdirectory
        # packs it under the new nested path only.
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            root = base / "repo"
            self._make_repo(root)
            (root / "module.py").write_text("x = 1\n", encoding="utf-8")
            self._commit_all(root)

            (root / "pkg").mkdir()
            self._git(root, "mv", "module.py", "pkg/module.py")

            code, paths, _ = self._changed_paths(base, root)

            self.assertEqual(code, 0)
            self.assertEqual(paths, ["pkg/module.py"])

    @unittest.skipUnless(shutil.which("git"), "git not available")
    def test_changed_renamed_and_modified_file_packs_new_name(self) -> None:
        # Issue #55, rename side: editing a file after staging its
        # rename (porcelain status RM) still packs the new name once,
        # with the modified content.
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            root = base / "repo"
            self._make_repo(root)
            (root / "draft.py").write_text("x = 1\n", encoding="utf-8")
            self._commit_all(root)

            self._git(root, "mv", "draft.py", "final.py")
            (root / "final.py").write_text("x = 2\n", encoding="utf-8")

            code, paths, _ = self._changed_paths(base, root)

            self.assertEqual(code, 0)
            self.assertEqual(paths, ["final.py"])
            packed = json.loads((base / "out.json").read_text(encoding="utf-8"))
            self.assertIn("x = 2", packed["files"][0]["content"])

    @unittest.skipUnless(shutil.which("git"), "git not available")
    def test_changed_staged_delete_is_skipped(self) -> None:
        # Issue #55, delete side (maintainer half of the pairing): a
        # staged deletion (git rm, porcelain status D in the index)
        # never packs, while a modified sibling still does.
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            root = base / "repo"
            self._make_repo(root)
            (root / "removed.py").write_text("x = 1\n", encoding="utf-8")
            (root / "edited.py").write_text("x = 2\n", encoding="utf-8")
            self._commit_all(root)

            self._git(root, "rm", "--quiet", "removed.py")
            (root / "edited.py").write_text("x = 22\n", encoding="utf-8")

            code, paths, _ = self._changed_paths(base, root)

            self.assertEqual(code, 0)
            self.assertEqual(paths, ["edited.py"])
            self.assertNotIn("removed.py", paths)

    @unittest.skipUnless(shutil.which("git"), "git not available")
    def test_changed_delete_only_packs_empty_and_exits_zero(self) -> None:
        # Issue #55, delete side: when the only change is a deletion,
        # --changed packs nothing and still exits 0.
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            root = base / "repo"
            self._make_repo(root)
            (root / "only.py").write_text("x = 1\n", encoding="utf-8")
            (root / "clean.py").write_text("x = 2\n", encoding="utf-8")
            self._commit_all(root)

            (root / "only.py").unlink()

            code, paths, _ = self._changed_paths(base, root)

            self.assertEqual(code, 0)
            self.assertEqual(paths, [])

    @unittest.skipUnless(shutil.which("git"), "git not available")
    def test_changed_deleted_then_recreated_packs_new_content(self) -> None:
        # Issue #55, delete side: deleting a tracked file and then
        # recreating it at the same path packs it once, with the new
        # content, instead of treating it as deleted.
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            root = base / "repo"
            self._make_repo(root)
            (root / "pkg").mkdir()
            (root / "pkg" / "module.py").write_text("x = 1\n", encoding="utf-8")
            self._commit_all(root)

            (root / "pkg" / "module.py").unlink()
            (root / "pkg" / "module.py").write_text("x = 2\n", encoding="utf-8")

            code, paths, _ = self._changed_paths(base, root)

            self.assertEqual(code, 0)
            self.assertEqual(paths, ["pkg/module.py"])
            packed = json.loads((base / "out.json").read_text(encoding="utf-8"))
            self.assertIn("x = 2", packed["files"][0]["content"])

    @unittest.skipUnless(shutil.which("git"), "git not available")
    def test_changed_untracked_directory_and_gitignored_excluded(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            root = base / "repo"
            self._make_repo(root)
            (root / ".gitignore").write_text("*.log\n", encoding="utf-8")
            (root / "app.py").write_text("x = 1\n", encoding="utf-8")
            self._commit_all(root)

            new_dir = root / "newpkg"
            new_dir.mkdir()
            (new_dir / "a.py").write_text("a = 1\n", encoding="utf-8")
            (new_dir / "b.py").write_text("b = 2\n", encoding="utf-8")
            (root / "debug.log").write_text("noise\n", encoding="utf-8")

            code, paths, _ = self._changed_paths(base, root)

            self.assertEqual(code, 0)
            self.assertEqual(paths, ["newpkg/a.py", "newpkg/b.py"])

    @unittest.skipUnless(shutil.which("git"), "git not available")
    def test_changed_modified_env_still_secret_safe(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            root = base / "repo"
            self._make_repo(root)
            (root / ".env").write_text("API_KEY=old\n", encoding="utf-8")
            (root / "app.py").write_text("x = 1\n", encoding="utf-8")
            self._git(root, "add", "-f", ".env", "app.py")
            self._git(root, "commit", "--quiet", "-m", "initial")

            (root / ".env").write_text("API_KEY=new-secret\n", encoding="utf-8")
            (root / "app.py").write_text("x = 2\n", encoding="utf-8")

            code, paths, _ = self._changed_paths(base, root)
            self.assertEqual(code, 0)
            self.assertEqual(paths, ["app.py"])

            code, paths, _ = self._changed_paths(
                base, root, "--include-secrets"
            )
            self.assertEqual(code, 0)
            self.assertEqual(paths, [".env", "app.py"])

    @unittest.skipUnless(shutil.which("git"), "git not available")
    def test_changed_subdirectory_only_packs_changes_under_it(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            root = base / "repo"
            self._make_repo(root)
            (root / "top.py").write_text("x = 1\n", encoding="utf-8")
            sub = root / "sub"
            sub.mkdir()
            (sub / "inner.py").write_text("y = 1\n", encoding="utf-8")
            self._commit_all(root)

            (root / "top.py").write_text("x = 2\n", encoding="utf-8")
            (sub / "inner.py").write_text("y = 2\n", encoding="utf-8")
            (sub / "fresh.py").write_text("z = 1\n", encoding="utf-8")

            code, paths, _ = self._changed_paths(base, sub)

            self.assertEqual(code, 0)
            self.assertEqual(paths, ["fresh.py", "inner.py"])

    @unittest.skipUnless(shutil.which("git"), "git not available")
    def test_changed_clean_repo_packs_empty_exit_0(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            root = base / "repo"
            self._make_repo(root)
            (root / "app.py").write_text("x = 1\n", encoding="utf-8")
            self._commit_all(root)

            code, paths, stderr_text = self._changed_paths(base, root)

            self.assertEqual(code, 0)
            self.assertEqual(paths, [])
            self.assertIn("no changed files", stderr_text)

    

    def test_changed_non_repo_directory_returns_2(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            root = base / "plain"
            root.mkdir()
            (root / "app.py").write_text("x = 1\n", encoding="utf-8")

            code, paths, stderr_text = self._changed_paths(base, root)

            self.assertEqual(code, 2)
            self.assertEqual(paths, [])
            self.assertIn("git repository", stderr_text)

    def test_config_changed_key_is_ignored_with_warning(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            root = base / "proj"
            root.mkdir()
            (root / "ctxpack.toml").write_text(
                "changed = true\n", encoding="utf-8"
            )
            (root / "app.py").write_text("print('ok')\n", encoding="utf-8")
            out_file = base / "out.md"

            code, stderr_text = self._run_cli(root, out_file)

            self.assertEqual(code, 0)
            self.assertIn("'changed' cannot be set in the config", stderr_text)
            self.assertIn("app.py", out_file.read_text(encoding="utf-8"))

    # --- --task relevance ranking (issue #5) ---

    def test_task_relevant_file_survives_budget(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "aaa.py").write_text("a" * 40, encoding="utf-8")  # ~10 tokens
            (root / "login.py").write_text(
                "login " + "x" * 34, encoding="utf-8"
            )  # ~10 tokens

            # Alphabetically aaa.py would eat the whole budget and
            # login.py would be dropped; ranked, login.py wins.
            result = pack_directory(
                root, PackOptions(task="fix the login bug", max_tokens=10)
            )
            self.assertEqual([f.path for f in result.files], ["login.py"])
            self.assertEqual(result.skipped_budget, 1)
            self.assertEqual(result.skipped_budget_files, ["aaa.py"])

    def test_task_path_beats_content_and_splits_camel_case(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "notes.py").write_text("login " * 5, encoding="utf-8")
            (root / "LoginForm.tsx").write_text("x = 1\n", encoding="utf-8")
            (root / "auth").mkdir()
            (root / "auth" / "helpers.py").write_text("y = 2\n", encoding="utf-8")

            result = pack_directory(root, PackOptions(task="login auth"))
            # Filename stem (LoginForm -> login + form) first, then the
            # auth/ directory match, then content-only matches.
            self.assertEqual(
                [f.path for f in result.files],
                ["LoginForm.tsx", "auth/helpers.py", "notes.py"],
            )

    def test_task_content_occurrences_are_capped(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "huge.py").write_text("login " * 100, encoding="utf-8")
            (root / "small.py").write_text("login " * 5, encoding="utf-8")

            result = pack_directory(root, PackOptions(task="login"))
            # Both hit the per-keyword content cap, so the tie breaks on
            # smaller size instead of huge.py dominating by volume.
            self.assertEqual(
                [f.path for f in result.files], ["small.py", "huge.py"]
            )

    def test_task_deterministic_ties(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "b.py").write_text("x" * 40, encoding="utf-8")
            (root / "a.py").write_text("x" * 40, encoding="utf-8")
            (root / "c.py").write_text("x" * 8, encoding="utf-8")

            result = pack_directory(root, PackOptions(task="login"))
            # No matches: smaller tokens first, then path alphabetical.
            self.assertEqual(
                [f.path for f in result.files], ["c.py", "a.py", "b.py"]
            )

    def test_task_budget_skips_and_continues_to_smaller(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "login_a.py").write_text("x" * 40, encoding="utf-8")
            (root / "login_b.py").write_text("x" * 400, encoding="utf-8")
            (root / "zzz.py").write_text("x" * 40, encoding="utf-8")

            result = pack_directory(
                root, PackOptions(task="login", max_tokens=20)
            )
            self.assertEqual(
                [f.path for f in result.files], ["login_a.py", "zzz.py"]
            )
            self.assertEqual(result.skipped_budget_files, ["login_b.py"])

    def test_task_stopword_only_is_an_error(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "app.py").write_text("x = 1\n", encoding="utf-8")

            with self.assertRaises(TaskError):
                pack_directory(root, PackOptions(task="fix the bug"))

            code, stderr_text = self._run_cli(
                root, root / "out.md", "--task", "fix the bug"
            )
            self.assertEqual(code, 2)
            self.assertIn("no usable keywords", stderr_text)

    def test_no_task_output_unchanged(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "zzz_login.py").write_text("login\n", encoding="utf-8")
            (root / "aaa.py").write_text("a" * 40, encoding="utf-8")

            plain = pack_directory(root, PackOptions(max_tokens=10))
            explicit_none = pack_directory(
                root, PackOptions(max_tokens=10, task=None)
            )
            self.assertEqual([f.path for f in plain.files], ["aaa.py"])
            self.assertEqual(plain.skipped_budget_files, ["zzz_login.py"])
            self.assertEqual(
                plain.format("markdown"), explicit_none.format("markdown")
            )

    def test_task_secret_file_stays_excluded(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / ".env").write_text("LOGIN_SECRET=hidden\n", encoding="utf-8")
            (root / "login.py").write_text("login\n", encoding="utf-8")

            result = pack_directory(root, PackOptions(task="login secret"))
            self.assertEqual([f.path for f in result.files], ["login.py"])
            self.assertEqual(result.skipped_secrets, 1)
            self.assertNotIn(".env", result.skipped_budget_files)

    def test_task_stats_and_json_name_skipped_files(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            root = base / "proj"
            root.mkdir()
            (root / "aaa.py").write_text("a" * 40, encoding="utf-8")
            (root / "login.py").write_text("login " + "x" * 34, encoding="utf-8")
            out_file = base / "out.json"

            code, stderr_text = self._run_cli(
                root,
                out_file,
                "-f",
                "json",
                "--task",
                "fix the login bug",
                "--max-tokens",
                "10",
                "--stats",
            )

            self.assertEqual(code, 0)
            self.assertIn("skipped over budget", stderr_text)
            self.assertIn("aaa.py", stderr_text)
            parsed = json.loads(out_file.read_text(encoding="utf-8"))
            self.assertEqual(
                parsed["summary"]["skipped_budget_files"], ["aaa.py"]
            )
            self.assertEqual(
                [f["path"] for f in parsed["files"]], ["login.py"]
            )

    def test_config_task_key_is_ignored_with_warning(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            root = base / "proj"
            root.mkdir()
            (root / "ctxpack.toml").write_text(
                'task = "login"\n', encoding="utf-8"
            )
            (root / "aaa.py").write_text("a" * 40, encoding="utf-8")
            (root / "login.py").write_text("login\n", encoding="utf-8")
            out_file = base / "out.md"

            code, stderr_text = self._run_cli(
                root, out_file, "--max-tokens", "10"
            )

            self.assertEqual(code, 0)
            self.assertIn("'task' cannot be set in the config", stderr_text)
            # Config task ignored: walk order, aaa.py eats the budget.
            content = out_file.read_text(encoding="utf-8")
            self.assertIn("aaa.py", content)
            self.assertNotIn("### `login.py`", content)

    @unittest.skipUnless(shutil.which("git"), "git not available")
    def test_changed_and_task_compose(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            root = base / "repo"
            self._make_repo(root)
            (root / "aaa.py").write_text("x = 1\n", encoding="utf-8")
            (root / "login.py").write_text("x = 1\n", encoding="utf-8")
            (root / "clean_login.py").write_text("x = 1\n", encoding="utf-8")
            self._commit_all(root)

            (root / "aaa.py").write_text("x = 2\n", encoding="utf-8")
            (root / "login.py").write_text("x = 2\n", encoding="utf-8")

            code, paths, _ = self._changed_paths(
                base, root, "--task", "fix the login bug"
            )

            self.assertEqual(code, 0)
            # Only changed files, ranked: login.py before aaa.py, and
            # the clean login file stays out.
            self.assertEqual(paths, ["login.py", "aaa.py"])


    @unittest.skipUnless(shutil.which("git"), "git not available")
    def test_changed_empty_repo_packs_empty_exit_0(self) -> None:
        # Issue #62: a freshly initialised repo with no commits and no
        # files is not an error for --changed; it packs an empty bundle
        # and exits 0, like a clean repo.
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            root = base / "repo"
            self._make_repo(root)

            code, paths, stderr_text = self._changed_paths(base, root)

            self.assertEqual(code, 0)
            self.assertEqual(paths, [])
            self.assertIn("no changed files", stderr_text)
            packed = json.loads((base / "out.json").read_text(encoding="utf-8"))
            self.assertEqual(packed["summary"]["files"], 0)
            self.assertEqual(packed["files"], [])


if __name__ == "__main__":
    unittest.main()
