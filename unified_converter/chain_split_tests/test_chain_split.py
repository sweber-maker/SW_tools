"""2.11 checks: a mixed one/two-chain input splits EC_upload, v4.2 and v3.1 alike.

Synthetic inputs only; no customer data. Covers the v4.2, EC and legacy Sequence routes, the
format-preserving v4.2 split (other tabs, styles and the template's own AD formula) and the
unchanged single-chain-count behaviour.
"""
import base64
import io
from pathlib import Path
import sys
import unittest

import openpyxl

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from engine import load_engine

ENGINE = load_engine(ROOT / "Twist_Unified_Intake_Converter_v2.11.ipynb")

VH = "ATGAAAGGGCCCTTTACGACGACGTTTGGGCCCAAATTTGGGCCCAAATTTGGGCCCAAA"
VL = "ATGCCCGGGTTTAAACCCGGGTTTAAACCCGGGTTTAAACCCGGGTTTAAACCCGGGTTT"
HEADERS = {3: "Antibody Name", 9: "Construct 1 Name", 10: "Vector Name - Insertion Site Name",
           11: "Kozak Setting", 12: "Kozak Sequence (DNA)", 13: "Leader Setting",
           14: "Leader Sequence (DNA or AA)", 15: "Construct 1 Sequence (DNA or AA)",
           16: "Construct 2 Name", 17: "Vector Name - Insertion Site Name",
           18: "Kozak Setting", 19: "Kozak Sequence (DNA)", 20: "Leader Setting",
           21: "Leader Sequence (DNA or AA)", 22: "Construct 2 Sequence (DNA or AA)"}
# name -> number of chains, in source row order
MIXED = [("AB_two_1", 2), ("AB_one_1", 1), ("AB_two_2", 2), ("AB_one_2", 1), ("AB_two_3", 2)]


def write_designs(ws, designs):
    for row, (name, chains) in enumerate(designs, 4):
        values = {1: 1, 2: row - 3, 3: name, 4: "Protein A", 7: "hIgG1" if chains == 2 else "hIgG1 VHH Fc Fusion",
                  8: "KAPPA" if chains == 2 else "N/A",
                  9: name + "_VH", 10: "pTwist CMV hIgG1-HuIgG1Fc_TAG",
                  11: "Contained In Insert Sequence", 12: "GCCGCCACC",
                  13: "Contained In Insert Sequence", 14: "ATGAAACCC", 15: VH}
        if chains == 2:
            values.update({16: name + "_VL", 17: "pTwist CMV hIgK-Kappa_TAG",
                           18: "Contained In Insert Sequence", 19: "GCCGCCACC",
                           20: "Contained In Insert Sequence", 21: "ATGAAACCC", 22: VL})
        for col, value in values.items():
            ws.cell(row, col, value)


def synthetic_v42(designs=MIXED):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Antibody Designs"
    for col, text in HEADERS.items():
        ws.cell(3, col, text)
    write_designs(ws, designs)
    settings = wb.create_sheet("Antibody Settings")
    settings.append(["Cell Line*", "HEK293"])
    settings.append(["Scale*", "1mL Purified"])
    addons = wb.create_sheet("Characterization Add-ons")
    addons.append(["Characterization Add-ons"])
    addons.append(["Service Request Type", None, None, "Notes"])
    buffer = io.BytesIO()
    wb.save(buffer)
    wb.close()
    return buffer.getvalue()


def template_v42(designs=MIXED):
    """The bundled v4.2 template, filled in: keeps the real tabs, styles and AD formulas."""
    blob = ENGINE["V42_TEMPLATE"]
    blob = base64.b64decode(blob) if isinstance(blob, str) else blob
    wb = openpyxl.load_workbook(io.BytesIO(blob))
    ws = wb["Antibody Designs"]
    for row in range(4, ws.max_row + 1):
        for col in range(1, 38):
            cell = ws.cell(row, col)
            if cell.data_type != "f":
                cell.value = None
    write_designs(ws, designs)
    buffer = io.BytesIO()
    wb.save(buffer)
    wb.close()
    return buffer.getvalue()


def outputs(blob, name="mixed_case.xlsx"):
    _, produced = ENGINE["process_one"](blob, name)
    return {label: (data, count) for label, data, count, *_ in produced}


def names_in(blob, label):
    wb = openpyxl.load_workbook(io.BytesIO(blob), data_only=True)
    if label.startswith("v3.1"):
        ws, col = wb["Sequence"], 3
    elif label.startswith("v4.2"):
        ws, col = wb["Antibody Designs"], 3
    else:
        ws = wb["Data entry"]
        col = next(c.column for c in ws[3] if str(c.value) == "IGG Name")
    found = [ws.cell(r, col).value for r in range(4, ws.max_row + 1) if ws.cell(r, col).value]
    wb.close()
    return found


ONE = [name for name, chains in MIXED if chains == 1]
TWO = [name for name, chains in MIXED if chains == 2]


class MixedV42Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.produced = outputs(synthetic_v42())

    def test_every_output_is_split_by_chain_count(self):
        self.assertEqual(sorted(self.produced), ["EC_upload_1chain", "EC_upload_2chain",
                                                 "v3.1_1chain", "v3.1_2chain",
                                                 "v4.2_1chain", "v4.2_2chain"])

    def test_counts_and_membership(self):
        for label, expected in (("EC_upload_1chain", ONE), ("v3.1_1chain", ONE), ("v4.2_1chain", ONE),
                                ("EC_upload_2chain", TWO), ("v3.1_2chain", TWO), ("v4.2_2chain", TWO)):
            with self.subTest(label=label):
                blob, count = self.produced[label]
                self.assertEqual(count, len(expected))
                self.assertEqual(names_in(blob, label), expected)

    def test_v42_split_rows_start_at_row_4_and_are_contiguous(self):
        blob, _ = self.produced["v4.2_2chain"]
        wb = openpyxl.load_workbook(io.BytesIO(blob), data_only=True)
        ws = wb["Antibody Designs"]
        self.assertEqual([ws.cell(r, 3).value for r in range(4, 7)], TWO)
        self.assertIsNone(ws.cell(7, 3).value)
        self.assertEqual(ws.cell(4, 22).value, VL)  # construct 2 preserved
        wb.close()

    def test_v42_split_keeps_the_other_tabs(self):
        blob, _ = self.produced["v4.2_1chain"]
        wb = openpyxl.load_workbook(io.BytesIO(blob), data_only=True)
        self.assertIn("Antibody Settings", wb.sheetnames)
        self.assertIn("Characterization Add-ons", wb.sheetnames)
        self.assertEqual(wb["Antibody Settings"]["B1"].value, "HEK293")
        wb.close()

    def test_one_chain_v42_split_has_no_construct_2(self):
        blob, _ = self.produced["v4.2_1chain"]
        wb = openpyxl.load_workbook(io.BytesIO(blob), data_only=True)
        ws = wb["Antibody Designs"]
        self.assertEqual([ws.cell(r, 22).value for r in (4, 5)], [None, None])
        wb.close()

    def test_v31_split_still_reads_source_settings(self):
        """The split keeps Antibody Settings, so Order Details is filled per chain count."""
        blob, _ = self.produced["v3.1_1chain"]
        wb = openpyxl.load_workbook(io.BytesIO(blob), data_only=True)
        details = wb["Order Details"]
        values = [details.cell(r, 2).value for r in range(3, 18)]
        self.assertIn("HEK293", values)
        wb.close()

    def test_ec_split_uses_the_matching_template(self):
        one, _ = self.produced["EC_upload_1chain"]
        two, _ = self.produced["EC_upload_2chain"]
        wb = openpyxl.load_workbook(io.BytesIO(one), data_only=True)
        ws = wb["Data entry"]
        header = {str(c.value): c.column for c in ws[3] if c.value}
        self.assertIsNone(ws.cell(4, header["VL Sequence (DNA or AA)"]).value
                          if "VL Sequence (DNA or AA)" in header else None)
        wb.close()
        wb = openpyxl.load_workbook(io.BytesIO(two), data_only=True)
        ws = wb["Data entry"]
        header = {str(c.value): c.column for c in ws[3] if c.value}
        self.assertEqual(ws.cell(4, header["VL Sequence (DNA or AA)"]).value, VL)
        wb.close()


class TemplateSourceTests(unittest.TestCase):
    def test_real_template_split_keeps_tabs_and_fixes_the_ad_formula(self):
        produced = outputs(template_v42(), "template_mixed.xlsx")
        self.assertIn("v4.2_2chain", produced)
        blob, count = produced["v4.2_2chain"]
        self.assertEqual(count, len(TWO))
        wb = openpyxl.load_workbook(io.BytesIO(blob))
        ws = wb["Antibody Designs"]
        self.assertEqual([ws.cell(r, 3).value for r in range(4, 7)], TWO)
        for row in range(4, 8):
            value = ws.cell(row, 30).value  # AD: =IF(Y<row> ...)
            if isinstance(value, str) and value.startswith("="):
                self.assertIn(f"Y{row} ", value, "AD formula must reference its own row")
        for tab in ("Instructions", "Contact Information", "Antibody Settings",
                    "Dropdown Lists", "Characterization Add-ons", "Antigens"):
            self.assertIn(tab, wb.sheetnames)
        wb.close()

    def test_real_template_split_is_not_rejected_as_extra_constructs(self):
        produced = outputs(template_v42(), "template_mixed.xlsx")
        self.assertEqual(sorted(produced), ["EC_upload_1chain", "EC_upload_2chain",
                                            "v3.1_1chain", "v3.1_2chain",
                                            "v4.2_1chain", "v4.2_2chain"])


class UniformInputTests(unittest.TestCase):
    def test_two_chain_only_v42_is_unchanged(self):
        produced = outputs(synthetic_v42([(name, 2) for name, _ in MIXED]))
        self.assertEqual(sorted(produced), ["EC_upload", "v3.1"])

    def test_one_chain_only_v42_is_unchanged(self):
        produced = outputs(synthetic_v42([(name, 1) for name, _ in MIXED]))
        self.assertEqual(sorted(produced), ["EC_upload", "v3.1"])


class EcInputTests(unittest.TestCase):
    def test_mixed_ec_input_returns_split_v42(self):
        ec_two = outputs(synthetic_v42())["EC_upload_2chain"][0]
        ec_one = outputs(synthetic_v42())["EC_upload_1chain"][0]
        # Merge both EC outputs into one mixed EC workbook.
        wb = openpyxl.load_workbook(io.BytesIO(ec_two))
        ws = wb["Data entry"]
        header = {str(c.value): c.column for c in ws[3] if c.value}
        source = openpyxl.load_workbook(io.BytesIO(ec_one), data_only=True)["Data entry"]
        source_header = {str(c.value): c.column for c in source[3] if c.value}
        start = len(TWO) + 4
        for offset, row in enumerate(range(4, 4 + len(ONE))):
            for name, col in header.items():
                if name in source_header:
                    ws.cell(start + offset, col).value = source.cell(row, source_header[name]).value
        buffer = io.BytesIO()
        wb.save(buffer)
        wb.close()
        produced = outputs(buffer.getvalue(), "mixed_ec.xlsx")
        self.assertEqual(sorted(produced), ["v4.2_1chain", "v4.2_2chain"])
        self.assertEqual(names_in(produced["v4.2_1chain"][0], "v4.2"), ONE)
        self.assertEqual(names_in(produced["v4.2_2chain"][0], "v4.2"), TWO)

    def test_uniform_ec_input_is_unchanged(self):
        ec = outputs(synthetic_v42([(name, 2) for name, _ in MIXED]))["EC_upload"][0]
        produced = outputs(ec, "uniform_ec.xlsx")
        self.assertEqual(sorted(produced), ["v4.2"])


class LegacySequenceTests(unittest.TestCase):
    def legacy(self, designs=MIXED):
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "Sequence"
        columns = ["IgG Name", "VH Name", "VH (VDJ) Sequence (DNA or AA)", "VL Name",
                   "VL Sequence (DNA or AA)", "IgG Isotype", "Purification", "Plate", "Well"]
        for col, text in enumerate(columns, 1):
            ws.cell(1, col, text)
        for row, (name, chains) in enumerate(designs, 2):
            ws.cell(row, 1, name)
            ws.cell(row, 2, name + "_VH")
            ws.cell(row, 3, VH)
            if chains == 2:
                ws.cell(row, 4, name + "_VL")
                ws.cell(row, 5, VL)
            ws.cell(row, 6, "hIgG1" if chains == 2 else "VHH-Fc-IgG1")
            ws.cell(row, 7, "Protein A")
            ws.cell(row, 8, 1)
            ws.cell(row, 9, row - 1)
        buffer = io.BytesIO()
        wb.save(buffer)
        wb.close()
        return buffer.getvalue()

    def test_mixed_legacy_sequence_splits_all_three_outputs(self):
        produced = outputs(self.legacy(), "legacy_mixed.xlsx")
        self.assertEqual(sorted(produced), ["EC_upload_1chain", "EC_upload_2chain",
                                            "v3.1_1chain", "v3.1_2chain",
                                            "v4.2_1chain", "v4.2_2chain"])
        self.assertEqual(names_in(produced["v3.1_1chain"][0], "v3.1"), ONE)
        self.assertEqual(names_in(produced["v4.2_2chain"][0], "v4.2"), TWO)


if __name__ == "__main__":
    unittest.main()
