# Oligo flank parser changelog

## 1.01 — 2026-12-04
- First release, replacing `originals/oligo_flank_parser_colab_1.ipynb` (kept for reference).
- One ▶ click in Colab: setup is hidden and a drag-and-drop / multi-file chooser processes files as soon as they are selected.
- Input-mode option and paste box removed. Accepts a filled Twist MGF submission form (`Sequence Input` tab), or a plain sequence list in .csv/.tsv, .xlsx, FASTA or .txt.
- Outputs per file (in one ZIP): `<name>_parsed_v1.01.xlsx` (MGF form with flanks in D14/D17 and trimmed sequences in column B) and `<name>_parsed_v1.01.csv` (Name, 5' Flank, Sequence, 3' Flank).
- Form edited at XML level to preserve formulas, dropdowns, protection and images. Cached formula results are cleared so lengths and counts recalculate on open.
- Flanks already filled in on a form are kept, and the newly found shared sequence is added inside them, so every full oligo stays the same.
- Rejects AA forms, non-DNA sequences, fewer than two sequences, and sequences that would be entirely flank. Warns when a flank is under 20 bp or contains non-ACGT characters.
