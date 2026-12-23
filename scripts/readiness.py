"""Inspect a candidate without reading external profiles or disclosing matched values."""

from __future__ import annotations

import argparse
import hashlib
import importlib.metadata as metadata
import json
import os
import re
import uuid
from collections import Counter
from pathlib import Path, PurePosixPath
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
DOCS = {
    "README.md",
    "README.zh-CN.md",
    "AGENTS.md",
    "CLAUDE.md",
    "ARCHITECTURE.md",
    "INSTALLATION.md",
    "DEVELOPMENT.md",
    "MIGRATION.md",
    "MANIFEST.in",
    "CONTRIBUTING.md",
    "CODE_OF_CONDUCT.md",
    "GOVERNANCE.md",
    "SECURITY.md",
    "ROADMAP.md",
    "CHANGELOG.md",
    "CITATION.cff",
    "THIRD_PARTY_NOTICES",
    "LICENSE",
    "LICENSE-MIT",
    "LICENSE-APACHE",
    "Start MedAevora Evidence.command",
    "Start MedAevora Evidence.sh",
    "Start MedAevora Evidence.bat",
    "pyproject.toml",
    "Dockerfile",
    "docker-compose.yml",
    ".gitignore",
    ".dockerignore",
    ".env.example",
}
IGNORED = {
    ".git",
    ".venv",
    ".readiness",
    "__pycache__",
    ".ruff_cache",
    ".mypy_cache",
    ".pytest_cache",
    "dist",
    "build",
    ".DS_Store",
}
REVIEW_SCRIPTS = {
    "readiness.py",
    "check_i18n.py",
    "check_english.py",
    "check_docs.py",
    "build_candidate.py",
    "docker-entrypoint.sh",
    "smoke_studio_v10.py",
    "validate_studio_v10.py",
    "smoke_i18n.py",
    "quickstart.sh",
    "quickstart.ps1",
}
RULES = {
    "private-key-material": r"-----BEGIN (?:RSA |EC |OPENSSH |DSA |ENCRYPTED )?PRIVATE KEY-----",
    "github-token": r"\b(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[0-9A-Za-z_]{30,})\b",
    "provider-token": r"\b(?:sk-(?:proj-|ant-)?[0-9A-Za-z_-]{24,}|AKIA[A-Z0-9]{16}|xox[baprs]-[0-9A-Za-z-]{20,})\b",
    "credential-url": r"https?://[A-Za-z0-9_.%+-]+:[^\s/'\"@]+@[^\s/'\"]+",
    "absolute-private-path": r"/(?:Users|home)/[A-Za-z0-9_.-]+/(?:\.codex|\.metasearch|Desktop|Documents|Downloads)/",
    "private-ip-url": r"https?://(?:192\.168\.\d+\.\d+|10\.\d+\.\d+\.\d+|172\.(?:1[6-9]|2\d|3[01])\.\d+\.\d+)(?=[:/\s'\"<>])",
    "literal-credential": r"""(?mi)^[ \t]*(?:export[ \t]+)?(?:[A-Z0-9_]*(?:API_KEY|ACCESS_TOKEN|PASSWORD|INST_TOKEN))[ \t]*[=:][ \t]*['"]?[A-Za-z0-9_-]{24,}['"]?[ \t]*$""",
}
SENSITIVE_NAMES = re.compile(
    r"^(?:\.env(?:\..*)?|storage_state\.json|credentials\.json|secrets\.json)$|\.(?:sqlite3?|db|pem|key|cookies?|har|token)(?:-wal|-shm)?$",
    re.I,
)


def allowed(path: Path) -> bool:
    rel = path.relative_to(ROOT)
    if len(rel.parts) == 1:
        return rel.name in DOCS or rel.name == "requirements.txt"
    top = rel.parts[0]
    if top == "requirements":
        return len(rel.parts) == 2 and rel.suffix == ".txt"
    if top in {"medaevora_evidence", "metasearch"}:
        return rel.suffix in {".py", ".js", ".css", ".html", ".json", ".R", ".lock"}
    if top == "scripts":
        return len(rel.parts) == 2 and rel.name in REVIEW_SCRIPTS
    if rel.parts[:2] == ("examples", "v10"):
        return len(rel.parts) == 3 and rel.suffix == ".csv"
    if top == "tests":
        return rel.name in {
            "test_v9_studio.py",
            "test_v10_studio.py",
            "test_readiness.py",
            "test_global_readiness.py",
            "test_search_diagnostics.py",
            "test_reference_cases.py",
            "test_job_messages.py",
            "test_project_management.py",
        }
    if rel.as_posix() == "docs/studio-demo.png":
        return True
    if (
        rel.parts[:2] == ("docs", "showcase")
        and len(rel.parts) == 3
        and rel.suffix == ".png"
    ):
        return True
    if top in {"docs", ".github", "third_party"}:
        return rel.suffix in {".md", ".yml", ".yaml", ".json", ".rst"} or rel.name in {
            "CODEOWNERS",
            "biopython-LICENSE",
        }
    return False


def inventory():
    for current, dirs, files in os.walk(ROOT, followlinks=False):
        directory = Path(current)
        dirs[:] = sorted(
            d for d in dirs if d not in IGNORED and not (directory / d).is_symlink()
        )
        for name in sorted(files):
            if name in IGNORED or name.endswith(".pyc"):
                continue
            yield directory / name


def scan(paths):
    files = Counter()
    findings = []
    for path in paths:
        relative = path.relative_to(ROOT).as_posix()
        files[path.suffix or "(none)"] += 1
        if path.is_symlink():
            findings.append({"path": relative, "rule": "symlink"})
            continue
        if path.name != ".env.example" and SENSITIVE_NAMES.search(path.name):
            findings.append({"path": relative, "rule": "sensitive-filename"})
        try:
            content = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            files["(non-UTF8, manual review)"] += 1
            continue
        for label, rule in RULES.items():
            for match in re.finditer(rule, content):
                findings.append(
                    {
                        "path": relative,
                        "line": content.count("\n", 0, match.start()) + 1,
                        "rule": label,
                    }
                )
    return {"type_counts": dict(files), "findings": findings}


def sbom():
    components = []
    unresolved = []
    for dist in sorted(
        metadata.distributions(), key=lambda p: (p.metadata.get("Name") or "").lower()
    ):
        name = dist.metadata.get("Name")
        if not name:
            continue
        version = dist.version
        expression = dist.metadata.get("License-Expression")
        classifiers = [
            c
            for c in dist.metadata.get_all("Classifier", [])
            if c.startswith("License ::")
        ]
        files = [
            str(f)
            for f in (dist.files or ())
            if "license" in f.name.lower() or f.name.lower() == "copying"
        ]
        license_text = (dist.metadata.get("License") or "").splitlines()
        declared = license_text[0][:180] if license_text else ""
        if not expression:
            unresolved.append(name)
        components.append(
            {
                "type": "library",
                "name": name,
                "version": version,
                "purl": f"pkg:pypi/{name.lower().replace('_', '-')}@{version}",
                **({"licenses": [{"expression": expression}]} if expression else {}),
                "properties": [
                    {
                        "name": "medaevora-evidence:distribution-license-evidence",
                        "value": json.dumps(
                            {
                                "classifiers": classifiers,
                                "declared": declared,
                                "files": files,
                            }
                        ),
                    }
                ],
            }
        )
    return {
        "bomFormat": "CycloneDX",
        "specVersion": "1.6",
        "version": 1,
        "serialNumber": f"urn:uuid:{uuid.uuid4()}",
        "components": components,
        "properties": [
            {
                "name": "medaevora-evidence:missing-spdx-expression",
                "value": ", ".join(unresolved),
            }
        ],
    }


def license_review():
    """Compare the installed inventory with the owner's distribution policy."""
    policy = json.loads((ROOT / "docs/license-policy.json").read_text(encoding="utf-8"))
    allowed = set(policy["approved_expressions"])
    exceptions = set(policy["approved_packages"])
    pending = []
    for component in sbom()["components"]:
        key = f"{component['name']}=={component['version']}"
        expression = next(
            (item["expression"] for item in component.get("licenses", [])), None
        )
        if key not in exceptions and expression not in allowed:
            pending.append(
                {
                    "package": key,
                    "expression": expression,
                    "license_evidence": json.loads(component["properties"][0]["value"]),
                }
            )
    decision = policy["project_license"]
    return {
        "project_license": decision,
        "status": "policy-pending"
        if not decision
        else "review-required"
        if pending
        else "policy-match",
        "packages_requiring_review": pending,
    }


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


def archive_members(archive):
    """Verify member identity and checksums before extracting a review bundle."""
    names = archive.namelist()
    if len(names) != len(set(names)):
        raise ValueError("Duplicate archive member")
    manifest = json.loads(archive.read("CANDIDATE_SHA256.json"))
    if not isinstance(manifest, dict) or set(names) != set(manifest) | {
        "CANDIDATE_SHA256.json"
    }:
        raise ValueError("Archive membership does not match the checksum manifest")
    for name, digest in manifest.items():
        path = PurePosixPath(name)
        if (
            not path.parts
            or path.is_absolute()
            or path.as_posix() != name
            or ".." in path.parts
            or any(ch in name for ch in ("\\", ":"))
            or not allowed(ROOT / name)
        ):
            raise ValueError(f"Unexpected candidate path: {name}")
        if hashlib.sha256(archive.read(name)).hexdigest() != digest:
            raise ValueError(f"Checksum mismatch: {name}")
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "command",
        choices=("audit", "verify", "bundle", "verify-archive", "sbom", "licenses"),
    )
    parser.add_argument("--output", type=Path)
    parser.add_argument(
        "--archive", type=Path, default=Path("dist/medaevora-evidence-review.zip")
    )
    args = parser.parse_args()
    if args.command == "verify-archive":
        with ZipFile(args.archive) as archive:
            members = archive_members(archive)
        print(f"Review ZIP checksums verified for {len(members)} files.")
        return
    if args.command == "sbom":
        write_json(args.output or Path(".readiness/sbom.cdx.json"), sbom())
        return
    if args.command == "licenses":
        decision = license_review()
        write_json(args.output or Path(".readiness/license-check.json"), decision)
        print(decision["status"], len(decision["packages_requiring_review"]))
        if decision["status"] == "review-required":
            raise SystemExit("Installed packages require license review.")
        return
    paths = sorted(inventory())
    candidate = [p for p in paths if allowed(p)]
    if args.command == "audit":
        report = scan(paths)
        report.update(
            file_count=len(paths),
            candidate_count=len(candidate),
            candidate_findings=scan(candidate)["findings"],
        )
        write_json(args.output or Path(".readiness/audit.json"), report)
        print(
            f"Scanned {len(paths)} paths and identified {len(candidate)} candidate files."
        )
        return
    findings = scan(candidate)["findings"]
    for item in findings:
        print(f"{item['path']}:{item.get('line', 0)} {item['rule']}")
    if findings:
        raise SystemExit("Candidate contains items requiring review.")
    if args.command == "verify":
        print(
            f"Candidate check passed for {len(candidate)} files within the configured rule set."
        )
        return
    output = args.output or Path("dist/medaevora-evidence-review.zip")
    output.parent.mkdir(parents=True, exist_ok=True)
    manifest = {}
    with ZipFile(output, "w", compression=ZIP_DEFLATED) as archive:
        for path in candidate:
            name = path.relative_to(ROOT).as_posix()
            data = path.read_bytes()
            manifest[name] = hashlib.sha256(data).hexdigest()
            info = ZipInfo(name)
            info.external_attr = (
                0o100755 if path.stat().st_mode & 0o111 else 0o100644
            ) << 16
            archive.writestr(info, data, compress_type=ZIP_DEFLATED)
        archive.writestr(
            ZipInfo("CANDIDATE_SHA256.json"),
            json.dumps(manifest, sort_keys=True, indent=2),
        )
    print(f"Wrote {output} ({len(manifest)} source files). For local owner review.")


if __name__ == "__main__":
    main()
