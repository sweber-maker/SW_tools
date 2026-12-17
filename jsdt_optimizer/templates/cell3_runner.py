
#@title Run Fast Full Optimization Module

# Codon selection mode -- pick ONE strategy. These were formerly four separate
# checkboxes (CAI, Scramble, RE-only, Max Hamming) that could be set in
# contradictory combinations and were silently resolved by precedence in the
# engine. A single dropdown makes them mutually exclusive by construction.
#   Standard (match usage) : sample synonymous codons weighted by host Kazusa usage (default)
#   Max CAI                : always take the highest-usage allowed codon (maximizes CAI)
#   Scramble               : uniform-random synonymous codons, rare codons allowed --
#                            maximum codon diversity, ignores usage (antithetical to Max CAI)
#   RE-only                : keep the input DNA codons as-is; only change codons that sit
#                            inside a restriction-site / motif / GC violation (DNA input only;
#                            parent-ORF matching, if a Parent DNA ORF is given, takes priority)
#   Max Hamming            : spread a SET of duplicate optimizations as far apart as possible
#                            (needs Number of duplicate optimizations > 1)
codon_mode = "Standard (match usage)" #@param ["Standard (match usage)", "Max CAI", "Scramble", "RE-only", "Max Hamming (needs >1 duplicate)"]

# One-hot translation to the engine's existing flags, so exactly one is ever set.
# The engine (worker.py) is unchanged and still reads these four booleans.
res_only = (codon_mode == "RE-only")
CAI = (codon_mode == "Max CAI")
scramble_mode = (codon_mode == "Scramble")
max_hamming_distance_mode = (codon_mode == "Max Hamming (needs >1 duplicate)")

# This avoids only the literal CATCATCAT DNA repeat. It does not remove an
# amino-acid His tag and does not target all synonymous His-tag encodings.
# Avoid the exact DNA repeat CATCATCAT through synonymous repair
his_tag = False #@param {type:"boolean"}

# Codons below this within-amino-acid Kazusa frequency are excluded.
rare_codon_threshold = 0.1 #@param {type:"number"}

# If the threshold removes every codon for an amino acid:
# - fallback_to_best keeps only its highest-frequency codon
# - strict blocks that sequence
rare_codon_policy = "fallback_to_best" #@param ["fallback_to_best", "strict"]

# With Force Complexity enabled, GC/repeat/homopolymer constraints are checked after repair;
# up to 20 extra attempts are made, and best remaining violations are reported.
set_gc_window = 50 #@param {type:"integer"}
global_gc_min = 25 #@param {type:"number"}
global_gc_max = 64 #@param {type:"number"}
local_gc_min = 35 #@param {type:"number"}
local_gc_max = 68 #@param {type:"number"}
repeat_length = 10 #@param {type:"integer"}

# Comma, semicolon, or newline-separated IUPAC DNA motifs. Invalid characters
# cause a blocking error before optimization begins.
# Additional IUPAC DNA motifs to avoid, separated by commas, semicolons, or line breaks
complexities = "" #@param {type:"string"}

max_repair_rounds = 100 #@param {type:"integer"}

# Up to 20 extra optimization starts to repair GC, repeats and homopolymers. Off by default.
force_complexity = False #@param {type:"boolean"}

# Number of duplicate optimizations (independent synonymous designs) generated per
# input sequence. The "Max Hamming" codon mode spreads these duplicates as far apart
# as possible, so it only does anything when this is > 1.
num_optimizations = 1 #@param {type:"integer"}
if max_hamming_distance_mode and int(num_optimizations) <= 1:
    print("NOTE: codon mode 'Max Hamming (needs >1 duplicate)' requires Number of "
          "duplicate optimizations > 1. With 1 duplicate it behaves like Standard.")

# -1 gives non-reproducible randomization. Any nonnegative integer is reproducible.
random_seed = -1 #@param {type:"integer"}

# Leave blank to auto-select the only matching worksheet. Ignored for CSV.
input_worksheet = "" #@param {type:"string"}

# Choose DNA for DNA files so invalid letters cannot be interpreted as amino acids.
# Auto retains existing detection; it cannot distinguish ambiguous DNA from AA text.
input_sequence_type = "Auto" #@param ["Auto", "DNA", "AA"]

# v2.17 output settings (Excel is always generated)
export_parquet = False #@param {type:"boolean"}
# CPU cores to use (0 = all available). On a shared/company server, set a polite
# number so you do not take the whole machine. 0 uses every core the runtime allows
# (respects SLURM/cgroup/affinity limits). Files are processed one at a time, each
# optimized across these cores.
cpu_cores = 4 #@param {type:"integer"}

# One Choose Files dialog accepts multiple CSV or XLSX inputs.
from google.colab import files
import pandas as pd, concurrent.futures, re, json, sys, subprocess, zipfile, time
from pathlib import Path
uploaded = files.upload()
if not uploaded:
    raise ValueError("Choose at least one input file.")
if len(uploaded) > 10:
    raise ValueError("A maximum of 10 input files is supported.")
if any(not name.lower().endswith((".csv", ".xlsx")) for name in uploaded):
    raise ValueError("Inputs must be CSV or XLSX.")
settings = {k:globals()[k] for k in (
    'res_only','CAI','his_tag','rare_codon_threshold','rare_codon_policy',
    'set_gc_window','global_gc_min','global_gc_max','local_gc_min','local_gc_max',
    'repeat_length','complexities','max_repair_rounds','num_optimizations',
    'max_hamming_distance_mode','scramble_mode','random_seed','force_complexity','export_parquet')}
settings['max_workers'] = int(cpu_cores)  # 0 = auto (all available/allowed cores); >0 = hard cap
if int(cpu_cores) < 0:
    raise ValueError("cpu_cores must be 0 (all cores) or a positive integer.")
OUT = ROOT / 'JSDT Outputs'
OUT.mkdir(exist_ok=True)
# Avoid mixing stale files from previous runs into the current ZIP.
for old in OUT.iterdir():
    if old.is_file(): old.unlink()
(ROOT/'settings.json').write_text(json.dumps(settings))

def run_one(item):
    idx, (filename, content) = item
    safe_stem = OUTPUT_STEMS[idx]
    job = ROOT/f'job_{idx}'
    job.mkdir(exist_ok=True)
    input_path = job/('input.xlsx' if filename.lower().endswith('.xlsx') else 'input.csv')
    input_path.write_bytes(content)
    status = job/'status.json'
    cmd = [sys.executable, str(ROOT/'worker.py'), '--input', str(input_path),
           '--out', str(OUT), '--status', str(status),
           '--settings', str(ROOT/'settings.json'), '--output-stem', safe_stem]
    with (job/'worker.log').open('w') as log:
        proc = subprocess.Popen(cmd, stdout=log, stderr=subprocess.STDOUT)
        last = -1
        while proc.poll() is None:
            if status.exists():
                try:
                    state = json.loads(status.read_text())
                    count = state.get('current', 0)
                    # Report on each crossed 1,000-row milestone even if
                    # polling skips the exact multiple (e.g. 998 -> 1002).
                    if count != last and (last < 0 or count <= 5 or count // 1000 > max(0, last) // 1000 or state.get('state') in ('done', 'failed', 'error')):
                        print(f'{filename}: {count:,}/{state.get("total", "?"):,} | success {state.get("success", 0):,} | failed {state.get("failed", 0):,}', flush=True)
                    last = count
                except Exception:
                    pass
            time.sleep(2)
        code = proc.wait()
    if code:
        print(f'ERROR {filename}: ' + (job/'worker.log').read_text()[-1800:], flush=True)
    else:
        print(f'COMPLETE {filename}', flush=True)
    return code

# Output files carry the (deduplicated) input file name; the worker appends "_optimized".
from collections import Counter as _Counter
_raw_bases = {idx: (re.sub(r'[^a-zA-Z0-9_.-]+', '_', Path(fn).stem) or f'input_{idx}')
             for idx, (fn, _c) in enumerate(uploaded.items(), 1)}
_base_counts = _Counter(_raw_bases.values())
_base_used = _Counter()
OUTPUT_STEMS = {}
for _idx in sorted(_raw_bases):
    _b = _raw_bases[_idx]
    if _base_counts[_b] > 1:
        _base_used[_b] += 1
        OUTPUT_STEMS[_idx] = f'{_b}_{_base_used[_b]}'
    else:
        OUTPUT_STEMS[_idx] = _b

# Name the downloaded ZIP after the input file(s) plus "_optimized".
_combined_stem = "_".join(OUTPUT_STEMS[_k] for _k in sorted(OUTPUT_STEMS))[:80].strip("_") or "optimized"

# Files are processed one at a time; each worker parallelizes its rows across CPU cores.
codes = [run_one(item) for item in enumerate(uploaded.items(), 1)]
if any(codes):
    # Include worker logs and status files for troubleshooting, but do not
    # represent this as a successful results bundle.
    error_zip = ROOT/f'{_combined_stem}_optimized_ERRORS.zip'
    with zipfile.ZipFile(error_zip, 'w', compression=zipfile.ZIP_DEFLATED) as z:
        for job in sorted(ROOT.glob('job_*')):
            for name in ('worker.log', 'status.json'):
                p = job/name
                if p.exists(): z.write(p, f'{job.name}/{name}')
    print('ERROR: One or more optimizations failed. Download diagnostic logs:')
    files.download(str(error_zip))
    raise RuntimeError('Optimization failed. No success ZIP was created. See diagnostic logs above.')
zip_path = ROOT/f'{_combined_stem}_optimized.zip'
with zipfile.ZipFile(zip_path, 'w', compression=zipfile.ZIP_STORED, allowZip64=True) as z:
    for output in OUT.iterdir():
        if output.is_file():
            z.write(output, output.name)
print('Download:', zip_path.name)
files.download(str(zip_path))
