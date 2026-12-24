# Oligo flank parser · 1.10

[**Open in Google Colab**](https://colab.research.google.com/github/sweber-maker/SW_tools/blob/main/oligo_flank_parser/Oligo_Flank_Parser.ipynb)

Finds the shared 5′ and 3′ constant flanks in a set of oligos, trims them off, and fills in a Twist **Multiplexed Gene Fragments (MGF) submission form** (current form: **Oct 2026**).

## Use it
1. Open the Colab link and click **▶ Start oligo flank parser** once.
2. Drop one or more files on the upload area, or click **Choose files**. Parsing starts automatically.
3. Each file downloads as `<name>_parsed_v1.10.zip`.

### Very large files (hundreds of MB)
The browser upload is the slow and fragile part, and a split pool's ZIP is too big to come back through it. Use the notebook's **second cell** instead: paste the file's Drive path (`MyDrive/CH437/CH437b_v0.2_codon_opt_table_optimized.xlsx`) or its sharing link into `FILE` and run it. The runtime reads the file from Drive — mounting it, or downloading the link with `gdown` — parses it from disk, and writes the ZIP back beside the input in Drive (or into `OUTPUT_FOLDER`). Nothing passes through the browser in either direction; results under 50 MB are also downloaded for convenience.

## Inputs
| Input | How it is read |
|---|---|
| MGF submission form (.xlsx) | `Sequence Input` tab: names in column A, sequences in column B from row 3. |
| Codon-optimisation output (.xlsx) with a `Results` tab | Only that tab is read; every other tab (e.g. `Summary`) is ignored and nothing from it reaches the output. Names from `Name`, sequences from `Optimized Sequence` (flanks included, so they are detected and trimmed back to the ORF). Rows whose `Success/Failure` is not `SUCCESS` stop the run. |
| Codon-optimisation output (.xlsx) with a `Results` tab | Only that tab is read; every other tab (e.g. `Summary`) is ignored and nothing from it reaches the output. Names from `Name`, sequences from `Optimized Sequence` (flanks included, so they are detected and trimmed back to the ORF). Rows whose `Success/Failure` is not `SUCCESS` stop the run. |
| Sequence list (.csv, .tsv, .xlsx) | One sequence per row. The longest DNA cell in a row is the sequence, and the first non-DNA cell is its name. Header rows are skipped. |
| FASTA (.fasta, .fa, .fna, .fas) | Header lines become names. Sequences can wrap across lines. |
| Text (.txt) | One sequence per line, optionally `name<tab>sequence`. |

A plain list (for example a `name,sequence` CSV) is placed into the blank Oct 2026 form in [`templates/MGF_SubmissionForm_Oct_2026.xlsx`](templates/MGF_SubmissionForm_Oct_2026.xlsx). A filled form, Oct 2026 or the older Mar 2026 layout, is filled in place so the customer's shipping, billing and order details are kept.

## Outputs (in the ZIP)
- `<name>_parsed_v1.10.xlsx`: the MGF form. The upstream flank goes in *Order design and details* D15, the downstream flank in D18 (D14/D17 on a Mar 2026 form), DNA is selected in D10 for a plain list, and names and trimmed sequences go in *Sequence Input* columns A and B, contiguously from row 3. Everything else in the form is left unchanged, and its checks (flank length and GC, fragment count, min/max full length, 15% spread, invalid characters) recalculate when the file is opened. Project name and the other order details are left for the customer.
- `<name>_parsed_v1.10.csv`: columns `Name, 5' Flank, Sequence, 3' Flank`. Unnamed rows get `seq_001`, `seq_002`, and so on.

A pool larger than one form holds (696,000 sequences) is **split evenly across as many forms as it needs** (the same plan as the oligo file splitter: as few files as possible, rows shared out equally — 1.5M sequences become three forms of 500,000, not 696,000 / 696,000 / 108,000): `<name>_parsed_v1.10_part1of6.xlsx` and its CSV, and so on in sheet order, plus `<name>_parsed_v1.10_manifest.csv` listing each part, its sequence count, its first and last name, and the flanks. Every part carries the same flanks and is a complete, orderable form.

## Rules
- 5′ flank = longest prefix shared by every sequence. 3′ flank = longest shared suffix of what remains, so the two flanks never overlap.
- The flank and format cells are found by their labels in column B, so a form whose rows move between releases is still filled correctly.
- If the form already has flanks, the newly found shared sequence is added inside them, so every full oligo is unchanged.
- Rejected: AA-format forms, `Results` tabs containing a failed optimisation row, non-DNA sequences, fewer than two sequences, and any sequence that would be entirely flank (for example, duplicates).
- Warning (still produces output): a `Fixed 5'/3' DNA flank` declared in a `Results` tab that is not shared by every optimised sequence, a flank shorter than 20 bp (the form's minimum), non-ACGT characters, or an input form in the older Mar 2026 layout.

## Large pools
The parser streams from end to end, so pool size costs time, not memory. The upload is spooled to a file on the kernel's disk; a `Results` tab is read straight from the sheet XML (openpyxl is not used for it) and any shared-string table is spooled to disk too, so only 8 bytes per string stay in RAM; the input is walked twice, once to find the flanks and once to write the output, and nothing but the running flanks is kept; each part's sequences are spooled to its CSV and streamed from there into its form; and every finished file is added to the ZIP from disk. The ZIP is handed to the browser by path, so the output never becomes bytes in the kernel either.

Big forms are handled by streaming the input and regenerating the Sequence Input tab rather than editing its ~700,000 blank rows, so a 400,000-sequence form parses in well under a minute. In Colab the file is read in ~1.5 MB slices and streamed to the kernel (with a progress indicator), and the parsed ZIP is written on the kernel and delivered with Colab's own downloader (saved to `/content`), so large transfers never overload the memory-limited output frame. If the runtime does die, the page says so and what to do, instead of showing a JavaScript error. The stale calculation chain is dropped and the workbook is marked for full recalculation, so counts and lengths recompute the first time Excel opens it.

## Developers
```bash
python oligo_flank_parser.py input1.xlsx list.fasta -o out/
```
```bash
python -m unittest discover -s tests -v
```
- `build_notebook.py <commit>` rebuilds the notebook by embedding `oligo_flank_parser.py` and `upload.html`. It pins the template download to that commit and checks its SHA-256. A test fails if the notebook and the module drift apart.
- Customer example workbooks stay outside GitHub. `tests/private_fixtures.json` lists their hashes and expected results. Set `OFP_PRIVATE_FIXTURES=<folder>` to run them; without it the test is reported as skipped, not passed. Latest results: [`tests/test_results_v1.10.txt`](tests/test_results_v1.10.txt).
- [Changelog](CHANGELOG.md). The original notebook is preserved in [`originals/`](originals/).
