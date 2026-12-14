"""Build owner-review artifacts from the audited bundle without uploading them."""

import argparse
import gzip
import hashlib
import os
import shutil
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile
from zipfile import ZipFile

from readiness import ROOT, archive_members

SOURCE_DATE_EPOCH = 1767225600


def deterministic_sdist(path):
    """Normalize the source archive's gzip header and tar metadata."""
    temp = path.with_suffix(".tmp")
    with tarfile.open(path, "r:gz") as original, temp.open("wb") as stream:
        with gzip.GzipFile(
            fileobj=stream, filename="", mode="wb", mtime=SOURCE_DATE_EPOCH
        ) as gzip_stream:
            with tarfile.open(
                fileobj=gzip_stream, mode="w", format=tarfile.PAX_FORMAT
            ) as archive:
                for member in sorted(original.getmembers(), key=lambda item: item.name):
                    if not (member.isfile() or member.isdir()):
                        raise ValueError(
                            f"Unexpected source distribution member {member.name}"
                        )
                    member.pax_headers = {}
                    member.mtime = SOURCE_DATE_EPOCH
                    member.uid = member.gid = 0
                    member.uname = member.gname = ""
                    archive.addfile(
                        member,
                        original.extractfile(member) if member.isfile() else None,
                    )
    temp.replace(path)


def run(*args, **kwargs):
    subprocess.run([sys.executable, *map(str, args)], check=True, **kwargs)


def build(output):
    output.mkdir(parents=True, exist_ok=True)
    bundle = output / "medaevora-evidence-review.zip"
    run(ROOT / "scripts/readiness.py", "bundle", "--output", bundle)
    env = os.environ | {"SOURCE_DATE_EPOCH": str(SOURCE_DATE_EPOCH)}
    with tempfile.TemporaryDirectory(prefix="evidence-build-") as staging:
        local = Path(staging)
        source = local / "source"
        files = local / "distributions"
        with ZipFile(bundle) as archive:
            manifest = archive_members(archive)
            archive.extractall(source)
            for name in manifest:
                mode = archive.getinfo(name).external_attr >> 16 & 0o777
                (source / name).chmod(mode)
        run("-m", "build", "--sdist", "--wheel", "--outdir", files, source, env=env)
        (sdist,) = files.glob("*.tar.gz")
        (wheel,) = files.glob("*.whl")
        deterministic_sdist(sdist)
        for path in (sdist, wheel):
            shutil.move(str(path), output / path.name)
    artifacts = [bundle, output / sdist.name, output / wheel.name]
    manifest = "\n".join(
        f"{hashlib.sha256(path.read_bytes()).hexdigest()}  {path.name}"
        for path in sorted(artifacts)
    )
    (output / "MEDAEVORA_SHA256SUMS").write_text(manifest + "\n", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out-dir", default=ROOT / "dist", type=Path)
    options = parser.parse_args()
    build(options.out_dir.resolve())


if __name__ == "__main__":
    main()
