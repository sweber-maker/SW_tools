"""Tests for the oligo flank table parser. All sequences here are synthetic."""
import csv
import io
import json
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))
import oligo_flank_table_parser as oftp  # noqa: E402

FIVE = "ACGTTGCAAGGCTTCCAGGTAC"
THREE = "GATCCGGTTAACCGGTTCAGCT"
INSERTS = ["AAACCCGGGTTT", "CCCAAATTTGGGA", "GGGTTTAAACC", "TTTGGGCCCAAAT"]
SEQS = [FIVE + i + THREE for i in INSERTS]


def read_csv(data, delimiter=","):
    return list(csv.reader(io.StringIO(data.decode("utf-8-sig"), newline=""), delimiter=delimiter))


class TableCsv(unittest.TestCase):
    def setUp(self):
        rows = [["Well", "Name", "Sequence", "Notes"]]
        for n, (well, seq) in enumerate(zip(["A1", "B1", "C1", "D1"], SEQS), 1):
            rows.append([well, f"oligo_{n}", seq, f"note {n}"])
        buf = io.StringIO()
        csv.writer(buf, lineterminator="\r\n").writerows(rows)
        self.rows = rows
        self.result = oftp.parse_file("pool.csv", buf.getvalue().encode())

    def test_flanks(self):
        self.assertEqual(self.result["five_prime"], FIVE)
        self.assertEqual(self.result["three_prime"], THREE)
        self.assertEqual(self.result["count"], 4)

    def test_other_columns_kept_and_flank_columns_appended(self):
        out = read_csv(self.result["data"])
        self.assertEqual(out[0], ["Well", "Name", "Sequence", "Notes", "5' Flank", "3' Flank"])
        for src, row, insert in zip(self.rows[1:], out[1:], INSERTS):
            self.assertEqual(row[0], src[0])
            self.assertEqual(row[1], src[1])
            self.assertEqual(row[2], insert)
            self.assertEqual(row[3], src[3])
            self.assertEqual(row[4:], [FIVE, THREE])

    def test_output_name_has_stem_and_version(self):
        self.assertEqual(self.result["output"], "pool_flanks_v" + oftp.VERSION + ".csv")

    def test_line_endings_preserved(self):
        self.assertIn(b"\r\n", self.result["data"])


class Detection(unittest.TestCase):
    def test_short_acgt_column_is_not_the_sequence_column(self):
        # A column of plate rows A/C/G must not be mistaken for sequences.
        text = "Row,Seq\n" + "\n".join(f"{r},{s}" for r, s in zip("ACGA", SEQS))
        result = oftp.parse_file("rows.csv", text.encode())
        self.assertEqual(result["column"], 1)

    def test_picks_column_with_most_sequences(self):
        text = "Barcode,Seq\n" + "ACGTACGTAC," + SEQS[0] + "\n" + "\n".join("," + s for s in SEQS[1:])
        result = oftp.parse_file("bc.csv", text.encode())
        self.assertEqual(result["column"], 1)
        self.assertEqual(read_csv(result["data"])[1][0], "ACGTACGTAC")

    def test_non_acgt_cell_disqualifies_column(self):
        text = "Seq\n" + "\n".join(SEQS[:3]) + "\nACGTNNACGTAC\n"
        with self.assertRaises(oftp.ParseError) as ctx:
            oftp.parse_file("bad.csv", text.encode())
        self.assertIn("row 5", str(ctx.exception))

    def test_lowercase_and_spaces_accepted(self):
        text = "Seq\n" + "\n".join(" " + s.lower() + " " for s in SEQS)
        result = oftp.parse_file("lc.csv", text.encode())
        self.assertEqual(result["inserts"], INSERTS)

    def test_blank_rows_left_alone(self):
        text = "Name,Seq\na," + SEQS[0] + "\n,\nb," + SEQS[1] + "\n"
        out = read_csv(oftp.parse_file("blank.csv", text.encode())["data"])
        self.assertEqual(out[2], ["", ""])
        self.assertEqual(out[3], ["b", INSERTS[1], FIVE, THREE])

    def test_no_header(self):
        text = "\n".join(f"n{i}\t{s}" for i, s in enumerate(SEQS))
        out = read_csv(oftp.parse_file("plain.txt", text.encode())["data"], "\t")
        self.assertEqual(out[0], ["n0", INSERTS[0], FIVE, THREE])

    def test_tsv(self):
        text = "id\tseq\textra\n" + "\n".join(f"{i}\t{s}\tx" for i, s in enumerate(SEQS))
        out = read_csv(oftp.parse_file("t.tsv", text.encode())["data"], "\t")
        self.assertEqual(out[0], ["id", "seq", "extra", "5' Flank", "3' Flank"])
        self.assertEqual(out[1], ["0", INSERTS[0], "x", FIVE, THREE])

    def test_entirely_flank_rejected(self):
        text = "Seq\n" + SEQS[0] + "\n" + SEQS[0] + "\n"
        with self.assertRaises(oftp.ParseError):
            oftp.parse_file("dup.csv", text.encode())

    def test_no_sequence_column(self):
        with self.assertRaises(oftp.ParseError):
            oftp.parse_file("none.csv", b"a,b\nc,d\n")

    def test_unsupported_type(self):
        with self.assertRaises(oftp.ParseError):
            oftp.parse_file("x.pdf", b"%PDF")


class TableXlsx(unittest.TestCase):
    def test_xlsx_other_sheets_and_columns_kept(self):
        import openpyxl
        wb = openpyxl.Workbook()
        info = wb.active
        info.title = "Info"
        info["A1"] = "Project"
        info["B1"] = "test"
        ws = wb.create_sheet("Oligos")
        ws.append(["Name", "Length", "Sequence"])
        for n, s in enumerate(SEQS, 1):
            ws.append([f"o{n}", len(s), s])
        ws["B6"] = "=SUM(B2:B5)"
        buf = io.BytesIO()
        wb.save(buf)
        result = oftp.parse_file("pool.xlsx", buf.getvalue())
        self.assertEqual(result["table"], "Oligos")
        self.assertEqual(result["output"], "pool_flanks_v" + oftp.VERSION + ".xlsx")
        out = openpyxl.load_workbook(io.BytesIO(result["data"]))
        self.assertEqual(out.sheetnames, ["Info", "Oligos"])
        self.assertEqual(out["Info"]["B1"].value, "test")
        rows = list(out["Oligos"].iter_rows(values_only=True))
        self.assertEqual(rows[0], ("Name", "Length", "Sequence", "5' Flank", "3' Flank"))
        for n, (row, insert, seq) in enumerate(zip(rows[1:5], INSERTS, SEQS), 1):
            self.assertEqual(row, (f"o{n}", len(seq), insert, FIVE, THREE))
        self.assertEqual(rows[5][1], "=SUM(B2:B5)")

    def test_mgf_form_redirected(self):
        import openpyxl
        wb = openpyxl.Workbook()
        wb.active.title = "Order design and details"
        wb.create_sheet("Sequence Input")
        buf = io.BytesIO()
        wb.save(buf)
        with self.assertRaises(oftp.ParseError) as ctx:
            oftp.parse_file("form.xlsx", buf.getvalue())
        self.assertIn("Oligo flank parser", str(ctx.exception))


class Upload(unittest.TestCase):
    def test_chunked_upload(self):
        import base64
        text = ("Seq\n" + "\n".join(SEQS)).encode()
        up = oftp.Upload()
        half = len(text) // 2
        r1 = up.receive_json("u", "c.csv", 0, 2, base64.b64encode(text[:half]).decode(), False)
        self.assertEqual(r1["ack"], 0)
        r2 = up.receive_json("u", "c.csv", 1, 2, base64.b64encode(text[half:]).decode(), True)
        self.assertTrue(r2["ready"])
        name, data = up.pop_result("u")
        self.assertEqual(name, "c_flanks_v" + oftp.VERSION + ".csv")
        self.assertEqual(read_csv(data)[1], [INSERTS[0], FIVE, THREE])


class Notebook(unittest.TestCase):
    def test_notebook_embeds_current_sources_and_has_no_outputs(self):
        nb = json.loads((ROOT / "Oligo_Flank_Table_Parser.ipynb").read_text())
        code = "".join(nb["cells"][1]["source"])
        self.assertIn((ROOT / "oligo_flank_table_parser.py").read_text(), code)
        self.assertIn((ROOT / "upload.html").read_text(), code)
        for cell in nb["cells"]:
            self.assertFalse(cell.get("outputs"))
        self.assertEqual(nb["metadata"]["sw_tools"]["version"], oftp.VERSION)


if __name__ == "__main__":
    unittest.main()
