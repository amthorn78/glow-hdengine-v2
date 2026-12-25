"""``python -m tools.bench``: the bench harness command line (HDE-EPIC044 WU-PR-03)."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Sequence

from tools.bench import compare, harness, slo_verify, surfaces, vendor_profile


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m tools.bench")
    commands = parser.add_subparsers(dest="command", required=True)
    run = commands.add_parser("run", help="run a profile and write a report to a caller-named path")
    run.add_argument("--profile", required=True, choices=("small", "default", "long"))
    run.add_argument("--temperature", choices=("warm", "cold", "both"), default="both")
    run.add_argument("--unit", action="append", choices=surfaces.UNIT_NAMES, dest="units")
    run.add_argument("--out", required=True, type=Path)
    # HDE-EPIC044 WU-PR-05: the identity of the image whose tree is the code root
    # (the release bench workflow); given together or not at all.
    run.add_argument("--code-image", help="the image's reference by digest, <repository>@sha256:<64 hex>")
    run.add_argument("--code-commit", help="the image's source commit, 40 hex")
    pins = commands.add_parser("expected", help="write or check tools/bench/expected_results.json")
    mode = pins.add_mutually_exclusive_group(required=True)
    mode.add_argument("--write", action="store_true")
    mode.add_argument("--check", action="store_true")
    comparison = commands.add_parser("compare", help="compare two reports and write the result to a caller-named path")
    modes = comparison.add_subparsers(dest="mode", required=True)
    repeatability = modes.add_parser("repeatability", help="symmetric comparison of two reports of one candidate")
    repeatability.add_argument("--first", required=True, type=Path)
    repeatability.add_argument("--second", required=True, type=Path)
    repeatability.add_argument("--out", required=True, type=Path)
    regression = modes.add_parser("regression", help="one-direction comparison of a candidate against a baseline")
    regression.add_argument("--baseline", required=True, type=Path)
    regression.add_argument("--candidate", required=True, type=Path)
    regression.add_argument("--out", required=True, type=Path)
    # HDE-CRD-0006 WU-PR-03: regression only, and never chosen from the reports.
    regression.add_argument("--declared-update", help="a declaration's name in tools/bench/declared_updates.json; default: strict")
    verify = commands.add_parser("verify", help="verify one report against HDE Governance Appendix C.4 (read-only)")
    verify.add_argument("--report", required=True, type=Path)
    vendor = commands.add_parser("vendor-open", help="run the scripted vendor-conformance profile under open rails")
    vendor.add_argument("--out", required=True, type=Path)
    args = parser.parse_args(argv)
    if args.command == "verify":
        return slo_verify.command(args.report)
    if args.command == "vendor-open":
        return vendor_profile.command(args.out, root=harness.ROOT)
    if args.command == "expected":
        return harness.expected_command(write=args.write)
    if args.command == "compare":
        if args.mode == "repeatability":
            return compare.command("repeatability", args.first, args.second, args.out, root=harness.ROOT)
        return compare.command(
            "regression", args.baseline, args.candidate, args.out, root=harness.ROOT, declared_update=args.declared_update
        )
    if (args.code_image is None) != (args.code_commit is None):
        parser.error("--code-image and --code-commit are given together or not at all")
    temperatures = ("warm", "cold") if args.temperature == "both" else (args.temperature,)
    units = tuple(args.units) if args.units else surfaces.UNIT_NAMES
    ordered = tuple(name for name in surfaces.UNIT_NAMES if name in units)
    command = ["python", "-m", "tools.bench", *(sys.argv[1:] if argv is None else argv)]
    return harness.run(
        profile=args.profile, temperatures=temperatures, units=ordered, out=args.out, command=command,
        code_image=args.code_image, code_commit=args.code_commit,
    )


if __name__ == "__main__":
    sys.exit(main())
