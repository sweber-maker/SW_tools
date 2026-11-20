"""Incomplete v4.2 designs must fail visibly rather than disappear."""
import base64
import contextlib
import csv
import io
import json
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest.mock import patch
import zipfile

import openpyxl
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from engine import load_engine
N=load_engine(ROOT.parent/'START_HERE.ipynb')


def source(first=True, later_missing=False, name=True):
    w=openpyxl.Workbook();s=w.active;s.title='Antibody Designs'
    s.cell(3,15,'Construct 1 Sequence (DNA or AA)')
    for r in range(4,6 if later_missing else 5):
        if name:s.cell(r,3,'Synthetic_'+str(r))
        s.cell(r,4,'Protein A');s.cell(r,7,'hIgG1');s.cell(r,9,'Heavy')
        if first and r==4:s.cell(r,15,'ATGAAA')
        s.cell(r,16,'Light');s.cell(r,22,'ATGCCC')
    out=io.BytesIO();w.save(out);w.close();return out.getvalue()


def load_ui():
    colab=types.ModuleType('google.colab');colab.output=types.SimpleNamespace()
    namespace={'__name__':'test_ui'}
    with patch.dict(sys.modules,{'google.colab':colab}):
        exec(compile((ROOT/'ui_v2_07/colab_ui.py').read_text(),'colab_ui.py','exec'),namespace)
    return namespace


class IncompleteTests(unittest.TestCase):
    def test_missing_vh_first_row_is_actionable(self):
        with self.assertRaisesRegex(ValueError,r'Antibody Designs!O4.*VH sequence is missing.*V4 contains'):
            N['process_one'](source(first=False),'input.xlsx')

    def test_later_missing_vh_does_not_silently_shrink_batch(self):
        with self.assertRaisesRegex(ValueError,r'Antibody Designs!O5'):
            N['process_one'](source(later_missing=True),'input.xlsx')

    def test_sequence_without_antibody_name_is_not_discarded(self):
        with self.assertRaisesRegex(ValueError,r'Antibody Designs!C4'):
            N['process_one'](source(name=False),'input.xlsx')

    def test_failed_input_reports_cause_and_exports_no_workbook(self):
        with tempfile.TemporaryDirectory() as d:
            archive=N['run_unified']({'input.xlsx':source(first=False)},d)[0]
            self.assertEqual(archive.name,'input_converted_v'+N['VERSION']+'.zip')
            with zipfile.ZipFile(archive) as z:
                self.assertFalse(any(n.endswith('.xlsx') for n in z.namelist()))
                report=list(csv.DictReader(io.StringIO(z.read(next(n for n in z.namelist() if n.endswith('_report.csv'))).decode('utf-8-sig'))))
                self.assertEqual(report[0]['Status'],'FAILED');self.assertIn('Antibody Designs!O4',report[0]['Detail'])

    def test_next_upload_still_converts(self):
        with tempfile.TemporaryDirectory() as d:
            archives=N['run_unified']({'bad.xlsx':source(first=False),'good.xlsx':source()},d)
            self.assertEqual(len(archives),2)
            with zipfile.ZipFile(archives[1]) as z:
                self.assertEqual(sum(n.endswith('.xlsx') for n in z.namelist()),2)

    def test_colab_displays_missing_cell_and_keeps_report_download(self):
        ui=load_ui()
        with tempfile.TemporaryDirectory() as d:
            result=ui['convert_upload']('input.xlsx',base64.b64encode(source(first=False)).decode(),N['run_unified'],d)
            self.assertNotIn('error',result)
            self.assertIn('Antibody Designs!O4',result['message'])
            self.assertIn('V4 contains',result['message'])
            self.assertTrue(base64.b64decode(result['data']).startswith(b'PK'))


if __name__=='__main__':unittest.main()
