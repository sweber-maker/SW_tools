"""2.12: normalization and aliquoting requests belong in the notes column, never the dropdown."""
import io,sys,unittest
from pathlib import Path
import openpyxl
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from engine import load_engine
sys.path.insert(0,str(ROOT/'signal_tests'))
from test_signals import source
N=load_engine(ROOT.parent/'START_HERE.ipynb')

def convert(settings):
    w=openpyxl.load_workbook(io.BytesIO(source()));tab=w.create_sheet('Antibody Settings')
    for row in settings:tab.append(list(row))
    out=io.BytesIO();w.save(out);w.close()
    content,_,issues=N['convert_v3'](out.getvalue())
    book=openpyxl.load_workbook(io.BytesIO(content),data_only=True)
    details=book['Order Details'];cells={r:(details[f'B{r}'].value,details[f'C{r}'].value) for r in range(3,18)}
    book.close();return cells,issues

BASE=[('Scale*','1mL Purified')]

class OrderNotesTests(unittest.TestCase):
    def test_normalization_value_moves_to_notes(self):
        cells,_=convert(BASE+[('Normalization','0.5 mg/mL')])
        self.assertEqual(cells[9],(None,'0.5 mg/mL'))
    def test_aliquots_value_moves_to_notes(self):
        cells,_=convert(BASE+[('Aliquots','2 x 0.5 mL')])
        self.assertEqual(cells[11],(None,'2 x 0.5 mL'))
    def test_value_and_source_note_are_combined(self):
        cells,_=convert(BASE+[('Normalization','0.5 mg/mL','normalize after QC')])
        self.assertEqual(cells[9],(None,'0.5 mg/mL; normalize after QC'))
    def test_note_without_value_is_kept(self):
        cells,_=convert(BASE+[('Aliquots',None,'split evenly across tubes')])
        self.assertEqual(cells[11],(None,'split evenly across tubes'))
    def test_free_text_request_is_never_matched_to_an_option(self):
        cells,_=convert(BASE+[('Normalization','as high as possible, no dilution')])
        self.assertEqual(cells[9],(None,'as high as possible, no dilution'))
    def test_unrecognised_aliquot_request_is_not_dropped(self):
        cells,_=convert(BASE+[('Aliquots','aliquot into 4, label by clone')])
        self.assertEqual(cells[11],(None,'aliquot into 4, label by clone'))
    def test_move_is_reported(self):
        _,issues=convert(BASE+[('Normalization','0.5 mg/mL'),('Aliquots','2 aliquots')])
        statuses={item['location']:item['status'] for item in issues}
        self.assertIn('moved to the notes column',statuses.get('Order Details!B9',''))
        self.assertIn('moved to the notes column',statuses.get('Order Details!B11',''))
    def test_other_rows_still_use_the_dropdown(self):
        cells,_=convert(BASE+[('Normalization','0.5 mg/mL'),('Purification','Protein A'),('Shipping Container','2mL Tubes - tubes come with tube labels')])
        self.assertEqual(cells[3][0],'HT IgG 1 mL Purified')
        self.assertEqual(cells[6][0],'Protein A purification')
        self.assertEqual(cells[12][0],'2mL Tubes - tubes come with tube labels')
    def test_blank_rows_stay_blank(self):
        cells,_=convert(BASE)
        self.assertEqual(cells[9],(None,None));self.assertEqual(cells[11],(None,None))
    def test_existing_v31_normalization_is_also_moved(self):
        # A v3.1 upload normalized through the same engine must come back with the cell blanked.
        # Even an exact template option is now written as a note, not selected in the dropdown.
        cells,_=convert(BASE+[('Normalization','0.5 mg/mL Normalization'),('Aliquots','2 aliquots (1mL Pur)')])
        self.assertEqual(cells[9],(None,'0.5 mg/mL Normalization'))
        self.assertEqual(cells[11],(None,'2 aliquots (1mL Pur)'))

if __name__=='__main__':unittest.main()
