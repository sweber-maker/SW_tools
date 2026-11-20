"""96-well output and exact-option service mapping checks on the packaged draft."""
import io
from pathlib import Path
import sys
import unittest
import openpyxl
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from engine import load_engine
from wells_v2_08 import well96
N=load_engine(ROOT/'Twist_Unified_Intake_Converter_v2.08.ipynb')


def pack(w):
    b=io.BytesIO();w.save(b);w.close();return b.getvalue()


def source(wells=(1,),addons=(),settings=()):
    w=openpyxl.Workbook();s=w.active;s.title='Antibody Designs'
    s.cell(3,15,'Construct 1 Sequence (DNA or AA)')
    for r,well in enumerate(wells,4):
        for c,v in {1:7,2:well,3:'Design_'+str(r),4:'Protein A',7:'hIgG1',9:'VH_'+str(r),15:'ATGAAA'}.items():
            if v is not None:s.cell(r,c,v)
    a=w.create_sheet('Characterization Add-ons')
    a.append(['Characterization Add-ons']);a.append(['Service Request Type',None,None,'Notes'])
    for row in addons:a.append(row)
    s=w.create_sheet('Antibody Settings')
    for row in settings:s.append(row)
    return pack(w)


def convert(**kwargs):
    b,c,issues=N['convert_v3'](source(**kwargs))
    return openpyxl.load_workbook(io.BytesIO(b),data_only=True),issues


class WellTests(unittest.TestCase):
    def test_all_96_positions_unique_and_column_major(self):
        expected=[r+str(c) for c in range(1,13) for r in 'ABCDEFGH']
        self.assertEqual([well96(i) for i in range(1,97)],expected)
    def test_canonical_labels_and_integral_numeric_types(self):
        for value,expected in [(' a01 ','A1'),('h012','H12'),(8.0,'H1'),('9.0','A2'),('96','H12')]:
            with self.subTest(value=value):self.assertEqual(well96(value),expected)
        self.assertIsNone(well96(None));self.assertIsNone(well96(''))
    def test_invalid_wells_fail_instead_of_guessing(self):
        for value in (0,97,-1,1.5,'I1','A13','A0','nan','inf','1e999'):
            with self.subTest(value=value),self.assertRaises(ValueError):well96(value)
    def test_all_numeric_wells_in_v31_and_ec_and_v42(self):
        _,outputs=N['process_one'](source(wells=range(1,97)),'input.xlsx')
        expected=[well96(i) for i in range(1,97)]
        for label,blob,count,*_ in outputs:
            w=openpyxl.load_workbook(io.BytesIO(blob));s=w['Sequence'] if label=='v3.1' else w['Data entry']
            col=2 if label=='v3.1' else next(c.column for c in s[3] if N['norm'](c.value)=='well')
            self.assertEqual([s.cell(r,col).value for r in range(4,100)],expected);self.assertEqual(count,96);w.close()
        ec=next(o[1] for o in outputs if o[0]=='EC_upload')
        _,back=N['process_one'](ec,'input_ec.xlsx')
        w=openpyxl.load_workbook(io.BytesIO(back[0][1]));self.assertEqual([w['Antibody Designs'].cell(r,2).value for r in range(4,100)],expected);w.close()
    def test_existing_v31_numeric_wells_normalize(self):
        b,_,_=N['convert_v3'](source());w=openpyxl.load_workbook(io.BytesIO(b));w['Sequence']['B4']=9
        b,_,_=N['convert_v3'](pack(w));w=openpyxl.load_workbook(io.BytesIO(b));self.assertEqual(w['Sequence']['B4'].value,'A2');w.close()


class AddonTests(unittest.TestCase):
    def test_known_requests_use_exact_yes_option(self):
        names={3:'Endotoxin Testing',4:'Analytical SEC (aSEC)',5:'Thermostability (nanoDSF) + DLS',6:'BVP ELISA',7:'AC-SINS (Fc region must be present)',8:'Cross-Interaction Chromatography (CIC)',9:'OVA Off-target',10:'Hydrophobic Interaction Chromatography (HIC)',11:'Hydrophobic Interaction (HI)',12:'Multi-Point Affinity Determination by SPR',13:'Epitope Binning by SPR',14:'Single-point Kinetics (Affinity Ranking) by BLI',15:'Affinity Ranking and Ligand Blocking Analysis by Octet BLI',16:'Multi-Point Affinity Determination by BLI',17:'Mass Spectrometry - Intact Mass'}
        w,_=convert(addons=[(None,label,'Yes (enter relevant antigen info below)','note '+str(row)) for row,label in names.items()])
        s=w['Additional Service Requests']
        for row in names:
            self.assertEqual(s.cell(row,2).value,'Yes');self.assertIn('note '+str(row),s.cell(row,3).value)
        w.close()
    def test_unknown_assay_and_bli_binning_go_to_notes(self):
        w,_=convert(addons=[(None,'Unknown assay','Yes','Keep this instruction'),(None,'Epitope Binning by BLI','Yes',None)],settings=[('Additional Requests','Existing request','Existing notes')])
        self.assertIsNone(w['Additional Service Requests']['B13'].value)
        s=w['Order Details'];self.assertEqual(s['B17'].value,'Existing request')
        for text in ('Existing notes','Unknown assay','Keep this instruction','Epitope Binning by BLI'):self.assertIn(text,s['C17'].value)
        w.close()
    def test_nanodsf_alone_does_not_request_dls(self):
        w,_=convert(addons=[(None,'Thermostability (nanoDSF)','Yes','nanoDSF only')]);s=w['Additional Service Requests']
        self.assertIsNone(s['B5'].value);self.assertIn('nanoDSF only',s['C5'].value);w.close()
    def test_unclear_selection_retained_in_matching_notes(self):
        w,_=convert(addons=[(None,'BVP ELISA','Ask scientist first','Preserve note')]);s=w['Additional Service Requests']
        self.assertIsNone(s['B6'].value);self.assertIn('Ask scientist first',s['C6'].value);self.assertIn('Preserve note',s['C6'].value);w.close()
    def test_no_and_conflicting_requests_never_become_yes(self):
        w,_=convert(addons=[(None,'BVP ELISA','No',None),(None,'AC-SINS','Yes',None),(None,'AC-SINS','No','Conflicting order')]);s=w['Additional Service Requests']
        self.assertIsNone(s['B6'].value);self.assertIsNone(s['B7'].value);self.assertIn('Conflicting',s['C7'].value);w.close()
    def test_settings_services_and_characterization_notes_merge(self):
        w,_=convert(addons=[(None,'Endotoxin Testing','Yes','Assay note')],settings=[('Endotoxin Testing','Yes','Settings note')]);s=w['Additional Service Requests']
        self.assertEqual(s['B3'].value,'Yes');self.assertIn('Assay note',s['C3'].value);self.assertIn('Settings note',s['C3'].value);w.close()
    def test_antigen_fields_and_unmapped_metadata_preserved(self):
        addons=[('Antigens','Antigen 1','Not found on list (fill out custom section below)',None),
                (None,'Custom Antigen 1',None,None),(None,'Target Antigen Name','Synthetic target','Target note'),
                (None,'Target Antigen Tags (if applicable)','his',None),
                (None,'Molecular Weight (kDa)',50,None),(None,'Extinction Coefficient (M-1cm-1)',1234,None),
                (None,'Custom Antigen 4',None,None),(None,'Target Antigen Name','Fourth target',None)]
        w,_=convert(addons=addons);s=w['Additional Service Requests']
        self.assertIsNone(s['B19'].value);self.assertIn('Synthetic target',s['C20'].value);self.assertIn('Target note',s['C20'].value)
        self.assertIn('A19:C19',{str(r) for r in s.merged_cells.ranges})
        self.assertEqual(s['B20'].value,' His');self.assertEqual(s['B26'].value,'50')
        for text in ('1234','Fourth target'):self.assertIn(text,w['Order Details']['C17'].value)
        w.close()
    def test_unknown_antigen_dropdown_option_goes_to_notes(self):
        w,_=convert(addons=[('Antigens','Antigen 1','Target',None),(None,'Custom Antigen 1',None,None),(None,'Target Antigen Tags (if applicable)','Unrecognized tag',None)])
        s=w['Additional Service Requests'];self.assertIsNone(s['B20'].value);self.assertIn('Unrecognized tag',s['C20'].value);w.close()
    def test_existing_v31_services_survive_normalization(self):
        b,_,_=N['convert_v3'](source(addons=[(None,'BVP ELISA','Yes','Keep note')]))
        b,_,_=N['convert_v3'](b);w=openpyxl.load_workbook(io.BytesIO(b));self.assertEqual(w['Additional Service Requests']['B6'].value,'Yes');self.assertIn('Keep note',w['Additional Service Requests']['C6'].value);w.close()


if __name__=='__main__':unittest.main()
