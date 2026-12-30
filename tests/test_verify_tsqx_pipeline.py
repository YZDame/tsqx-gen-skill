"""Dependency-free tests for the upstream TSQX v2.0.0 -> [tsqx_theme.py] -> Asymptote verifier.

External compilers are stubbed so that failure paths are deterministic.
The real toolchain remains a separate smoke-test concern.
"""

from __future__ import annotations

import importlib.util
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "verify_tsqx_pipeline.py"
SPEC = importlib.util.spec_from_file_location("tsqx_verifier", SCRIPT)
assert SPEC is not None and SPEC.loader is not None
verifier = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(verifier)


class VerifyPipelineTests(unittest.TestCase):
    def test_select_backend_accepts_upstream_v2(self):
        with patch.object(
            subprocess,
            "run",
            return_value=subprocess.CompletedProcess(
                ["tsqx", "-t"], 0, "pair D = projection(B, C)*A;\n", ""
            ),
        ) as mock_run:
            self.assertEqual(verifier.select_backend(["tsqx"]), ["tsqx"])
            self.assertEqual(mock_run.call_args.args[0], ["tsqx", "-t"])

    def test_select_backend_rejects_v1_and_legacy_flags(self):
        with patch.object(
            subprocess,
            "run",
            return_value=subprocess.CompletedProcess(
                ["tsqx", "-t"], 0, "pair D = foot(A, B, C);\n", ""
            ),
        ):
            with self.assertRaises(ValueError):
                verifier.select_backend(["tsqx"])
        for bad in ("--v1", "--v2"):
            with self.assertRaises(ValueError):
                verifier.select_backend(["tsqx", bad])

    def test_cli_rejects_removed_v1_and_v2_flags(self):
        for bad in ("--v1", "--v2"):
            with patch.object(sys, "argv", ["verify_tsqx_pipeline.py", bad, "a.tsqx"]):
                with self.assertRaises(SystemExit) as ctx:
                    verifier.main()
                self.assertEqual(ctx.exception.code, 2)

    def run_case(
        self,
        *,
        asy_pdf: bytes | None = b"%PDF-1.4\nexample",
        tsqx_text: str = "pair A = (0,0);\n",
        existing: bytes | None = None,
        extra_argv: list[str] | None = None,
        theme_stdout: str | None = None,
        theme_rc: int = 0,
        env_patch: dict[str, str] | None = None,
    ):
        with tempfile.TemporaryDirectory() as temp:
            directory = Path(temp)
            source = directory / "example.tsqx"
            source.write_text("A = dir 110\n", encoding="utf-8")
            destination = directory / "out"
            destination.mkdir()
            final_pdf = destination / "example.pdf"
            if existing is not None:
                final_pdf.write_bytes(existing)
            observed_commands = []
            piped_commands = []

            def fake_run(cmd, stdin_path=None):
                observed_commands.append(cmd)
                if cmd[0] == "python3":
                    self.assertEqual(cmd[:3], ["python3", "-m", "tsqx"])
                    self.assertEqual(stdin_path, source)
                    return subprocess.CompletedProcess(cmd, 0, tsqx_text, "")
                if cmd[0] == "asy":
                    self.assertIn("-f", cmd)
                    if asy_pdf is not None:
                        pdf_base = Path(cmd[cmd.index("-o") + 1])
                        pdf_base.with_suffix(".pdf").write_bytes(asy_pdf)
                    return subprocess.CompletedProcess(cmd, 0, "", "")
                self.fail(f"Unexpected executable: {cmd}")

            def fake_pipe(cmd, input_text):
                piped_commands.append((cmd, input_text))
                out = input_text if theme_stdout is None else theme_stdout
                return subprocess.CompletedProcess(cmd, theme_rc, out, "theme err" if theme_rc else "")

            argv = [
                "verify_tsqx_pipeline.py",
                str(source),
                "--output-dir",
                str(destination),
                "--tsqx-cmd",
                "python3 -m tsqx",
                "--pre",
                *(extra_argv or []),
            ]
            clean_env = dict(os.environ)
            clean_env.pop("TSQX_THEME_SCRIPT", None)
            if env_patch:
                clean_env.update(env_patch)
            with (
                patch.dict(os.environ, clean_env, clear=True),
                patch.object(sys, "argv", argv),
                patch.object(verifier, "select_backend", return_value=["python3", "-m", "tsqx"]),
                patch.object(verifier, "run", side_effect=fake_run),
                patch.object(verifier, "run_pipe", side_effect=fake_pipe),
                patch.object(verifier.shutil, "which", return_value="/fake/executable"),
            ):
                status = verifier.main()

            result_pdf = final_pdf.read_bytes() if final_pdf.exists() else None
            result_asy = (
                (destination / "example.asy").read_text(encoding="utf-8")
                if (destination / "example.asy").exists()
                else None
            )
            self.assertEqual(list(destination.glob(".example-verify-*")), [])
            return status, result_pdf, result_asy, observed_commands, piped_commands

    def test_success_with_quoted_command_components(self):
        status, pdf, asy, cmds, piped = self.run_case(extra_argv=["--theme", "none"])
        self.assertEqual(status, 0)
        self.assertTrue(pdf.startswith(b"%PDF-"))
        self.assertIn("pair A", asy)
        self.assertIn("-p", cmds[0])
        self.assertEqual(piped, [])

    def test_theme_script_pipes_from_asy_and_propagates_errors(self):
        with tempfile.TemporaryDirectory() as temp:
            script = Path(temp) / "tsqx_theme.py"
            script.write_text("#!/usr/bin/env python3\n", encoding="utf-8")
            themed = "// --- Begin inlined ldgeo.asy (theme: latte) ---\npair A = (0,0);\n// --- End inlined ldgeo.asy ---\n"
            status, pdf, asy, cmds, piped = self.run_case(
                extra_argv=["--theme", "latte", "--theme-script", str(script)],
                theme_stdout=themed,
            )
            self.assertEqual(status, 0)
            self.assertTrue(pdf.startswith(b"%PDF-"))
            self.assertEqual(asy, themed)
            self.assertEqual(len(piped), 1)
            self.assertIn("--from-asy", piped[0][0])
            self.assertIn("latte", piped[0][0])
            self.assertIn("-p", cmds[0])

            # Env var fallback
            status_env, _, _, _, piped_env = self.run_case(
                extra_argv=["--theme", "okabe-ito"],
                theme_stdout=themed,
                env_patch={"TSQX_THEME_SCRIPT": str(script)},
            )
            self.assertEqual(status_env, 0)
            self.assertEqual(len(piped_env), 1)

            # Theme script failure stops before asy
            status_err, _, asy_err, cmds_err, _ = self.run_case(
                extra_argv=["--theme", "okabe-ito", "--theme-script", str(script)],
                theme_rc=2,
            )
            self.assertEqual(status_err, 2)
            self.assertIsNone(asy_err)
            self.assertEqual(len(cmds_err), 1)

    def test_explicit_theme_missing_script_errors(self):
        status, pdf, asy, _, _ = self.run_case(extra_argv=["--theme", "okabe-ito"])
        self.assertEqual(status, 1)
        self.assertIsNone(pdf)
        self.assertIsNone(asy)

    def test_missing_pdf_does_not_replace_previous_output(self):
        status, pdf, asy, _, _ = self.run_case(asy_pdf=None, existing=b"old PDF")
        self.assertEqual(status, 1)
        self.assertEqual(pdf, b"old PDF")
        self.assertIsNone(asy)

    def test_empty_asy_is_failure(self):
        status, pdf, asy, cmds, _ = self.run_case(tsqx_text="", existing=b"old PDF")
        self.assertEqual(status, 1)
        self.assertEqual(pdf, b"old PDF")
        self.assertIsNone(asy)
        self.assertEqual(len(cmds), 1)

    def test_pdf_must_have_valid_header(self):
        status, pdf, asy, _, _ = self.run_case(asy_pdf=b"not a PDF")
        self.assertEqual(status, 1)
        self.assertIsNone(pdf)
        self.assertIsNone(asy)

    def test_ancestor_discovery_and_cache_key_differ_by_asy(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            script = root / "book" / "scripts" / "tsqx_theme.py"
            script.parent.mkdir(parents=True)
            script.write_text("#!/usr/bin/env python3\n", encoding="utf-8")
            nested = root / "book" / "examples" / "figures" / "x.tsqx"
            nested.parent.mkdir(parents=True)
            nested.write_text("A = dir 90\n", encoding="utf-8")
            with patch.dict(os.environ, {}, clear=True):
                self.assertEqual(verifier.resolve_theme_script(None, nested), script.resolve())

        k1 = verifier._asy_cache_key("theme A\npair P=(0,0);", ["asy"])
        k2 = verifier._asy_cache_key("theme B\npair P=(0,0);", ["asy"])
        self.assertNotEqual(k1, k2)
        self.assertEqual(k1, verifier._asy_cache_key("theme A\npair P=(0,0);", ["asy"]))

    def test_batch_parallel_execution(self):
        with tempfile.TemporaryDirectory() as temp:
            directory = Path(temp)
            f1 = directory / "a.tsqx"
            f2 = directory / "b.tsqx"
            f1.write_text("A = dir 90\n", encoding="utf-8")
            f2.write_text("B = dir 180\n", encoding="utf-8")
            out = directory / "out"

            def fake_run(cmd, stdin_path=None):
                if cmd[0] == "python3":
                    assert stdin_path is not None
                    return subprocess.CompletedProcess(cmd, 0, f"// {stdin_path.name}\n", "")
                if cmd[0] == "asy":
                    pdf_base = Path(cmd[cmd.index("-o") + 1])
                    pdf_base.with_suffix(".pdf").write_bytes(b"%PDF-1.4\nok")
                    return subprocess.CompletedProcess(cmd, 0, "", "")
                self.fail(f"Unexpected cmd: {cmd}")

            argv = [
                "verify_tsqx_pipeline.py",
                str(f1),
                str(f2),
                "--theme",
                "none",
                "--output-dir",
                str(out),
                "-j",
                "2",
            ]
            with (
                patch.object(sys, "argv", argv),
                patch.object(verifier, "select_backend", return_value=["python3", "-m", "tsqx"]),
                patch.object(verifier, "run", side_effect=fake_run),
                patch.object(verifier.shutil, "which", return_value="/fake/executable"),
            ):
                status = verifier.main()
            self.assertEqual(status, 0)
            self.assertTrue((out / "a.pdf").is_file())
            self.assertTrue((out / "b.pdf").is_file())


if __name__ == "__main__":
    unittest.main()
