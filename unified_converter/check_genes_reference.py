"""Verify the private v4.2 -> genes template reference and the codon-optimization template format.

Reference checker, not a new supported route. Raw customer workbooks stay outside GitHub; this
script reads them from a private fixtures directory, verifies their SHA-256 against the committed
catalog (genes_reference.json), regenerates the genes output through the packaged 2.09 engine, and
compares it row-for-row to the supplied expected genes workbook. It writes a sanitized JSON report
(counts and booleans only, never sequences). Missing or altered fixtures fail; they are never
counted as passing.

Usage:
    python unified_converter/check_genes_reference.py --fixtures-dir /path/to/private --report out.json
"""
import argparse
import csv
import hashlib
import io
import json
from pathlib import Path
import tempfile
import zipfile

import openpyxl

from engine import load_engine

ROOT = Path(__file__).resolve().parent
CATALOG = ROOT / "genes_reference.json"
NOTEBOOK = ROOT / "Twist_Unified_Intake_Converter_v2.09.ipynb"


def _sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _genes_rows(blob):
    wb = openpyxl.load_workbook(io.BytesIO(blob), data_only=True)
    try:
        ws = wb[wb.sheetnames[0]]
        return [tuple(ws.cell(r, c).value for c in range(1, 4)) for r in range(1, ws.max_row + 1)]
    finally:
        wb.close()


def _run_genes(engine, input_path):
    blob = Path(input_path).read_bytes()
    out = tempfile.mkdtemp(prefix="genes-ref-")
    archives = engine["run_unified"]({Path(input_path).name: blob}, out)
    with zipfile.ZipFile(archives[0]) as z:
        genes = [n for n in z.namelist() if n.endswith("_genes.xlsx")]
        if not genes:
            return None
        return z.read(genes[0])


def check_genes_pair(engine, fixtures, case):
    input_path = fixtures / case["input_filename"]
    expected_path = fixtures / case["expected_filename"]
    for path, digest in ((input_path, case["input_sha256"]), (expected_path, case["expected_sha256"])):
        if not path.exists():
            raise FileNotFoundError(f"Required private fixture missing: {path.name}")
        actual = _sha256(path)
        if actual != digest:
            raise ValueError(f"Fixture {path.name} SHA-256 {actual} does not match catalog {digest}")
    produced = _run_genes(engine, input_path)
    if produced is None:
        return {"status": "failed", "reason": "no genes output produced"}
    got = _genes_rows(produced)
    expected = _genes_rows(expected_path.read_bytes())
    headers_ok = got[:1] == [("NAME", "SEQUENCE", "VECTOR")] == expected[:1]
    rows_match = got == expected
    return {
        "status": "passed" if (headers_ok and rows_match) else "failed",
        "genes_rows": len(got) - 1,
        "expected_rows": len(expected) - 1,
        "headers_match": headers_ok,
        "rows_identical": rows_match,
    }


def check_codon_template(engine, fixtures, case):
    reference_path = fixtures / case["reference_filename"]
    if not reference_path.exists():
        raise FileNotFoundError(f"Required private fixture missing: {reference_path.name}")
    actual = _sha256(reference_path)
    if actual != case["reference_sha256"]:
        raise ValueError(f"Fixture {reference_path.name} SHA-256 {actual} does not match catalog")
    with reference_path.open(newline="") as handle:
        reference_header = next(csv.reader(handle))
    return {
        "status": "passed" if reference_header == case["columns"] else "failed",
        "reference_columns_match_catalog": reference_header == case["columns"],
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--fixtures-dir", required=True)
    parser.add_argument("--report")
    parser.add_argument("--notebook", default=str(NOTEBOOK))
    args = parser.parse_args()

    catalog = json.loads(CATALOG.read_text())
    fixtures = Path(args.fixtures_dir)
    engine = load_engine(args.notebook)

    results = {"release": catalog["release"], "cases": {}}
    results["cases"]["genes_pair"] = check_genes_pair(engine, fixtures, catalog["cases"]["genes_pair"])
    results["cases"]["codon_template"] = check_codon_template(engine, fixtures, catalog["cases"]["codon_template"])
    results["all_passed"] = all(case["status"] == "passed" for case in results["cases"].values())

    text = json.dumps(results, indent=2)
    if args.report:
        Path(args.report).write_text(text + "\n")
    print(text)
    return 0 if results["all_passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
