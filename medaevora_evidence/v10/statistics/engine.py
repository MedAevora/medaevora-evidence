"""Managed R worker. Its only entrypoints are packaged, fixed scripts."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import threading

from ...settings import env

HERE = Path(__file__).parent
LIB = Path(env("R_LIB") or Path.home() / ".metasearch" / "r-v10")
setup_lock = threading.Lock()


def rscript():
    for path in [
        shutil.which("Rscript"),
        "/usr/local/bin/Rscript",
        "/opt/homebrew/bin/Rscript",
        *sorted(
            Path(os.getenv("ProgramFiles", "C:/Program Files")).glob(
                "R/R-*/bin/Rscript.exe"
            ),
            reverse=True,
        ),
    ]:
        if path and Path(path).is_file():
            return str(path)
    raise ValueError("未找到 Rscript。请安装 R 并重新检测统计环境。")


def invoke(script, *args, timeout=180):
    try:
        p = subprocess.run(
            [rscript(), "--vanilla", str(HERE / script), str(LIB), *map(str, args)],
            capture_output=True,
            timeout=timeout,
            text=True,
            errors="replace",
        )
    except subprocess.TimeoutExpired:
        raise ValueError("统计进程超时，未采用本次结果") from None
    if p.returncode:
        raise ValueError("R 统计失败，请核对组件与数据。" + p.stderr[-800:])
    return p.stdout


def setup(install=False):
    with setup_lock:
        output = invoke(
            "setup.R",
            "install" if install else "check",
            timeout=1800 if install else 60,
        )
        return dict(
            line.split("=", 1)
            for line in output.splitlines()
            if "=" in line and " " not in line.split("=")[0]
        )


def fit(spec, rows):
    with tempfile.TemporaryDirectory() as d:
        src, dst = Path(d) / "request.json", Path(d) / "result.json"
        req = {k: spec[k] for k in ("route", "metric", "model", "reference", "lower")}
        req["rows"] = rows
        src.write_text(json.dumps(req, allow_nan=False), encoding="utf-8")
        invoke("fit.R", src, dst)
        return json.loads(dst.read_text(encoding="utf-8"))
