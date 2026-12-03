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
    return summary, rows[0], rows[1:]


def test_end_to_end_mgf(tmp_path):
    p = _mgf(seqs=[("VH%d" % i, "GAGTCACGTGCAAAGATCACGACATCGACTACAAG") for i in range(5)])
    summary, _hdr, rows = _run(p, tmp_path, "mgf")
    assert summary["Successful"] == 5 and summary["Failed"] == 0
    assert all("E. coli" in str(r) for r in rows)


def test_end_to_end_genepools_cho(tmp_path):
    p = _genepools(host="CHO", aa_rows=[("%d" % i, "actcgcggcc", "EVQLVESGGGLVQPGGSLRL", "gcggccgca") for i in range(5)])
    summary, hdr, rows = _run(p, tmp_path, "gp")
    assert summary["Successful"] == 5 and summary["Failed"] == 0
    host_col = hdr.index("Kazusa Host Organism")
    assert all("Cricetulus griseus" in str(r[host_col]) for r in rows)
