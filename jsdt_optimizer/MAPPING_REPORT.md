# Dropdown mapping audit — v2.18

Every selectable host and restriction enzyme offered by the MGF and Gene Pools order
forms was checked against the engine's resolvers. This is the evidence behind the
host/RE handling in v2.18.

## Host dropdown (N/A, E. coli, Human, CHO, Mouse, S. cerevisiae, Other)

| Dropdown value | Kazusa TaxID | Codon table | Status |
|----------------|--------------|-------------|--------|
| E. coli | 155864 | `e_coli_316407` (built-in override) | ✅ offline |
| Human | 9606 | `h_sapiens_9606` | ✅ offline (bundled) |
| Mouse | 10090 | `m_musculus_10090` | ✅ offline (bundled) |
| S. cerevisiae | 4932 | `s_cerevisiae_4932` | ✅ offline (bundled) |
| CHO | 10029 | `CHO_10029_USAGE` (embedded in v2.18) | ✅ offline (was network-only) |
| N/A | — | — | ⛔ rejected (cannot optimize) |
| Other | — | — | ⛔ rejected (pick a host or numeric TaxID) |

`python-codon-tables` ships only 9 tables and **no CHO**; before v2.18 CHO depended on a
live Kazusa download (and failed on restricted networks). v2.18 embeds the authentic
Kazusa *Cricetulus griseus* (10029) table, recomputed to exact per-amino-acid fractions
from the Kazusa per-codon counts.

## Restriction-enzyme catalog ("Restriction Enzymes" sheet, 267 entries)

- **224** resolve directly by name against the engine reference (local
  `COMMON_RE_SITES` + Biopython `Bio.Restriction`).
- **41 names** are not in the reference. These are catalog variants/placeholders:
  NEB high-fidelity (`-HF`), version (`-v2`) and nicking (`Nt.`/`Nb.`) names, homing
  endonucleases (`I-SceI`, `PI-PspI`, …), and non-enzymes (`None`, `Other`). v2.18
  normalizes `-HF`/`-v2`/`Nt.`/`Nb.` to the base enzyme (same recognition site); the
  rest fall back to the recognition-sequence cell, or are rejected if that is not valid
  IUPAC DNA.

### ⚠ Data-quality finding (customer spreadsheet)

The sheet's **recognition-sequence column is wrong/misaligned for ~14+ rows** — the
enzyme name is correct but the adjacent sequence belongs to a different enzyme, e.g.:

| Enzyme | Sheet sequence | Correct site |
|--------|----------------|--------------|
| ApeKI | `GACGTC` | `GCWGC` |
| BfuAI | `GTMKAC` | `ACCTGC` |
| BsoBI | `GGTACC` | `CYCGRG` |
| HpaII | `CTGAAG` | `CCGG` |
| Sau3AI | `GTGCAC` | `GATC` |
| PaeR7I | `ACCGGT` | `CTCGAG` |
| SalI-HF | `GGGCCC` | `GTCGAC` |
| NotI-HF | `AGCGCT` | `GCGGCCGC` |

Because of this, v2.18 resolves order-form RE selections **by enzyme name**
(authoritative site), not by the spreadsheet's sequence column. The recognition
sequence is used only as a fallback when a name cannot be resolved at all. Fixing the
spreadsheet's sequence column is a separate task on the form itself; the optimizer no
longer trusts it.

## How to reproduce

The audit script is not committed (it reads customer workbooks, which stay out of
GitHub). Re-run it against a form workbook with `worker.py`'s
`resolve_reference_enzyme`, `normalize_host_input` and `resolve_kazusa_input`.
