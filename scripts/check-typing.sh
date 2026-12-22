#!/bin/sh
# Build and check the wheel with the development tools on PATH.
set -eu
root=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd -P)
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
case "$(cd "$work" && pwd -P)" in
    "$root"/*) echo "Set TMPDIR outside the checkout" >&2; exit 1 ;;
esac
unset PYTHONPATH VIRTUAL_ENV
python -m build --wheel --no-isolation --outdir "$work" "$root"
python -m venv "$work/venv"
cp "$root/typing_tests/consumer.py" "$work/"
(
    cd "$work"
    venv/bin/python -I -m pip install --no-index --no-deps ./*.whl
    venv/bin/python -I -c '
from importlib.resources import files
if not files("pyrattl").joinpath("py.typed").is_file():
    raise SystemExit("Installed pyrattl is missing py.typed")
'
    ty check --python venv --error unused-ignore-comment consumer.py
)
