"""Synthetic checks for the 2.09 v4.2 (>2 constructs) -> genes template route.

No private customer data: every input here is built in-memory. Covers catalog-vector naming,
construct-major ordering, Twist-Sequence concatenation, the amino-acid codon-optimization
fallback, hard-failure handling and the "genes only, no other output" guarantee.
"""
import csv
import io
from pathlib import Path
import sys
import unittest
import zipfile

import openpyxl

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from engine import load_engine
import genes_v2_09 as genes

ENGINE = load_engine(ROOT / "Twist_Unified_Intake_Converter_v2.09.ipynb")

# Construct block base columns (1-based) in the v4.2 "Antibody Designs" sheet.
BASES = {1: 9, 2: 16, 3: 24, 4: 31}


def make_v42(rows, cellline="CHO", ratio="1:1:1"):
    """rows: list of row-dicts {antibody, constructs:[{name,vector,seq,kset,lset,kozak,leader}]}."""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Antibody Designs"
    ws.cell(3, 3, "Antibody Name")
    for ci, base in BASES.items():
        ws.cell(3, base, f"Construct {ci} Name")
        ws.cell(3, base + 1, "Vector Name - Insertion Site Name")
        ws.cell(3, base + 6, f"Construct {ci} Sequence (DNA or AA)")
    for r, row in enumerate(rows, 4):
        ws.cell(r, 3, row["antibody"])
        if ratio:
            ws.cell(r, 23, ratio)
        for ci, c in enumerate(row["constructs"], 1):
            base = BASES[ci]
            ws.cell(r, base, c.get("name"))
            ws.cell(r, base + 1, c.get("vector"))
            ws.cell(r, base + 2, c.get("kset", "Contained In Insert Sequence"))
            ws.cell(r, base + 3, c.get("kozak", "GCCGCCACC"))
            ws.cell(r, base + 4, c.get("lset", "Contained In Insert Sequence"))
            ws.cell(r, base + 5, c.get("leader", "ATGAAA"))
            ws.cell(r, base + 6, c.get("seq"))
    settings = wb.create_sheet("Antibody Settings")
    settings.append(["Cell Line*", cellline])
    buffer = io.BytesIO()
    wb.save(buffer)
    wb.close()
    return buffer.getvalue()


def run(blob, name="synthetic_v42.xlsx"):
    import tempfile
    out = tempfile.mkdtemp(prefix="genes-test-")
    archive = ENGINE["run_unified"]({name: blob}, out)[0]
    files = {}
    with zipfile.ZipFile(archive) as z:
        for item in z.namelist():
            files[item] = z.read(item)
    return files


def genes_sheet(data):
    wb = openpyxl.load_workbook(io.BytesIO(data), data_only=True)
    ws = wb[wb.sheetnames[0]]
    return [tuple(ws.cell(r, c).value for c in range(1, 4)) for r in range(1, ws.max_row + 1)]


def only(files, suffix):
    return [name for name in files if name.endswith(suffix)]


class CatalogVectorTests(unittest.TestCase):
    def test_empty_vector_prefix_stripped(self):
        self.assertEqual(genes.catalog_vector("Empty Vector - pTwist CMV BG WPRE Neo-NotI_XbaI")[0],
                         "pTwist CMV BG WPRE Neo-NotI_XbaI")

    def test_catalog_vector_passthrough_and_recognized(self):
        value, recognized = genes.catalog_vector("pTwist CMV hIgK-Kappa_TAG")
        self.assertEqual(value, "pTwist CMV hIgK-Kappa_TAG")
        self.assertTrue(recognized)

    def test_unknown_vector_passed_through_unrecognized(self):
        value, recognized = genes.catalog_vector("my custom backbone v7")
        self.assertEqual(value, "my custom backbone v7")
        self.assertFalse(recognized)

    def test_blank_vector(self):
        self.assertEqual(genes.catalog_vector("   ")[0], "")

    def test_organism_from_cellline(self):
        self.assertEqual(genes.organism_from_cellline("HEK293"), "Homo sapiens")
        self.assertEqual(genes.organism_from_cellline("CHO"), "Cricetulus griseus")
        self.assertEqual(genes.organism_from_cellline("N/A"), "")


class GenesOutputTests(unittest.TestCase):
    def _three_construct_rows(self):
        return [
            {"antibody": "AB1", "constructs": [
                {"name": "AB1-VH", "vector": "Empty Vector - pTwist CMV BG WPRE Neo-NotI_XbaI", "seq": "ACGTACGTAA"},
                {"name": "AB1-VL", "vector": "pTwist CMV hIgK-Kappa_TAG", "seq": "TTTTGGGGCC"},
                {"name": "AB1-VHH", "vector": "my custom backbone", "seq": "CCCCAAAATT"},
            ]},
            {"antibody": "AB2", "constructs": [
                {"name": "AB2-VH", "vector": "Empty Vector - pTwist CMV BG WPRE Neo-NotI_XbaI", "seq": "GGGGCCCCAA"},
                {"name": "AB2-VL", "vector": "pTwist CMV hIgK-Kappa_TAG", "seq": "ATATATATGC"},
                {"name": "AB2-VHH", "vector": "my custom backbone", "seq": "TGTGTGTGCA"},
            ]},
        ]

    def test_genes_is_only_output_and_rejects_normal_routes(self):
        files = run(make_v42(self._three_construct_rows()))
        self.assertEqual(len(only(files, "_genes.xlsx")), 1)
        self.assertFalse(only(files, "_v3.1.xlsx"))
        self.assertFalse(only(files, "_EC_upload.xlsx"))
        report = list(csv.reader(io.StringIO(files[only(files, "_report.csv")[0]].decode("utf-8-sig"))))
        statuses = {row[1]: row[3] for row in report[1:]}
        self.assertEqual(statuses.get("v3.1"), "REJECTED")
        self.assertEqual(statuses.get("EC_upload"), "REJECTED")
        self.assertEqual(statuses.get("genes"), "REVIEW")  # custom-vector rows add a review note

    def test_construct_major_order_and_vector_mapping(self):
        rows = genes_sheet(run(make_v42(self._three_construct_rows()))[
            [n for n in run(make_v42(self._three_construct_rows())) if n.endswith("_genes.xlsx")][0]])
        self.assertEqual(rows[0], ("NAME", "SEQUENCE", "VECTOR"))
        names = [r[0] for r in rows[1:]]
        # all construct 1, then all construct 2, then all construct 3
        self.assertEqual(names, ["AB1-VH", "AB2-VH", "AB1-VL", "AB2-VL", "AB1-VHH", "AB2-VHH"])
        vectors = {r[0]: r[2] for r in rows[1:]}
        self.assertEqual(vectors["AB1-VH"], "pTwist CMV BG WPRE Neo-NotI_XbaI")
        self.assertEqual(vectors["AB1-VL"], "pTwist CMV hIgK-Kappa_TAG")
        self.assertEqual(vectors["AB1-VHH"], "my custom backbone")

    def test_contained_in_insert_not_concatenated(self):
        rows = self._three_construct_rows()
        files = run(make_v42(rows))
        got = {r[0]: r[1] for r in genes_sheet(files[only(files, "_genes.xlsx")[0]])[1:]}
        self.assertEqual(got["AB1-VH"], "ACGTACGTAA")  # insert verbatim, no prefix added

    def test_twist_sequence_concatenation(self):
        row = [{"antibody": "TS", "constructs": [
            {"name": "TS-1", "vector": "pTwist CMV hIgK-Kappa_TAG", "seq": "ACGTACGT",
             "kset": "Twist Sequence", "lset": "Twist Sequence", "kozak": "GCCGCCACC", "leader": "ATGAAA"},
            {"name": "TS-2", "vector": "pTwist CMV hIgK-Kappa_TAG", "seq": "TTTTGGGG",
             "kset": "Contained In Insert Sequence", "lset": "Contained In Insert Sequence"},
            {"name": "TS-3", "vector": "pTwist CMV hIgK-Kappa_TAG", "seq": "CCCCAAAA",
             "kset": "Twist Sequence", "lset": "Twist Sequence", "kozak": "GCCGCCACC", "leader": "ATGAAA"},
        ]}]
        files = run(make_v42(row))
        got = {r[0]: r[1] for r in genes_sheet(files[only(files, "_genes.xlsx")[0]])[1:]}
        self.assertEqual(got["TS-1"], "GCCGCCACC" + "ATGAAA" + "ACGTACGT")
        self.assertEqual(got["TS-2"], "TTTTGGGG")  # not Twist Sequence -> no concat

    def test_mismatched_settings_fail_without_file(self):
        row = [{"antibody": "MM", "constructs": [
            {"name": "MM-1", "vector": "v", "seq": "ACGT", "kset": "Twist Sequence", "lset": "Contained In Insert Sequence"},
            {"name": "MM-2", "vector": "v", "seq": "ACGT"},
            {"name": "MM-3", "vector": "v", "seq": "ACGT"},
        ]}]
        files = run(make_v42(row))
        self.assertFalse(only(files, "_genes.xlsx"))  # no partial export
        report = list(csv.reader(io.StringIO(files[only(files, "_report.csv")[0]].decode("utf-8-sig"))))
        genes_row = [r for r in report[1:] if r[1] == "genes"][0]
        self.assertEqual(genes_row[3], "FAILED")


class CodonFallbackTests(unittest.TestCase):
    def _aa_rows(self):
        return [{"antibody": "AA1", "constructs": [
            {"name": "AA1-VH", "vector": "Empty Vector - pTwist CMV BG WPRE Neo-NotI_XbaI",
             "seq": "EVQLVESGGGLVQPGG", "kozak": "GCCGCCACC", "leader": "ATGAAA"},
            {"name": "AA1-VL", "vector": "pTwist CMV hIgK-Kappa_TAG",
             "seq": "DIQMTQSPSSMSASVG", "kozak": "GCCGCCACC", "leader": "ATGAAA"},
            {"name": "AA1-VHH", "vector": "x",
             "seq": "QVQLVESGGGVVQPGR", "kozak": "GCCGCCACC", "leader": "ATGAAA"},
        ]}]

    def test_aa_routes_to_codon_template_no_genes(self):
        files = run(make_v42(self._aa_rows(), cellline="HEK293"))
        self.assertFalse(only(files, "_genes.xlsx"))
        csv_files = only(files, "_codon_opt_input.csv")
        self.assertEqual(len(csv_files), 1)
        rows = list(csv.reader(io.StringIO(files[csv_files[0]].decode("utf-8"))))
        self.assertEqual(rows[0], list(genes.CODON_COLUMNS))
        self.assertEqual(len(rows) - 1, 3)
        first = dict(zip(rows[0], rows[1]))
        self.assertEqual(first["seq_type"], "igg")
        self.assertEqual(first["organism"], "Homo sapiens")
        self.assertEqual(first["flank_five"], "GCCGCCACCATGAAA")
        self.assertEqual(first["sequence"], "EVQLVESGGGLVQPGG")
        self.assertEqual(first["flank_three"], "")
        self.assertEqual(first["product_type"], "gene_pool")
        self.assertEqual(first["gene_score_cutoff"], "0.4")
        self.assertEqual(first["gene_repair_mode_from_hub"], "last-mode")

    def test_cho_sets_cricetulus(self):
        files = run(make_v42(self._aa_rows(), cellline="CHO"))
        rows = list(csv.reader(io.StringIO(files[only(files, "_codon_opt_input.csv")[0]].decode("utf-8"))))
        self.assertEqual(dict(zip(rows[0], rows[1]))["organism"], "Cricetulus griseus")


class AdditionalCodonOutputTests(unittest.TestCase):
    """The codon-optimization input is an ADDITIONAL output for any format (2-construct here)."""

    def test_two_construct_aa_adds_codon_alongside_normal_outputs(self):
        rows = [{"antibody": "MAB1", "constructs": [
            {"name": "MAB1-VH", "vector": "Empty Vector - pTwist CMV BG WPRE Neo-NotI_XbaI",
             "seq": "EVQLVESGGGLVQPGG", "kset": "Twist Sequence", "lset": "Twist Sequence"},
            {"name": "MAB1-VL", "vector": "pTwist CMV hIgK-Kappa_TAG",
             "seq": "GCCGCCACCATGAAAACGTACGTACGT"},
        ]}]
        files = run(make_v42(rows, cellline="HEK293", ratio=""))
        # standard conversion still produced
        self.assertTrue(only(files, "_v3.1.xlsx"))
        self.assertTrue(only(files, "_EC_upload.xlsx"))
        # and the codon-optimization input is added for the amino-acid construct only
        codon = only(files, "_codon_opt_input.csv")
        self.assertEqual(len(codon), 1)
        body = list(csv.reader(io.StringIO(files[codon[0]].decode("utf-8"))))
        self.assertEqual(body[0], list(genes.CODON_COLUMNS))
        self.assertEqual(len(body) - 1, 1)
        row = dict(zip(body[0], body[1]))
        self.assertEqual(row["id"], "MAB1-VH")
        self.assertEqual(row["organism"], "Homo sapiens")
        self.assertEqual(row["sequence"], "EVQLVESGGGLVQPGG")

    def test_all_dna_two_construct_has_no_codon_output(self):
        rows = [{"antibody": "D1", "constructs": [
            {"name": "D1-VH", "vector": "Empty Vector - pTwist CMV BG WPRE Neo-NotI_XbaI", "seq": "ACGTACGTAC"},
            {"name": "D1-VL", "vector": "pTwist CMV hIgK-Kappa_TAG", "seq": "TTTTGGGGCC"},
        ]}]
        files = run(make_v42(rows, ratio=""))
        self.assertFalse(only(files, "_codon_opt_input.csv"))


if __name__ == "__main__":
    unittest.main()
