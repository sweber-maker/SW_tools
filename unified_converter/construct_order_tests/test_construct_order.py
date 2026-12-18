"""2.11 checks: formulas read as their value, and >2-construct workbooks come back rearranged.

Synthetic inputs only. Covers the array-formula regression reported against 2.10, the new
rearranged v4.2 output (4-construct designs first, then 3, 2, 1) and the matching order of the
genes / codon-optimization outputs.
"""
import base64
import csv
import io
from pathlib import Path
import sys
import tempfile
import unittest
import zipfile

import openpyxl
from openpyxl.worksheet.formula import ArrayFormula

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from engine import load_engine

ENGINE = load_engine(ROOT / "Twist_Unified_Intake_Converter_v2.11.ipynb")

DNA = "ATGAAAGGGCCCTTTACGACGACGTTTGGGCCCAAATTTGGGCCCAAATTTGGGCCCAAA"
BASES = {1: 9, 2: 16, 3: 24, 4: 31}  # construct block start columns (1-based)


def make_v42(designs, cellline="CHO"):
    """designs: list of (name, construct_count). Built on the bundled v4.2 template."""
    blob = ENGINE["V42_TEMPLATE"]
    blob = base64.b64decode(blob) if isinstance(blob, str) else blob
    wb = openpyxl.load_workbook(io.BytesIO(blob))
    ws = wb["Antibody Designs"]
    for row in range(4, ws.max_row + 1):
        for col in range(1, 38):
            cell = ws.cell(row, col)
            if cell.data_type != "f":
                cell.value = None
    for row, (name, count) in enumerate(designs, 4):
        ws.cell(row, 3, name)
        ws.cell(row, 4, "Protein A")
        ws.cell(row, 7, "hIgG1")
        if count >= 3:
            ws.cell(row, 23, ":".join(["1"] * count))
        for index in range(1, count + 1):
            base = BASES[index]
            ws.cell(row, base, f"{name}_C{index}")
            ws.cell(row, base + 1, "pTwist CMV hIgG1-HuIgG1Fc_TAG")
            ws.cell(row, base + 2, "Contained In Insert Sequence")
            ws.cell(row, base + 3, "GCCGCCACC")
            ws.cell(row, base + 4, "Contained In Insert Sequence")
            ws.cell(row, base + 5, "ATGAAACCC")
            ws.cell(row, base + 6, DNA)
    settings = wb["Antibody Settings"]
    settings.cell(settings.max_row + 1, 1, "Cell Line*")
    settings.cell(settings.max_row, 2, cellline)
    buffer = io.BytesIO()
    wb.save(buffer)
    wb.close()
    return buffer.getvalue()


def with_cached_formula(blob, coordinate, formula, cached):
    """Store a formula together with its calculated value, the way Excel saves a workbook."""
    import re as _re
    source = zipfile.ZipFile(io.BytesIO(blob))
    target = io.BytesIO()
    sheet_path = "xl/worksheets/sheet3.xml"  # Antibody Designs in the bundled template
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as out:
        for item in source.infolist():
            data = source.read(item.filename)
            if item.filename == sheet_path:
                text = data.decode("utf-8")
                cell = _re.search(r'<c r="%s"[^>]*>.*?</c>|<c r="%s"[^>]*/>' % (coordinate, coordinate), text, _re.S)
                assert cell, coordinate
                opening = _re.match(r'<c r="[^"]+"([^>]*?)/?>', cell.group(0)).group(1)
                opening = _re.sub(r'\s*t="[^"]*"', "", opening)
                replacement = f'<c r="{coordinate}"{opening} t="str"><f>{formula[1:]}</f><v>{cached}</v></c>'
                text = text[:cell.start()] + replacement + text[cell.end():]
                data = text.encode("utf-8")
            out.writestr(item, data)
    source.close()
    return target.getvalue()


def run(blob, name="case.xlsx"):
    out = tempfile.mkdtemp(prefix="order-test-")
    archive = ENGINE["run_unified"]({name: blob}, out)[0]
    with zipfile.ZipFile(archive) as package:
        return {item: package.read(item) for item in package.namelist()}


def only(files, suffix):
    return [name for name in files if name.endswith(suffix)]


def report_rows(files):
    data = files[only(files, "_report.csv")[0]].decode("utf-8-sig")
    rows = list(csv.reader(io.StringIO(data)))
    return {row[1]: (row[2], row[3]) for row in rows[1:]}


def design_rows(blob):
    wb = openpyxl.load_workbook(io.BytesIO(blob), data_only=True)
    ws = wb["Antibody Designs"]
    out = []
    for row in range(4, ws.max_row + 1):
        name = ws.cell(row, 3).value
        if not name or not str(name).strip():
            continue
        count = sum(1 for base in BASES.values()
                    if ws.cell(row, base + 6).value and str(ws.cell(row, base + 6).value).strip())
        out.append((str(name), count))
    wb.close()
    return out


MIXED = [("TW-M01", 4), ("TW-M05", 1), ("TW-M06", 2), ("TW-M07", 3),
         ("TW-M09", 2), ("TW-M11", 4), ("TW-M13", 4)]
EXPECTED_ORDER = [("TW-M01", 4), ("TW-M11", 4), ("TW-M13", 4), ("TW-M07", 3),
                  ("TW-M06", 2), ("TW-M09", 2), ("TW-M05", 1)]


class ArrayFormulaTests(unittest.TestCase):
    """A leftover array formula in the name column must not fail the whole conversion."""

    def two_chain_with_stray_array_formula(self):
        blob = make_v42([("AB1", 2), ("AB2", 2)])
        wb = openpyxl.load_workbook(io.BytesIO(blob))
        ws = wb["Antibody Designs"]
        ws["C20"] = ArrayFormula(ref="C20:C40", text='=SUBSTITUTE(C4:C19,"  site 2","")')
        buffer = io.BytesIO()
        wb.save(buffer)
        wb.close()
        return buffer.getvalue()

    def test_stray_array_formula_does_not_fail_the_conversion(self):
        files = run(self.two_chain_with_stray_array_formula(), "array_formula.xlsx")
        statuses = report_rows(files)
        self.assertEqual(statuses["EC_upload"][1], "OK", statuses)
        self.assertEqual(statuses["v3.1"][1], "OK", statuses)
        self.assertEqual(statuses["EC_upload"][0], "2")

    def test_array_formula_is_not_read_as_a_populated_construct(self):
        blob = make_v42([("AB1", 2)])
        wb = openpyxl.load_workbook(io.BytesIO(blob))
        ws = wb["Antibody Designs"]
        # An array formula in a construct-3 column must not look like a third construct.
        ws.cell(5, BASES[3] + 6).value = ArrayFormula(ref="AD5:AD9", text="=TRANSPOSE(O4:O4)")
        buffer = io.BytesIO()
        wb.save(buffer)
        wb.close()
        files = run(buffer.getvalue(), "array_extra.xlsx")
        statuses = report_rows(files)
        self.assertEqual(statuses["EC_upload"][1], "OK", statuses)
        self.assertFalse(only(files, "_genes.xlsx"))

    def test_formula_name_with_a_stored_value_is_read_as_that_value(self):
        """A formula cell stands for its calculated value."""
        blob = with_cached_formula(make_v42([("AB1", 2), ("PLACEHOLDER", 2)]),
                                   "C5", '=CONCATENATE("AB","2")', "AB2")
        files = run(blob, "formula_name.xlsx")
        statuses = report_rows(files)
        self.assertEqual(statuses["EC_upload"][1], "OK", statuses)
        self.assertEqual(statuses["EC_upload"][0], "2")
        ec = files[only(files, "_EC_upload.xlsx")[0]]
        wb = openpyxl.load_workbook(io.BytesIO(ec), data_only=True)
        ws = wb["Data entry"]
        column = next(c.column for c in ws[3] if str(c.value) == "IGG Name")
        self.assertEqual([ws.cell(r, column).value for r in (4, 5)], ["AB1", "AB2"])
        wb.close()

    def test_formula_name_without_a_stored_value_fails_loudly(self):
        """No calculated value means no name: the row is refused, never silently dropped."""
        blob = make_v42([("AB1", 2), ("AB2", 2)])
        wb = openpyxl.load_workbook(io.BytesIO(blob))
        wb["Antibody Designs"]["C5"] = '=CONCATENATE("AB","2")'
        buffer = io.BytesIO()
        wb.save(buffer)
        wb.close()
        files = run(buffer.getvalue(), "formula_name_blank.xlsx")
        statuses = report_rows(files)
        self.assertEqual(statuses["conversion"][1], "FAILED")
        detail = files[only(files, "_report.csv")[0]].decode("utf-8-sig")
        self.assertIn("C5", detail)


class RearrangedV42Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.files = run(make_v42(MIXED), "mixed_constructs.xlsx")

    def test_grouped_v42_is_emitted_and_normal_routes_stay_rejected(self):
        self.assertEqual(len(only(self.files, "_v4.2_grouped.xlsx")), 1)
        statuses = report_rows(self.files)
        self.assertEqual(statuses["v3.1"][1], "REJECTED")
        self.assertEqual(statuses["EC_upload"][1], "REJECTED")
        self.assertEqual(statuses["v4.2_grouped"][1], "OK")

    def test_rows_are_ordered_four_three_two_one(self):
        blob = self.files[only(self.files, "_v4.2_grouped.xlsx")[0]]
        self.assertEqual(design_rows(blob), EXPECTED_ORDER)

    def test_grouped_workbook_keeps_the_v42_tabs_and_settings(self):
        blob = self.files[only(self.files, "_v4.2_grouped.xlsx")[0]]
        wb = openpyxl.load_workbook(io.BytesIO(blob), data_only=True)
        for tab in ("Instructions", "Contact Information", "Antibody Designs",
                    "Antibody Settings", "Dropdown Lists", "Characterization Add-ons"):
            self.assertIn(tab, wb.sheetnames)
        wb.close()
        self.assertEqual(ENGINE["kind_from_source"](blob, "regrouped.xlsx"), "v42")

    def test_transfection_ratio_travels_with_its_design(self):
        blob = self.files[only(self.files, "_v4.2_grouped.xlsx")[0]]
        wb = openpyxl.load_workbook(io.BytesIO(blob), data_only=True)
        ws = wb["Antibody Designs"]
        ratios = {ws.cell(r, 3).value: ws.cell(r, 23).value for r in range(4, 11)}
        self.assertEqual(ratios["TW-M01"], "1:1:1:1")
        self.assertEqual(ratios["TW-M07"], "1:1:1")
        self.assertIsNone(ratios["TW-M06"])
        wb.close()

    def test_genes_output_follows_the_same_arrangement(self):
        blob = self.files[only(self.files, "_genes.xlsx")[0]]
        wb = openpyxl.load_workbook(io.BytesIO(blob), data_only=True)
        ws = wb[wb.sheetnames[0]]
        names = [ws.cell(r, 1).value for r in range(2, ws.max_row + 1)]
        wb.close()
        # construct-major, and within construct 1 the rearranged design order
        self.assertEqual(names[:7], [f"{name}_C1" for name, _ in EXPECTED_ORDER])
        self.assertEqual(names[7:13], [f"{name}_C2" for name, count in EXPECTED_ORDER if count >= 2])
        self.assertEqual(names[13:17], [f"{name}_C3" for name, count in EXPECTED_ORDER if count >= 3])
        self.assertEqual(names[17:], [f"{name}_C4" for name, count in EXPECTED_ORDER if count >= 4])

    def test_single_construct_count_workbook_keeps_source_order(self):
        designs = [("A", 3), ("B", 3), ("C", 3)]
        files = run(make_v42(designs), "uniform_three.xlsx")
        blob = files[only(files, "_v4.2_grouped.xlsx")[0]]
        self.assertEqual(design_rows(blob), designs)


class TwoConstructWorkbookTests(unittest.TestCase):
    def test_no_grouped_output_without_a_third_construct(self):
        files = run(make_v42([("AB1", 2), ("AB2", 1)]), "two_max.xlsx")
        self.assertFalse(only(files, "_v4.2_grouped.xlsx"))


if __name__ == "__main__":
    unittest.main()
