import ast
import contextlib
import hashlib
import io
import json
from pathlib import Path
import shutil
import sys
import types
import unittest
from unittest.mock import patch
import urllib.error
import zipfile
import nbformat
import openpyxl  # Load optional NumPy support before mocking sys.modules.

ROOT=Path(__file__).resolve().parents[1]
NOTEBOOK=ROOT.parent/'START_HERE.ipynb'
DATA=json.loads(NOTEBOOK.read_text())
DESCRIPTOR=DATA['metadata']['sw_tools']
VERSION=DESCRIPTOR['version']
PACKAGE=(ROOT/'releases'/DESCRIPTOR['bundle_filename']).read_bytes()
CODE=''.join(DATA['cells'][1]['source'])

class LauncherTests(unittest.TestCase):
    def setUp(self):self.directories=[]
    def tearDown(self):
        for directory in self.directories:shutil.rmtree(directory,ignore_errors=True)
    def execute(self,payload=PACKAGE,code=CODE,side_effect=None):
        callbacks={};colab=types.ModuleType('google.colab')
        colab.output=types.SimpleNamespace(register_callback=callbacks.__setitem__)
        namespace={}
        with patch.dict(sys.modules,{'google.colab':colab}),patch('urllib.request.urlopen',side_effect=side_effect,return_value=io.BytesIO(payload)) as fetch,patch('subprocess.run') as install,patch('IPython.display.display') as display,patch('IPython.display.clear_output'),contextlib.redirect_stdout(io.StringIO()):
            try:exec(compile(code,'START_HERE.ipynb','exec'),namespace)
            finally:
                if 'work_dir' in namespace:self.directories.append(namespace['work_dir'])
        return namespace,callbacks,fetch,install,display
    def test_notebook_schema(self):nbformat.validate(nbformat.read(NOTEBOOK,as_version=4))
    def test_notebook_small_and_lines_short(self):
        self.assertLess(NOTEBOOK.stat().st_size,20000);self.assertLess(max(map(len,CODE.splitlines())),300)
        self.assertNotIn('RELEASE_SOURCES',CODE)
    def test_root_and_versioned_notebook_identical(self):
        self.assertEqual(NOTEBOOK.read_bytes(),(ROOT/f'Twist_Unified_Intake_Converter_v{VERSION}.ipynb').read_bytes())
    def test_package_hash_and_manifest(self):
        self.assertEqual(hashlib.sha256(PACKAGE).hexdigest(),DESCRIPTOR['bundle_sha256'])
        with zipfile.ZipFile(io.BytesIO(PACKAGE)) as z:
            self.assertIsNone(z.testzip());manifest=json.loads(z.read('manifest.json'))
            self.assertEqual(manifest['version'],VERSION)
            for name,digest in manifest['files'].items():self.assertEqual(hashlib.sha256(z.read(name)).hexdigest(),digest)
    def test_expected_runtime_sources_are_embedded(self):
        old=json.loads((ROOT/'Twist_Unified_Intake_Converter_v2.03.ipynb').read_text())
        tree=ast.parse(''.join(old['cells'][1]['source']))
        literals={node.targets[0].id:ast.literal_eval(node.value) for node in tree.body if isinstance(node,ast.Assign) and isinstance(node.targets[0],ast.Name) and node.targets[0].id in ('RELEASE_SOURCES','RUNTIME_SOURCE')}
        with zipfile.ZipFile(io.BytesIO(PACKAGE)) as z:
            current=json.loads(z.read('sources.json'))
            expected=dict(literals['RELEASE_SOURCES'])
            if VERSION=='2.12':
                # 2.12 writes normalization/aliquoting requests to the v3.1 notes column.
                expected['signals']=(ROOT/'signals_v2_05.py').read_text()
                expected['ec_engine']=(ROOT/'ec_engine_v2_11.py').read_text()
                expected['v3_engine']=(ROOT/'v3_engine_v2_12.py').read_text()
                expected['intake']=(ROOT/'intake_v2_06.py').read_text()
                expected['routing']=(ROOT/'routing_v2_12.py').read_text()
                expected['genes']=(ROOT/'genes_v2_11.py').read_text()
                expected['constructs']=(ROOT/'constructs_v2_11.py').read_text()
                expected['wells']=(ROOT/'wells_v2_08.py').read_text()
                expected['addons']=(ROOT/'addons_v2_08.py').read_text()
                self.assertEqual(z.read('runtime.py').decode(),(ROOT/'runtime_v2_11.py').read_text())
            elif VERSION=='2.11':
                # 2.11 splits mixed one/two-chain inputs across EC_upload, v4.2 and v3.1.
                expected['signals']=(ROOT/'signals_v2_05.py').read_text()
                expected['ec_engine']=(ROOT/'ec_engine_v2_11.py').read_text()
                expected['v3_engine']=(ROOT/'v3_engine_v2_11.py').read_text()
                expected['intake']=(ROOT/'intake_v2_06.py').read_text()
                expected['routing']=(ROOT/'routing_v2_11.py').read_text()
                expected['genes']=(ROOT/'genes_v2_11.py').read_text()
                expected['constructs']=(ROOT/'constructs_v2_11.py').read_text()
                expected['wells']=(ROOT/'wells_v2_08.py').read_text()
                expected['addons']=(ROOT/'addons_v2_08.py').read_text()
                self.assertEqual(z.read('runtime.py').decode(),(ROOT/'runtime_v2_11.py').read_text())
            elif VERSION=='2.10':
                # 2.10 keeps custom vector / Kozak / leader values and drops 'Empty Vector - '.
                expected['signals']=(ROOT/'signals_v2_05.py').read_text()
                expected['ec_engine']=(ROOT/'ec_engine_v2_10.py').read_text()
                expected['v3_engine']=(ROOT/'v3_engine_v2_10.py').read_text()
                expected['intake']=(ROOT/'intake_v2_06.py').read_text()
                expected['routing']=(ROOT/'routing_v2_10.py').read_text()
                expected['genes']=(ROOT/'genes_v2_09.py').read_text()
                expected['wells']=(ROOT/'wells_v2_08.py').read_text()
                expected['addons']=(ROOT/'addons_v2_08.py').read_text()
                self.assertEqual(z.read('runtime.py').decode(),(ROOT/'runtime_v2_10.py').read_text())
            elif VERSION=='2.09':
                # 2.09 adds the genes-template route for >2-construct v4.2 workbooks.
                expected['signals']=(ROOT/'signals_v2_05.py').read_text()
                expected['ec_engine']=(ROOT/'ec_engine_v2_08.py').read_text()
                expected['v3_engine']=(ROOT/'v3_engine_v2_08.py').read_text()
                expected['intake']=(ROOT/'intake_v2_06.py').read_text()
                expected['routing']=(ROOT/'routing_v2_09.py').read_text()
                expected['genes']=(ROOT/'genes_v2_09.py').read_text()
                expected['wells']=(ROOT/'wells_v2_08.py').read_text()
                expected['addons']=(ROOT/'addons_v2_08.py').read_text()
                self.assertEqual(z.read('runtime.py').decode(),(ROOT/'runtime_v2_09.py').read_text())
            elif 'signals' in current:
                expected['signals']=(ROOT/'signals_v2_05.py').read_text()
                expected['ec_engine']=(ROOT/('ec_engine_v2_'+VERSION.split('.')[1]+'.py' if VERSION in ('2.07','2.08') else 'ec_engine_v2_05.py')).read_text()
                expected['v3_engine']=(ROOT/'v3_engine_v2_08.py').read_text() if VERSION=='2.08' else (ROOT/'v3_engine_v2_05.py').read_text().replace("VERSION = '2.05'","VERSION = '"+VERSION+"'",1)
                if 'intake' in current:
                    expected['intake']=(ROOT/'intake_v2_06.py').read_text()
                    expected['routing']=(ROOT/'routing_v2_06.py').read_text().replace('VERSION = "2.06"','VERSION = "'+VERSION+'"',1)
                    runtime='runtime_v2_08.py' if VERSION=='2.08' else 'runtime_v2_06.py'
                else:
                    expected['routing']=expected['routing'].replace('VERSION = "2.03"','VERSION = "'+VERSION+'"',1)
                    runtime='runtime_v2_05.py'
                for key in ('wells','addons'):
                    if key in current:expected[key]=(ROOT/(key+'_v2_08.py')).read_text()
                self.assertEqual(z.read('runtime.py').decode(),(ROOT/runtime).read_text())
            else:
                expected['v3_engine']=expected['v3_engine'].replace("VERSION = '2.03'","VERSION = '"+VERSION+"'",1)
                expected['routing']=expected['routing'].replace('VERSION = "2.03"','VERSION = "'+VERSION+'"',1)
                self.assertEqual(z.read('runtime.py').decode(),literals['RUNTIME_SOURCE'])
            self.assertEqual(current,expected)
    def test_real_startup_registers_upload_controls(self):
        namespace,callbacks,fetch,install,display=self.execute()
        self.assertEqual(namespace['_engine']['VERSION'],VERSION);self.assertEqual(len(callbacks),1)
        fetch.assert_called_once_with(DESCRIPTOR['bundle_url'],timeout=30)
        self.assertTrue(install.call_args.kwargs['check']);self.assertIn('openpyxl==3.1.5',install.call_args.args[0])
        markup=display.call_args.args[0].data
        self.assertIn('dataTransfer.files',markup);self.assertIn('multiple hidden',markup);self.assertIn('Version '+VERSION,markup)
    def test_checksum_failure_blocks_start(self):
        with self.assertRaisesRegex(ValueError,'did not match'):self.execute(payload=b'not the converter')
    def test_network_failure_is_not_silent(self):
        with self.assertRaises(urllib.error.HTTPError):self.execute(side_effect=urllib.error.HTTPError(DESCRIPTOR['bundle_url'],404,'not found',{},None))
    def test_invalid_extraction_path_rejected(self):
        data=io.BytesIO()
        with zipfile.ZipFile(data,'w') as z:z.writestr('../outside.py','bad')
        payload=data.getvalue();code=CODE.replace(DESCRIPTOR['bundle_sha256'],hashlib.sha256(payload).hexdigest())
        with self.assertRaisesRegex(ValueError,'package path'):self.execute(payload=payload,code=code)
    def test_restart_uses_fresh_ui(self):
        _,a,_,_,_=self.execute();_,b,_,_,_=self.execute();self.assertNotEqual(set(a),set(b))

if __name__=='__main__':unittest.main()
