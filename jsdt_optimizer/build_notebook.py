#!/usr/bin/env python3
"""Rebuild the JSDT Optimizer Colab notebook from worker.py (single source of truth).

Usage:
    python jsdt_optimizer/build_notebook.py

Embeds the current worker.py as a gzip+base64 blob into the initialization cell and
writes JSDT_Optimizer_Colab_v<VERSION>.ipynb. worker.py is the authoritative engine;
the notebook is a thin loader plus the Colab run cell.
"""
import base64
import gzip
import json
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
WORKER = HERE / "worker.py"
CELL2_TMPL = HERE / "templates" / "cell2_init.py.tmpl"
CELL3 = HERE / "templates" / "cell3_runner.py"

CELL0_MD = (
    "# Fast Sequence Optimization v{VERSION}\n"
    "\n"
    "Classic Colab layout, one multi-file chooser (up to 10 CSV/XLSX files). "
    "Accepts the flat Name/Sequence/Organism templates **and** three added inputs: "
    "Twist **Multiplexed Gene Fragments** and **Gene Pools** order forms (multi-tab; host, "
    "up to 5 restriction sites and constant flanks are read automatically), and the "
    "**gene-pool CSV** (`id, organism, flank_five, sequence, flank_three, patterns_to_avoid`; "
    "all other columns ignored). Gene Pools is AA-only — DNA input is rejected. "
    "For an MGF or Gene Pools order form, an extra output `*_optimized_form.xlsx` is also "
    "produced: the same form re-emitted with the optimized DNA (MGF sequence list swapped "
    "to DNA; Gene Pools DNA tab filled with 5'+ORF+3'). "
    "Add an optional **`Parent DNA ORF`** column (flat templates) to codon-match a variant "
    "to a parent ORF as closely as the host and RE rules allow — amino-acid aligned, so CDR3 "
    "length differences keep the frameworks on both sides matched. "
    "A single **Codon selection mode** dropdown picks one strategy — **Standard** (usage-weighted), "
    "**Max CAI** (highest-usage codon), **Scramble** (max diversity), **RE-only** (preserve input "
    "codons), or **Max Hamming** (spread duplicate optimizations apart) — so the modes can no longer "
    "be combined in contradictory ways. Every run now reports the **CAI** of each optimized ORF "
    "(per-row column plus mean/min/max on the Summary sheet), in all modes. "
    "**CHO (Cricetulus griseus, TaxID 10029)** now resolves offline. "
    "Custom codon frequencies from an XLSX second worksheet when host is `custom`. "
    "Optional Force Complexity mode (off by default)."
)


def get_version() -> str:
    m = re.search(r'JSDT_VERSION\s*=\s*"([^"]+)"', WORKER.read_text())
    if not m:
        raise SystemExit("JSDT_VERSION not found in worker.py")
    return m.group(1)


def build() -> Path:
    version = get_version()
    worker_bytes = WORKER.read_bytes()
    compile(worker_bytes, "worker.py", "exec")  # fail fast on a broken engine
    blob = base64.b64encode(gzip.compress(worker_bytes, 9)).decode()

    cell2 = CELL2_TMPL.read_text().replace("{WORKER_B64}", blob).replace("{VERSION}", version)
    cell3 = CELL3.read_text()
    cell0 = CELL0_MD.replace("{VERSION}", version)

    nb = {
        "nbformat": 4,
        "nbformat_minor": 0,
        "metadata": {
            "colab": {"provenance": []},
            "kernelspec": {"name": "python3", "display_name": "Python 3"},
            "language_info": {"name": "python"},
        },
        "cells": [
            {"cell_type": "markdown", "metadata": {}, "source": [cell0]},
            {"cell_type": "code", "metadata": {}, "execution_count": None, "outputs": [], "source": [""]},
            {"cell_type": "code", "metadata": {}, "execution_count": None, "outputs": [], "source": [cell2]},
            {"cell_type": "code", "metadata": {}, "execution_count": None, "outputs": [], "source": [cell3]},
            {"cell_type": "code", "metadata": {}, "execution_count": None, "outputs": [], "source": [""]},
        ],
    }
    out = HERE / f"JSDT_Optimizer_Colab_v{version}.ipynb"
    out.write_text(json.dumps(nb, indent=1))

    # Verify the embedded engine round-trips exactly.
    rt = gzip.decompress(base64.b64decode(blob))
    assert rt == worker_bytes, "embedded worker does not round-trip"
    print(f"Wrote {out.name} (engine {len(worker_bytes)} bytes, v{version})")
    return out


if __name__ == "__main__":
    build()
