"""Build 696K_file_splitter.ipynb from oligo_file_splitter.py.

Usage: python build_notebook.py
The module source is embedded in the notebook, so the notebook is self-contained.
"""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import oligo_file_splitter as ofs  # noqa: E402


def build():
    source = (HERE / "oligo_file_splitter.py").read_text()
    if "'''" in source:
        raise SystemExit("The embedded source must not contain triple single quotes.")

    code = f'''# @title ▶ Split a large oligo file from Google Drive {{ display-mode: "form" }}
# Paste the file's Drive sharing link (or its path, or its id), set the rows per file,
# and run this cell. The file is read from Drive and the parts are written back to Drive,
# into a new "<file name>_parsed" folder beside the input. Nothing goes through the
# browser, so file size costs time, not reliability.
FILE = ""  # @param {{type:"string"}}
ROWS_PER_FILE = {ofs.MAX_ROWS_PER_FILE}  # @param {{type:"integer"}}
SHEET_NAME = ""  # @param {{type:"string"}}
OUTPUT_FOLDER = ""  # @param {{type:"string"}}

import logging, os, re, shutil, sys, types

# We set the timeout when constructing httplib2.Http, which is exactly what this warning
# asks for, and it is logged on every single request.
logging.getLogger("google_auth_httplib2").setLevel(logging.ERROR)

MODULE_SOURCE = r\'\'\'{source}\'\'\'

ofs = types.ModuleType("oligo_file_splitter")
exec(compile(MODULE_SOURCE, "oligo_file_splitter.py", "exec"), ofs.__dict__)
sys.modules["oligo_file_splitter"] = ofs

MOUNT = "/content/drive"
WORK = "/content"
TIMEOUT = 120          # seconds; a chunk that stalls this long is retried, not waited on
LINK = re.compile(r"/d/([A-Za-z0-9_-]{{20,}})|[?&]id=([A-Za-z0-9_-]{{20,}})|^([A-Za-z0-9_-]{{25,}})$")


def _service():
    """The Drive API as the account running this notebook, so private files are fine.

    Built on a transport with a socket timeout. Colab's default httplib2 transport has
    none, so a transfer that stalls mid-chunk waits for ever: the cell looks busy and
    never finishes. With a timeout the stalled chunk fails, and _try retries it.
    """
    from google.colab import auth
    auth.authenticate_user()
    from googleapiclient.discovery import build as _build
    import google.auth
    credentials, _ = google.auth.default()
    try:
        import google_auth_httplib2
        import httplib2
        transport = google_auth_httplib2.AuthorizedHttp(
            credentials, http=httplib2.Http(timeout=TIMEOUT))
        return _build("drive", "v3", http=transport), credentials
    except ImportError:
        print("  (no socket timeout available on this runtime)")
        return _build("drive", "v3"), credentials


def _mount():
    if not os.path.ismount(MOUNT) and not os.path.isdir(MOUNT + "/MyDrive"):
        from google.colab import drive as _drive
        _drive.mount(MOUNT)
    return MOUNT + "/MyDrive"


def _human(size):
    return format(size / 1e6, ".1f") + " MB" if size >= 1e6 else format(size / 1e3, ".0f") + " KB"


class Stop(Exception):
    """Something the user can act on; reported as a message, not a traceback."""


BUSY = ("ratelimitexceeded", "userratelimitexceeded", "quota exceeded", "backenderror",
        "internalerror", "too many requests")


STALLS = (TimeoutError, ConnectionError, BrokenPipeError, OSError)


def _busy(exc):          # noqa: F821 - Busy is defined below
    """True for Drive's transient refusals and for a stalled connection."""
    status = getattr(getattr(exc, "resp", None), "status", None)
    if status in (429, 500, 502, 503, 504):
        return True
    if status == 403 and any(word in str(exc).lower() for word in BUSY):
        return True
    import socket
    import ssl
    if isinstance(exc, Busy):
        return True
    return isinstance(exc, STALLS + (socket.timeout, ssl.SSLError))


def _try(call, what, attempts=6):
    """Run a Drive call, waiting out the per-minute quota rather than giving up.

    Colab shares one Drive API project between everyone using it, so
    "rateLimitExceeded" says the minute is busy, not that anything is wrong with
    the file or the account. The quota refills every minute, so backing off clears it.
    """
    import random
    import time
    for attempt in range(attempts):
        try:
            return call()
        except Exception as exc:
            if attempt == attempts - 1 or not _busy(exc):
                raise
            delay = min(70, 8 * 2 ** attempt) + random.random() * 3
            print("\\n  Drive is busy or stalled on " + what + "; waiting "
                  + str(int(delay)) + "s and trying again "
                  + "(" + str(attempt + 1) + " of " + str(attempts - 1) + ")...")
            time.sleep(delay)


def _download(service, file_id):
    from googleapiclient.http import MediaIoBaseDownload
    try:
        meta = _try(lambda: service.files().get(fileId=file_id, fields="name,size,parents",
                                                supportsAllDrives=True).execute(num_retries=4),
                    "this link")
    except Exception as exc:
        if _busy(exc):
            raise Stop("Drive kept refusing or stalling on this link. Its quota is shared "
                       "across Colab and refills every minute, so wait a couple of minutes "
                       "and click the button again - nothing is wrong with the file.")
        raise Stop("Drive would not open that file: " + str(exc)
                   + "\\nCheck the link, or paste the file's path instead, for example "
                     "MyDrive/oligos/CH437b.xlsx")
    target = os.path.join(WORK, meta["name"])
    size = int(meta.get("size") or 0)
    print("Downloading " + meta["name"] + (" (" + _human(size) + ")" if size else "") + "...")
    request = service.files().get_media(fileId=file_id, supportsAllDrives=True)
    import time as _time
    started = _time.time()
    with open(target, "wb") as handle:
        downloader = MediaIoBaseDownload(handle, request, chunksize=16 * 1024 * 1024)
        done = False
        while not done:
            status, done = _try(lambda: downloader.next_chunk(num_retries=4), "the download")
            if status:
                spent = max(1.0, _time.time() - started)
                print("\\r  " + str(int(status.progress() * 100)) + "%  "
                      + _human(status.resumable_progress) + " in " + str(int(spent)) + "s  ("
                      + format(status.resumable_progress / 1e6 / spent, ".1f") + " MB/s)",
                      end="")
    print("\\r  100%  " + _human(size) + " in " + str(int(_time.time() - started)) + "s"
          + " " * 20)
    parents = meta.get("parents") or []
    return target, (parents[0] if parents else None)


def _resolve(text):
    """A Drive link, id or path -> (local path, Drive parent folder id or None)."""
    text = text.strip().strip('"').strip("'")
    if not text:
        raise Stop("Paste the file's Drive link, id or path into FILE, then run again.")
    link = LINK.search(text)
    if link:
        service, _credentials = _service()
        return _download(service, link.group(1) or link.group(2) or link.group(3))
    if os.path.exists(text):
        return text, None
    my_drive = _mount()
    for candidate in (text, re.sub(r"^/?(My ?Drive/)?", "", text)):
        path = os.path.join(my_drive, candidate.lstrip("/"))
        if os.path.exists(path):
            return path, None
    raise Stop("No such file: " + text + "\\nUse the path as Drive shows it, for example "
                     "MyDrive/oligos/CH437b.xlsx")


def _drive_folder(service, name, parent_id):
    """Reuse <name> under the input's folder if it is already there, else create it."""
    safe = name.replace("'", "\\\\'")
    query = ("mimeType='application/vnd.google-apps.folder' and trashed=false and name='"
             + safe + "' and '" + parent_id + "' in parents")
    found = _try(lambda: service.files().list(q=query, fields="files(id)", pageSize=1,
                                              supportsAllDrives=True,
                                              includeItemsFromAllDrives=True
                                              ).execute(num_retries=4),
                 "the output folder").get("files")
    if found:
        return found[0]["id"]
    body = {{"name": name, "mimeType": "application/vnd.google-apps.folder",
            "parents": [parent_id]}}
    return _try(lambda: service.files().create(body=body, fields="id", supportsAllDrives=True
                                               ).execute(num_retries=4),
                "the output folder")["id"]


UPLOAD_URL = ("https://www.googleapis.com/upload/drive/v3/files"
              "?uploadType=resumable&supportsAllDrives=true&fields=id")
UPLOAD_CHUNK = 16 * 1024 * 1024        # must be a multiple of 256 KB


class Busy(Exception):
    """A reply Drive wants us to send again."""


def _send(session, method, url, **kwargs):
    """One HTTP call, with Drive's "try again" replies raised so _try can retry them."""
    reply = session.request(method, url, timeout=TIMEOUT, **kwargs)
    if reply.status_code == 429 or reply.status_code >= 500 or (
            reply.status_code == 403 and any(w in reply.text.lower() for w in BUSY)):
        raise Busy(str(reply.status_code) + " " + reply.text[:200])
    return reply


def _upload(credentials, path, folder_id):
    """Upload one file, chunk by chunk, over requests rather than httplib2.

    httplib2 treats Drive's "308 Resume Incomplete" - sent after every chunk of a
    resumable upload - as a redirect, and dies on the missing Location header with
    RedirectMissingLocation. requests reports 308 as an ordinary status, so the
    resumable protocol works; it also honours a real timeout.
    """
    from google.auth.transport.requests import AuthorizedSession
    session = AuthorizedSession(credentials)
    name = os.path.basename(path)
    size = os.path.getsize(path)
    started = _try(lambda: _send(session, "POST", UPLOAD_URL,
                                 json={{"name": name, "parents": [folder_id]}}),
                   "the upload of " + name)
    if started.status_code not in (200, 201) or "Location" not in started.headers:
        raise Stop("Drive would not start the upload of " + name + ": "
                   + str(started.status_code) + " " + started.text[:300])
    session_uri = started.headers["Location"]

    sent = 0
    with open(path, "rb") as handle:
        while sent < size:
            handle.seek(sent)
            block = handle.read(UPLOAD_CHUNK)
            last = sent + len(block) - 1
            headers = {{"Content-Range": "bytes " + str(sent) + "-" + str(last) + "/" + str(size)}}
            reply = _try(lambda: _send(session, "PUT", session_uri, data=block, headers=headers),
                         "the upload of " + name)
            if reply.status_code in (200, 201):
                print("\\r  " + name + " 100%" + " " * 10)
                return reply.json()["id"]
            if reply.status_code != 308:
                raise Stop("Drive refused a chunk of " + name + ": "
                           + str(reply.status_code) + " " + reply.text[:300])
            given = reply.headers.get("Range")       # what Drive says it actually holds
            sent = int(given.split("-")[-1]) + 1 if given else last + 1
            print("\\r  " + name + " " + str(int(100 * sent / size)) + "%", end="")
    raise Stop("The upload of " + name + " ended without Drive confirming the file.")


def _need_xlsxwriter():
    """Make sure the Excel writer is here before anything slow happens.

    Colab does not always ship xlsxwriter, and finding that out after a 280 MB
    download is a waste of several minutes.
    """
    try:
        import xlsxwriter  # noqa: F401
        return
    except ImportError:
        pass
    print("Installing xlsxwriter...")
    import subprocess
    import sys as _sys
    done = subprocess.run([_sys.executable, "-m", "pip", "install", "-q", "xlsxwriter"],
                          capture_output=True, text=True)
    try:
        import xlsxwriter  # noqa: F401
    except ImportError:
        raise Stop("xlsxwriter could not be installed, and Excel files cannot be written "
                   "without it:\\n" + (done.stderr or done.stdout or "").strip()[-500:]
                   + "\\nRun  %pip install xlsxwriter  in a cell above, then try again.")


def run():
    if os.path.splitext(FILE.strip().strip('"').strip("'"))[1].lower() not in (".csv", ".tsv",
                                                                               ".txt"):
        _need_xlsxwriter()                 # before the download, not after it
    source_path, parent_id = _resolve(FILE)
    name = os.path.basename(source_path)
    folder_name = os.path.splitext(name)[0] + ofs.OUTPUT_FOLDER_SUFFIX

    if OUTPUT_FOLDER.strip():
        destination = OUTPUT_FOLDER.strip()
        if not (os.path.isabs(destination) or destination.startswith(MOUNT)):
            destination = os.path.join(_mount(), re.sub(r"^/?(My ?Drive/)?", "", destination))
        local_out, upload_to = os.path.join(destination, folder_name), None
    elif source_path.startswith(MOUNT):                   # read from a mounted Drive folder
        local_out, upload_to = os.path.join(os.path.dirname(source_path), folder_name), None
    elif parent_id:                                       # came from a link: write back beside it
        local_out, upload_to = os.path.join(WORK, folder_name), parent_id
    else:
        local_out, upload_to = os.path.join(WORK, folder_name), None

    result = ofs.split_file(source_path, local_out, int(ROWS_PER_FILE),
                            SHEET_NAME.strip() or None, spool_dir=WORK, progress=print)
    print()
    print(ofs.summary(result))

    if not upload_to:
        print("\\nDone: " + local_out)
        return
    service, credentials = _service()
    folder_id = _drive_folder(service, folder_name, upload_to)
    print("\\nUploading " + str(len(result["files"])) + " file(s) to Drive folder "
          + folder_name + "/ ...")
    for path in result["files"]:
        _upload(credentials, path, folder_id)
        os.remove(path)
    shutil.rmtree(local_out, ignore_errors=True)
    print("\\nDone: https://drive.google.com/drive/folders/" + folder_id)


# Report anything the user can act on as a message. A raised error inside a Colab form
# cell buries it under several screens of traceback.
try:
    run()
except Stop as stop:
    print("\\n" + str(stop))
except ofs.SplitError as problem:
    print("\\nCould not split that file: " + str(problem))
except MemoryError:
    print("\\nThe runtime ran out of memory. Reconnect it (Runtime > Restart), and if the "
          "file is unusually wide, try a high-RAM runtime.")
'''

    nb = {
        "nbformat": 4,
        "nbformat_minor": 5,
        "metadata": {
            "kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"},
            "colab": {"name": f"Oligo file splitter {ofs.VERSION}", "provenance": []},
            "sw_tools": {"version": ofs.VERSION},
        },
        "cells": [
            {"id": "intro", "cell_type": "markdown", "metadata": {"id": "intro"},
             "source": [f"# Oligo file splitter · {ofs.VERSION}\n",
                        "Splits one large CSV or Excel file into evenly sized files, keeping the "
                        "header row in every part.\n",
                        "\n",
                        "**Click ▶ once**, with the file's Google Drive link (or path, or id) in "
                        "`FILE`. The parts are written back to Drive, into a new "
                        "`<file name>_parsed` folder beside the input, so nothing is uploaded or "
                        "downloaded through the browser and file size costs time, not "
                        "reliability.\n",
                        "\n",
                        "- as few files as possible, sizes differing by at most one row\n",
                        "- `.csv`/`.tsv`/`.txt` in gives the same format out; `.xlsx`/`.xlsm` in "
                        "gives `.xlsx` parts from one worksheet (`SHEET_NAME`, blank = the first)\n",
                        "- Excel parts keep cell values (text, numbers, dates) but not "
                        "formatting, formulas or other sheets\n"]},
            {"id": "splitter", "cell_type": "code", "execution_count": None, "outputs": [],
             "metadata": {"id": "splitter", "cellView": "form", "tags": ["hide-input"]},
             "source": code.splitlines(keepends=True)},
        ],
    }
    (HERE / "696K_file_splitter.ipynb").write_text(json.dumps(nb, indent=1, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    build()
