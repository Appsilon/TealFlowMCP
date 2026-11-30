#!/usr/bin/env python3
"""Compare the knowledge base with the modules exported by the teal packages.

The check reads the upstream ``NAMESPACE`` file of ``teal.modules.clinical`` and
``teal.modules.general`` (plain text, no R needed) and compares the exported
``tm_*`` functions with the modules listed in the knowledge base JSON files.

Exit code 0 means no drift, 1 means drift (a readable diff is printed), 2 means an
upstream file could not be read.

Examples:
    uv run python scripts/check_kb_drift.py
    uv run python scripts/check_kb_drift.py --ref v0.4.0
    uv run python scripts/check_kb_drift.py \\
        --clinical-namespace /path/NAMESPACE.clinical --general-namespace /path/NAMESPACE.general
"""

from __future__ import annotations

import argparse
import re
import sys
import urllib.error
import urllib.request
from collections.abc import Iterable
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from tealflow_mcp.data import loaders

NAMESPACE_URL = "https://raw.githubusercontent.com/insightsengineering/{package}/{ref}/NAMESPACE"
PACKAGES = ("teal.modules.clinical", "teal.modules.general")
_EXPORT_RE = re.compile(r"^export\((tm_\w+)\)\s*$", re.MULTILINE)


def parse_exported_modules(namespace_text: str) -> set[str]:
    """Return the ``tm_*`` function names exported by a NAMESPACE file."""
    return set(_EXPORT_RE.findall(namespace_text))


def knowledge_base_modules() -> dict[str, set[str]]:
    """Return the module names the server loads, per teal package."""
    return {
        "teal.modules.clinical": set(
            loaders._get_clinical_module_requirements().get("modules", {})
        ),
        "teal.modules.general": set(loaders._get_general_modules().get("modules", {})),
    }


def diff_modules(package: str, upstream: set[str], local: set[str]) -> list[str]:
    """Return report lines for one package; an empty list means no drift."""
    missing = sorted(upstream - local)
    extra = sorted(local - upstream)
    if not missing and not extra:
        return []
    lines = [f"{package}: {len(upstream)} exported upstream, {len(local)} in the knowledge base"]
    lines += [f"  missing from knowledge base: {name}" for name in missing]
    lines += [f"  not exported upstream (removed or renamed?): {name}" for name in extra]
    return lines


def check(upstream: dict[str, set[str]], local: dict[str, set[str]]) -> list[str]:
    """Compare every package and return all report lines."""
    report: list[str] = []
    for package in PACKAGES:
        report += diff_modules(package, upstream[package], local[package])
    return report


def _read(source: str) -> str:
    if source.startswith(("http://", "https://")):
        with urllib.request.urlopen(source, timeout=30) as response:
            return response.read().decode("utf-8")
    return Path(source).read_text(encoding="utf-8")


def main(argv: Iterable[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument(
        "--ref", default="main", help="git ref of the teal packages (default: main)"
    )
    parser.add_argument(
        "--clinical-namespace", help="local file or URL instead of the upstream one"
    )
    parser.add_argument("--general-namespace", help="local file or URL instead of the upstream one")
    args = parser.parse_args(list(argv) if argv is not None else None)

    sources = {
        "teal.modules.clinical": args.clinical_namespace
        or NAMESPACE_URL.format(package="teal.modules.clinical", ref=args.ref),
        "teal.modules.general": args.general_namespace
        or NAMESPACE_URL.format(package="teal.modules.general", ref=args.ref),
    }
    upstream: dict[str, set[str]] = {}
    for package, source in sources.items():
        try:
            upstream[package] = parse_exported_modules(_read(source))
        except (OSError, urllib.error.URLError) as exc:
            print(f"Could not read {source}: {exc}", file=sys.stderr)
            return 2

    report = check(upstream, knowledge_base_modules())
    if report:
        print("Knowledge base drift detected:")
        print("\n".join(report))
        return 1
    print("Knowledge base matches the upstream module exports.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
