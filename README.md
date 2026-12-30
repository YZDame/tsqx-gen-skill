# TSQX Gen Skill

A Codex skill for turning geometry problem statements, figure descriptions, or images into TSQX v2 code.

This repository packages a reusable skill with:

- a triggerable [SKILL.md](./SKILL.md)
- style references distilled from local TSQX usage
- a small extracted dataset from Evan Chen handouts
- helper scripts for local `tsqx -> asy -> pdf` verification

## TSQX ecosystem

- [TSQX 中文入门与语法手册](https://github.com/YZDame/tsqx-book) ([语法参考](https://github.com/YZDame/tsqx-book/blob/main/docs/syntax-reference.md))
- [TSQX Compiler VS Code extension](https://github.com/YZDame/tsqx-compiler)
- [Upstream language/compiler](https://github.com/vEnhance/tsqx)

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
cd "${CODEX_HOME:-$HOME/.codex}/skills"
git clone https://github.com/YZDame/tsqx-gen-skill.git
```

After that, Codex can invoke the skill by name:

```text
Use $tsqx-gen to turn this geometry problem into TSQX.
```

Existing installations need a refresh. Update the installed checkout or replace a copied skill with the new version, then start a new session.

## Local Validation

New drawings target [TSQX 2.0.0](https://github.com/vEnhance/tsqx/blob/v2.0.0/docs/SPEC.md). Use Python 3.11+ and install one backend per virtual environment. For PDFs also install Asymptote and TeX with pdfLaTeX.

| Tool | New drawings | Historical v1 |
| --- | --- | --- |
| [TSQX Compiler 0.8.0](https://marketplace.visualstudio.com/items?itemName=LYDT.tsqx-compiler) | Default v2 | Set `"tsqx.extraTsqxArgs": ["-p", "--v1"]` in the workspace |
| [Book fork](https://github.com/YZDame/tsqx-book) | `tsqx --v2 -p file.tsqx` | `tsqx -p file.tsqx` defaults to v1 |
| Stock upstream 2.0.0 | `tsqx -p file.tsqx` without fork flags | Select a compatible backend |
| This verifier | Default v2 | Pass `--v1` to the verifier |

For stock Python run the following in the skill directory.

```bash
python3 -m pip install 'git+https://github.com/vEnhance/tsqx.git@v2.0.0'
python3 scripts/verify_tsqx_pipeline.py --no-cache --output-dir /tmp/plain testdata/v2.tsqx
```

For semantic drawings install Book from a local checkout in a separate environment. The verifier passes the filename so Book can resolve project settings. Unconfigured semantic drawings use Okabe–Ito. Keep existing palettes including `okabe-ito-v1` independent of the grammar.

```bash
python3 -m pip install -e /path/to/tsqx-book
python3 scripts/verify_tsqx_pipeline.py --output-dir /tmp/new testdata/pedal.tsqx testdata/reflections.tsqx
python3 scripts/verify_tsqx_pipeline.py --v1 --output-dir /tmp/legacy testdata/evan-handouts/cases/*.tsqx
```

Stock upstream requires external theme loading for semantic pens. Set `ASYMPTOTE_DIR` to Book's `templates/tsqx` and pass `--asy-cmd "asy -autoimport ldgeo"` for the default palette. Use `--no-cache` after changing external libraries. To select another executable use `--tsqx-cmd "/path/to/tsqx"`. The default is `python3 -m tsqx`.

PDF verification automatically includes the preamble and stages output before replacement. `--pre --no-pdf` only produces ASY. Inspect the PDF and check geometry independently. The verifier never rewrites the source.

The verifier accepts quoted command arguments without running a shell. Unit tests (no local Asymptote installation required):

```sh
python3 -m unittest discover -s tests -v
```

## Evan Handout Dataset

The repository includes an extracted dataset from:

- `/Users/leyudame/Downloads/web.evanchen.cc-main/handouts`

The preserved TSQX subset is intentionally small but high-quality. See:

- [testdata/evan-handouts/README.md](./testdata/evan-handouts/README.md)
- [references/evan-style.md](./references/evan-style.md)

## License

[MIT](LICENSE)
