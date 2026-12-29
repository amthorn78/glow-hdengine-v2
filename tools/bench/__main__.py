"""``python -m tools.bench``: the bench harness command line (HDE-EPIC044 WU-PR-03)."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Sequence

from tools.bench import compare, harness, release_record, release_speed, slo_verify, surfaces, vendor_profile


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m tools.bench")
    commands = parser.add_subparsers(dest="command", required=True)
    run = commands.add_parser("run", allow_abbrev=False, help="run a profile and write a report to a caller-named path")
    run.add_argument("--profile", required=True, choices=("small", "default", "long"))
    run.add_argument("--temperature", choices=("warm", "cold", "both"), default="both")
    run.add_argument("--unit", action="append", choices=surfaces.UNIT_NAMES, dest="units")
    run.add_argument("--out", required=True, type=Path)
    # HDE-EPIC044 WU-PR-05: the identity of the image whose tree is the code root
    # (the release bench workflow); given together or not at all.
    run.add_argument("--code-image", help="the image's reference by digest, <repository>@sha256:<64 hex>")
    run.add_argument("--code-commit", help="the image's source commit, 40 hex")
    run.add_argument("--release-times", action="store_true", help=argparse.SUPPRESS)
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
    verify = commands.add_parser("verify", help="verify one report against HDE Governance Appendix C.4 (read-only)")
    verify.add_argument("--report", required=True, type=Path)
    verify.add_argument("--stored-as", type=Path, help="verify a v2 copy against this indexed path")
    verify.add_argument("--binding", type=Path, help="independent release run identity")
    release = commands.add_parser("verify-release", allow_abbrev=False, help="replay one release check or all its attempts offline")
    source = release.add_mutually_exclusive_group(required=True)
    source.add_argument("--run", type=Path)
    source.add_argument("--attempts", type=Path)
    release.add_argument("--binding", required=True, type=Path)
    vendor = commands.add_parser("vendor-open", help="run the scripted vendor-conformance profile under open rails")
    vendor.add_argument("--out", required=True, type=Path)
    args = parser.parse_args(argv)
    if args.command == "verify":
        if args.binding and args.stored_as:
            parser.error("choose one evidence format")
        return slo_verify.command(args.report, stored_as=args.stored_as, binding=args.binding)
    if args.command == "verify-release":
        return release_record.verify(args.binding, run=args.run, attempts=args.attempts)
    if args.command == "vendor-open":
        return vendor_profile.command(args.out, root=harness.ROOT)
    if args.command == "expected":
        return harness.expected_command(write=args.write)
    if args.command == "compare":
        if args.mode == "repeatability":
            return compare.command("repeatability", args.first, args.second, args.out, root=harness.ROOT)
        return compare.command(
            "regression", args.baseline, args.candidate, args.out, root=harness.ROOT
        )
    if (args.code_image is None) != (args.code_commit is None):
        parser.error("--code-image and --code-commit are given together or not at all")
    temperatures = ("warm", "cold") if args.temperature == "both" else (args.temperature,)
    units = tuple(args.units) if args.units else surfaces.UNIT_NAMES
    ordered = tuple(name for name in surfaces.UNIT_NAMES if name in units)
    command = ["python", "-m", "tools.bench", *(sys.argv[1:] if argv is None else argv)]
    descriptor = None
    if args.release_times:
        try:
            descriptor = release_record.read(Path("/run-input.json"))
            release_record.validate_descriptor(descriptor)
            if (args.profile != "default" or args.temperature != "both" or not args.code_image
                    or command[3:] != release_record.bench_args(
                        release_record.series_dir(descriptor["round"], descriptor["role"]),
                        dict(image=args.code_image, source_commit=args.code_commit))
                    or units != release_speed.UNITS or args.out.name != "bench_report.json"
                    or args.out.parent != Path("/out") / release_record.series_dir(descriptor["round"], descriptor["role"])
                    or not args.out.parent.is_dir() or any(args.out.parent.iterdir())):
                raise ValueError
        except (OSError, TypeError, ValueError, KeyError):
            parser.error("invalid release series")
    return harness.run(
        profile=args.profile, temperatures=temperatures, units=ordered, out=args.out, command=command,
        code_image=args.code_image, code_commit=args.code_commit, release=descriptor,
    )


if __name__ == "__main__":
    sys.exit(main())
