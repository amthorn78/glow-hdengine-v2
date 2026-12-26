"""Glow HD Engine CLI package."""
import argparse

from . import main as _main
from .main import cli

__all__ = ["cli"]

_build_parser = _main._build_parser


def _build_plain_parser() -> argparse.ArgumentParser:
    """``main``'s parser, whose help and usage texts carry no colour codes (HDE-CRD-0006 WU-PR-05).

    From Python 3.14, ``argparse`` colours them when stdout is a terminal, and HDE
    CLI/API/Vendor Ref §3.4 wants plain text. Older versions ignore the attribute.
    It is set here, where every launcher passes, because ``main.py`` is a release member.
    """
    parsers = [_build_parser()]
    for parser in parsers:
        parser.color = False
        for action in parser._actions:
            if isinstance(action, argparse._SubParsersAction):
                parsers.extend(action.choices.values())
    return parsers[0]


_main._build_parser = _build_plain_parser
