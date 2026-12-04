# JSDT Optimizer — local web app (v1.01)

A small, **dependency-free** (Python standard library only) web front end for the
JSDT optimizer. Drop in CSV / XLSX files, pick settings, and run several at once.
Each file is handed to the existing `../worker.py` engine as a subprocess, so the
results are identical to the Colab notebook — including the v2.19 filled order-form
output for MGF / Gene Pools inputs.

## Requirements

- Python 3.9+
- The engine's own packages: `openpyxl`, `biopython`, `pandas`
  (`pip install -r ../requirements.txt`). `pyarrow` is only needed if you tick
  **Export parquet**.
- **No web framework** — the app uses only the standard library.

## Run

From this folder:

```bash
python3 app.py
```

It prints a URL (default <http://127.0.0.1:8765>) and opens your browser. Then:

1. Drag & drop (or browse) up to 25 CSV / XLSX files.
2. Set **Parallel files** (default **4**) and any optimizer settings.
3. Click **Optimize**. Watch per-file progress; download each output or **Download all (ZIP)**.

Helper launchers: `./run.sh` (macOS/Linux) or `run.bat` (Windows) just call `python3 app.py`.

### Options

```bash
PORT=9000 python3 app.py        # change the port
HOST=0.0.0.0 python3 app.py     # expose on the LAN (default is localhost only)
JSDT_NO_BROWSER=1 python3 app.py # don't auto-open a browser
JSDT_WORKER=/path/worker.py python3 app.py  # point at a specific engine
```

## Parallelism & CPU

- **Parallel files** = how many inputs run at the same time (1–8, default 4).
- **CPU cores / file** = cores each worker may use. `0` (default) **auto-splits** your
  machine's cores across the parallel files (e.g. 4 cores ÷ 4 files = 1 core each). A
  single big file with `0` cores and 1 parallel file uses all cores. Set a specific
  number to override. Each worker only uses multiple cores past ~400 sequences.

## Outputs

Every file produces `<name>_optimized.xlsx` (results) and `<name>_optimized_list.xlsx`.
**MGF / Gene Pools order forms** also produce `<name>_optimized_form.xlsx` — the submitted
form re-emitted with the optimized DNA (MGF sequence list swapped to DNA + designator
flipped; Gene Pools DNA tab filled with 5′+ORF+3′). Files land in `runs/<run_id>/out/`
and are also downloadable from the page.

## Notes

- Binds to `127.0.0.1` by default (local only). Use `HOST=0.0.0.0` deliberately if you
  want other machines on your network to reach it.
- `runs/` holds uploaded inputs and generated outputs; it is git-ignored. Delete it any
  time to reclaim space.

## Stopping runs

- **Stop** on a file cancels just that file; **Stop all** cancels the whole run — both
  without taking the server down. Stopping kills the worker's entire process tree
  (parent + parallel children), so nothing is left running.
- `Ctrl+C` in the terminal stops the server and kills any running workers on the way out.
- Runs are fully isolated (each gets its own worker-slot pool), so a stuck or stopped run
  can never block a future run. Old run folders are auto-pruned (keep the newest
  `JSDT_MAX_RUNS`, default 25) so disk never fills.
- Optional watchdog: set `JSDT_JOB_TIMEOUT=<seconds>` to auto-stop any single file that
  runs longer than that (0 = off, the default).

## Changelog

- **1.02** — Stop button per file + Stop all; elapsed shown as H:MM:SS; robustness:
  process-tree kills, per-run isolation, shutdown cleanup, run-folder pruning, optional
  per-file watchdog.
- **1.01** — initial release: stdlib web UI, drag-and-drop + multi-file chooser,
  N-way parallel runs, live progress, per-file + ZIP downloads, filled order-form output.
