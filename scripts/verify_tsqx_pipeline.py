#!/usr/bin/env python3
"""
Compile one or more TSQX files through the local tsqx -> asy pipeline.

Supports grammar detection, project-aware CLI invocation,
parallel batch verification (-j/--jobs), and SHA256 content-hash caching.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import shlex
import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory

DEFAULT_TSQX_CMD = "python3 -m tsqx"


def run(cmd: list[str], stdin_path: Path | None = None) -> subprocess.CompletedProcess[str]:
    if stdin_path is None:
        return subprocess.run(cmd, text=True, capture_output=True, check=False)
    with stdin_path.open("r", encoding="utf-8") as fh:
        return subprocess.run(cmd, stdin=fh, text=True, capture_output=True, check=False)


_ORIGINAL_RUN = run


def select_backend(cmd: list[str], grammar: str | None) -> tuple[list[str], bool]:
    """Select once per batch. Only the Book CLI needs a filename for project settings."""
    flags = {arg[2:] for arg in cmd if arg in ("--v1", "--v2")}
    if grammar:
        flags.add(grammar)
    if len(flags) > 1:
        raise ValueError("Conflicting TSQX versions")
    version = next(iter(flags), "v2")
    base = [arg for arg in cmd if arg not in ("--v1", "--v2")]
    if not base:
        raise ValueError("Missing TSQX executable")
    help_result = run([*base, "--help"])
    if help_result.returncode:
        raise ValueError(help_result.stderr.strip() or "Cannot inspect TSQX command")
    if "--v2" in help_result.stdout:
        return (base + ["--v2"] if version == "v2" else base), True

    # Stock v1 has no --version. Check actual emitted geometry before touching user files.
    probe = subprocess.run(base, input="D = foot A B C\n", text=True, capture_output=True)
    expected = "projection(B, C)*A" if version == "v2" else "foot(A, B, C)"
    if probe.returncode or f"pair D = {expected};" not in probe.stdout.splitlines():
        raise ValueError(f"Cannot confirm {version} grammar with this TSQX command. "
                         "Choose upstream 2.0.0 for v2 or tsqx-book for either grammar.")
    return base, False


def _cache_dir() -> Path:
    xdg = os.environ.get("XDG_CACHE_HOME")
    base = Path(xdg) if xdg else Path.home() / ".cache"
    return base / "tsqx-gen-verify"


def _asy_cache_key(asy_text: str, asy_cmd: list[str]) -> str:
    h = hashlib.sha256()
    h.update(b"v1\0")
    h.update("\0".join(asy_cmd).encode("utf-8"))
    h.update(b"\0")
    h.update(asy_text.encode("utf-8"))
    return h.hexdigest()


def _verify_one(
    input_path: Path,
    *,
    output_dir: Path | None,
    tsqx_cmd: list[str],
    pass_filename: bool,
    asy_cmd: list[str],
    no_pdf: bool,
    pre: bool,
    use_cache: bool,
) -> tuple[int, list[str], list[str]]:
    stdout_lines: list[str] = []
    stderr_lines: list[str] = []

    resolved_input = input_path.expanduser().resolve()
    if not resolved_input.exists():
        return 1, [], [f"[ERROR] Input not found: {resolved_input}"]

    target_dir = (
        output_dir
        if output_dir is not None
        else resolved_input.parent
    )
    target_dir.mkdir(parents=True, exist_ok=True)
    out_asy = target_dir / f"{resolved_input.stem}.asy"
    out_pdf = target_dir / f"{resolved_input.stem}.pdf"

    allow_cache = run is _ORIGINAL_RUN
    with TemporaryDirectory(prefix=f".{resolved_input.stem}-verify-", dir=target_dir) as workdir:
        staging = Path(workdir)
        staged_asy = staging / f"{resolved_input.stem}.asy"
        staged_pdf = staging / f"{resolved_input.stem}.pdf"

        tsqx_full = [*tsqx_cmd]
        if pre:
            tsqx_full.append("-p")
        if pass_filename:
            tsqx_full.append(str(resolved_input))
        tsqx_result = run(tsqx_full, stdin_path=None if pass_filename else resolved_input)
        if tsqx_result.returncode != 0:
            stderr_lines.append("[ERROR] tsqx step failed")
            if tsqx_result.stderr.strip():
                stderr_lines.append(tsqx_result.stderr.strip())
            return tsqx_result.returncode, [], stderr_lines
        asy_stdout = tsqx_result.stdout

        if not asy_stdout.strip():
            return 1, [], ["[ERROR] tsqx reported success but generated empty ASY"]
        staged_asy.write_text(asy_stdout, encoding="utf-8")

        if not no_pdf:
            cache_hit = False
            cache_file: Path | None = None
            if use_cache and allow_cache:
                cache_root = _cache_dir()
                cache_file = cache_root / f"{_asy_cache_key(asy_stdout, asy_cmd)}.pdf"
                if cache_file.is_file() and cache_file.stat().st_size > 0:
                    with cache_file.open("rb") as fh:
                        if fh.read(5) == b"%PDF-":
                            shutil.copy2(cache_file, staged_pdf)
                            cache_hit = True

            if not cache_hit:
                asy_full = [
                    *asy_cmd,
                    "-f",
                    "pdf",
                    "-o",
                    str(staged_pdf.with_suffix("")),
                    str(staged_asy),
                ]
                asy_result = run(asy_full)
                if asy_result.returncode != 0:
                    stderr_lines.append("[ERROR] asy step failed")
                    if asy_result.stderr.strip():
                        stderr_lines.append(asy_result.stderr.strip())
                    return asy_result.returncode, [], stderr_lines
                if not staged_pdf.is_file() or staged_pdf.stat().st_size == 0:
                    return 1, [], ["[ERROR] asy reported success but did not produce a nonempty PDF"]
                with staged_pdf.open("rb") as stream:
                    if stream.read(5) != b"%PDF-":
                        return 1, [], ["[ERROR] generated file is not a PDF"]
                if cache_file is not None:
                    try:
                        cache_file.parent.mkdir(parents=True, exist_ok=True)
                        tmp_cache = cache_file.with_suffix(".pdf.tmp")
                        shutil.copy2(staged_pdf, tmp_cache)
                        tmp_cache.replace(cache_file)
                    except OSError:
                        pass

        staged_asy.replace(out_asy)
        stdout_lines.append(f"[OK] Generated ASY: {out_asy}")
        if not no_pdf:
            staged_pdf.replace(out_pdf)
            stdout_lines.append(f"[OK] Generated PDF: {out_pdf}")
    return 0, stdout_lines, stderr_lines


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify TSQX files with local tools.")
    parser.add_argument("inputs", nargs="+", help="Path(s) to .tsqx file(s)")
    parser.add_argument("--tsqx-cmd", default=DEFAULT_TSQX_CMD, help="Command used to run tsqx")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--v1", dest="grammar", action="store_const", const="v1", help="Verify legacy sources")
    mode.add_argument("--v2", dest="grammar", action="store_const", const="v2", help="Verify TSQX 2 (default)")
    parser.add_argument("--asy-cmd", default="asy", help="Command used to run Asymptote")
    parser.add_argument(
        "--output-dir",
        help="Directory for generated .asy/.pdf files; defaults to each input file directory",
    )
    parser.add_argument("--no-pdf", action="store_true", help="Stop after generating .asy")
    parser.add_argument("--pre", action="store_true", help="Include preamble for ASY-only output (automatic for PDF)")
    parser.add_argument(
        "-j",
        "--jobs",
        type=int,
        default=0,
        help="Parallel worker count for multiple inputs (default: min(cpu_count, len(inputs)))",
    )
    parser.add_argument("--no-cache", action="store_true", help="Disable SHA256 PDF cache")
    args = parser.parse_args()

    output_dir = Path(args.output_dir).expanduser().resolve() if args.output_dir else None

    try:
        tsqx_cmd = shlex.split(args.tsqx_cmd)
        asy_cmd = shlex.split(args.asy_cmd)
    except ValueError as error:
        print(f"[ERROR] Invalid command argument: {error}", file=sys.stderr)
        return 1

    if not tsqx_cmd or shutil.which(tsqx_cmd[0]) is None:
        print(f"[ERROR] tsqx command not found: {args.tsqx_cmd}", file=sys.stderr)
        return 1
    if not args.no_pdf and (not asy_cmd or shutil.which(asy_cmd[0]) is None):
        print(f"[ERROR] asy command not found: {args.asy_cmd}", file=sys.stderr)
        return 1

    try:
        tsqx_cmd, pass_filename = select_backend(tsqx_cmd, args.grammar)
    except (ValueError, OSError) as error:
        print(f"[ERROR] {error}", file=sys.stderr)
        return 1

    input_paths = [Path(raw) for raw in args.inputs]
    workers = args.jobs if args.jobs > 0 else min(os.cpu_count() or 2, len(input_paths))
    workers = max(1, workers)
    use_cache = not args.no_cache

    def run_task(path: Path) -> tuple[int, list[str], list[str]]:
        return _verify_one(
            path,
            output_dir=output_dir,
            tsqx_cmd=tsqx_cmd,
            pass_filename=pass_filename,
            asy_cmd=asy_cmd,
            no_pdf=args.no_pdf,
            pre=args.pre or not args.no_pdf,
            use_cache=use_cache,
        )

    if len(input_paths) == 1 or workers == 1:
        results = [run_task(path) for path in input_paths]
    else:
        with ThreadPoolExecutor(max_workers=workers) as pool:
            results = list(pool.map(run_task, input_paths))

    exit_code = 0
    for code, out_lines, err_lines in results:
        for line in out_lines:
            print(line)
        for line in err_lines:
            print(line, file=sys.stderr)
        if code != 0 and exit_code == 0:
            exit_code = code
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
