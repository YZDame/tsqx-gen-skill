---
name: tsqx-gen
description: Generate TSQX v2 geometry code from Chinese or English problem statements, diagram descriptions, or provided images; use when the user wants a fast, repeatable workflow from natural language or figure content to valid TSQX, including batch generation, normalization, ambiguity handling, and optional compile-check against local tsqx and asymptote toolchains.
---

# TSQX Generator

Use this skill when the task is to convert a geometry problem into TSQX source, especially when the input is:

- a text-only problem statement
- a rough figure description
- an existing diagram image that needs to be reconstructed
- a batch of similar problems that should be normalized to one output style

This skill is for **TSQX generation**, not for explaining TSQX syntax in the abstract.

## Grammar and palette

Generate **TSQX v2** for new work. Preserve the grammar, explicit pens, palette and project settings of existing diagrams. If an old source has no declared version, confirm its toolchain before editing. Never convert historical sources automatically.

- Follow the [v2.0.0 spec](https://github.com/vEnhance/tsqx/blob/v2.0.0/docs/SPEC.md). Write tuples as `(1, 2)` and midpoints as `(A+B)/2`. Multiplication and division bind before addition and subtraction. `f A - B` takes one difference, `f A -B` takes two arguments. Group computed endpoints as in `(foot A B C)--(foot B C A) / linewidth(2)`. Space the pen separator and keep division tight.
- Use `refl P A B` for reflection across AB and `reflpoint P M` for reflection about M. Use `second O A P` for the other intersection of line AP with the circle centered at O through A. Require P distinct from A and check for tangency. Index arrays from zero, e.g. `intersectionpoints(A--P,B--C)[0]`. Check count and branch before indexing. `OP` only selects index 1.
- Use `!` for native Asymptote statements and assertions. The v2 preamble omits olympiad/cse5 shims. Inside native lines use `circle(O,r)` and `projection(A,B)*P`. Avoid legacy `Line` and the removed `-A+2*foot` shorthand.
- For new semantic figures use Okabe–Ito (`okabe-ito`, default). The 5 primary palettes are `okabe-ito`, `latte`, `tol-muted`, `matlab`, and `colormath` (plus compatibility presets such as `okabe-ito-v1`, `classic`, `print`, `flexoki`, `slides`, `evan`). Use `given` for the skeleton, `aux` for dashed construction lines, `circ` or `incirc` for known circles (0.70 pt), `circ2` for auxiliary circles (solid #009E73, 0.52 pt), and `mark` for angle arcs, right angles and equal-length ticks (#555555, 0.55 pt). Apply themes via `book/scripts/tsqx_theme.py --from-asy` on upstream `tsqx -p` output.

## Goal

Produce TSQX that is:

- geometrically faithful to the problem
- structurally clean and reusable
- consistent across multiple problems
- ready for `tsqx -> asy -> pdf` verification when local tools are available

## Inputs

Accept any of these:

- full problem statement
- partial problem statement plus figure notes
- image only
- image plus text
- a batch list of problems

If an image is provided, inspect the visible geometry first and only infer missing facts when the diagram strongly suggests them. Clearly label inferences.

## Output Contract

Default output should contain these sections in order:

1. `Assumptions`
2. `Geometry Parse`
3. `TSQX`
4. `Checks`
5. `Open Questions`

If the user explicitly wants only code, return only the `TSQX` section.

Read [references/output-contract.md](references/output-contract.md) for the exact section format.
Read [references/idioms.md](references/idioms.md) when choosing constructions and TSQX phrasing.
Read [references/few-shot.md](references/few-shot.md) when the task resembles a known geometry pattern.
Read [references/evan-style.md](references/evan-style.md) for concise TSQX style anchored by preserved handout examples from Evan Chen.

## Sources of Truth and Verification Boundaries

- Use [upstream TSQX](https://github.com/vEnhance/tsqx) to resolve compiler behavior and actual syntax.
- Use [TSQX Chinese handbook](https://github.com/YZDame/tsqx-book) for examples and [syntax reference](https://github.com/YZDame/tsqx-book/blob/main/book/docs/syntax-reference.md) when available.
- Use [tsqx-compiler](https://github.com/YZDame/tsqx-compiler) for the VS Code compile/preview workflow.
- **Successful compilation validates the toolchain, not the geometry.** Always check stated incidence, perpendicularity, collinearity, cyclicity, and choice of intersection branch against the question.
- Report whether checks were **compiled**, **visually inspected**, or **verified against explicit constraints**, rather than calling all three "verified".

## Core Workflow

1. Parse the problem into atomic geometry facts.
2. Separate **stated facts** from **diagram-only guesses**.
3. Decide the construction order:
   - base points
   - derived points
   - supporting objects
   - highlight or annotation objects
4. Choose coordinates or symbolic constructions that preserve the intended constraints with minimal complexity.
5. Write TSQX in a normalized style.
6. If local verification is feasible, compile through the TSQX toolchain and fix obvious breakage.
7. Report unresolved ambiguity instead of hiding it in code.

Use [references/geometry-checklist.md](references/geometry-checklist.md) as the parsing checklist.

## Normalization Rules

- Prefer simple, robust constructions over overfitted coordinates.
- Keep a stable naming scheme from the problem statement unless it is internally inconsistent.
- Do not encode unstated equalities, perpendicularities, or cyclic relations unless they are explicit or visually unavoidable.
- When a diagram is not metrically reliable, preserve incidence and relative position first.
- Use auxiliary constructions only when they materially improve faithfulness or readability.
- Prefer standard TSQX built-ins over raw injected Asymptote whenever the geometry is already expressible in TSQX.
- Keep code compact, but not cryptic.

## Ambiguity Policy

When the source is underspecified:

- provide the best faithful version
- list every nontrivial inference in `Assumptions`
- list blocking uncertainties in `Open Questions`

Do not pretend the source determines more than it does.

## Batch Mode

For multiple problems:

- normalize naming and style across all outputs
- keep the same section layout for each problem
- flag which items were fully determined and which required inference
- if asked for machine-friendly output, emit one fenced `tsqx` block per problem with a short identifier

## Local Verification

Run from the skill directory in an environment with upstream `vEnhance/tsqx` `v2.0.0`, Asymptote, and TeX (pdfLaTeX). Use an isolated output directory when checking sample or problem files.

```bash
python3 scripts/verify_tsqx_pipeline.py --no-cache --output-dir /tmp/tsqx-check testdata/v2.tsqx
python3 scripts/verify_tsqx_pipeline.py --theme okabe-ito --theme-script /path/to/tsqx-book/book/scripts/tsqx_theme.py --output-dir /tmp/tsqx-themed testdata/pedal.tsqx testdata/reflections.tsqx
```

- The verifier validates upstream TSQX v2.0.0 (`D = foot A B C` -> `projection(B, C)*A`) without version switches (legacy version-switching flags are rejected).
- When `--theme` is not `none`, it pipes raw `.asy` through `book/scripts/tsqx_theme.py --from-asy` (discovered via `--theme-script`, `TSQX_THEME_SCRIPT`, or ancestor walk). Pass `--theme none` for plain upstream output.
- See [toolchain setup](README.md#local-validation) for full CLI examples.
- Use `--pre --no-pdf` only for transpilation checks. A PDF build runs native assertions. Neither check verifies interactive SVG.

After compiling, inspect the rendered diagram and re-check its actual geometric constraints. A visual match is not a mathematical proof: if the input is ambiguous, keep its assumptions visible.

If compilation fails:

- fix syntax or construction issues when the intent is still clear
- otherwise keep the best draft and explain the blocker in `Checks`

## Image-Driven Tasks

For image-based reconstruction:

1. identify named points, lines, circles, and marked relations
2. distinguish printed labels from visual decoration
3. recover the likely incidence graph before writing code
4. only then choose coordinates or constructions

If the image contains text, reconcile the text with the drawing. Prefer explicit text over approximate visual proportions.

## When To Escalate Beyond This Skill

This skill is enough for:

- one-off TSQX generation
- repeated TSQX generation in the same session
- small batch conversions
- consistent output formatting

Consider a plugin or MCP only if the user needs one of these:

- a persistent custom UI, commands, or one-click workflow inside Codex or VS Code
- a service that ingests folders or datasets and runs unattended conversions
- external model orchestration, OCR, or dataset-backed retrieval
- queueing, job state, caching, or multi-stage pipelines across many sessions

Until those are required, keep the system as a skill.
