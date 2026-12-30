#!/usr/bin/env python3
"""After a release cut, refresh the two recorded values that only name the release.

It writes ``tools/score_distribution/reference_baseline_v1.json`` (the release identity and
the release named in ``source``, nothing else) and ``FROZEN_OPEN_ABBA_SHA256`` in
``tools/evidence/generate_open_rails_abba_proof.py``, and only after it has measured both
again: the pinned corpus must give the committed counts under the committed configuration,
and the tracked AB/BA record must be the one its generator builds now. Run it after that
generator, at its place in ``docs/runbooks/build_verify_release_rollback.md``. With a new
release it does not compare the new AB/BA record with the earlier one; the cut's review does.

Exit codes: ``0`` -- refreshed, or both values are current and nothing was written; ``3`` --
the release is not admitted; ``1`` -- any other refusal, named on stderr. A refusal writes nothing.
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from engine.config.registry_loader import RegistryConfigError  # noqa: E402
from engine.serializer.canon import sercanon  # noqa: E402
from tools.evidence import generate_open_rails_abba_proof as abba  # noqa: E402
from tools.score_distribution import score_distribution as scores  # noqa: E402

PIN_PATH = ROOT / "tools/evidence/generate_open_rails_abba_proof.py"
_PIN = re.compile(r'^(FROZEN_OPEN_ABBA_SHA256 = ")([0-9a-f]{64})"$', re.M)
_SOURCE_RELEASE = re.compile(r"at release [0-9][^ ;,]*(?: \([^)]*\))?")


def refresh() -> str:
    scores.require_closed_rails()
    scores.require_repository_root()
    abba.generate_fixture(check=True)  # exit 3 when not admitted; refuses failed predicates and a stale record
    digest = abba.sha((abba.ROOT / abba.OPEN_ABBA_REL).read_bytes())
    pin_text = PIN_PATH.read_text(encoding="utf-8")
    pins = _PIN.findall(pin_text)
    if len(pins) != 1:
        raise scores.Refusal("PIN_NOT_FOUND")
    bundle = scores.admit()
    baseline = scores.load_baseline(bundle, scores.load_corpus()[0])
    if baseline["release"]["release_id"] == bundle.release_id:
        if pins[0][1] != digest:
            raise scores.Refusal("PROOF_CHANGED_WITHOUT_A_NEW_RELEASE")
        return "CURRENT"
    if baseline["release"]["config_id"] != bundle.mechanics["config_id"]:
        raise scores.Refusal("CONFIGURATION_CHANGED")
    source, named = _SOURCE_RELEASE.subn(f"at release {bundle.manifest.version}", baseline["source"])
    if named != 1:
        raise scores.Refusal("SOURCE_NAMES_NO_RELEASE")
    report = scores.run_reference("baseline")
    if report["band_counts"] != baseline["band_counts"]:
        raise scores.Refusal("DISTRIBUTION_CHANGED")
    # The baseline goes last: until it names the release, a repeated run does everything again.
    PIN_PATH.write_text(_PIN.sub(rf'\g<1>{digest}"', pin_text), encoding="utf-8")
    scores.BASELINE_PATH.write_bytes(sercanon({**baseline, "release": report["release"], "source": source}))
    return f"REFRESHED:{bundle.manifest.version}"


def main(argv: list[str] | None = None) -> int:
    argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter).parse_args(argv)
    try:
        print(f"REFRESH_CUT_IDENTITIES:{refresh()}")
    except (scores.Refusal, RegistryConfigError) as exc:
        print(f"REFRESH_CUT_IDENTITIES_REFUSED:{exc.code}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
