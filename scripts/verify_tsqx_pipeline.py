#!/usr/bin/env python3
"""
Compile one or more TSQX files through the upstream TSQX v2.0.0 -> asy pipeline.

Optionally pipes raw `.asy` through `book/scripts/tsqx_theme.py --from-asy`
before running Asymptote, with parallel batch verification (-j/--jobs) and
SHA256 content-hash PDF caching.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import re
import shlex
import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory

DEFAULT_TSQX_CMD = "python3 -m tsqx"
DEFAULT_THEME = "auto"

PRIMARY_THEMES = ("okabe-ito", "latte", "tol-muted", "matlab", "colormath")
COMPAT_THEMES = ("okabe-ito-v1", "classic", "print", "flexoki", "slides", "evan")
VALID_THEMES = ("auto", "none", *PRIMARY_THEMES, *COMPAT_THEMES)

_LDGEO_ASY_FEATURE_RE = re.compile(
    r"(?<![.\w])(?:"
    r"given|aux|aux2|key|accent|circ|circ2|mark|fill1|fill2|fillkey|"
    r"maintri|incirc|related|claim|"
    r"otherPt|other|perpPt|paraPt|bisectorPt|extBisectorPt|tangentPt|tangentPtR|"
    r"rightanglemark|anglemark|pathtick|radicalAxis|"
    r"check_perp|check_parallel|check_collinear|check_cyclic|check_on_circle|check_equal_dist"
    r")\b"
)
_ASY_STRIP_RE = re.compile(
    r'"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\'|/\*[\s\S]*?\*/|//[^\n]*'
)


def run(
    cmd: list[str], stdin_path: Path | None = None
) -> subprocess.CompletedProcess[str]:
    if stdin_path is None:
        return subprocess.run(
            cmd, text=True, encoding="utf-8", capture_output=True, check=False
        )
    with stdin_path.open("r", encoding="utf-8") as fh:
        return subprocess.run(
            cmd, stdin=fh, text=True, encoding="utf-8", capture_output=True, check=False
        )


def run_pipe(cmd: list[str], input_text: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        cmd,
        input=input_text,
        text=True,
        encoding="utf-8",
        capture_output=True,
        check=False,
    )


_ORIGINAL_RUN = run
_ORIGINAL_RUN_PIPE = run_pipe


def select_backend(cmd: list[str]) -> list[str]:
    """Validate upstream TSQX v2.0.0 CLI once per batch (fail fast on v1 or fork flags)."""
    if not cmd:
        raise ValueError("Missing TSQX executable")
    for arg in cmd:
        if arg in ("--v1", "--v2"):
            raise ValueError(
                f"{arg} is no longer supported. Use upstream vEnhance/tsqx v2.0.0 without version switches."
            )
    probe = subprocess.run(
        [*cmd, "-t"],
        input="D = foot A B C\n",
        text=True,
        encoding="utf-8",
        capture_output=True,
        check=False,
    )
    if (
        probe.returncode != 0
        or "pair D = projection(B, C)*A;" not in probe.stdout.splitlines()
    ):
        raise ValueError(
            "Cannot confirm upstream TSQX v2.0.0 grammar with this command. "
            "Install vEnhance/tsqx v2.0.0 (e.g. pip install 'git+https://github.com/vEnhance/tsqx.git@v2.0.0')."
        )
    return list(cmd)


def resolve_theme_script(
    explicit: str | None, input_path: Path | None = None
) -> Path | None:
    """Resolve book/scripts/tsqx_theme.py from flag, env var, or ancestor walk."""
    if explicit is not None and explicit.strip():
        return Path(explicit).expanduser().resolve()
    env_script = os.environ.get("TSQX_THEME_SCRIPT", "").strip()
    if env_script:
        return Path(env_script).expanduser().resolve()
    if input_path is None:
        return None
    resolved = input_path.expanduser().resolve()
    current = resolved if resolved.is_dir() else resolved.parent
    for _ in range(32):
        candidate = current / "book" / "scripts" / "tsqx_theme.py"
        if candidate.is_file():
            return candidate
        if current.parent == current:
            break
        current = current.parent
    return None


def _uses_ldgeo_in_asy(asy_text: str) -> bool:
    cleaned = _ASY_STRIP_RE.sub(" ", asy_text)
    return bool(_LDGEO_ASY_FEATURE_RE.search(cleaned))


def _cache_dir() -> Path:
    xdg = os.environ.get("XDG_CACHE_HOME")
    base = Path(xdg) if xdg else Path.home() / ".cache"
    return base / "tsqx-gen-verify"


def _asy_cache_key(asy_text: str, asy_cmd: list[str]) -> str:
    h = hashlib.sha256()
    h.update(b"v2\0")
    h.update("\0".join(asy_cmd).encode("utf-8"))
    h.update(b"\0")
    h.update(asy_text.encode("utf-8"))
    return h.hexdigest()


def _verify_one(
    input_path: Path,
    *,
    output_dir: Path | None,
    tsqx_cmd: list[str],
    asy_cmd: list[str],
    python_cmd: list[str],
    theme: str,
    theme_script_arg: str | None,
    ldgeo_path: Path | None,
    no_pdf: bool,
    pre: bool,
    use_cache: bool,
) -> tuple[int, list[str], list[str]]:
    stdout_lines: list[str] = []
    stderr_lines: list[str] = []

    resolved_input = input_path.expanduser().resolve()
    if not resolved_input.exists():
        return 1, [], [f"[ERROR] Input not found: {resolved_input}"]

    target_dir = output_dir if output_dir is not None else resolved_input.parent
    target_dir.mkdir(parents=True, exist_ok=True)
    out_asy = target_dir / f"{resolved_input.stem}.asy"
    out_pdf = target_dir / f"{resolved_input.stem}.pdf"

    allow_cache = run is _ORIGINAL_RUN and run_pipe is _ORIGINAL_RUN_PIPE
    with TemporaryDirectory(
        prefix=f".{resolved_input.stem}-verify-", dir=target_dir
    ) as workdir:
        staging = Path(workdir)
        staged_asy = staging / f"{resolved_input.stem}.asy"
        staged_pdf = staging / f"{resolved_input.stem}.pdf"

        tsqx_full = [*tsqx_cmd]
        if pre:
            tsqx_full.append("-p")
        tsqx_result = run(tsqx_full, stdin_path=resolved_input)
        if tsqx_result.returncode != 0:
            stderr_lines.append("[ERROR] tsqx step failed")
            if tsqx_result.stderr.strip():
                stderr_lines.append(tsqx_result.stderr.strip())
            return tsqx_result.returncode, [], stderr_lines
        asy_stdout = tsqx_result.stdout

        if not asy_stdout.strip():
            return 1, [], ["[ERROR] tsqx reported success but generated empty ASY"]

        if theme != "none":
            script_path = resolve_theme_script(theme_script_arg, resolved_input)
            if script_path is not None and script_path.is_file():
                theme_cmd = [
                    *python_cmd,
                    str(script_path),
                    "--from-asy",
                    "--theme",
                    theme,
                    "--source",
                    str(resolved_input),
                ]
                if ldgeo_path is not None:
                    theme_cmd.extend(["--ldgeo", str(ldgeo_path)])
                theme_result = run_pipe(theme_cmd, asy_stdout)
                if theme_result.returncode != 0:
                    stderr_lines.append("[ERROR] theme post-process step failed")
                    if theme_result.stderr.strip():
                        stderr_lines.append(theme_result.stderr.strip())
                    return theme_result.returncode, [], stderr_lines
                if not theme_result.stdout.strip():
                    return (
                        1,
                        [],
                        [
                            "[ERROR] tsqx_theme.py reported success but generated empty ASY"
                        ],
                    )
                asy_stdout = theme_result.stdout
            elif theme != "auto":
                missing_hint = (
                    f" ({script_path} not found)"
                    if script_path is not None
                    else " (set --theme-script or TSQX_THEME_SCRIPT)"
                )
                return (
                    1,
                    [],
                    [
                        f"[ERROR] Theme '{theme}' requested, but book/scripts/tsqx_theme.py "
                        f"could not be found{missing_hint}"
                    ],
                )
            elif script_path is not None and not script_path.is_file():
                return (
                    1,
                    [],
                    [f"[ERROR] Theme script not found: {script_path}"],
                )
            elif not no_pdf and _uses_ldgeo_in_asy(asy_stdout):
                stderr_lines.append(
                    "[WARN] Semantic/ldgeo tokens detected but no book/scripts/tsqx_theme.py found; "
                    "passing raw upstream ASY through (set --theme-script or TSQX_THEME_SCRIPT)."
                )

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
                    return (
                        1,
                        [],
                        [
                            "[ERROR] asy reported success but did not produce a nonempty PDF"
                        ],
                    )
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
    parser = argparse.ArgumentParser(
        description="Verify TSQX v2.0.0 files with upstream tsqx, optional tsqx_theme.py, and Asymptote."
    )
    parser.add_argument("inputs", nargs="+", help="Path(s) to .tsqx file(s)")
    parser.add_argument(
        "--tsqx-cmd",
        default=DEFAULT_TSQX_CMD,
        help="Command used to run upstream tsqx v2.0.0",
    )
    parser.add_argument(
        "--asy-cmd", default="asy", help="Command used to run Asymptote"
    )
    parser.add_argument(
        "--python-cmd",
        default=sys.executable,
        help="Python interpreter command used to run book/scripts/tsqx_theme.py",
    )
    parser.add_argument(
        "--theme",
        choices=VALID_THEMES,
        default=DEFAULT_THEME,
        help="Theme preset passed to tsqx_theme.py --from-asy (default: auto; use none to bypass)",
    )
    parser.add_argument(
        "--theme-script",
        default=None,
        help="Path to book/scripts/tsqx_theme.py (falls back to TSQX_THEME_SCRIPT then ancestor discovery)",
    )
    parser.add_argument(
        "--ldgeo",
        default=None,
        help="Optional custom ldgeo.asy path forwarded to tsqx_theme.py --ldgeo",
    )
    parser.add_argument(
        "--output-dir",
        help="Directory for generated .asy/.pdf files; defaults to each input file directory",
    )
    parser.add_argument(
        "--no-pdf", action="store_true", help="Stop after generating .asy"
    )
    parser.add_argument(
        "--pre",
        action="store_true",
        help="Include preamble for ASY-only output (automatic for PDF)",
    )
    parser.add_argument(
        "-j",
        "--jobs",
        type=int,
        default=0,
        help="Parallel worker count for multiple inputs (default: min(cpu_count, len(inputs)))",
    )
    parser.add_argument(
        "--no-cache", action="store_true", help="Disable SHA256 PDF cache"
    )
    args = parser.parse_args()

    output_dir = (
        Path(args.output_dir).expanduser().resolve() if args.output_dir else None
    )
    ldgeo_path = Path(args.ldgeo).expanduser().resolve() if args.ldgeo else None
    if ldgeo_path is not None and not ldgeo_path.is_file():
        print(f"[ERROR] ldgeo.asy not found: {ldgeo_path}", file=sys.stderr)
        return 1

    try:
        tsqx_cmd = shlex.split(args.tsqx_cmd)
        asy_cmd = shlex.split(args.asy_cmd)
        python_cmd = shlex.split(args.python_cmd)
    except ValueError as error:
        print(f"[ERROR] Invalid command argument: {error}", file=sys.stderr)
        return 1

    if not tsqx_cmd or shutil.which(tsqx_cmd[0]) is None:
        print(f"[ERROR] tsqx command not found: {args.tsqx_cmd}", file=sys.stderr)
        return 1
    if not args.no_pdf and (not asy_cmd or shutil.which(asy_cmd[0]) is None):
        print(f"[ERROR] asy command not found: {args.asy_cmd}", file=sys.stderr)
        return 1
    if not python_cmd or (
        not Path(python_cmd[0]).is_file() and shutil.which(python_cmd[0]) is None
    ):
        print(f"[ERROR] python command not found: {args.python_cmd}", file=sys.stderr)
        return 1

    try:
        tsqx_cmd = select_backend(tsqx_cmd)
    except (ValueError, OSError) as error:
        print(f"[ERROR] {error}", file=sys.stderr)
        return 1

    input_paths = [Path(raw) for raw in args.inputs]
    workers = (
        args.jobs if args.jobs > 0 else min(os.cpu_count() or 2, len(input_paths))
    )
    workers = max(1, workers)
    use_cache = not args.no_cache

    def run_task(path: Path) -> tuple[int, list[str], list[str]]:
        return _verify_one(
            path,
            output_dir=output_dir,
            tsqx_cmd=tsqx_cmd,
            asy_cmd=asy_cmd,
            python_cmd=python_cmd,
            theme=args.theme,
            theme_script_arg=args.theme_script,
            ldgeo_path=ldgeo_path,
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
