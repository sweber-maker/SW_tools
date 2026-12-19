"""Tests for the JSDT Optimizer v2.18 input adapters, host mapping, and RE handling.

All fixtures are synthetic (no customer data). Every host exercised here resolves
offline (E. coli, CHO, Human, Mouse, S. cerevisiae are bundled or embedded), so the
suite does not touch the network.

Run:  python -m pytest jsdt_optimizer/tests/ -q
"""
import csv
import importlib.util
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest
from openpyxl import Workbook

HERE = Path(__file__).resolve().parent
WORKER = HERE.parent / "worker.py"

spec = importlib.util.spec_from_file_location("jsdt_worker", WORKER)
W = importlib.util.module_from_spec(spec)
spec.loader.exec_module(W)


# --------------------------------------------------------------------------- #
# Synthetic workbook builders
# --------------------------------------------------------------------------- #
def _mgf(host="E. coli", dna_or_aa="DNA", re_rows=None, seqs=None,
         up="CAATCCGCCCTCACTACAACCG", dn="CTACTCTGGCGTCGATGAGGGA"):
    wb = Workbook()
    od = wb.active
    od.title = "Order design and details"
    od["A1"] = "MULTIPLEXED GENE FRAGMENTS DESIGN DETAILS"
    od["B10"] = "DNA or AA VARIANT SEQUENCES?"; od["D10"] = dna_or_aa
    od["B11"] = "ORGANISM OF EXPRESSION (AA INPUT ONLY)"; od["D11"] = host
    od["B14"] = "UPSTREAM CONSTANT FLANK  (20+ BP)"; od["D14"] = up
    od["B17"] = "DOWNSTREAM CONSTANT FLANK (20+ BP)"; od["D17"] = dn
    od["B31"] = "RESTRICTION SITES TO AVOID"
    od["B34"] = "Enzyme"; od["D34"] = "Sequence"
    for i, (nm, sq) in enumerate(re_rows or [], start=35):
        od.cell(row=i, column=2, value=nm)
        od.cell(row=i, column=4, value=sq)
    si = wb.create_sheet("Sequence Input")
    si["A1"] = "instructions"; si["A2"] = "Name"; si["B2"] = "Sequence"
    for i, (nm, sq) in enumerate(seqs or [("VH1", "GAGTCACGTGCAAAGATCACGACA")], start=3):
        si.cell(row=i, column=1, value=nm)
        si.cell(row=i, column=2, value=sq)
    p = Path(tempfile.mktemp(suffix=".xlsx")); wb.save(p); return p


def _genepools(host="E. coli", dna_or_aa="AA", aa_rows=None):
    wb = Workbook()
    od = wb.active
    od.title = "Order Design and Details"
    od["A1"] = "GENE POOL DESIGN DETAILS"
    od["B10"] = "DNA or AA VARIANT SEQUENCES?"; od["D10"] = dna_or_aa
    od["B11"] = "ORGANISM OF EXPRESSION (AA INPUT ONLY)"; od["D11"] = host
    od["B19"] = "UPSTREAM CONSTANT FLANK (5'->3')"; od["D19"] = "IGNOREDFLANK"
    od["B20"] = "DOWNSTREAM CONSTANT FLANK  (5'->3')"; od["D20"] = "IGNOREDFLANK"
    od["B28"] = "RESTRICTION SITES TO AVOID"
    od["B31"] = "Enzyme"; od["D31"] = "Sequence"
    dna = wb.create_sheet("DNA Sequence Input"); dna.append(["Name", "Sequence"])
    aa = wb.create_sheet("AA Sequence Input")
    aa.append(["Name", "5' constant flank (DNA)", "ORF sequence", "3' constant flank (DNA)"])
    for row in (aa_rows or [("1", "actcgcggcc", "EVQLVESGGGLVQPGG", "gcggccgca")]):
        aa.append(list(row))
    p = Path(tempfile.mktemp(suffix=".xlsx")); wb.save(p); return p


def _adapt(path):
    out = Path(tempfile.mktemp(suffix=".csv"))
    W._adapt_submission_form(Path(path), out)
    rows = list(csv.reader(open(out)))
    return rows[0], rows[1:]


# --------------------------------------------------------------------------- #
# Host dropdown mapping
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("name,taxid", [
    ("E. coli", 155864), ("Human", 9606), ("CHO", 10029),
    ("Mouse", 10090), ("S. cerevisiae", 4932), ("Cricetulus griseus", 10029),
])
def test_host_dropdown_resolves_offline(name, taxid):
    tx, _disp = W.normalize_host_input(name)
    assert tx == taxid
    resolved_taxid, table, display = W.resolve_kazusa_input(tx, None)
    usage = W.load_codon_usage(table)
    # every amino acid present and normalized to sum ~1
    assert set("ACDEFGHIKLMNPQRSTVWY").issubset(usage.keys())
    assert display


def test_cho_table_is_embedded_and_valid():
    usage = W.load_codon_usage(W.CHO_10029_USAGE)
    for aa in "ACDEFGHIKLMNPQRSTVWY*":
        assert aa in usage
        assert abs(sum(usage[aa].values()) - 1) < 0.05


@pytest.mark.parametrize("bad", ["N/A", "Other", "", "none"])
def test_na_and_other_hosts_blocked(bad):
    with pytest.raises(ValueError):
        W._host_from_form([[None, "ORGANISM OF EXPRESSION (AA INPUT ONLY)", None, bad]])


# --------------------------------------------------------------------------- #
# Restriction-enzyme resolution (names, variants, literal sites)
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("name,base,site", [
    ("AatII", "AatII", "GACGTC"),
    ("NotI-HF", "NotI", "GCGGCCGC"),
    ("BsmBI-v2", "BsmBI", "CGTCTC"),
    ("Nt.BbvCI", "BbvCI", "CCTCAGC"),
    ("Nb.BsrDI", "BsrDI", "GCAATG"),
])
def test_enzyme_variant_resolution(name, base, site):
    canon, resolved_site = W.resolve_reference_enzyme(name)
    assert canon == base
    assert resolved_site == site


def test_re_literal_sequence_accepted():
    import pandas as pd
    df = pd.DataFrame([{"Name": "x", "RE Sites to Avoid": "GAATTC"}])
    assert W.validate_re_sites_column(df)[0] == ["GAATTC"]


def test_re_invalid_entry_blocks():
    import pandas as pd
    df = pd.DataFrame([{"Name": "x", "RE Sites to Avoid": "NotAnEnzyme!"}])
    with pytest.raises(ValueError):
        W.validate_re_sites_column(df)


# --------------------------------------------------------------------------- #
# MGF adapter
# --------------------------------------------------------------------------- #
def test_mgf_detection_and_global_flanks():
    hdr, rows = _adapt(_mgf(seqs=[("VH1", "GAGTCACGTG"), ("VH2", "CAAAGATCAC")]))
    assert hdr == W.CANON_SUBMISSION_HEADERS
    assert len(rows) == 2
    # every row gets the same global flanks + host
    for r in rows:
        assert r[1] == "CAATCCGCCCTCACTACAACCG"   # 5' flank
        assert r[3] == "CTACTCTGGCGTCGATGAGGGA"   # 3' flank
        assert r[5] == "E. coli"


def test_mgf_re_capture_dedup_and_fallback():
    # name, variant->base, None (skip), literal-seq via col D, None/None (skip), dup
    _hdr, rows = _adapt(_mgf(re_rows=[
        ("AatII", "GACGTC"), ("NotI-HF", "AGCGCT"), ("None", ""),
        ("", "GAATTC"), ("None", "None"), ("AatII", "GACGTC"),
    ]))
    captured = rows[0][4].split(", ")
    assert captured == ["AatII", "NotI", "GAATTC"]  # deduped, variant normalized, literal kept


def test_mgf_accepts_both_dna_and_aa():
    _h, dna_rows = _adapt(_mgf(dna_or_aa="DNA", seqs=[("d", "GAGTCACGTGCAA")]))
    _h, aa_rows = _adapt(_mgf(dna_or_aa="AA", seqs=[("a", "EVQLVESGGG")]))
    assert dna_rows and aa_rows


# --------------------------------------------------------------------------- #
# Gene Pools adapter
# --------------------------------------------------------------------------- #
def test_genepools_aa_per_row_flanks_and_ignores_order_flanks():
    hdr, rows = _adapt(_genepools(aa_rows=[
        ("1", "actcgcggcc", "EVQLVESGGG", "gcggccgca"),
        ("2", "TTTTTTTTTT", "QVQLVQSGAE", "AAAAAAAAAA"),
    ]))
    assert len(rows) == 2
    assert rows[0][1] == "actcgcggcc" and rows[0][3] == "gcggccgca"
    assert rows[1][1] == "TTTTTTTTTT" and rows[1][3] == "AAAAAAAAAA"
    # order-tab flank "IGNOREDFLANK" must never appear
    assert all("IGNOREDFLANK" not in cell for r in rows for cell in r)


def test_genepools_dna_is_rejected():
    with pytest.raises(ValueError, match="DNA input cannot be optimized"):
        _adapt(_genepools(dna_or_aa="DNA"))


# --------------------------------------------------------------------------- #
# Non-submission inputs must NOT be mis-detected
# --------------------------------------------------------------------------- #
def test_flat_template_not_detected_as_form():
    from openpyxl import load_workbook
    wb = Workbook(); ws = wb.active
    ws.append(["Name", "Sequence (AA or DNA)", "Organism of Expression"])
    ws.append(["a", "EVQLVESGGG", "Human"])
    p = Path(tempfile.mktemp(suffix=".xlsx")); wb.save(p)
    w = load_workbook(p, read_only=True, data_only=True)
    try:
        assert W._detect_submission_form(w) is None
    finally:
        w.close()


# --------------------------------------------------------------------------- #
# Full end-to-end run through worker.py (subprocess), one per format
# --------------------------------------------------------------------------- #
def _settings(tmp):
    import json
    cfg = {
        "res_only": False, "CAI": False, "his_tag": False, "rare_codon_threshold": 0.1,
        "rare_codon_policy": "fallback_to_best", "set_gc_window": 50, "global_gc_min": 25,
        "global_gc_max": 64, "local_gc_min": 35, "local_gc_max": 68, "repeat_length": 10,
        "complexities": "", "max_repair_rounds": 100, "num_optimizations": 1,
        "max_hamming_distance_mode": False, "scramble_mode": False, "random_seed": 7,
        "force_complexity": False, "export_parquet": False, "max_workers": 1,
    }
    p = tmp / "settings.json"; p.write_text(json.dumps(cfg)); return p


def _run(input_path, tmp, stem):
    import json
    from openpyxl import load_workbook
    out = tmp / "out"; out.mkdir(exist_ok=True)
    st = tmp / "status.json"
    r = subprocess.run(
        [sys.executable, "-I", str(WORKER), "--input", str(input_path), "--out", str(out),
         "--status", str(st), "--settings", str(_settings(tmp)), "--output-stem", stem],
        capture_output=True, text=True,
    )
    assert r.returncode == 0, r.stderr[-2000:]
    assert json.loads(st.read_text())["state"] == "done"
    wb = load_workbook(out / f"{stem}_optimized.xlsx")
    summary = {row[0]: row[1] for row in wb["Summary"].iter_rows(values_only=True) if row[0]}
    rows = list(wb["Results"].iter_rows(values_only=True))
    return summary, rows[0], rows[1:], out


def _results_by_name(header, rows):
    iN = header.index("Name"); iS = header.index("Optimized Sequence"); iO = header.index("Optimized ORF")
    return {str(r[iN]): (r[iS], r[iO]) for r in rows}


def test_end_to_end_mgf(tmp_path):
    p = _mgf(seqs=[("VH%d" % i, "GAGTCACGTGCAAAGATCACGACATCGACTACAAG") for i in range(5)])
    summary, _hdr, rows, _out = _run(p, tmp_path, "mgf")
    assert summary["Successful"] == 5 and summary["Failed"] == 0
    assert all("E. coli" in str(r) for r in rows)


def test_end_to_end_genepools_cho(tmp_path):
    p = _genepools(host="CHO", aa_rows=[("%d" % i, "actcgcggcc", "EVQLVESGGGLVQPGGSLRL", "gcggccgca") for i in range(5)])
    summary, hdr, rows, _out = _run(p, tmp_path, "gp")
    assert summary["Successful"] == 5 and summary["Failed"] == 0
    host_col = hdr.index("Kazusa Host Organism")
    assert all("Cricetulus griseus" in str(r[host_col]) for r in rows)


# --------------------------------------------------------------------------- #
# Filled order-form echo output (the additional MGF / Gene Pools DNA form)
# --------------------------------------------------------------------------- #
def test_mgf_filled_form_swaps_aa_for_dna_and_flips_designator(tmp_path):
    from openpyxl import load_workbook
    # AA input so the swapped column is reverse-translated DNA, not a copy.
    p = _mgf(dna_or_aa="AA", seqs=[("A1", "EVQLVESGGGLVQPGGSLRL"),
                                   ("A2", "QVQLVQSGAEVKKPGSSVKV")])
    _summary, hdr, rows, out = _run(p, tmp_path, "mgf")
    form = out / "mgf_optimized_form.xlsx"
    assert form.exists(), "filled MGF form was not written"
    rmap = _results_by_name(hdr, rows)
    wb = load_workbook(form)
    ws = next(s for s in wb.worksheets if "sequence input" in s.title.lower())
    order = next(s for s in wb.worksheets if "order design" in s.title.lower())
    # Designator flipped to DNA (the list is now DNA).
    assert str(order["D10"].value).strip().upper() == "DNA"
    written = 0
    for r in range(3, ws.max_row + 1):
        name = ws.cell(r, 1).value
        seq = ws.cell(r, 2).value
        if not (seq and str(seq).strip()):
            break
        written += 1
        # Column B is now the Optimized ORF (DNA only, flanks stay in the order tab).
        assert str(seq).strip() == str(rmap[str(name).strip()][1])
        assert set(str(seq).strip()) <= set("ACGT")
    assert written == 2


def test_genepools_filled_dna_tab_concatenates_flanks(tmp_path):
    from openpyxl import load_workbook
    from Bio.Seq import Seq
    aa_rows = [("1", "actcgcggcc", "EVQLVESGGGLVQPGGSLRL", "gcggccgca"),
               ("2", "actcgcggcc", "QVQLVQSGAEVKKPGSSVKV", "gcggccgca")]
    p = _genepools(host="E. coli", aa_rows=aa_rows)
    _summary, hdr, rows, out = _run(p, tmp_path, "gp")
    form = out / "gp_optimized_form.xlsx"
    assert form.exists(), "filled Gene Pools form was not written"
    rmap = _results_by_name(hdr, rows)
    want = {r[0]: (r[1], r[2], r[3]) for r in aa_rows}
    wb = load_workbook(form)
    dna = next(s for s in wb.worksheets if s.title.lower() == "dna sequence input")
    aa = next(s for s in wb.worksheets if s.title.lower() == "aa sequence input")
    assert dna.cell(1, 1).value == "Name" and dna.cell(1, 2).value == "Sequence"
    # AA input tab is left intact.
    assert aa.cell(2, 3).value == "EVQLVESGGGLVQPGGSLRL"
    written = 0
    for r in range(2, dna.max_row + 1):
        name = dna.cell(r, 1).value
        seq = dna.cell(r, 2).value
        if not (seq and str(seq).strip()):
            break
        written += 1
        full = str(seq).strip()
        # DNA tab holds the full construct = Optimized Sequence (flank5 + ORF + flank3).
        assert full == str(rmap[str(name).strip()][0])
        f5, orf_aa, f3 = want[str(name).strip()]
        assert full.upper().startswith(f5.upper()) and full.upper().endswith(f3.upper())
        core = full.upper()[len(f5):len(full) - len(f3)]
        assert str(Seq(core).translate(to_stop=False)).rstrip("*") == orf_aa.rstrip("*")
    assert written == 2


# --------------------------------------------------------------------------- #
# Parent-ORF matching (v2.20)
# --------------------------------------------------------------------------- #
def _human_usage():
    return W.load_codon_usage(W.resolve_kazusa_input(W.normalize_host_input("human")[0], None)[1])


_LOOSE = dict(gc_min=0, gc_max=100, local_gc_min=0, local_gc_max=100, repeat_len=0)


def test_parent_match_reuses_codons_and_handles_cdr3_indel():
    """Conserved frameworks on BOTH sides of a CDR3 indel reuse the parent codons."""
    W.random.seed(0)
    u = _human_usage()
    parent_aa = "QVQLVESGGGLVQPGGSLRLSCAAS" + "ARDYW" + "GQGTLVTVSS"
    parent_dna = W.build_initial_orf(parent_aa, u)
    # One upstream framework substitution (Q->E at pos 0) + a 2-residue CDR3 insertion.
    variant_aa = "EVQLVESGGGLVQPGGSLRLSCAAS" + "ARDGGYW" + "GQGTLVTVSS"
    r = W.optimize_one_sequence(variant_aa, usage=u, parent_orf=parent_dna, **_LOOSE)
    assert r["translation_ok"]
    pm = r["parent_match"]
    assert pm["inserted"] == 2 and pm["substituted"] == 1 and pm["deleted"] == 0
    assert pm["identity"] >= 95.0
    # Downstream framework (FR4) reuses parent codons verbatim despite the upstream indel.
    pairs = W.align_variant_to_parent(variant_aa, parent_aa)
    rep = r["final_orf"]
    repc = [rep[i:i+3] for i in range(0, len(rep), 3)]
    pc = [parent_dna[i:i+3] for i in range(0, len(parent_dna), 3)]
    fr4 = range(len(variant_aa) - 10, len(variant_aa))
    assert all(repc[vi] == pc[pairs[vi]] for vi in fr4
               if vi in pairs and variant_aa[vi] == parent_aa[pairs[vi]])


def test_parent_match_identical_aa_is_verbatim_without_constraints():
    """No AA change and no hard rules -> output DNA is the parent, byte for byte."""
    u = _human_usage()
    parent_dna = "ATGGCAGCAGCAGAATTCGCAGCAGCAAAA"  # also contains an EcoRI site
    parent_aa = W.translate_dna(parent_dna)
    r = W.optimize_one_sequence(parent_aa, usage=u, enzymes=[], parent_orf=parent_dna, **_LOOSE)
    assert r["final_orf"] == parent_dna
    assert r["parent_match"]["identity"] == 100.0


def test_parent_match_respects_re_rules_over_parent():
    """A restriction site inside the parent is still removed when that site is requested."""
    import pandas as pd
    u = _human_usage()
    parent_dna = "ATGGCAGCAGCAGAATTCGCAGCAGCAAAA"  # EcoRI (GAATTC) spans the E,F codons
    parent_aa = W.translate_dna(parent_dna)
    enzymes = W.validate_re_sites_column(
        pd.DataFrame([{"Name": "x", "RE Sites to Avoid": "EcoRI"}])).get(0, [])
    r = W.optimize_one_sequence(parent_aa, usage=u, enzymes=enzymes, parent_orf=parent_dna, **_LOOSE)
    assert r["translation_ok"]
    assert "GAATTC" not in r["final_orf"]
    assert not W.specified_re_conflicts(r["unresolved_hits"], enzymes)


@pytest.mark.parametrize("bad", ["ATGGC", "ATGTAAGCC", "QVQL"])
def test_parent_match_rejects_invalid_parent(bad):
    """Out-of-frame, internal-stop, or non-DNA parents fail with a clear error."""
    u = _human_usage()
    with pytest.raises(ValueError):
        W.optimize_one_sequence("MAAA", usage=u, parent_orf=bad, **_LOOSE)


def test_end_to_end_parent_match_columns(tmp_path):
    """Flat CSV with an optional Parent DNA ORF column: stat columns appear and populate."""
    W.random.seed(0)
    u = _human_usage()
    parent_aa = "QVQLVESGGGLVQPGGSLRLSCAASARDYWGQGTLVTVSS"
    parent_dna = W.build_initial_orf(parent_aa, u)
    variant_aa = "EVQLVESGGGLVQPGGSLRLSCAASARDGGYWGQGTLVTVSS"
    csv_path = tmp_path / "parent.csv"
    with open(csv_path, "w", newline="") as f:
        wri = csv.writer(f)
        wri.writerow(["Name", "Sequence (AA or DNA)", "Organism of Expression", "Parent DNA ORF"])
        wri.writerow(["clone1", variant_aa, "Human", parent_dna])   # parent-matched
        wri.writerow(["clone2", parent_aa, "Human", ""])            # normal, blank stats
    summary, hdr, rows, _out = _run(csv_path, tmp_path, "pm")
    assert "Parent DNA Identity (%)" in hdr
    iId = hdr.index("Parent DNA Identity (%)")
    iIns = hdr.index("Residues Inserted vs Parent")
    iN = hdr.index("Name")
    by = {str(r[iN]): r for r in rows}
    assert float(by["clone1"][iId]) > 0 and int(by["clone1"][iIns]) == 2
    assert by["clone2"][iId] in (None, "")   # no parent -> blank
    assert summary["Successful"] == 2 and summary["Failed"] == 0


# --------------------------------------------------------------------------- #
# Achieved-CAI reporting (v2.21): always emitted, in every codon-selection mode.
# --------------------------------------------------------------------------- #
def _run_with(input_path, tmp, stem, **overrides):
    """Like _run but with an overridable settings dict, for per-mode runs."""
    import json
    from openpyxl import load_workbook
    cfg = {
        "res_only": False, "CAI": False, "his_tag": False, "rare_codon_threshold": 0.1,
        "rare_codon_policy": "fallback_to_best", "set_gc_window": 50, "global_gc_min": 25,
        "global_gc_max": 64, "local_gc_min": 35, "local_gc_max": 68, "repeat_length": 10,
        "complexities": "", "max_repair_rounds": 100, "num_optimizations": 1,
        "max_hamming_distance_mode": False, "scramble_mode": False, "random_seed": 7,
        "force_complexity": False, "export_parquet": False, "max_workers": 1,
    }
    cfg.update(overrides)
    sp = tmp / f"settings_{stem}.json"; sp.write_text(json.dumps(cfg))
    out = tmp / f"out_{stem}"; out.mkdir(exist_ok=True)
    st = tmp / f"status_{stem}.json"
    r = subprocess.run(
        [sys.executable, "-I", str(WORKER), "--input", str(input_path), "--out", str(out),
         "--status", str(st), "--settings", str(sp), "--output-stem", stem],
        capture_output=True, text=True,
    )
    assert r.returncode == 0, r.stderr[-2000:]
    wb = load_workbook(out / f"{stem}_optimized.xlsx")
    summary = {row[0]: row[1] for row in wb["Summary"].iter_rows(values_only=True) if row[0]}
    rows = list(wb["Results"].iter_rows(values_only=True))
    return summary, rows[0], rows[1:], out


def _cai_input(tmp):
    aas = ["EVQLVESGGGLVQPGGSLRLSCAASGFTFSSYAMSWVRQAPGKGLEWVS",
           "DIQMTQSPSSLSASVGDRVTITCRASQSISSYLNWYQQKPGKAPKLLIY",
           "QVQLQESGPGLVKPSETLSLTCTVSGGSISSYYWSWIRQPPGKGLEWIG"]
    p = tmp / "cai_in.csv"
    with open(p, "w", newline="") as f:
        wri = csv.writer(f)
        wri.writerow(["Name", "Sequence (AA or DNA)", "Organism of Expression"])
        for idx, aa in enumerate(aas):
            wri.writerow([f"seq{idx}", aa, "Human"])
    return p


def test_cai_reported_in_every_mode(tmp_path):
    """The CAI column and the summary aggregate appear for Standard, Max CAI and Scramble alike."""
    p = _cai_input(tmp_path)
    for mode_kwargs, tag in [({}, "std"), ({"CAI": True}, "cai"), ({"scramble_mode": True}, "scr")]:
        summary, hdr, rows, _out = _run_with(p, tmp_path, tag, **mode_kwargs)
        assert "CAI" in hdr, f"CAI column missing in {tag} mode"
        iC = hdr.index("CAI")
        vals = [float(r[iC]) for r in rows]
        assert len(vals) == 3 and all(0.0 < v <= 1.0 for v in vals), (tag, vals)
        for k in ("Mean CAI (optimized)", "Min CAI (optimized)", "Max CAI (optimized)"):
            assert isinstance(summary[k], (int, float)), (tag, k, summary[k])


def test_max_cai_mode_beats_scramble_on_reported_cai(tmp_path):
    """Reported CAI is meaningful: with constraints relaxed, Max CAI ~1.0 and tops Scramble."""
    p = _cai_input(tmp_path)
    loose = dict(global_gc_min=0, global_gc_max=100, local_gc_min=0, local_gc_max=100, repeat_length=0)
    s_cai, _h1, _r1, _o1 = _run_with(p, tmp_path, "cai2", CAI=True, **loose)
    s_scr, _h2, _r2, _o2 = _run_with(p, tmp_path, "scr2", scramble_mode=True, **loose)
    assert s_cai["Mean CAI (optimized)"] > s_scr["Mean CAI (optimized)"]
    assert s_cai["Mean CAI (optimized)"] >= 0.99  # best-codon with no complexity repair is near-maximal
