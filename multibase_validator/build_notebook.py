"""Build Multibase_Validator.ipynb from multibase_validator.py and upload.html.

Usage: python build_notebook.py
The validator and the upload page are embedded in the notebook, so the notebook
needs nothing from GitHub at run time.
"""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import multibase_validator as mbv  # noqa: E402


def build():
    source = (HERE / "multibase_validator.py").read_text()
    page = (HERE / "upload.html").read_text()
    for text in (source, page):
        if "'''" in text:
            raise SystemExit("Embedded sources must not contain triple single quotes.")
    accept = ",".join(sorted(mbv.EXCEL_EXTENSIONS))
    code = f'''# @title ▶ Start multibase / SSVL validator {{ display-mode: "form" }}
# Click ▶ once, then drop both forms. Everything below runs automatically.
import sys, types, uuid
from IPython.display import HTML, JSON, display
from google.colab import output

MODULE_SOURCE = r\'\'\'{source}\'\'\'

UPLOAD_HTML = r\'\'\'{page}\'\'\'

mbv = types.ModuleType("multibase_validator")
exec(compile(MODULE_SOURCE, "multibase_validator.py", "exec"), mbv.__dict__)
sys.modules["multibase_validator"] = mbv

_uploader = mbv.Upload()


def _on_upload(*args):
    out = _uploader.receive_json(*args)
    if out.get("ready"):  # both forms are in: write the report and let Colab serve it
        try:
            name, data = _uploader.pop_result(args[0])
            path = "/content/" + name
            with open(path, "wb") as handle:
                handle.write(data)
            from google.colab import files as _colab_files
            _colab_files.download(path)
        except Exception as exc:
            out = {{"error": "Validated OK, but the automatic download failed (" + str(exc)
                    + "). The report is in the Colab Files panel under /content."}}
    return JSON(out)


_host = "mbv_" + uuid.uuid4().hex
output.register_callback(_host + ".upload", lambda *args: _on_upload(*args))
display(HTML(UPLOAD_HTML.replace("__HOST_ID__", _host)
             .replace("__CALLBACK_UPLOAD__", _host + ".upload")
             .replace("__VERSION__", mbv.VERSION).replace("__ACCEPT__", "{accept}")))
'''
    folder_code = '''# @title ▶ Validate a whole Google Drive folder { display-mode: "form" }
# Paste the folder's address, run this cell, and allow access when Colab asks.
# Every multibase form is paired with the SSVL form whose file name ends the same way.
drive_folder = ""  # @param {type:"string"}

import shutil
from pathlib import Path

if "mbv" not in dir():
    raise SystemExit("Run the cell above first (it loads the validator).")
if not drive_folder.strip():
    raise SystemExit("Paste the Drive folder's address into the drive_folder box, "
                     "then run this cell again.")

from google.colab import auth, files as _colab_files
auth.authenticate_user()

_work = Path("/content/mbv_drive")
shutil.rmtree(_work, ignore_errors=True)
_files = mbv.drive_download_folder(drive_folder, _work, progress=print)
_stem = mbv.drive_folder_name(drive_folder)
# Form pairs give the ZIP of reports; a folder of reports from an earlier run
# gives the consolidated workbook instead.
_name, _blob, _overview = mbv.run_folder(_files, stem=_stem, progress=print)
shutil.rmtree(_work, ignore_errors=True)   # keep the copies off the Colab disk

print("\\n" + _overview)
_out = "/content/" + _name
with open(_out, "wb") as _handle:
    _handle.write(_blob)
print("\\nDownloading: " + _out)
_colab_files.download(_out)
'''
    nb = {
        "nbformat": 4,
        "nbformat_minor": 5,
        "metadata": {
            "kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"},
            "colab": {"name": f"Multibase SSVL validator {mbv.VERSION}", "provenance": []},
            "sw_tools": {"version": mbv.VERSION},
        },
        "cells": [
            {"id": "intro", "cell_type": "markdown", "metadata": {"id": "intro"},
             "source": [f"# Multibase / SSVL validator · {mbv.VERSION}\n",
                        "**Click ▶ below once**, then drop the multibase form and the SSVL "
                        "form together (or one after the other - each is recognised "
                        "automatically).\n",
                        "\n",
                        "The report downloads as `<multibase name>"
                        f"{mbv.SUFFIX}.xlsx`: a **Summary** tab listing every rule with "
                        "PASS/FAIL and where it broke, and a **Multibase** tab holding every "
                        "input row with the offending cells highlighted.\n"]},
            {"id": "validator", "cell_type": "code", "execution_count": None, "outputs": [],
             "metadata": {"id": "validator", "cellView": "form", "tags": ["hide-input"]},
             "source": code.splitlines(keepends=True)},
            {"id": "folder-intro", "cell_type": "markdown", "metadata": {"id": "folder-intro"},
             "source": ["## Or validate a whole Google Drive folder\n",
                        "\n",
                        "For a tranche of pairs, skip the uploads: paste the folder's "
                        "address below and run the cell. Each multibase form is paired with "
                        "the SSVL form whose file name ends the same way "
                        "(`…_multibase_FBXO38.xlsx` with `…_Tranche2_FBXO38.xlsx`), and all "
                        "the reports come back in one ZIP together with "
                        f"`{mbv.BATCH_SUMMARY_NAME}` and a consolidated workbook "
                        "(`All sets` - one row per pair; `Rule results` - every set's rule "
                        "results in one tab).\n",
                        "\n",
                        "Point the same cell at a folder of **reports** from an earlier run "
                        "and it consolidates those instead, without revalidating. Run the "
                        "cell above first either way.\n"]},
            {"id": "folder", "cell_type": "code", "execution_count": None, "outputs": [],
             "metadata": {"id": "folder", "cellView": "form"},
             "source": folder_code.splitlines(keepends=True)},
        ],
    }
    (HERE / "Multibase_Validator.ipynb").write_text(json.dumps(nb, indent=1, ensure_ascii=False) + "\n")
    print(f"Wrote {HERE / 'Multibase_Validator.ipynb'} ({mbv.VERSION})")


if __name__ == "__main__":
    build()
