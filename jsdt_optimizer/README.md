# JSDT Optimizer — v2.21

Fast codon optimization / reverse-translation tool. `worker.py` is the engine; the
Colab notebook (`JSDT_Optimizer_Colab_v2.21.ipynb`) is a thin loader that embeds the
engine as a gzip+base64 blob plus the Colab run cell.

> The engine source lives only here (and historically as a Drive Colab notebook). Keep
> raw customer workbooks, sequences and converted outputs **out of GitHub** (see the
> repo `AGENTS.md`). The tests use synthetic fixtures only.

## What v2.21 adds — one codon-selection mode + always-on CAI

### Codon selection mode (single dropdown)

The codon-selection strategy was previously **four independent checkboxes** (`CAI`,
`scramble_mode`, `res_only`, `max_hamming_distance_mode`) that could be ticked in
contradictory combinations (e.g. CAI **and** Scramble, which are antithetical) and were
then silently resolved by implicit precedence inside the engine. They are now one
mutually-exclusive **Codon selection mode** dropdown in the run cell:

| Mode | What it does | When to use it |
|------|--------------|----------------|
| **Standard (match usage)** *(default)* | Samples synonymous codons weighted by the host's Kazusa usage. Multiple duplicates give different valid designs. | The normal choice — natural-looking, usage-realistic sequences. |
| **Max CAI** | Always takes the highest-usage allowed codon (`use_best_codon`), maximizing the codon adaptation index. | When you want the single most "adapted" sequence per protein. |
| **Scramble** | Uniform-random synonymous codons, **rare codons allowed** — maximum codon diversity, ignores usage. | Diversity / de-biasing; deliberately *low* CAI. Antithetical to Max CAI. |
| **RE-only** | Keeps the **input DNA codons** and only changes codons that sit inside a restriction-site / motif / GC violation. DNA input only. | Touch an existing construct as little as possible. A `Parent DNA ORF`, if given, takes priority over this. |
| **Max Hamming** | Spreads a **set of duplicate optimizations** as far apart as possible in codon space. | Needs **Number of duplicate optimizations > 1**; building a maximally-diverse variant set. |

The dropdown is translated one-hot into the engine's existing four booleans in the run
cell, so `worker.py` and every direct caller are unchanged — the modes simply can no
longer be combined incoherently. "Max Hamming" with only one duplicate prints a note and
behaves like Standard.

### Always-on CAI reporting

Every run now reports the **Sharp–Li codon adaptation index (CAI)** of each optimized ORF
against the host table, **in all modes** (it had not actually been emitted anywhere before):

- a per-row **`CAI`** column in the Results sheet (0–1; 1.0 = the most-frequent codon everywhere);
- **Mean / Min / Max CAI (optimized)** on the Summary sheet.

It is computed from the final, post-repair ORF, so it reflects what was actually shipped —
high under Max CAI (~1.0), moderate under Standard, and intentionally low under Scramble, which
is the useful confirmation that Scramble did its job. The cost is one `log` per codon, so it is
negligible even on the 2,000-sequence order forms and is never gated behind a toggle.

## What v2.20 adds — parent-ORF matching

Optional: codon-optimize a variant so its DNA matches a **parent ORF** as closely as the
host and RE/complexity rules allow, tolerating length differences (e.g. CDR3 indels with
fixed frameworks). Add a per-row **`Parent DNA ORF`** column (flat templates only for now;
aliases `parent_dna_orf` / `parent_orf`). Blank → normal optimization.

- The variant is globally aligned to the parent **at the amino-acid level** (Biopython
  `PairwiseAligner`, affine gaps — no new dependency), so conserved frameworks **both
  upstream and downstream** of a length-variable region re-register onto the parent instead
  of drifting out of position after the first indel.
- Per residue: conserved → reuse the parent codon verbatim; substituted → host-legal
  synonymous codon nearest (nt Hamming) the parent's (ties toward usage); inserted →
  optimized normally.
- **RE / motif / GC rules remain hard constraints.** The parent codons are only the seed;
  `repair_orf` still removes sites/motifs/GC violations and, in parent mode, prefers the
  legal replacement closest to the parent (minimal drift). Non-parent runs are byte-identical.
- Results gain, only when the column is present: `Parent DNA Identity (%)`,
  `Parent Codons Reused`, `Parent Codons Substituted`, `Residues Inserted vs Parent`,
  `Residues Deleted vs Parent`. Template: `template_jsdt_parent_match.csv`.

## What v2.18 adds

Three input formats in addition to the existing flat templates, plus an offline CHO
codon table. See [`CHANGELOG.md`](CHANGELOG.md) and the dropdown audit in
[`MAPPING_REPORT.md`](MAPPING_REPORT.md).

### Accepted inputs (auto-detected)

| Input | Detect | Host / RE | Flanks | Sequence source | DNA/AA |
|-------|--------|-----------|--------|-----------------|--------|
| Flat template (XLSX/CSV) | row-1 headers | per row | per row | the sheet | DNA or AA (per row) |
| Gene-pool CSV | `id,organism,flank_five,sequence,flank_three,patterns_to_avoid` headers | per row | per row | the CSV | DNA or AA |
| **MGF order form** | "MULTIPLEXED GENE FRAGMENTS" title + `Sequence Input` tab | once, on order tab | **one global pair** (upstream/downstream constant flank cells), applied to every row | `Sequence Input` tab | DNA **or** AA |
| **Gene Pools order form** | "GENE POOL" title + `AA Sequence Input` tab | once, on order tab | **per row** from the AA tab (cols B/D); order-tab flank cells ignored | `AA Sequence Input` tab (ORF in col C) | **AA only — DNA is rejected** |

For the two order forms the adapter normalizes everything into the engine's canonical
columns (`Name, Fixed 5' DNA flank, Sequence (AA or DNA), Fixed 3' DNA flank,
RE Sites to Avoid, Organism of Expression`), then the existing per-row pipeline runs
unchanged.

### Outputs

Every run writes the results workbook (`<stem>_optimized.xlsx`), the sequence list
(`<stem>_optimized_list.xlsx`), and — when enabled — a parquet export. **New in v2.19:**
when the input is an MGF or Gene Pools order form, the run *also* writes the submitted
form back out with the optimized DNA in place, as `<stem>_optimized_form.xlsx`:

- **MGF** — the `Sequence Input` tab's Sequence column is swapped to each variant's
  optimized **ORF DNA** (the constant flanks stay in their order-tab cells), and the
  order tab's `DNA or AA VARIANT SEQUENCES?` field is set to `DNA`.
- **Gene Pools** — the empty `DNA Sequence Input` tab is filled with `Name` + the full
  construct **5′ flank + optimized ORF + 3′ flank**; the `AA Sequence Input` tab is left
  intact.

The original results/list outputs are unchanged — this is an additional file, bundled
into the same download ZIP. Rows that fail optimization keep their name/position with a
blank sequence cell; the failure reason is in the results workbook as always.

**Gene-pool CSV note:** only columns A and C–G are read
(`id, organism, flank_five, sequence, flank_three, patterns_to_avoid`). Column B
(`seq_type`) and every column from H onward (`preserved_sites`, `product_type`,
`gene_repair_mode_from_hub`, the `*_only` / `skip_*` flags, `gene_score_cutoff`, …)
are ignored.

### Host dropdown → Kazusa codon table

`E. coli, Human, CHO, Mouse, S. cerevisiae` all resolve **offline**. CHO
(*Cricetulus griseus*, TaxID 10029) is embedded in `worker.py` as `CHO_10029_USAGE`
(fractions recomputed from Kazusa per-codon counts for species 10029), because
`python-codon-tables` ships no CHO table. `N/A` and `Other` are rejected with a clear
message — they cannot be codon optimized; pick a specific host or enter a numeric
Kazusa TaxID.

### Restriction sites

Up to 5 sites are captured from an order form. Each is resolved **by enzyme name**
against the authoritative reference (the engine's site table is correct where the
customer spreadsheet's recognition-sequence column is not — see `MAPPING_REPORT.md`),
with NEB variant handling (`-HF`, `-v2`, `Nt.`/`Nb.` nicking all map to the base
enzyme). If a name can't be resolved, the adjacent recognition-sequence cell is used
as a literal IUPAC site. A populated entry that is neither a known enzyme nor a valid
IUPAC site **blocks the run** — sites are never silently dropped. Duplicates are
collapsed.

## Build the notebook

`worker.py` is the single source of truth. After editing it:

```sh
python jsdt_optimizer/build_notebook.py
```

This re-embeds the engine, bumps nothing (version comes from `JSDT_VERSION` in
`worker.py`), verifies the blob round-trips, and writes
`JSDT_Optimizer_Colab_v<version>.ipynb`.

## Test

```sh
python -m pip install -r jsdt_optimizer/requirements.txt pytest
python -m pytest jsdt_optimizer/tests/ -q
```

All tests are offline (every host they use is bundled or embedded) and use only
synthetic workbooks.
