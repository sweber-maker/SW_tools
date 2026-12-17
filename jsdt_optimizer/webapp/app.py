#!/usr/bin/env python3
"""JSDT Optimizer — local web app (v1.01).

A tiny, dependency-free (standard-library only) web front end for worker.py.
Drop in CSV / XLSX inputs (flat templates, MGF / Gene Pools order forms, or the
gene-pool CSV), pick settings, and run several files in parallel. Each file is
handed to the existing worker.py engine as a subprocess; live progress comes from
the engine's own status.json protocol. Outputs (results, list, and the v2.19
filled order form when applicable) download individually or as one ZIP.

Run:
    python app.py                 # then open the URL it prints (default :8765)
    PORT=9000 python app.py       # custom port
    JSDT_WORKER=/path/worker.py python app.py

Only Python 3.9+ and the engine's own deps (openpyxl, biopython, pandas; pyarrow
only if you enable parquet) are required — no web framework.
"""
import json
import os
import re
import signal
import shutil
import subprocess
import sys
import threading
import time
import uuid
import webbrowser
import zipfile
from collections import Counter
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse, parse_qs

APP_VERSION = "1.02"
HERE = Path(__file__).resolve().parent


def _find_worker():
    env = os.environ.get("JSDT_WORKER")
    if env and Path(env).is_file():
        return Path(env).resolve()
    for c in (HERE.parent / "worker.py", HERE / "worker.py"):
        if c.is_file():
            return c.resolve()
    raise SystemExit(
        "worker.py not found. Put this app in jsdt_optimizer/webapp/ next to "
        "../worker.py, or set JSDT_WORKER=/path/to/worker.py."
    )


WORKER = _find_worker()
RUNS_DIR = HERE / "runs"
RUNS_DIR.mkdir(exist_ok=True)
CPU = os.cpu_count() or 4
# Per-file watchdog (seconds); 0 = off. A runaway worker is killed so its slot frees.
JOB_TIMEOUT = int(os.environ.get("JSDT_JOB_TIMEOUT", "0") or "0")
# Keep disk tidy: prune older finished run folders beyond this many.
MAX_RUNS_KEEP = int(os.environ.get("JSDT_MAX_RUNS", "25") or "25")

# run_id -> {"dir": Path, "parallelism": int, "jobs": {job_id: job_dict}, "order": [job_id,...]}
RUNS = {}
LOCK = threading.Lock()

MAX_FILES = 25
SAFE = re.compile(r"[^A-Za-z0-9_.-]+")


# --------------------------------------------------------------------------- #
# Multipart parsing (byte-exact; stdlib `cgi` is gone in 3.13)
# --------------------------------------------------------------------------- #
def parse_multipart(content_type, body):
    m = re.search(r'boundary=(?:"([^"]+)"|([^;]+))', content_type or "")
    if not m:
        return {}, []
    boundary = (m.group(1) or m.group(2)).strip()
    dash = b"--" + boundary.encode("latin-1")
    fields, files = {}, []
    for part in body.split(dash):
        if not part or part in (b"--\r\n", b"--", b"\r\n"):
            continue
        if part.startswith(b"--"):  # closing boundary
            continue
        if part.startswith(b"\r\n"):
            part = part[2:]
        if part.endswith(b"\r\n"):
            part = part[:-2]
        head, sep, content = part.partition(b"\r\n\r\n")
        if not sep:
            continue
        headers = head.decode("latin-1", "replace")
        cd = next((ln for ln in headers.split("\r\n")
                   if ln.lower().startswith("content-disposition")), "")
        name = re.search(r'name="([^"]*)"', cd)
        filename = re.search(r'filename="([^"]*)"', cd)
        name = name.group(1) if name else None
        filename = filename.group(1) if filename else None
        if filename is not None:
            if filename:  # skip empty file slots
                files.append((name, filename, content))
        elif name is not None:
            fields.setdefault(name, []).append(content.decode("utf-8", "replace"))
    return fields, files


# --------------------------------------------------------------------------- #
# Settings
# --------------------------------------------------------------------------- #
def build_settings(fields):
    def g(k, d):
        v = fields.get(k, [None])[0]
        return v if v not in (None, "") else d

    def gb(k, d):
        v = fields.get(k, [None])[0]
        return d if v is None else str(v).lower() in ("1", "true", "on", "yes")

    def gf(k, d):
        try:
            return float(g(k, d))
        except (TypeError, ValueError):
            return d

    def gi(k, d):
        try:
            return int(float(g(k, d)))
        except (TypeError, ValueError):
            return d

    policy = g("rare_codon_policy", "fallback_to_best")
    if policy not in ("fallback_to_best", "strict"):
        policy = "fallback_to_best"
    return {
        "res_only": gb("res_only", False),
        "CAI": gb("CAI", False),
        "his_tag": gb("his_tag", False),
        "rare_codon_threshold": gf("rare_codon_threshold", 0.1),
        "rare_codon_policy": policy,
        "set_gc_window": gi("set_gc_window", 50),
        "global_gc_min": gf("global_gc_min", 25),
        "global_gc_max": gf("global_gc_max", 64),
        "local_gc_min": gf("local_gc_min", 35),
        "local_gc_max": gf("local_gc_max", 68),
        "repeat_length": gi("repeat_length", 10),
        "complexities": g("complexities", "") or "",
        "max_repair_rounds": gi("max_repair_rounds", 100),
        "num_optimizations": gi("num_optimizations", 1),
        "max_hamming_distance_mode": gb("max_hamming_distance_mode", False),
        "scramble_mode": gb("scramble_mode", False),
        "random_seed": gi("random_seed", -1),
        "force_complexity": gb("force_complexity", False),
        "export_parquet": gb("export_parquet", False),
    }


def dedup_stems(filenames):
    raw = {i: (SAFE.sub("_", Path(fn).stem) or f"input_{i}") for i, fn in enumerate(filenames, 1)}
    counts = Counter(raw.values())
    used, stems = Counter(), {}
    for i in sorted(raw):
        b = raw[i]
        if counts[b] > 1:
            used[b] += 1
            stems[i] = f"{b}_{used[b]}"
        else:
            stems[i] = b
    return stems


# --------------------------------------------------------------------------- #
# Job execution
# --------------------------------------------------------------------------- #
OUTPUT_LABELS = [
    ("_optimized_form.xlsx", "Order form (DNA)"),
    ("_optimized_list.xlsx", "Sequence list"),
    ("_optimized.xlsx", "Results"),
    ("_optimized.parquet", "Parquet"),
]


def read_status(job):
    try:
        return json.loads((job["dir"] / "status.json").read_text(encoding="utf-8"))
    except Exception:
        return {}


def job_outputs(run, job):
    out = run["dir"] / "out"
    stem = job["stem"]
    found = []
    for suffix, label in OUTPUT_LABELS:
        f = out / f"{stem}{suffix}"
        if f.exists():
            found.append({"name": f.name, "label": label})
    return found


def kill_process_tree(proc):
    """Terminate a worker AND any parallel children it forked/spawned, cross-platform.
    Workers run in their own process group / session (see run_one) so one signal
    takes the whole tree down — no orphaned optimizer processes left behind."""
    if proc is None:
        return
    try:
        if os.name == "nt":
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        else:
            os.killpg(os.getpgid(proc.pid), signal.SIGTERM)
    except Exception:
        try:
            proc.terminate()
        except Exception:
            pass


def prune_runs(keep=MAX_RUNS_KEEP):
    """Delete the oldest FINISHED run folders so disk never gums up future runs.
    Never touches a run that still has queued/running work."""
    try:
        dirs = [d for d in RUNS_DIR.iterdir() if d.is_dir()]
    except Exception:
        return
    with LOCK:
        active = {run["dir"].name for run in RUNS.values()
                  if any(j["state"] in ("queued", "running") for j in run["jobs"].values())}
    candidates = sorted((d for d in dirs if d.name not in active),
                        key=lambda d: d.stat().st_mtime, reverse=True)
    for d in candidates[max(0, keep):]:
        shutil.rmtree(d, ignore_errors=True)


def cleanup_all():
    """Kill every still-running worker (called on shutdown) so nothing is orphaned."""
    with LOCK:
        procs = [j.get("proc") for run in RUNS.values() for j in run["jobs"].values()
                 if j.get("proc") is not None and j["state"] == "running"]
    for p in procs:
        kill_process_tree(p)


def run_one(run_id, job_id, sem):
    with LOCK:
        run = RUNS[run_id]
        job = run["jobs"][job_id]
    with sem:
        # A fresh Semaphore is created per run, so a stuck/old run can never hold a
        # slot that a FUTURE run needs — runs are fully isolated from each other.
        with LOCK:
            if job.get("cancelled"):
                job["state"] = "cancelled"
                job["ended"] = time.time()
                return
            job["state"] = "running"
            job["started"] = time.time()
        cmd = [sys.executable, str(WORKER),
               "--input", str(job["input"]),
               "--out", str(run["dir"] / "out"),
               "--status", str(job["dir"] / "status.json"),
               "--settings", str(run["dir"] / "settings.json"),
               "--output-stem", job["stem"]]
        log = (job["dir"] / "worker.log").open("w", encoding="utf-8")
        code = -1
        timed_out = False
        try:
            # Own process group (POSIX) / group (Windows) so kill_process_tree can
            # reap the worker and its multiprocessing children together.
            popen_kw = ({"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP}
                        if os.name == "nt" else {"start_new_session": True})
            proc = subprocess.Popen(cmd, stdout=log, stderr=subprocess.STDOUT, **popen_kw)
            with LOCK:
                job["proc"] = proc
                cancel_now = job.get("cancelled")
            if cancel_now:
                kill_process_tree(proc)
            try:
                code = proc.wait(timeout=(JOB_TIMEOUT or None))
            except subprocess.TimeoutExpired:
                timed_out = True
                kill_process_tree(proc)
                code = proc.wait()
        except Exception as e:
            try:
                log.write(f"\nLAUNCH ERROR: {e}\n")
            except Exception:
                pass
        finally:
            log.close()
        st = read_status(job)
        with LOCK:
            job["returncode"] = code
            job["ended"] = time.time()
            job["proc"] = None
            if job.get("cancelled"):
                job["state"] = "cancelled"
            elif timed_out:
                job["state"] = "error"
                job["error"] = f"Stopped by watchdog after {JOB_TIMEOUT}s (set JSDT_JOB_TIMEOUT=0 to disable)."
            elif code == 0 and st.get("state") == "done":
                job["state"] = "done"
            else:
                job["state"] = "error"
                # Prefer the engine's own brief error message; fall back to the log tail.
                msg = (st.get("message") or "").strip()
                if not msg:
                    try:
                        msg = (job["dir"] / "worker.log").read_text(encoding="utf-8", errors="replace")[-600:].strip()
                    except Exception:
                        msg = ""
                    msg = msg or f"worker exited with code {code}"
                job["error"] = msg[:1200]


def cancel_run(run_id, job_id=None):
    """Cancel one job (job_id) or the whole run. Queued jobs are skipped before they
    start; running jobs have their process tree killed. Returns True if the run exists."""
    procs = []
    with LOCK:
        run = RUNS.get(run_id)
        if not run:
            return False
        targets = [job_id] if job_id else list(run["order"])
        for jid in targets:
            job = run["jobs"].get(jid)
            if not job or job["state"] in ("done", "error", "cancelled"):
                continue
            job["cancelled"] = True
            if job.get("proc") is not None and job["state"] == "running":
                procs.append(job["proc"])
            elif job["state"] == "queued":
                job["state"] = "cancelled"
                job["ended"] = time.time()
    for proc in procs:
        kill_process_tree(proc)
    return True


def start_run(filenames, file_bytes, settings, parallelism, cores_per_file):
    run_id = uuid.uuid4().hex[:12]
    run_dir = RUNS_DIR / run_id
    (run_dir / "in").mkdir(parents=True)
    (run_dir / "out").mkdir(parents=True)
    # Distribute CPU cores across the concurrent files unless the user forced a value.
    if cores_per_file and cores_per_file > 0:
        settings["max_workers"] = int(cores_per_file)
    else:
        settings["max_workers"] = max(1, CPU // max(1, parallelism))
    (run_dir / "settings.json").write_text(json.dumps(settings), encoding="utf-8")

    stems = dedup_stems(filenames)
    jobs, order = {}, []
    for i, (fn, data) in enumerate(zip(filenames, file_bytes), 1):
        job_id = f"job_{i}"
        jdir = run_dir / job_id
        jdir.mkdir()
        ext = ".xlsx" if fn.lower().endswith(".xlsx") else ".csv"
        inp = jdir / f"input{ext}"
        inp.write_bytes(data)
        jobs[job_id] = {
            "id": job_id, "filename": fn, "stem": stems[i], "input": inp,
            "dir": jdir, "state": "queued", "returncode": None, "error": None,
            "started": None, "ended": None, "proc": None, "cancelled": False,
        }
        order.append(job_id)
    with LOCK:
        RUNS[run_id] = {"dir": run_dir, "parallelism": parallelism, "jobs": jobs,
                        "order": order, "created": time.time()}
    prune_runs()  # keep disk tidy; never removes an active run
    sem = threading.Semaphore(parallelism)
    for job_id in order:
        threading.Thread(target=run_one, args=(run_id, job_id, sem), daemon=True).start()
    return run_id


def run_status(run_id):
    with LOCK:
        run = RUNS.get(run_id)
        if not run:
            return None
        order = list(run["order"])
        jobs = {k: dict(v) for k, v in run["jobs"].items()}
    out_jobs = []
    for job_id in order:
        job = jobs[job_id]
        st = read_status({"dir": run["dir"] / job_id})
        elapsed = None
        if job["started"]:
            elapsed = (job["ended"] or time.time()) - job["started"]
        out_jobs.append({
            "id": job_id, "filename": job["filename"], "stem": job["stem"],
            "state": job["state"],
            "current": st.get("current", 0), "total": st.get("total", 0),
            "success": st.get("success", 0), "failed": st.get("failed", 0),
            "message": st.get("message", ""),
            "rate": round(st.get("rate", 0) or 0, 1),
            "elapsed": round(elapsed, 1) if elapsed is not None else None,
            "error": job["error"],
            "outputs": job_outputs(run, {"stem": job["stem"]}),
        })
    done = all(j["state"] in ("done", "error", "cancelled") for j in out_jobs)
    return {"run_id": run_id, "jobs": out_jobs, "all_done": done,
            "parallelism": run["parallelism"]}


# --------------------------------------------------------------------------- #
# HTTP handler
# --------------------------------------------------------------------------- #
class Handler(BaseHTTPRequestHandler):
    server_version = f"JSDT-webapp/{APP_VERSION}"

    def log_message(self, *a):  # quiet
        pass

    def _send(self, code, body, ctype="application/json; charset=utf-8", extra=None):
        if isinstance(body, str):
            body = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _json(self, code, obj):
        self._send(code, json.dumps(obj))

    # ---- GET ----
    def do_GET(self):
        u = urlparse(self.path)
        if u.path == "/":
            return self._send(200, INDEX_HTML, "text/html; charset=utf-8")
        if u.path == "/api/status":
            rid = parse_qs(u.query).get("run_id", [""])[0]
            st = run_status(rid)
            return self._json(200 if st else 404, st or {"error": "unknown run_id"})
        if u.path == "/api/file":
            return self._serve_file(parse_qs(u.query))
        if u.path == "/api/zip":
            return self._serve_zip(parse_qs(u.query))
        return self._json(404, {"error": "not found"})

    def _run_dir(self, qs):
        rid = qs.get("run_id", [""])[0]
        with LOCK:
            run = RUNS.get(rid)
        return run

    def _serve_file(self, qs):
        run = self._run_dir(qs)
        name = qs.get("name", [""])[0]
        if not run or not name or "/" in name or "\\" in name or name.startswith("."):
            return self._json(404, {"error": "not found"})
        path = (run["dir"] / "out" / name).resolve()
        outdir = (run["dir"] / "out").resolve()
        if outdir not in path.parents or not path.is_file():
            return self._json(404, {"error": "not found"})
        data = path.read_bytes()
        self._send(200, data, "application/octet-stream",
                   {"Content-Disposition": f'attachment; filename="{name}"'})

    def _serve_zip(self, qs):
        run = self._run_dir(qs)
        if not run:
            return self._json(404, {"error": "not found"})
        outdir = run["dir"] / "out"
        import io
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as z:
            for f in sorted(outdir.iterdir()):
                if f.is_file():
                    z.write(f, f.name)
        data = buf.getvalue()
        self._send(200, data, "application/zip",
                   {"Content-Disposition": 'attachment; filename="jsdt_optimized.zip"'})

    # ---- POST ----
    def do_POST(self):
        u = urlparse(self.path)
        if u.path == "/api/cancel":
            qs = parse_qs(u.query)
            # drain any body so the connection stays clean
            length = int(self.headers.get("Content-Length") or 0)
            if length:
                self.rfile.read(length)
            rid = qs.get("run_id", [""])[0]
            jid = qs.get("job_id", [None])[0]
            ok = cancel_run(rid, jid)
            return self._json(200 if ok else 404, {"ok": ok})
        if u.path != "/api/run":
            return self._json(404, {"error": "not found"})
        length = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(length) if length else b""
        fields, files = parse_multipart(self.headers.get("Content-Type", ""), body)
        if not files:
            return self._json(400, {"error": "Choose at least one CSV or XLSX file."})
        if len(files) > MAX_FILES:
            return self._json(400, {"error": f"At most {MAX_FILES} files per run."})
        bad = [fn for _n, fn, _d in files if not fn.lower().endswith((".csv", ".xlsx"))]
        if bad:
            return self._json(400, {"error": "Inputs must be .csv or .xlsx: " + ", ".join(bad[:5])})
        try:
            parallelism = int(fields.get("parallelism", ["4"])[0])
        except (TypeError, ValueError):
            parallelism = 4
        parallelism = max(1, min(8, parallelism))
        try:
            cores = int(fields.get("cores_per_file", ["0"])[0])
        except (TypeError, ValueError):
            cores = 0
        settings = build_settings(fields)
        filenames = [fn for _n, fn, _d in files]
        data = [d for _n, _fn, d in files]
        run_id = start_run(filenames, data, settings, parallelism, cores)
        return self._json(200, {"run_id": run_id,
                                "jobs": [{"id": f"job_{i}", "filename": fn}
                                         for i, fn in enumerate(filenames, 1)]})


# --------------------------------------------------------------------------- #
# Front end (single page, inline; no external assets)
# --------------------------------------------------------------------------- #
INDEX_HTML = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>JSDT Optimizer — local</title>
<style>
  :root{
    --bg:#f6f7f9; --card:#fff; --ink:#1b1f24; --muted:#5b6673; --line:#e3e7ec;
    --accent:#2563eb; --accent-ink:#fff; --ok:#15803d; --okbg:#e8f6ec;
    --err:#b42318; --errbg:#fdecea; --bar:#dfe4ea; --chip:#eef2f7;
  }
  @media (prefers-color-scheme:dark){:root{
    --bg:#0f1318; --card:#171c23; --ink:#e8ecf1; --muted:#9aa6b2; --line:#272f39;
    --accent:#3b82f6; --accent-ink:#fff; --ok:#4ade80; --okbg:#133225;
    --err:#f87171; --errbg:#3a1d1d; --bar:#272f39; --chip:#212a34;
  }}
  *{box-sizing:border-box}
  body{margin:0;background:var(--bg);color:var(--ink);
       font:15px/1.5 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Helvetica,Arial,sans-serif}
  .wrap{max-width:900px;margin:0 auto;padding:24px 16px 72px}
  h1{font-size:22px;margin:0 0 2px} .sub{color:var(--muted);margin:0 0 20px;font-size:13px}
  .card{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:18px;margin-bottom:16px}
  #drop{border:2px dashed var(--line);border-radius:12px;padding:30px;text-align:center;cursor:pointer;
        transition:.15s;background:transparent}
  #drop.hot{border-color:var(--accent);background:color-mix(in srgb,var(--accent) 8%,transparent)}
  #drop b{color:var(--accent)}
  .files{list-style:none;margin:12px 0 0;padding:0}
  .files li{display:flex;justify-content:space-between;align-items:center;gap:10px;
            padding:6px 10px;background:var(--chip);border-radius:8px;margin-top:6px;font-size:13px}
  .files button{border:none;background:transparent;color:var(--err);cursor:pointer;font-size:16px;line-height:1}
  .row{display:flex;flex-wrap:wrap;gap:14px}
  .fld{display:flex;flex-direction:column;gap:4px;font-size:13px;min-width:130px}
  .fld label{color:var(--muted)} .fld input,.fld select{padding:7px 8px;border:1px solid var(--line);
        border-radius:8px;background:var(--card);color:var(--ink);font:inherit;font-size:13px}
  .checks{display:flex;flex-wrap:wrap;gap:12px 18px;margin-top:4px}
  .checks label{display:flex;gap:6px;align-items:center;font-size:13px;color:var(--ink)}
  details{margin-top:12px;border-top:1px solid var(--line);padding-top:12px}
  summary{cursor:pointer;color:var(--muted);font-size:13px;user-select:none}
  .btn{appearance:none;border:none;border-radius:10px;padding:11px 20px;font:inherit;font-weight:600;
       background:var(--accent);color:var(--accent-ink);cursor:pointer}
  .btn:disabled{opacity:.5;cursor:default}
  .btn.ghost{background:var(--chip);color:var(--ink)}
  .bar{height:8px;background:var(--bar);border-radius:6px;overflow:hidden;margin:8px 0}
  .bar>i{display:block;height:100%;width:0;background:var(--accent);transition:width .3s}
  .job{border:1px solid var(--line);border-radius:10px;padding:14px;margin-top:12px}
  .job h3{margin:0;font-size:14px;word-break:break-all}
  .meta{color:var(--muted);font-size:12px;margin-top:3px}
  .pill{display:inline-block;font-size:11px;font-weight:700;padding:2px 8px;border-radius:999px;vertical-align:middle;margin-left:6px}
  .pill.queued{background:var(--chip);color:var(--muted)}
  .pill.running{background:color-mix(in srgb,var(--accent) 16%,transparent);color:var(--accent)}
  .pill.done{background:var(--okbg);color:var(--ok)}
  .pill.error{background:var(--errbg);color:var(--err)}
  .pill.cancelled{background:var(--chip);color:var(--muted)}
  .jhead{display:flex;justify-content:space-between;align-items:flex-start;gap:10px}
  .mini{appearance:none;border:1px solid var(--line);background:var(--card);color:var(--err);
        border-radius:7px;padding:4px 10px;font:inherit;font-size:12px;font-weight:600;cursor:pointer;white-space:nowrap}
  .mini:hover{background:var(--errbg)}
  .dl{display:flex;flex-wrap:wrap;gap:8px;margin-top:10px}
  .dl a{font-size:12px;text-decoration:none;border:1px solid var(--line);border-radius:8px;padding:6px 10px;color:var(--ink);background:var(--card)}
  .dl a.form{border-color:var(--accent);color:var(--accent);font-weight:600}
  .errbox{background:var(--errbg);color:var(--err);border-radius:8px;padding:8px 10px;margin-top:8px;font-size:12px;white-space:pre-wrap;word-break:break-word}
  .top{display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap}
  .hint{font-size:12px;color:var(--muted);margin-top:6px}
  code{background:var(--chip);padding:1px 5px;border-radius:5px;font-size:12px}
</style>
</head>
<body>
<div class="wrap">
  <h1>JSDT Optimizer <span class="meta">local</span></h1>
  <p class="sub">Codon optimization / reverse-translation. Accepts flat templates, the gene-pool CSV, and MGF / Gene Pools order forms. Order forms also get a filled-in DNA form back.</p>

  <div class="card">
    <div id="drop">
      <div>Drag &amp; drop CSV / XLSX here, or <b>browse</b></div>
      <div class="hint">Up to 25 files. Order forms auto-detected.</div>
      <input id="file" type="file" accept=".csv,.xlsx" multiple hidden>
    </div>
    <ul id="files" class="files"></ul>
  </div>

  <div class="card">
    <div class="row">
      <div class="fld">
        <label title="How many files to optimize at the same time">Parallel files</label>
        <select id="parallelism">
          <option>1</option><option>2</option><option>3</option>
          <option selected>4</option><option>5</option><option>6</option><option>8</option>
        </select>
      </div>
      <div class="fld">
        <label title="CPU cores each file may use (0 = auto-split across the parallel files)">CPU cores / file</label>
        <input id="cores_per_file" type="number" min="0" step="1" value="0">
      </div>
      <div class="fld">
        <label>Rare-codon threshold</label>
        <input id="rare_codon_threshold" type="number" min="0" max="1" step="0.01" value="0.1">
      </div>
      <div class="fld">
        <label>Variants / sequence</label>
        <input id="num_optimizations" type="number" min="1" step="1" value="1">
      </div>
      <div class="fld">
        <label>Random seed (-1 = random)</label>
        <input id="random_seed" type="number" step="1" value="-1">
      </div>
    </div>
    <div class="checks">
      <label><input type="checkbox" id="res_only"> Preserve input DNA codons</label>
      <label><input type="checkbox" id="CAI"> High-CAI (prefer top codons)</label>
      <label><input type="checkbox" id="his_tag"> Avoid CATCATCAT repeat</label>
    </div>

    <details>
      <summary>Advanced settings</summary>
      <div class="row" style="margin-top:12px">
        <div class="fld"><label>GC window (bp)</label><input id="set_gc_window" type="number" value="50"></div>
        <div class="fld"><label>Global GC min %</label><input id="global_gc_min" type="number" value="25"></div>
        <div class="fld"><label>Global GC max %</label><input id="global_gc_max" type="number" value="64"></div>
        <div class="fld"><label>Local GC min %</label><input id="local_gc_min" type="number" value="35"></div>
        <div class="fld"><label>Local GC max %</label><input id="local_gc_max" type="number" value="68"></div>
        <div class="fld"><label>Repeat length</label><input id="repeat_length" type="number" value="10"></div>
        <div class="fld"><label>Max repair rounds</label><input id="max_repair_rounds" type="number" value="100"></div>
        <div class="fld">
          <label>Rare-codon policy</label>
          <select id="rare_codon_policy"><option value="fallback_to_best">fallback_to_best</option><option value="strict">strict</option></select>
        </div>
      </div>
      <div class="checks" style="margin-top:12px">
        <label><input type="checkbox" id="force_complexity"> Force complexity (extra repair attempts)</label>
        <label><input type="checkbox" id="max_hamming_distance_mode"> Maximize Hamming (variants)</label>
        <label><input type="checkbox" id="scramble_mode"> Scramble mode</label>
        <label><input type="checkbox" id="export_parquet"> Export parquet (needs pyarrow)</label>
      </div>
      <div class="fld" style="margin-top:12px;min-width:100%">
        <label>Additional IUPAC motifs to avoid (comma / semicolon / newline separated)</label>
        <input id="complexities" type="text" placeholder="e.g. GAATTC, GGTCTC">
      </div>
    </details>
  </div>

  <div class="top">
    <button id="run" class="btn" disabled>Optimize</button>
    <div id="runinfo" class="meta"></div>
  </div>

  <div id="results"></div>
</div>

<script>
const $=id=>document.getElementById(id);
let picked=[]; // {name, file}
const drop=$('drop'), fileInput=$('file');

drop.addEventListener('click',()=>fileInput.click());
drop.addEventListener('dragover',e=>{e.preventDefault();drop.classList.add('hot')});
drop.addEventListener('dragleave',()=>drop.classList.remove('hot'));
drop.addEventListener('drop',e=>{e.preventDefault();drop.classList.remove('hot');addFiles(e.dataTransfer.files)});
fileInput.addEventListener('change',()=>addFiles(fileInput.files));

function addFiles(list){
  for(const f of list){
    const ok=/\.(csv|xlsx)$/i.test(f.name);
    if(ok && !picked.some(p=>p.name===f.name && p.file.size===f.size)) picked.push({name:f.name,file:f});
  }
  if(picked.length>25) picked=picked.slice(0,25);
  renderFiles();
}
function renderFiles(){
  const ul=$('files'); ul.innerHTML='';
  picked.forEach((p,i)=>{
    const li=document.createElement('li');
    li.innerHTML=`<span>${p.name} <span class="meta">(${(p.file.size/1024).toFixed(0)} KB)</span></span>`;
    const b=document.createElement('button'); b.textContent='×'; b.title='remove';
    b.onclick=()=>{picked.splice(i,1);renderFiles()};
    li.appendChild(b); ul.appendChild(li);
  });
  $('run').disabled=picked.length===0;
}

const NUM=['parallelism','cores_per_file','rare_codon_threshold','num_optimizations','random_seed',
  'set_gc_window','global_gc_min','global_gc_max','local_gc_min','local_gc_max','repeat_length','max_repair_rounds'];
const SEL=['rare_codon_policy'];
const TXT=['complexities'];
const CHK=['res_only','CAI','his_tag','force_complexity','max_hamming_distance_mode','scramble_mode','export_parquet'];

$('run').addEventListener('click',async()=>{
  if(!picked.length)return;
  const fd=new FormData();
  picked.forEach(p=>fd.append('files',p.file,p.name));
  NUM.forEach(k=>fd.append(k,$(k).value));
  SEL.forEach(k=>fd.append(k,$(k).value));
  TXT.forEach(k=>fd.append(k,$(k).value));
  CHK.forEach(k=>fd.append(k,$(k).checked?'true':'false'));
  $('run').disabled=true; $('runinfo').textContent='Uploading…';
  let res;
  try{ res=await (await fetch('/api/run',{method:'POST',body:fd})).json(); }
  catch(e){ $('runinfo').textContent='Upload failed: '+e; $('run').disabled=false; return; }
  if(res.error){ $('runinfo').textContent='Error: '+res.error; $('run').disabled=false; return; }
  $('runinfo').textContent='Run '+res.run_id;
  poll(res.run_id);
});

function pill(state){return `<span class="pill ${state}">${state}</span>`;}
function fmtDur(sec){
  if(sec==null) return '';
  sec=Math.max(0,Math.floor(sec));
  const h=Math.floor(sec/3600), m=Math.floor((sec%3600)/60), s=sec%60;
  const p=n=>String(n).padStart(2,'0');
  return `${h}:${p(m)}:${p(s)}`;
}
async function cancelJob(runId,jobId){
  try{ await fetch('/api/cancel?run_id='+encodeURIComponent(runId)+'&job_id='+encodeURIComponent(jobId),{method:'POST'}); }catch(e){}
}
async function cancelAll(runId){
  try{ await fetch('/api/cancel?run_id='+encodeURIComponent(runId),{method:'POST'}); }catch(e){}
}

async function poll(runId){
  const results=$('results');
  let timer=setInterval(async()=>{
    let st;
    try{ st=await (await fetch('/api/status?run_id='+runId)).json(); }catch(e){ return; }
    if(st.error){clearInterval(timer);return;}
    results.innerHTML = renderRun(st, runId);
    if(st.all_done){
      clearInterval(timer);
      $('run').disabled=false;
      $('runinfo').textContent='Run '+runId+' — complete';
    }
  },1200);
}

function renderRun(st, runId){
  let anyOut = st.jobs.some(j=>j.outputs && j.outputs.length);
  let head = `<div class="card"><div class="top">
      <div><b>${st.jobs.length}</b> file(s) · up to <b>${st.parallelism}</b> in parallel
        ${st.all_done?pill('done'):pill('running')}</div>
      <div style="display:flex;gap:8px">
        ${st.all_done?'':`<button class="btn ghost" onclick="cancelAll('${runId}')">Stop all</button>`}
        ${anyOut?`<a class="btn ghost" style="text-decoration:none" href="/api/zip?run_id=${runId}">Download all (ZIP)</a>`:''}
      </div>
    </div></div>`;
  let cards = st.jobs.map(j=>{
    const pct = j.total ? Math.min(100, Math.round(100*j.current/j.total)) : (j.state==='done'?100:0);
    const counts = (j.total||j.success||j.failed)
      ? `${j.current||0}/${j.total||'?'} · ✓ ${j.success||0} · ✗ ${j.failed||0}` : '';
    const rate = j.rate ? ` · ${j.rate}/s` : '';
    const el = j.elapsed!=null ? ` · ${fmtDur(j.elapsed)}` : '';
    let dl='';
    if(j.outputs && j.outputs.length){
      dl='<div class="dl">'+j.outputs.map(o=>
        `<a class="${o.label.indexOf('form')>=0?'form':''}" href="/api/file?run_id=${runId}&name=${encodeURIComponent(o.name)}">⬇ ${o.label}</a>`
      ).join('')+'</div>';
    }
    const err = j.state==='error' ? `<div class="errbox">${(j.error||'failed').replace(/</g,'&lt;')}</div>`:'';
    const active = (j.state==='queued'||j.state==='running');
    const stop = active ? `<button class="mini" onclick="cancelJob('${runId}','${j.id}')">Stop</button>` : '';
    return `<div class="job">
      <div class="jhead"><h3>${j.filename} ${pill(j.state)}</h3>${stop}</div>
      <div class="bar"><i style="width:${pct}%"></i></div>
      <div class="meta">${counts}${rate}${el} ${j.message?('· '+j.message):''}</div>
      ${dl}${err}
    </div>`;
  }).join('');
  return head+cards;
}
</script>
</body>
</html>
"""


def main():
    port = int(os.environ.get("PORT", "8765"))
    host = os.environ.get("HOST", "127.0.0.1")
    prune_runs()  # clear leftovers from previous sessions up front
    ThreadingHTTPServer.allow_reuse_address = True   # port frees immediately on restart
    ThreadingHTTPServer.daemon_threads = True        # request threads never block shutdown
    httpd = ThreadingHTTPServer((host, port), Handler)
    url = f"http://{host}:{port}/"
    print(f"JSDT Optimizer web app v{APP_VERSION}")
    print(f"  engine : {WORKER}")
    print(f"  cores  : {CPU} detected   watchdog: {JOB_TIMEOUT or 'off'}")
    print(f"  serving: {url}  (Ctrl+C to stop)")
    if os.environ.get("JSDT_NO_BROWSER") != "1":
        threading.Thread(target=lambda: (time.sleep(0.6), webbrowser.open(url)), daemon=True).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nstopping… killing any running workers")
    finally:
        cleanup_all()        # never leave an orphaned optimizer process behind
        httpd.shutdown()


if __name__ == "__main__":
    main()
