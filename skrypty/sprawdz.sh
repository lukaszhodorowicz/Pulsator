#!/bin/sh
# Sprawdzenie projektu: zakłada .venv, instaluje pakiet z dodatkiem dev, uruchamia bramkę danych prywatnych, ruff, pyright i pytest.
set -u
cd "$(dirname "$0")/.." || exit 1

if [ ! -x .venv/bin/python ]; then
    python3 -m venv .venv || exit $?
fi
PY=.venv/bin/python

"$PY" -m pip install -q -e '.[dev]' || exit $?
"$PY" skrypty/sprawdz_prywatne.py || exit $?
"$PY" -m ruff check . || exit $?
"$PY" -m ruff format --check . || exit $?
.venv/bin/pyright || exit $?
"$PY" -m pytest -q || exit $?
