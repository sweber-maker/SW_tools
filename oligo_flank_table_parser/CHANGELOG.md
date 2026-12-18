# Oligo flank table parser changelog

## 1.01 — 2026-12-18
- First release, replacing `originals/oligo_flank_parser_colab_2.ipynb`. That copy is kept with its saved run outputs (customer file name and sequences) removed.
- Upload only: the input-mode option and paste box are gone. One ▶ click; setup code is hidden, and a drag-and-drop / multi-file chooser processes files as soon as they are selected.
- Finds the sequence column automatically: the column whose cells below the header are all A/C/G/T sequences (8 bp or longer). Other columns are ignored when finding flanks.
- Output is the input table, in the same format, with every other column kept in place. Trimmed sequences replace the originals in the sequence column, and `5' Flank` / `3' Flank` columns are added at the right edge, with the shared flank repeated on every sequence row.
- Accepts .csv, .tsv, .txt, .xlsx and .xlsm. Output name: `<name>_flanks_v1.01.<ext>`.
- Large files are streamed to the kernel in slices and downloaded with Colab's downloader. The UI is dark-mode friendly.
