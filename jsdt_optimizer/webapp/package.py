#!/usr/bin/env python3
"""Build a self-contained, runnable ZIP of the JSDT local web app.

Bundles the engine (worker.py) + requirements + the webapp into a single ZIP whose
layout lets `python app.py` find `../worker.py`:

    jsdt_optimizer_webapp_v<app>/
        worker.py
        requirements.txt
        webapp/{app.py, README.md, run.sh, run.bat}

The ZIP name carries both the engine and app versions. Run:

    python webapp/package.py            # writes webapp/build/<name>.zip
    python webapp/package.py --out DIR  # choose output dir

This is the one command to re-run whenever the engine or webapp changes, so the
prod copy can be refreshed from a known-good build.
"""
import argparse
import re
import zipfile
from pathlib import Path

WEBAPP = Path(__file__).resolve().parent
JSDT = WEBAPP.parent  # jsdt_optimizer/


def _version(path, pattern):
    m = re.search(pattern, path.read_text(encoding="utf-8"))
    if not m:
        raise SystemExit(f"version not found in {path}")
    return m.group(1)


def build(out_dir: Path) -> Path:
    eng = _version(JSDT / "worker.py", r'JSDT_VERSION\s*=\s*"([^"]+)"')
    app = _version(WEBAPP / "app.py", r'APP_VERSION\s*=\s*"([^"]+)"')
    root = f"jsdt_optimizer_webapp_v{app}"
    members = [
        (JSDT / "worker.py", f"{root}/worker.py"),
        (JSDT / "requirements.txt", f"{root}/requirements.txt"),
        (WEBAPP / "app.py", f"{root}/webapp/app.py"),
        (WEBAPP / "README.md", f"{root}/webapp/README.md"),
        (WEBAPP / "run.sh", f"{root}/webapp/run.sh"),
        (WEBAPP / "run.bat", f"{root}/webapp/run.bat"),
    ]
    missing = [str(src) for src, _ in members if not src.is_file()]
    if missing:
        raise SystemExit("missing files:\n  " + "\n  ".join(missing))
    out_dir.mkdir(parents=True, exist_ok=True)
    zip_path = out_dir / f"jsdt_optimizer_local_webapp_eng{eng}_app{app}.zip"
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as z:
        for src, arc in members:
            z.write(src, arc)
    total = sum(len(m[1]) for m in members)
    print(f"Wrote {zip_path}  (engine v{eng}, app v{app}, {len(members)} files)")
    return zip_path


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(WEBAPP / "build"), help="output directory")
    args = ap.parse_args()
    build(Path(args.out))
