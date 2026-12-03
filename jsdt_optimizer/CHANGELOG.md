# JSDT Optimizer — Changelog

## 2.18

Added three input formats and an offline CHO codon table. No change to the optimization
math, output columns, or the flat-template path.

### Added
- **Multiplexed Gene Fragments (MGF) order form** support. Reads host and up to 5
  restriction sites from the "Order design and details" tab, one global
  upstream/downstream constant flank pair (applied as fixed prefix/suffix to every
  row), and variant sequences from the "Sequence Input" tab. DNA or AA input accepted.
- **Gene Pools order form** support. AA input only — DNA input is rejected with a clear
  message (it cannot be reverse-translated/optimized). Per-row 5′/3′ flanks and the ORF
  are read from the "AA Sequence Input" tab; the flank cells on the order tab are
  ignored. Host and up to 5 restriction sites come from the order tab.
- **Gene-pool CSV** template (`id, organism, flank_five, sequence, flank_three,
  patterns_to_avoid`). Only columns A and C–G are read; `seq_type` (B) and all
  downstream mode/flag columns (H onward) are ignored.
- **Offline CHO codon table** (`CHO_10029_USAGE`, *Cricetulus griseus*, TaxID 10029),
  recomputed from Kazusa per-codon counts. CHO now resolves instantly offline instead
  of depending on a live Kazusa download; TaxID 10029 added to the embedded
  bacterial/eukaryotic domain map (eukaryotic) so the domain lookup is also offline.
- Restriction-enzyme **variant normalization**: `-HF`, `-v2`/`-v1`, and `Nt.`/`Nb.`
  nicking names resolve to their base enzyme's authoritative recognition site.
- Restriction-site entries may now be a **literal IUPAC recognition sequence** (treated
  as a hard, priority-0 RE target), used as a fallback when an order-form enzyme name
  cannot be resolved.

### Changed
- `N/A` and `Other` host selections are rejected with a specific, actionable error
  (previously an opaque "unrecognized organism").
- Submission-form sequence tabs stop scanning after a run of blank rows, so the
  inflated sheet dimension on these templates no longer forces a scan of hundreds of
  thousands of empty rows.

### Notes
- The customer "Restriction Enzymes" reference sheet has a misaligned
  recognition-sequence column for ~14 rows and the `-HF`/`-v2` region; the engine's
  name-based sites are authoritative. See `MAPPING_REPORT.md`.
- Validated end-to-end on the MGF (1,688 seqs), Gene Pools (2,000 seqs) and gene-pool
  CSV fixtures: 100% success, flanks correctly applied, hosts and RE sites resolved.
  26 synthetic unit/integration tests pass offline.

## 2.17 and earlier
See the Drive notebook history. v2.17: classic Colab layout, multi-file chooser (up to
10 CSV/XLSX), custom codon frequencies from an XLSX second worksheet, optional Force
Complexity mode.
