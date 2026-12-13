"""Report Han characters in owned engineering identifiers, comments and docstrings."""

from __future__ import annotations

import argparse
import ast
from collections import Counter
import json
from pathlib import Path
import re
import tokenize

ROOT = Path(__file__).resolve().parents[1]
BASELINE = ROOT / "docs/english-engineering-baseline.json"
HAN = re.compile(r"[\u3400-\u9fff\U00020000-\U000323AF]")


def scan():
    inventory = {}
    for folder in ("medaevora_evidence", "metasearch", "scripts", "tests"):
        for path in sorted((ROOT / folder).rglob("*.py")):
            hits = Counter()
            if HAN.search(path.relative_to(ROOT).as_posix()):
                hits["path"] += 1
            with tokenize.open(path) as handle:
                source = handle.read()
            with path.open("rb") as handle:
                for token in tokenize.tokenize(handle.readline):
                    if token.type in (tokenize.NAME, tokenize.COMMENT) and HAN.search(
                        token.string
                    ):
                        hits[
                            "identifier" if token.type == tokenize.NAME else "comment"
                        ] += 1
            for node in ast.walk(ast.parse(source)):
                if isinstance(
                    node,
                    (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef),
                ) and HAN.search(ast.get_docstring(node) or ""):
                    hits["docstring"] += 1
            if hits:
                inventory[path.relative_to(ROOT).as_posix()] = dict(hits)
    return inventory


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--report", action="store_true", help="Print the per-file inventory"
    )
    args = parser.parse_args()
    current = scan()
    if args.report:
        print(json.dumps(current, indent=2, sort_keys=True))
        return
    previous = json.loads(BASELINE.read_text(encoding="utf-8"))
    totals = Counter()
    violations = []
    for path, counts in current.items():
        totals.update(counts)
        for category, count in counts.items():
            permitted = previous.get(path, {}).get(category, 0)
            if count > permitted or category in {"path", "identifier"}:
                violations.append((path, category, count, permitted))
    for violation in violations:
        print("{}: {} {} (baseline {})".format(*violation))
    print(
        "Python engineering text inventory:",
        dict(totals),
        f"across {len(current)} files",
    )
    if violations:
        raise SystemExit("New engineering text requires review")


if __name__ == "__main__":
    main()
