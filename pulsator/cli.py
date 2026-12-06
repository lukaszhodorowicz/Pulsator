"""Punkt wejścia pulsator z podpoleceniami panel i uruchom."""

import argparse
import sys

import uvicorn

from pulsator.panel import utworz_aplikacje

uruchom_serwer = uvicorn.run


def parser_polecen() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="pulsator", description="Monitor automatów w tle i automaty ze skilli Claude Code."
    )
    pod = parser.add_subparsers(dest="polecenie", required=True)
    panel = pod.add_parser("panel", help="uruchamia serwer panelu")
    panel.add_argument("--host", default="127.0.0.1")
    panel.add_argument("--port", type=int, default=8765)
    uruchom = pod.add_parser("uruchom", help="nakładka przebiegu automatu")
    uruchom.add_argument("id", help="identyfikator automatu")
    return parser


def main(argumenty: list[str] | None = None) -> int:
    arg = parser_polecen().parse_args(argumenty)
    if arg.polecenie == "panel":
        uruchom_serwer(utworz_aplikacje(), host=arg.host, port=arg.port)
        return 0
    print("nie zaimplementowane", file=sys.stderr)
    return 2
