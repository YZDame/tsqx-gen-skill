# TSQX Gen Skill

A Codex skill for turning geometry problem statements, figure descriptions, or images into TSQX v2.0.0 code.

This repository packages a reusable skill with:

- a triggerable [SKILL.md](./SKILL.md)
- style references distilled from local TSQX usage
- a small extracted dataset from Evan Chen handouts
- helper scripts for local `tsqx -> [tsqx_theme.py] -> asy -> pdf` verification

## TSQX ecosystem

- [TSQX 中文入门与语法手册](https://github.com/YZDame/tsqx-book) ([语法参考](https://github.com/YZDame/tsqx-book/blob/main/book/docs/syntax-reference.md) · [主题指南](https://github.com/YZDame/tsqx-book/blob/main/book/docs/theme-guide.md))
- [TSQX Compiler VS Code extension](https://github.com/YZDame/tsqx-compiler)
- [Upstream language/compiler](https://github.com/vEnhance/tsqx) (`v2.0.0`)

The upstream compiler defines what TSQX actually accepts; this skill documents how to **generate and check** geometric constructions, not a separate dialect.

## What This Skill Does

Use this skill when you want Codex to:

- convert a geometry problem statement into TSQX
- reconstruct a figure from diagram text or an image
- normalize output format across multiple problems
- keep track of assumptions instead of hiding diagram guesses
- optionally verify the generated TSQX with local tools

## Repository Structure

```text
tsqx-gen-skill/
  SKILL.md
  agents/openai.yaml
  references/
  scripts/
  testdata/
```

- `SKILL.md`: the skill definition and workflow
- `agents/openai.yaml`: Codex UI metadata
- `references/`: style guides, output contract, few-shot patterns
- `scripts/`: dataset extraction and local compile helpers
- `testdata/`: extracted Evan-handout TSQX cases and manifest

## Installation

Clone or copy this repository into your Codex skills directory.

Typical path:

```bash
mkdir -p "${CODEX_HOME:-$HOME/.codex}/skills"
git clone https://github.com/YZDame/tsqx-gen-skill.git "${CODEX_HOME:-$HOME/.codex}/skills/tsqx-gen-skill"
```

After that, Codex can invoke the skill by name:

```text
Use $tsqx-gen to turn this geometry problem into TSQX.
```

Existing installations need a refresh. Update the installed checkout or replace a copied skill with the new version, then start a new session.

## Local Validation

All new drawings target upstream [TSQX v2.0.0](https://github.com/vEnhance/tsqx/blob/v2.0.0/docs/SPEC.md) (`tsqx -p`). Use Python 3.11+ with upstream `vEnhance/tsqx@v2.0.0`. For PDFs also install Asymptote and TeX with pdfLaTeX.

Install upstream TSQX v2.0.0 and verify a plain diagram:

```bash
python3 -m pip install 'git+https://github.com/vEnhance/tsqx.git@v2.0.0'
python3 scripts/verify_tsqx_pipeline.py --no-cache --output-dir /tmp/plain testdata/v2.tsqx
```

For semantic drawings using the 5 primary palettes (`okabe-ito` default, `latte`, `tol-muted`, `matlab`, `colormath`) or compatibility presets (`okabe-ito-v1`, `classic`, `print`, `flexoki`, `slides`, `evan`), pipe upstream `tsqx -p` output through `tsqx-book`'s standalone `book/scripts/tsqx_theme.py` post-processor:

```bash
# Direct CLI pipeline
tsqx -p testdata/pedal.tsqx \
  | python3 /path/to/tsqx-book/book/scripts/tsqx_theme.py --from-asy --theme okabe-ito > /tmp/pedal.asy
asy -f pdf /tmp/pedal.asy

# Or via verify_tsqx_pipeline.py (also honors TSQX_THEME_SCRIPT or ancestor book/scripts/tsqx_theme.py)
python3 scripts/verify_tsqx_pipeline.py \
  --theme okabe-ito \
  --theme-script /path/to/tsqx-book/book/scripts/tsqx_theme.py \
  --output-dir /tmp/themed \
  testdata/pedal.tsqx testdata/reflections.tsqx
```

To bypass theme post-processing completely, pass `--theme none`. To override the `ldgeo.asy` library (default `book/templates/tsqx/ldgeo.asy`), pass `--ldgeo /path/to/ldgeo.asy`. Use `--tsqx-cmd "/path/to/tsqx"` or `--python-cmd "/path/to/python3"` to select specific executables; default `--tsqx-cmd` is `python3 -m tsqx`.

PDF verification automatically includes the preamble (`-p`), verifies the upstream v2.0.0 grammar (`D = foot A B C` → `projection(B, C)*A`), caches compiled PDFs by SHA256 of the final (post-processed) `.asy`, and stages output before replacement. `--pre --no-pdf` only produces `.asy`. Inspect the PDF and check geometry independently. The verifier never rewrites the source.

Unit tests (no local Asymptote installation required):

```sh
python3 -m unittest discover -s tests -v
```

## Evan Handout Dataset

The repository includes a small subset extracted from Evan Chen's public handouts:

- [testdata/evan-handouts/README.md](./testdata/evan-handouts/README.md)
- [references/evan-style.md](./references/evan-style.md)

## License

[MIT](LICENSE)
