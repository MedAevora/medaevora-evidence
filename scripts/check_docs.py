"""Check parity of bilingual executable instructions and documentation links."""

from __future__ import annotations

from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
PAIRS = [
    ("README.md", "README.zh-CN.md"),
    ("docs/install.md", "docs/install.zh-CN.md"),
    ("docs/development.md", "docs/development.zh-CN.md"),
    ("docs/usage.md", "docs/usage.zh-CN.md"),
    ("MIGRATION.md", "docs/migration.zh-CN.md"),
    ("docs/api.md", "docs/api.zh-CN.md"),
]
FENCES = re.compile(r"^```(?:sh|bash|powershell|ps1)\n(.*?)^```", re.M | re.S)
LINKS = re.compile(r"\]\(([^)#\s]+)(?:#[^)]*)?\)")


def main():
    for filenames in PAIRS:
        paths = [ROOT / name for name in filenames]
        contents = [path.read_text(encoding="utf-8") for path in paths]
        if FENCES.findall(contents[0]) != FENCES.findall(contents[1]):
            raise SystemExit(f"Executable examples differ: {filenames}")
        for path, content in zip(paths, contents):
            for target in LINKS.findall(content):
                if "://" not in target and not (path.parent / target).exists():
                    raise SystemExit(f"{path.relative_to(ROOT)}: missing link {target}")
    print(f"Command and local-link checks passed for {len(PAIRS)} documentation pairs.")


if __name__ == "__main__":
    main()
