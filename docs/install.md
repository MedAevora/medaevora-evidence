# Install and run

Python 3.12 is the reference environment. Clone or extract the approved source in a writable directory. Create a virtual environment and install requirements.txt. To reproduce the dependency resolution used in the candidate, use uv with the hash-locked environment.

```sh
uv venv --python 3.12 .venv
uv pip sync --python .venv/bin/python --require-hashes requirements-lock.txt
uv pip install --python .venv/bin/python --no-deps .
.venv/bin/medaevora-evidence studio serve --host 127.0.0.1 --no-browser
```

On Windows, use scripts/quickstart.ps1 or the existing batch launcher in the development workspace. On Unix, scripts/quickstart.sh provides an equivalent local launcher. For browser search, run the environment's Python with -m playwright install chromium. For optional R models, install R and follow the in-app statistical environment setup. Use the table-based synthetic pairwise example for an offline first run.

To isolate native data, set MEDAEVORA_EVIDENCE_STATE_DIR and MEDAEVORA_EVIDENCE_WORKSPACE to new, private paths. Model and database credentials are optional for table workflows. No credentials need to be stored in source control.

For Docker Compose, copy .env.example to .env and set a unique token. Run docker compose up --build. Compose publishes to localhost and mounts state and projects under data. Set MEDAEVORA_EVIDENCE_WITH_R=1 before building to include R components. Test the Docker and Windows paths in the target environment before relying on them. Set `MEDAEVORA_EVIDENCE_USE_ALIYUN_MIRRORS=1` before building to use the Aliyun APT and PyPI mirrors.

Install the wheel in a separate virtual environment for owner review. Install locked prerequisites for Python 3.12 first. To remove the distribution from that environment, run `python -m pip uninstall medaevora-evidence`. Project files and configuration are kept in separate state locations. [Migration and rollback](../MIGRATION.md)
