# Barcode Generator — Colab v2.5 (Adaptive Attempts)

Generates a library of DNA barcodes that are mutually distinct (minimum Hamming
distance) and pass a set of sequence-quality filters. It automatically grows its
attempt budget based on the observed acceptance rate, so it won't quit early on a
feasible-but-slow target, while runtime and attempt ceilings prevent runaway runs.

- **Notebook:** `Barcode_Generator_Colab_v2.5_Adaptive_Attempts.ipynb`
- **Open in Colab:** upload the notebook to [Google Colab](https://colab.research.google.com/).
- **Input:** none — this tool takes **settings only** (no upload file, so no input template).
- **Output:** `barcode_library_outputs.zip` (downloads automatically).

## How to run

1. Adjust the settings in the single form cell.
2. Press **▶ once**. It installs ViennaRNA (only if structure screening is on),
   generates the library, prints a rejection summary + preview, and downloads the ZIP.

## Settings and accepted values

| Setting | Default | Accepted values / notes |
|---|---|---|
| `BARCODE_LENGTH` | `19` | Integer 1–10000 (bases). |
| `NUMBER_OF_BARCODES` | `1000` | Positive integer — how many to generate. |
| `MIN_HAMMING_DISTANCE` | `4` | Integer 1–`BARCODE_LENGTH`. Minimum differences between any two barcodes. |
| `GC_RANGE` | `"45-55"` | `"min-max"` percent string, e.g. `40-60`. |
| `MAX_HOMOPOLYMER` | `5` | Positive integer — longest allowed single-base run. |
| `AVOID_RBS` | `True` | Avoid bacterial ribosome-binding (Shine-Dalgarno) motifs. |
| `AVOID_POLY_A_SIGNALS` | `True` | Avoid polyadenylation signal variants (and reverse complements). |
| `AVOID_SECONDARY_STRUCTURE` | `True` | Screen RNA folding (ViennaRNA). Threshold is auto-scaled to length. |

Advanced constants (random seed, attempt/runtime ceilings, RBS/PAS motif lists) live in
the hidden engine section and rarely need changing.

### What the filters do

- **GC content** — keeps barcodes within `GC_RANGE`.
- **Homopolymer** — rejects runs longer than `MAX_HOMOPOLYMER`.
- **Polyadenylation signals** — rejects the 12 canonical PAS variants (+ reverse complements).
- **RBS motifs** — rejects Shine-Dalgarno-like motifs (+ reverse complements).
- **Hamming distance** — enforces `MIN_HAMMING_DISTANCE` via an exact pigeonhole index.
- **RNA secondary structure** — rejects barcodes whose predicted MFE is below an
  automatic length-scaled cutoff (`-0.25 kcal/mol per nt`). This is a screening
  heuristic, **not** a validated structural guarantee.

## Output (`barcode_library_outputs.zip`)

| File | Contents |
|---|---|
| `barcode_library_barcodes.csv` | Accepted barcodes with `gc_percent` and `rna_mfe_kcal`. |
| `barcode_library_summary.csv` | Requested/accepted counts, attempts, acceptance %, per-filter rejections. |
| `barcode_library_settings.json` | The exact effective settings used. |
| `barcode_library_diagnostics.txt` | Status and tuning suggestions if the target wasn't fully met. |

If the target can't be reached, the run still returns a **partial** library plus a stop
reason and concrete suggestions (widen GC range, lower Hamming distance, etc.).
