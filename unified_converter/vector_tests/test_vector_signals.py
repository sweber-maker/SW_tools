"""2.10 checks: 'Empty Vector - ' removal and verbatim custom vector / Kozak / leader values.

All inputs are built in memory; no customer data. Covers the v4.2 -> v3.1 and v4.2 -> EC_upload
routes plus the EC/CSV -> v4.2 return path.
"""
import io
from pathlib import Path
import sys
import unittest

import openpyxl

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from engine import load_engine

ENGINE = load_engine(ROOT / "Twist_Unified_Intake_Converter_v2.10.ipynb")

EMPTY_VECTOR = "Empty Vector - pTwist CMV BG WPRE Neo-NotI_XbaI"
CUSTOM_VECTOR = "pTwist CMV hIgG1 LALA-PG custom backbone - NotI_XbaI"
CUSTOM_KOZAK = "GCCGCCACCATG"
CUSTOM_LEADER = "ATGGGATGGAGCTGTATCATCCTCTTCTTGGTAGCAACAGCTACAGGTGTCCACTCC"
HEADERS = {
    3: "Antibody Name", 9: "Construct 1 Name", 10: "Vector Name - Insertion Site Name",
    11: "Kozak Setting", 12: "Kozak Sequence (DNA)", 13: "Leader Setting",
    14: "Leader Sequence (DNA or AA)", 15: "Construct 1 Sequence (DNA or AA)",
    16: "Construct 2 Name", 17: "Vector Name - Insertion Site Name",
    18: "Kozak Setting", 19: "Kozak Sequence (DNA)", 20: "Leader Setting",
    21: "Leader Sequence (DNA or AA)", 22: "Construct 2 Sequence (DNA or AA)",
}
INSERT = "ATGAAAGGGCCCTTTACGACGACGTTTGGGCCCAAATTTGGGCCCAAATTTGGGCCCAAA"


def make_v42(vh_vector=EMPTY_VECTOR, vl_vector=EMPTY_VECTOR, kozak=CUSTOM_KOZAK,
             leader=CUSTOM_LEADER, kozak_setting="Contained In Insert Sequence",
             leader_setting="Contained In Insert Sequence"):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Antibody Designs"
    for col, text in HEADERS.items():
        ws.cell(3, col, text)
    values = {1: 1, 2: 1, 3: "AB1", 4: "Protein A", 7: "hIgG1", 8: "KAPPA",
              9: "AB1_VH", 10: vh_vector, 11: kozak_setting, 12: kozak,
              13: leader_setting, 14: leader, 15: INSERT,
              16: "AB1_VL", 17: vl_vector, 18: kozak_setting, 19: kozak,
              20: leader_setting, 21: leader, 22: INSERT}
    for col, value in values.items():
        ws.cell(4, col, value)
    settings = wb.create_sheet("Antibody Settings")
    settings.append(["Cell Line*", "HEK293"])
    buffer = io.BytesIO()
    wb.save(buffer)
    wb.close()
    return buffer.getvalue()


def outputs(blob, name="vector_case.xlsx"):
    _, produced = ENGINE["process_one"](blob, name)
    return {label: data for label, data, *_ in produced}


def v31_row(blob):
    wb = openpyxl.load_workbook(io.BytesIO(blob), data_only=True)
    ws = wb["Sequence"]
    row = {ws.cell(2, c).value or ws.cell(3, c).value: ws.cell(4, c).value
           for c in range(1, ws.max_column + 1)}
    columns = {chr(64 + c): ws.cell(4, c).value for c in range(1, 20)}
    wb.close()
    return row, columns


def ec_row(blob):
    wb = openpyxl.load_workbook(io.BytesIO(blob), data_only=True)
    ws = wb["Data entry"]
    header = {str(ws.cell(3, c).value): c for c in range(1, ws.max_column + 1)}
    row = {name: ws.cell(4, col).value for name, col in header.items()}
    wb.close()
    return row


class EmptyVectorLabelTests(unittest.TestCase):
    def test_v31_drops_empty_vector_label(self):
        _, columns = v31_row(outputs(make_v42())["v3.1"])
        self.assertEqual(columns["G"], "pTwist CMV BG WPRE Neo-NotI_XbaI")
        self.assertEqual(columns["N"], "pTwist CMV BG WPRE Neo-NotI_XbaI")

    def test_ec_upload_drops_empty_vector_label(self):
        row = ec_row(outputs(make_v42())["EC_upload"])
        self.assertEqual(row["VH Vector Name - Insertion Site Name"],
                         "pTwist CMV BG WPRE Neo - NotI_XbaI")
        self.assertEqual(row["VL Vector Name - Insertion Site Name"],
                         "pTwist CMV BG WPRE Neo - NotI_XbaI")

    def test_empty_vector_label_on_custom_name_is_removed_but_name_kept(self):
        labelled = "Empty Vector - " + CUSTOM_VECTOR
        _, columns = v31_row(outputs(make_v42(vh_vector=labelled, vl_vector=labelled))["v3.1"])
        self.assertEqual(columns["G"], CUSTOM_VECTOR)
        row = ec_row(outputs(make_v42(vh_vector=labelled, vl_vector=labelled))["EC_upload"])
        self.assertEqual(row["VH Vector Name - Insertion Site Name"], CUSTOM_VECTOR)

    def test_label_alone_is_not_emptied(self):
        self.assertEqual(ENGINE["strip_empty_vector"]("Empty Vector - "), "Empty Vector - ")


class CustomVectorTests(unittest.TestCase):
    def test_v31_keeps_custom_vector_name(self):
        _, columns = v31_row(outputs(make_v42(vh_vector=CUSTOM_VECTOR,
                                              vl_vector=CUSTOM_VECTOR))["v3.1"])
        self.assertEqual(columns["G"], CUSTOM_VECTOR)
        self.assertEqual(columns["N"], CUSTOM_VECTOR)

    def test_ec_keeps_custom_vector_name(self):
        row = ec_row(outputs(make_v42(vh_vector=CUSTOM_VECTOR,
                                      vl_vector=CUSTOM_VECTOR))["EC_upload"])
        self.assertEqual(row["VH Vector Name - Insertion Site Name"], CUSTOM_VECTOR)
        self.assertEqual(row["VL Vector Name - Insertion Site Name"], CUSTOM_VECTOR)

    def test_near_catalog_name_is_not_snapped_to_the_menu(self):
        """A one-site-different backbone must stay as entered, not become the catalog vector."""
        near = "pTwist CMV BG WPRE Neo-EcoRI_SalI"
        row = ec_row(outputs(make_v42(vh_vector=near, vl_vector=near))["EC_upload"])
        self.assertEqual(row["VH Vector Name - Insertion Site Name"], near)
        _, columns = v31_row(outputs(make_v42(vh_vector=near, vl_vector=near))["v3.1"])
        self.assertEqual(columns["G"], near)

    def test_catalog_vector_still_normalizes_to_template_spelling(self):
        row = ec_row(outputs(make_v42(vh_vector="pTwist CMV BG WPRE Neo-NotI_XbaI",
                                      vl_vector="pTwist CMV hIgK-Kappa_TAG"))["EC_upload"])
        self.assertEqual(row["VH Vector Name - Insertion Site Name"],
                         "pTwist CMV BG WPRE Neo - NotI_XbaI")
        self.assertEqual(row["VL Vector Name - Insertion Site Name"],
                         "pTwist CMV hIgK - Kappa_TAG")


class KozakLeaderTests(unittest.TestCase):
    def test_custom_kozak_and_leader_sequences_survive_both_routes(self):
        produced = outputs(make_v42())
        _, columns = v31_row(produced["v3.1"])
        self.assertEqual(columns["I"], CUSTOM_KOZAK)
        self.assertEqual(columns["K"], CUSTOM_LEADER)
        self.assertEqual(columns["P"], CUSTOM_KOZAK)
        self.assertEqual(columns["R"], CUSTOM_LEADER)
        row = ec_row(produced["EC_upload"])
        self.assertEqual(row["VH Kozak Sequence (DNA)"], CUSTOM_KOZAK)
        self.assertEqual(row["VH Leader Sequence (DNA)"], CUSTOM_LEADER)
        self.assertEqual(row["VL Kozak Sequence (DNA)"], CUSTOM_KOZAK)
        self.assertEqual(row["VL Leader Sequence (DNA)"], CUSTOM_LEADER)

    def test_custom_kozak_leader_settings_are_not_forced_to_dropdown(self):
        blob = make_v42(kozak_setting="Partially contained in insert (see notes)",
                        leader_setting="Split across vector and insert")
        _, columns = v31_row(outputs(blob)["v3.1"])
        self.assertEqual(columns["H"], "Partially contained in insert (see notes)")
        self.assertEqual(columns["J"], "Split across vector and insert")
        self.assertEqual(columns["O"], "Partially contained in insert (see notes)")
        self.assertEqual(columns["Q"], "Split across vector and insert")

    def test_known_settings_still_use_template_options(self):
        _, columns = v31_row(outputs(make_v42())["v3.1"])
        self.assertEqual(columns["H"], "Contained In Insert Sequence")
        self.assertEqual(columns["J"], "Contained In Insert Sequence")

    def test_unmatched_values_are_reported_for_review(self):
        blob = make_v42(vh_vector=CUSTOM_VECTOR, vl_vector=CUSTOM_VECTOR,
                        kozak_setting="Partially contained in insert (see notes)")
        _, _, issues = ENGINE["convert_v3"](blob)
        statuses = " ".join(str(issue["status"]) for issue in issues)
        self.assertIn("custom vector retained verbatim", statuses)
        self.assertIn("custom Kozak/Leader setting retained verbatim", statuses)


class ReturnPathTests(unittest.TestCase):
    def test_ec_to_v42_keeps_custom_vector_and_signal_values(self):
        ec = outputs(make_v42(vh_vector=CUSTOM_VECTOR, vl_vector=CUSTOM_VECTOR))["EC_upload"]
        _, produced = ENGINE["process_one"](ec, "vector_case_ec.xlsx")
        back = {label: data for label, data, *_ in produced}["v4.2"]
        wb = openpyxl.load_workbook(io.BytesIO(back), data_only=True)
        ws = wb["Antibody Designs"]
        self.assertEqual(ws.cell(4, 10).value, CUSTOM_VECTOR)
        self.assertEqual(ws.cell(4, 17).value, CUSTOM_VECTOR)
        self.assertEqual(ws.cell(4, 12).value, CUSTOM_KOZAK)
        self.assertEqual(ws.cell(4, 14).value, CUSTOM_LEADER)
        wb.close()


if __name__ == "__main__":
    unittest.main()
