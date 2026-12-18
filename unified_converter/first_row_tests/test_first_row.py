"""First-record checks against the current packaged release, using synthetic sequences."""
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

N = load_engine(ROOT.parent / 'START_HERE.ipynb')
RECORDS = [('First_record', 'ATGAAACCC', 'ATGCCCAAA'),
           ('Second_record', 'ATGTTTGGG', 'ATGGGGTTT')]
HEADERS = ['Plate #', 'Well', 'IGG Name', 'Purification', 'His Tag Selection',
           'His Tag Sequence', 'IGG Isotype', 'Light Chain (LAMBDA or KAPPA)',
           'VH Name', 'VH Vector Name - Insertion Site Name', 'VH Kozak Settings',
           'VH Kozak Sequence (DNA)', 'VH Leader Setting', 'VH Leader Sequence (DNA)',
           'VH (VDJ) Sequence (DNA or AA)', 'VL Name',
           'VL Vector Name - Insertion Site Name', 'VL Kozak Settings (DNA)',
           'VL Kozak Sequence (DNA)', 'VL Leader Setting', 'VL Leader Sequence (DNA)',
           'VL Sequence (DNA or AA)']


def pack(w):
    output = io.BytesIO()
    w.save(output)
    w.close()
    return output.getvalue()


def source(chains=2, purification='Protein A', intake=False, count=2):
    w = openpyxl.Workbook()
    s = w.active
    s.title = 'Sequence' if intake else 'Antibody Designs'
    header_row = 1 if intake else 3
    for c, value in enumerate(HEADERS, 1):
        s.cell(header_row, c, value)
    if not intake:
        s.cell(3, 15, 'Construct 1 Sequence (DNA or AA)')
    for r, (name, vh, vl) in enumerate(RECORDS[:count], header_row + 1):
        fields = {3: name, 4: purification, 7: 'hIgG1', 8: 'KAPPA',
                  9: name + '_VH', 15: vh}
        if chains == 2:
            fields.update({16: name + '_VL', 22: vl})
        for c, value in fields.items():
            s.cell(r, c, value)
    return pack(w)


class FirstRowTests(unittest.TestCase):
    def assert_records(self, blob, label, records=RECORDS):
        w = openpyxl.load_workbook(io.BytesIO(blob), data_only=True)
        try:
            family = next((f for f in ('v3.1', 'v4.2') if label == f or label.startswith(f + '_')), label)
            title, cols = {'v3.1': ('Sequence', (3, 12, 19)),
                           'v4.2': ('Antibody Designs', (3, 15, 22))}.get(
                               family, ('Data entry', None))
            s = w[title]
            if cols is None:
                h = {N['norm'](c.value): c.column for c in s[3] if c.value}
                cols = (h['iggname'], h['vhvdjsequencednaoraa'], h.get('vlsequencednaoraa'))
            actual = [tuple(s.cell(r, c).value if c else None for c in cols)
                      for r in range(4, s.max_row + 1) if s.cell(r, cols[0]).value]
            self.assertEqual(actual, records)
            self.assertEqual(s.cell(4, cols[0]).value, records[0][0])
            self.assertFalse(s.row_dimensions[4].hidden)
            self.assertNotEqual(s.row_dimensions[4].height, 0)
            pane = s.sheet_view.pane
            if pane and pane.topLeftCell:
                self.assertLessEqual(openpyxl.utils.cell.coordinate_from_string(pane.topLeftCell)[1], 4)
        finally:
            w.close()

    def test_v42_to_ec_all_twelve_flavors_and_v31(self):
        for chains in (1, 2):
            records = [(name, vh, vl if chains == 2 else None) for name, vh, vl in RECORDS]
            for purification in ('Protein A', 'Nickel', 'None'):
                for container in ('plate', 'tube'):
                    with self.subTest(chains=chains, purification=purification, container=container):
                        _, outputs = N['process_one'](source(chains, purification), 'input ' + container + '.xlsx')
                        self.assertEqual([o[0] for o in outputs], ['EC_upload', 'v3.1'])
                        for label, blob, count, *_ in outputs:
                            self.assertEqual(count, 2)
                            self.assert_records(blob, label, records)

    def test_one_record_input_is_not_treated_as_an_example(self):
        _, outputs = N['process_one'](source(count=1), 'single.xlsx')
        for label, blob, count, *_ in outputs:
            self.assertEqual(count, 1)
            self.assert_records(blob, label, RECORDS[:1])

    def test_v31_normalization_retains_row_four(self):
        blob, _, _ = N['convert_v3'](source())
        kind, outputs = N['process_one'](blob, 'existing.xlsx')
        self.assertEqual(kind, 'v31')
        self.assert_records(outputs[0][1], 'v3.1')

    def test_ec_to_v42_retains_row_four(self):
        _, outputs = N['process_one'](source(), 'initial.xlsx')
        kind, outputs = N['process_one'](outputs[0][1], 'ec.xlsx')
        self.assertEqual(kind, 'ec')
        self.assert_records(outputs[0][1], 'v4.2')

    def test_intake_first_row_two_maps_to_output_row_four(self):
        kind, outputs = N['process_one'](source(intake=True), 'intake.xlsx')
        self.assertEqual(kind, 'sequence_intake')
        self.assertEqual([o[0] for o in outputs], ['EC_upload'])
        self.assert_records(outputs[0][1], 'EC_upload')

    def test_legacy_first_record_retained_in_all_three_outputs(self):
        w = openpyxl.Workbook()
        s = w.active
        s.title = 'Sequence Download'
        s.append(['IgG Name', 'VH Name', 'VH (VDJ) Sequence (DNA or AA)',
                  'VL Name', 'VL Sequence (DNA or AA)', 'IgG Isotype'])
        for name, vh, vl in RECORDS:
            s.append([name, name + '_VH', vh, name + '_VL', vl, 'hIgG1'])
        _, outputs = N['process_one'](pack(w), 'legacy.xlsx')
        self.assertEqual([o[0] for o in outputs], ['EC_upload', 'v4.2', 'v3.1'])
        for label, blob, *_ in outputs:
            self.assert_records(blob, label)

    def test_csv_first_pair_retained_in_all_three_outputs(self):
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(['IgG Name', 'Construct Name (DNA)', 'Insert Sequence (DNA)'])
        for name, vh, vl in RECORDS:
            writer.writerow([name, name + '_VH', vh])
            writer.writerow([name, name + '_VL', vl])
        _, outputs = N['process_one'](buf.getvalue().encode(), 'input.csv')
        for label, blob, *_ in outputs:
            self.assert_records(blob, label)

    def test_mixed_chain_split_retains_first_record(self):
        w = openpyxl.load_workbook(io.BytesIO(source()))
        w['Antibody Designs']['P5'] = None
        w['Antibody Designs']['V5'] = None
        _, outputs = N['process_one'](pack(w), 'mixed.xlsx')
        # 2.11: every output is split by chain count, and a mixed v4.2 also comes back as v4.2.
        one = [(RECORDS[1][0], RECORDS[1][1], None)]
        expected = {'EC_upload_1chain': one, 'EC_upload_2chain': RECORDS[:1],
                    'v3.1_1chain': one, 'v3.1_2chain': RECORDS[:1],
                    'v4.2_1chain': one, 'v4.2_2chain': RECORDS[:1]}
        self.assertEqual(sorted(o[0] for o in outputs), sorted(expected))
        for label, blob, *_ in outputs:
            self.assert_records(blob, label, expected[label])


if __name__ == '__main__':
    unittest.main()
