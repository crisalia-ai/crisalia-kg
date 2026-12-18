# Contributing

## Setup

```
python3.12 -m venv .venv
. .venv/bin/activate
pip install -e ".[test]" ruff==0.17.7
```

## Before opening a pull request

```
make lint
make test
make fingerprint
```

All three must pass; `make fingerprint` builds the sample in `build/sample` and compares it with `samples/FINGERPRINT`.

## Rules

- Code has no comments, and each module starts with a docstring of one or two lines that says what it does.
- Explanations go in `docs/CODE_GUIDE.md`, one section per phase of the build.
- Format with `ruff format` (line length 120, lint rules in `pyproject.toml`).
- Doubt messages, error texts on `Atto` nodes, provenance values and rule labels are part of the published graph:
  changing one changes the graph and needs a new release.
- Paths go in `configs/` or in command-line options, never in the code.
- A change to the reading code keeps the fingerprint, or the pull request explains each difference with the evidence
  in the source.
