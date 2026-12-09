


input_worksheet = ""  # optional exact XLSX worksheet name; blank = auto-select


import re, io, os, math, random, itertools, time, zipfile
JSDT_VERSION = "2.21"  # keep in sync with build_notebook.py / CHANGELOG

from collections import defaultdict, Counter
import pandas as pd
import python_codon_tables as pct
from Bio.Seq import Seq
from Bio.Data import CodonTable

STANDARD_TABLE = CodonTable.unambiguous_dna_by_name["Standard"]
AA_TO_CODONS = defaultdict(list)
CODON_TO_AA = {}
for codon, aa in STANDARD_TABLE.forward_table.items():
    AA_TO_CODONS[aa].append(codon)
    CODON_TO_AA[codon] = aa
# Stop codon support for amino-acid reverse translation
AA_TO_CODONS["*"] = list(STANDARD_TABLE.stop_codons)
for codon in STANDARD_TABLE.stop_codons:
    CODON_TO_AA[codon] = "*"
STOP_CODONS = set(STANDARD_TABLE.stop_codons)
DNA_ALPHABET = set("ACGT")

# Common enzyme recognition sites. Bio.Restriction is also used dynamically when possible.
COMMON_RE_SITES = {
    "AarI":"CACCTGC", "AatII":"GACGTC", "Acc65I":"GGTACC", "AclI":"AACGTT",
    "AfeI":"AGCGCT", "AgeI":"ACCGGT", "ApaI":"GGGCCC", "AscI":"GGCGCGCC",
    "AvrII":"CCTAGG", "BamHI":"GGATCC", "BbsI":"GAAGAC", "BbvCI":"CCTCAGC",
    "BclI":"TGATCA", "BglII":"AGATCT", "BlpI":"GCTNAGC", "BmtI":"GCTAGC",
    "BsaI":"GGTCTC", "BsaBI":"GATNNNNATC", "BsaHI":"GRCGYC", "BsaWI":"WCCGGW",
    "BseRI":"GAGGAG", "BsgI":"GTGCAG", "BsiWI":"CGTACG", "BsmBI":"CGTCTC",
    "BspQI":"GCTCTTC", "BsrGI":"TGTACA", "BssHII":"GCGCGC", "BstBI":"TTCGAA",
    "BstEII":"GGTNACC", "BstXI":"CCANNNNNNTGG", "ClaI":"ATCGAT", "DraI":"TTTAAA",
    "EcoRI":"GAATTC", "EcoRV":"GATATC", "Esp3I":"CGTCTC", "FseI":"GGCCGGCC",
    "HindIII":"AAGCTT", "KpnI":"GGTACC", "MfeI":"CAATTG", "MluI":"ACGCGT",
    "NcoI":"CCATGG", "NdeI":"CATATG", "NgoMIV":"GCCGGC", "NheI":"GCTAGC",
    "NotI":"GCGGCCGC", "NruI":"TCGCGA", "NsiI":"ATGCAT", "PacI":"TTAATTAA",
    "PaqCI":"CACCTGC", "PmeI":"GTTTAAAC", "PmlI":"CACGTG", "PstI":"CTGCAG",
    "PvuI":"CGATCG", "PvuII":"CAGCTG", "SacI":"GAGCTC", "SacII":"CCGCGG",
    "SalI":"GTCGAC", "SapI":"GCTCTTC", "SbfI":"CCTGCAGG", "ScaI":"AGTACT",
    "SfiI":"GGCCNNNNNGGCC", "SfoI":"GGCGCC", "SmaI":"CCCGGG", "SpeI":"ACTAGT",
    "SphI":"GCATGC", "SrfI":"GCCCGGGC", "SwaI":"ATTTAAAT", "XbaI":"TCTAGA",
    "XhoI":"CTCGAG", "XmaI":"CCCGGG",
}
IUPAC_TO_REGEX = {
    "A":"A", "C":"C", "G":"G", "T":"T", "R":"[AG]", "Y":"[CT]", "S":"[GC]", "W":"[AT]",
    "K":"[GT]", "M":"[AC]", "B":"[CGT]", "D":"[AGT]", "H":"[ACT]", "V":"[ACG]", "N":"[ACGT]"
}
IUPAC_COMP = str.maketrans("ACGTRYSWKMBDHVN", "TGCAYRSWMKVHDBN")


def clean_dna(seq):
    return re.sub(r"[^ACGTacgt]", "", str(seq or "")).upper()


def clean_seq(seq):
    # Preserve '*' (stop) so stop codons in DNA/AA input are not silently dropped.
    return re.sub(r"\s+", "", str(seq or "")).upper()


def is_dna_sequence(seq):
    s = clean_seq(seq)
    return bool(s) and set(s).issubset(DNA_ALPHABET) and len(s) >= 3


def translate_dna(dna):
    # Keep stop codons as '*' so a terminal (or internal) stop in DNA input is
    # preserved end-to-end instead of being dropped and truncating the output.
    dna = clean_dna(dna)
    trim = len(dna) - (len(dna) % 3)
    return str(Seq(dna[:trim]).translate(to_stop=False))


def reverse_complement_iupac(pattern):
    return pattern.upper().translate(IUPAC_COMP)[::-1]


def iupac_to_regex(pattern):
    pattern = pattern.upper().replace("_SITE", "")
    # Expand simple repeat strings like 9xA or 6xG.
    m = re.fullmatch(r"(\d+)x([ACGT])", pattern)
    if m:
        return f"{m.group(2)}{{{m.group(1)},}}"
    # Expand simple {15,19} syntax after converting symbols.
    out = []
    i = 0
    while i < len(pattern):
        ch = pattern[i]
        if ch in IUPAC_TO_REGEX:
            out.append(IUPAC_TO_REGEX[ch])
        elif ch in "{}0123456789,":
            out.append(ch)
        else:
            out.append(re.escape(ch))
        i += 1
    return "".join(out)


def get_enzyme_site(enzyme_name):
    """Get a recognition site case-insensitively."""
    name = str(enzyme_name or "").strip()
    if not name:
        return None
    resolved = resolve_reference_enzyme(name)
    if resolved is not None:
        return resolved[1]
    # Literal IUPAC motifs remain available only for internal extra-pattern controls.
    if re.fullmatch(r"[ACGTRYSWKMBDHVN]+", name.upper()):
        return name.upper()
    return None


_COMPILED_PATTERN_CACHE = {}

def compile_avoid_patterns(enzymes=None, extra_patterns=None, eukaryotic=False, bacterial=True, his_tag=False):
    # The compiled pattern set depends only on enzymes/motifs/host context, which are
    # constant for all sequences sharing a host. Compiling ~30+ regexes per sequence
    # was ~9% of runtime; cache and reuse the (read-only) compiled list per run.
    _ck = (tuple(enzymes or []), tuple(extra_patterns or []),
           bool(eukaryotic), bool(bacterial), bool(his_tag))
    _cached = _COMPILED_PATTERN_CACHE.get(_ck)
    if _cached is not None:
        return _cached
    # Priority 0 = user-specified restriction enzymes (hard constraints).
    # Priority 1 = user-specified additional motifs.
    # Priority 2 = broad host/context complexity motifs.
    # Keeping this metadata lets repair_orf prevent broad motifs from consuming
    # the entire repair budget before an explicitly requested RE site is fixed.
    patterns = []
    enzymes = enzymes or []
    extra_patterns = extra_patterns or []
    for enz in enzymes:
        site = get_enzyme_site(enz)
        if site:
            patterns.append((str(enz).strip(), site, 0, "restriction_enzyme"))
        elif str(enz).strip():
            print(f"WARNING: enzyme/pattern not recognized and skipped: {enz}")

    # Original broad constraints.
    patterns += [
        ("polyA_9", "9xA", 2, "context"), ("polyT_9", "9xT", 2, "context"),
        ("polyG_6", "6xG", 2, "context"), ("polyC_6", "6xC", 2, "context")
    ]
    if eukaryotic:
        patterns += [
            ("kozak_like_RCCRCCATG", "RCCRCCATG", 2, "context"),
            ("splice_donor_MAGGTRAGT", "MAGGTRAGT", 2, "context"),
            ("splice_acceptor_YYYYYYNYAG", "YYYYYYNYAG", 2, "context")
        ]
    if bacterial:
        patterns += [
            ("bacterial_RBS_TATAWAW", "TATAWAW", 2, "context"),
            ("bacterial_RBS_ATTTA", "ATTTA", 2, "context"),
            ("bacterial_promoter", "TTGMM{15,19}TAWAAT", 2, "context"),
            ("bacterial_RBS_GGAGG", "GGAGG", 2, "context"),
            ("bacterial_RBS_TAAGGAG", "TAAGGAG", 2, "context")
        ]
    if his_tag:
        patterns.append(("His_tag_CATCATCAT", "CATCATCAT", 2, "context"))
    for p in extra_patterns:
        p = str(p).strip()
        if p:
            patterns.append((p, p, 1, "user_motif"))

    compiled = []
    seen = set()
    for name, pat, priority, kind in patterns:
        pat = pat.upper().replace(" ", "")
        for strand, p2 in [("+", pat), ("-", reverse_complement_iupac(pat))]:
            # Palindromic recognition sites (e.g. NheI/XhoI) have identical + and -
            # patterns. Do not compile/report the same physical site twice.
            key = (name.casefold(), p2)
            if key in seen:
                continue
            seen.add(key)
            try:
                body = iupac_to_regex(p2)
                compiled.append({
                    "name": name, "strand": strand, "pattern": pat,
                    "regex": re.compile(body),
                    # Precompile the overlap-aware lookahead once. find_pattern_hits
                    # runs on every repair trial, so recompiling there was a hot-loop cost.
                    "look": re.compile(f"(?=({body}))"),
                    "priority": priority, "kind": kind,
                })
            except re.error as e:
                print(f"WARNING: pattern could not be compiled and was skipped: {name} / {pat} / {e}")
    _COMPILED_PATTERN_CACHE[_ck] = compiled
    return compiled


def find_pattern_hits(full_seq, compiled_patterns):
    hits = []
    seen_hits = set()
    for p in compiled_patterns:
        # Lookahead (precompiled) allows overlapping hits.
        look = p.get("look") or re.compile(f"(?=({p['regex'].pattern}))")
        for m in look.finditer(full_seq):
            matched = m.group(1)
            key = (str(p["name"]).casefold(), m.start(), m.start()+len(matched), matched)
            if key in seen_hits:
                continue
            seen_hits.add(key)
            hits.append({
                "name": p["name"], "strand": p["strand"],
                "start": m.start(), "end": m.start()+len(matched), "match": matched,
                "priority": int(p.get("priority", 2)), "kind": p.get("kind", "context"),
            })
    hits.sort(key=lambda h: (h.get("priority", 2), h["start"], h["end"], h["name"]))
    return hits


def load_codon_usage(taxid_or_table):
    """Load a Kazusa/python-codon-tables usage table.

    User-facing host input is strict numeric TaxID. Built-in package table keys
    such as h_sapiens_9606 are allowed only as internal lookup keys when loading
    the codon table. They are never treated as TaxIDs.
    """
    if isinstance(taxid_or_table, dict):
        raw = taxid_or_table
    else:
        lookup_key = taxid_or_table
        if isinstance(lookup_key, float) and lookup_key.is_integer():
            lookup_key = int(lookup_key)
        elif isinstance(lookup_key, str):
            lookup_text = lookup_key.strip()
            if re.fullmatch(r"\d+(?:\.0+)?", lookup_text):
                lookup_key = int(float(lookup_text))
            else:
                # Internal package table key, for example h_sapiens_9606.
                # Do not call int() on this string.
                lookup_key = lookup_text
        raw = pct.get_codons_table(lookup_key)
    # python-codon-tables returns AA -> codon -> frequency.
    usage = {}
    for aa, codons in raw.items():
        aa = str(aa).upper()
        usage[aa] = {str(c).upper().replace("U", "T"): float(v) for c, v in codons.items() if str(c).upper().replace("U", "T") in CODON_TO_AA or str(c).upper().replace("U", "T") in STOP_CODONS}
    # Fill any missing legal codons with a small frequency.
    for aa, codons in AA_TO_CODONS.items():
        usage.setdefault(aa, {})
        for c in codons:
            usage[aa].setdefault(c, 0.001)
    return usage


def _available_kazusa_table_lookup():
    """Return lookup dictionaries for the built-in python-codon-tables/Kazusa tables."""
    names = list(getattr(pct, "available_codon_tables_names", []))
    by_taxid = {}
    for table_name in names:
        m = re.search(r"_(\d+)$", str(table_name))
        if m:
            by_taxid[int(m.group(1))] = str(table_name)
    return names, by_taxid


def kazusa_display_name(taxid, table_key=None):
    """Readable host name for output without leaking internal table keys as IDs."""
    if isinstance(taxid, dict):
        return "Custom Codon Table"
    if str(taxid).lower() == "custom":
        return "Custom Codon Table"
    if table_key is None:
        table_key = taxid
    s = str(table_key)
    m = re.match(r"(.+?)_(\d+)$", s)
    if m:
        raw_org = m.group(1)
        parts = raw_org.split("_")
        if len(parts) >= 2 and len(parts[0]) == 1:
            organism = parts[0].upper() + ". " + " ".join(parts[1:])
        else:
            organism = " ".join(parts)
        return f"{organism} (Kazusa {int(taxid)})"
    return f"Kazusa {int(taxid)}"


def _strict_numeric_taxid(value):
    """Return an integer Kazusa TaxID from a row value. Reject prefixes such as h_sapiens_9606."""
    text = "" if pd.isna(value) else str(value).strip()
    if text == "" or text.lower() in {"nan", "none", "null"}:
        raise ValueError("Missing Organism of Expression / Kazusa TaxID")
    if not re.fullmatch(r"\d+(?:\.0+)?", text):
        raise ValueError(f"Invalid Kazusa TaxID '{text}'. Enter only the numeric Kazusa/taxonomy ID, for example 9606 or 4932.")
    taxid = int(float(text))
    if taxid <= 0:
        raise ValueError(f"Invalid Kazusa TaxID '{text}'. ID must be a positive integer.")
    return taxid


# Common hosts whose exact TaxID is NOT shipped as a built-in table map to the
# closest bundled table, so they resolve OFFLINE and instantly instead of forcing a
# live download from Kazusa (http://www.kazusa.or.jp). E. coli is the main case:
# none of its common TaxIDs (562 species, 83333/511145 K-12, 155864 O157:H7) ship a
# table -- only e_coli_316407 does -- so a run of E. coli sequences otherwise depends
# on the network for every unique host and can stall if Kazusa is slow/unreachable.
# Codon usage is effectively identical across E. coli strains for this purpose.
_TAXID_TABLE_OVERRIDES = {
    562: "e_coli_316407",     # Escherichia coli (species)
    83333: "e_coli_316407",   # E. coli K-12
    511145: "e_coli_316407",  # E. coli K-12 MG1655
    155864: "e_coli_316407",  # E. coli O157:H7 EDL933
    316407: "e_coli_316407",  # E. coli K-12 W3110 (the bundled table)
}

# Offline Cricetulus griseus (CHO) codon usage, Kazusa TaxID 10029. Fractions were
# recomputed from Kazusa per-codon counts (species=10029) so they are exact within each
# amino acid. Embedded because python-codon-tables ships no CHO table, so CHO otherwise
# depends on a live Kazusa download for every unique host -- fragile and slow on managed
# networks. This mirrors the offline E. coli override above.
CHO_10029_USAGE = {
    "*": {"TAA": 0.26271, "TAG": 0.23729, "TGA": 0.5},
    "A": {"GCA": 0.23409, "GCC": 0.37246, "GCG": 0.07172, "GCT": 0.32174},
    "C": {"TGC": 0.53215, "TGT": 0.46785},
    "D": {"GAC": 0.53269, "GAT": 0.46731},
    "E": {"GAA": 0.40831, "GAG": 0.59169},
    "F": {"TTC": 0.52944, "TTT": 0.47056},
    "G": {"GGA": 0.24938, "GGC": 0.33608, "GGG": 0.21216, "GGT": 0.20239},
    "H": {"CAC": 0.55885, "CAT": 0.44115},
    "I": {"ATA": 0.13977, "ATC": 0.50544, "ATT": 0.35479},
    "K": {"AAA": 0.39082, "AAG": 0.60918},
    "L": {"CTA": 0.07766, "CTC": 0.18641, "CTG": 0.39393, "CTT": 0.13382, "TTA": 0.0647, "TTG": 0.14348},
    "M": {"ATG": 1.0},
    "N": {"AAC": 0.54874, "AAT": 0.45126},
    "P": {"CCA": 0.29065, "CCC": 0.31743, "CCG": 0.07997, "CCT": 0.31195},
    "Q": {"CAA": 0.23655, "CAG": 0.76345},
    "R": {"AGA": 0.19272, "AGG": 0.19433, "CGA": 0.1364, "CGC": 0.17688, "CGG": 0.19285, "CGT": 0.10682},
    "S": {"AGC": 0.22188, "AGT": 0.15455, "TCA": 0.1388, "TCC": 0.22258, "TCG": 0.04656, "TCT": 0.21563},
    "T": {"ACA": 0.2881, "ACC": 0.3715, "ACG": 0.08162, "ACT": 0.25879},
    "V": {"GTA": 0.11998, "GTC": 0.24037, "GTG": 0.46197, "GTT": 0.17768},
    "W": {"TGG": 1.0},
    "Y": {"TAC": 0.55534, "TAT": 0.44466},
}

# TaxIDs whose codon usage is served from an embedded offline table (a dict), rather
# than a bundled python-codon-tables key or a live Kazusa fetch.
_TAXID_EMBEDDED_USAGE = {
    10029: CHO_10029_USAGE,  # CHO / Cricetulus griseus
}


def resolve_kazusa_input(org_value, custom_table=None):
    """Validate host input and return (numeric_taxid, internal_table_key, display_name).

    User input is strictly numeric, for example 9606 or 4932. Internal built-in
    table names like h_sapiens_9606 may be used only to load the table faster.
    They are not accepted as input and are not propagated as TaxIDs.
    """
    org_text = "" if pd.isna(org_value) else str(org_value).strip()

    if org_text.lower() == "custom":
        if not custom_table:
            raise ValueError("Organism is 'custom' but no valid 'Custom Codon Table (optional)' sheet was found")
        return "custom", custom_table, "Custom Codon Table"

    taxid = _strict_numeric_taxid(org_text)

    # Prefer an embedded offline table (e.g. CHO 10029) before anything else, so it
    # resolves instantly and offline instead of attempting a live Kazusa download.
    if taxid in _TAXID_EMBEDDED_USAGE:
        embedded = _TAXID_EMBEDDED_USAGE[taxid]
        try:
            load_codon_usage(embedded)
        except Exception as e:
            raise ValueError(f"Embedded codon table for TaxID '{taxid}' is invalid: {e}")
        nice = HOST_DISPLAY_OVERRIDES.get(taxid)
        display = f"{nice} (Kazusa {taxid}) [built-in offline]" if nice else f"Kazusa {taxid} [built-in offline]"
        return taxid, embedded, display

    names, by_taxid = _available_kazusa_table_lookup()

    # Prefer an offline override, then an exact built-in table, else the numeric TaxID
    # (which python-codon-tables will try to download from Kazusa).
    overridden = taxid in _TAXID_TABLE_OVERRIDES
    table_key = _TAXID_TABLE_OVERRIDES.get(taxid) or by_taxid.get(taxid, taxid)

    # Validate now. For non-built-in numeric IDs, python-codon-tables will attempt to fetch from Kazusa.
    try:
        usage = load_codon_usage(table_key)
    except Exception as e:
        raise ValueError(f"Invalid or unavailable Kazusa TaxID '{taxid}': {e}")

    if overridden:
        display = f"{kazusa_display_name(taxid, table_key)} [built-in {table_key}]"
    else:
        display = kazusa_display_name(taxid, table_key)
    return taxid, table_key, display


def rare_codon_usage_percent(orf, aa_seq, usage, rare_cutoff=0.09):
    """Percent of final ORF codons below the rare-codon cutoff for their encoded amino acid."""
    dna = clean_dna(orf)
    aa_seq = str(aa_seq).replace("*", "")
    total = 0
    rare = 0
    for i in range(0, min(len(dna), len(aa_seq) * 3), 3):
        codon = dna[i:i+3]
        if len(codon) != 3:
            continue
        aa = CODON_TO_AA.get(codon)
        if not aa:
            continue
        total += 1
        freq = float(usage.get(aa, {}).get(codon, 0.0))
        if freq < float(rare_cutoff):
            rare += 1
    return 0.0 if total == 0 else round((rare / total) * 100, 2)



def codons_for_aa(aa, usage, rare_cutoff=0.09, method="match_codon_usage", allow_rare=False):
    codons = list(AA_TO_CODONS.get(aa, []))
    if not codons:
        return []
    freqs = {c: float(usage.get(aa, {}).get(c, 0.001)) for c in codons}
    if allow_rare:
        allowed = codons
    else:
        nonrare = [c for c in codons if freqs[c] >= rare_cutoff]
        policy = str(globals().get("rare_codon_policy", "fallback_to_best")).strip().lower()
        if nonrare:
            allowed = nonrare
        elif policy == "strict":
            raise ValueError(
                f"No codon for amino acid {aa!r} meets rare_codon_threshold={rare_cutoff}. "
                "Lower the threshold or use rare_codon_policy='fallback_to_best'."
            )
        elif policy == "fallback_to_best":
            allowed = [max(codons, key=lambda c: freqs[c])]
        else:
            raise ValueError(
                f"Unknown rare_codon_policy {policy!r}. Use 'strict' or 'fallback_to_best'."
            )
    # Keep the highest-usage codons first for standard optimization and repair.
    return sorted(allowed, key=lambda c: freqs[c], reverse=True)


def codon_hamming(a, b):
    return sum(x != y for x, y in zip(a, b))


# ---------------------------------------------------------------------------
# Parent-ORF matching (v2.20).
#
# Given a parent DNA ORF, seed the variant's codons from the parent so the two
# DNA sequences match as closely as possible while tolerating length
# differences (e.g. CDR3 indels in antibody libraries with fixed frameworks).
# Residues are aligned at the amino-acid level, so conserved frameworks BOTH
# upstream and downstream of a length-variable region re-register onto the
# parent instead of drifting out of position after the first indel. Conserved
# residues reuse the parent codon verbatim; substituted residues use the
# host-legal synonymous codon closest (nucleotide Hamming) to the parent's;
# inserted residues are optimized normally. Restriction-site / motif / GC rules
# stay hard constraints applied afterward by repair_orf(), which only ever
# changes codons inside a violation and, in parent mode, prefers the legal
# replacement nearest the parent codon.
# ---------------------------------------------------------------------------
_PARENT_ALIGNER = None


def _parent_aligner():
    global _PARENT_ALIGNER
    if _PARENT_ALIGNER is None:
        from Bio.Align import PairwiseAligner
        a = PairwiseAligner()
        a.mode = "global"
        a.match_score = 2.0
        a.mismatch_score = -1.0
        a.open_gap_score = -10.0
        a.extend_gap_score = -0.5
        # Terminal gaps are free, so a variant that is longer/shorter at either
        # end than the parent is not forced into a spurious internal shift.
        a.end_gap_score = 0.0
        _PARENT_ALIGNER = a
    return _PARENT_ALIGNER


def align_variant_to_parent(variant_aa, parent_aa):
    """Map each variant residue index -> aligned parent residue index.

    Amino-acid global alignment with affine gaps. Returns a plain int->int dict;
    variant positions absent from the dict are insertions (no parent partner),
    and parent indices absent from the values are deletions.
    """
    if not variant_aa or not parent_aa:
        return {}
    aln = _parent_aligner().align(variant_aa, parent_aa)[0]
    pairs = {}
    for (t0, t1), (q0, q1) in zip(*aln.aligned):
        for k in range(int(t1) - int(t0)):
            pairs[int(t0) + k] = int(q0) + k
    return pairs


def best_synonymous_to_parent(aa, parent_codon, usage, rare_cutoff=0.09,
                              method="match_codon_usage", allow_rare=False):
    """Host-legal synonymous codon for `aa` closest to `parent_codon` (nt Hamming).

    Ties break toward the higher-usage codon. Respects rare-codon filtering (a
    host rule) exactly like normal optimization. Returns None if no codon exists.
    """
    choices = codons_for_aa(aa, usage, rare_cutoff, method, allow_rare=allow_rare)
    if not choices:
        return None
    freqs = usage.get(aa, {})
    return min(choices, key=lambda c: (codon_hamming(c, parent_codon),
                                       -float(freqs.get(c, 0.0))))


def validate_parent_orf(parent_raw):
    """Clean + validate a Parent DNA ORF.

    Returns uppercase ACGT DNA, or None if blank. Raises ValueError with a
    specific message on invalid input (not DNA, out of frame, internal stop).
    """
    s = clean_seq(parent_raw)
    if not s:
        return None
    if not is_dna_sequence(s):
        raise ValueError("Parent DNA ORF must be a DNA sequence (A/C/G/T).")
    dna = clean_dna(s)
    if len(dna) % 3 != 0:
        raise ValueError(
            f"Parent DNA ORF length ({len(dna)} nt) is not a multiple of 3.")
    aa = translate_dna(dna)
    core = aa[:-1] if aa.endswith("*") else aa
    if "*" in core:
        raise ValueError("Parent DNA ORF contains an internal stop codon.")
    return dna


def build_parent_matched_orf(variant_aa, parent_dna, usage, rare_cutoff=0.09,
                             method="match_codon_usage", diversify=False,
                             maximize_hamming=False, variant_index=0, n_variants=1,
                             scramble=False):
    """Seed a variant ORF from an aligned parent DNA ORF (see module note).

    Returns (orf, parent_track, pairs, parent_codons, parent_aa, stats) where
    parent_track[i] is the parent codon aligned to variant residue i (or None),
    pairs maps variant->parent residue indices, and stats counts reused /
    substituted / inserted / deleted residues.
    """
    parent_dna = clean_dna(parent_dna)
    parent_dna = parent_dna[:len(parent_dna) - (len(parent_dna) % 3)]
    parent_codons = [parent_dna[i:i+3] for i in range(0, len(parent_dna), 3)]
    parent_aa = translate_dna(parent_dna)
    pairs = align_variant_to_parent(variant_aa, parent_aa)
    codons = []
    track = []
    reused = substituted = inserted = 0
    for vi, aa in enumerate(variant_aa):
        pj = pairs.get(vi)
        if pj is not None and pj < len(parent_codons):
            pcodon = parent_codons[pj]
            track.append(pcodon)
            if pj < len(parent_aa) and parent_aa[pj] == aa:
                codons.append(pcodon)              # conserved: reuse verbatim
                reused += 1
            else:
                alt = best_synonymous_to_parent(aa, pcodon, usage, rare_cutoff, method)
                if alt is None:
                    alt = choose_initial_codon(aa, usage, rare_cutoff, method,
                                               diversify=diversify)
                codons.append(alt)                 # substituted: nearest synonym
                substituted += 1
        else:
            track.append(None)
            codons.append(choose_initial_codon(    # insertion: optimize normally
                aa, usage, rare_cutoff, method, diversify=diversify,
                maximize_hamming=maximize_hamming, variant_index=variant_index,
                n_variants=n_variants, scramble=scramble))
            inserted += 1
    stats = {"reused": reused, "substituted": substituted, "inserted": inserted,
             "deleted": len(parent_aa) - len(set(pairs.values()))}
    return "".join(codons), track, pairs, parent_codons, parent_aa, stats


def max_diversity_codon_schedule(aa, usage, n_variants):
    """Return a length-n codon schedule for one amino acid that spreads variants apart.

    This intentionally ignores rare-codon filtering. It greedily chooses the next codon that
    maximizes the minimum codon-level Hamming distance to codons already assigned at that AA
    position. If n_variants exceeds the number of synonymous codons, codons repeat in a
    balanced way.
    """
    codons = list(AA_TO_CODONS.get(aa, []))
    if not codons:
        return ["NNN"] * max(1, int(n_variants))
    freqs = {c: float(usage.get(aa, {}).get(c, 0.001)) for c in codons}
    # Start with the most-used codon, then spread out as much as possible.
    remaining = sorted(codons, key=lambda c: freqs[c], reverse=True)
    schedule = []
    counts = Counter()
    for _ in range(max(1, int(n_variants))):
        best = None
        for c in remaining:
            if not schedule:
                min_hd = 3
                total_hd = 3
            else:
                distances = [codon_hamming(c, prior) for prior in schedule]
                min_hd = min(distances)
                total_hd = sum(distances)
            # Prefer fewer reuses, then higher minimum distance, then higher total distance,
            # then higher usage frequency as a tie-breaker.
            key = (-counts[c], min_hd, total_hd, freqs[c])
            if best is None or key > best[0]:
                best = (key, c)
        chosen = best[1]
        schedule.append(chosen)
        counts[chosen] += 1
    return schedule


# The allowed-codon list and sampling weights for an amino acid depend only on
# (usage table, rare cutoff, method, rare-codon policy) -- all constant for a whole
# run. Recomputing them per residue dominated the profile, so memoize per amino acid.
# codons_for_aa() is still called lazily here, preserving strict-policy errors (they
# raise on first use of an offending amino acid).
_CHOICE_MEMO = {}

def _choices_and_weights(aa, usage, rare_cutoff, method):
    key = (aa, id(usage), round(float(rare_cutoff), 6), method,
           str(globals().get("rare_codon_policy", "fallback_to_best")).strip().lower())
    hit = _CHOICE_MEMO.get(key)
    if hit is None:
        choices = codons_for_aa(aa, usage, rare_cutoff, method, allow_rare=False)
        if choices:
            aa_u = usage.get(aa, {})
            power = 2 if method == "use_best_codon" else 1
            weights = [max(float(aa_u.get(c, 0.001)), 0.001) ** power for c in choices]
        else:
            weights = []
        hit = (choices, weights)
        _CHOICE_MEMO[key] = hit
    return hit


def choose_initial_codon(aa, usage, rare_cutoff=0.09, method="match_codon_usage", diversify=False,
                         maximize_hamming=False, variant_index=0, n_variants=1, scramble=False):
    if scramble:
        # Scramble mode intentionally ignores codon usage and rare-codon filtering.
        # Each synonymous codon has equal probability.
        choices = codons_for_aa(aa, usage, rare_cutoff, method, allow_rare=True)
        return random.choice(choices) if choices else "NNN"
    if maximize_hamming and n_variants > 1:
        schedule = max_diversity_codon_schedule(aa, usage, n_variants)
        return schedule[variant_index % len(schedule)]
    choices, weights = _choices_and_weights(aa, usage, rare_cutoff, method)
    if not choices:
        return "NNN"
    if (method == "use_best_codon" and not diversify) or len(choices) == 1:
        return choices[0]
    # For standard N>1 optimizations, keep a strong bias toward common/non-rare codons
    # while allowing multiple valid synonymous designs for the same protein.
    return random.choices(choices, weights=weights, k=1)[0]


def build_initial_orf(input_seq, usage, rare_cutoff=0.09, method="match_codon_usage", diversify=False,
                      maximize_hamming=False, variant_index=0, n_variants=1, scramble=False):
    s = clean_seq(input_seq)
    if is_dna_sequence(s):
        dna = clean_dna(s)
        trim = len(dna) - (len(dna) % 3)
        aa_seq = translate_dna(dna[:trim])
    else:
        aa_seq = s
    return "".join(
        choose_initial_codon(
            aa, usage, rare_cutoff, method, diversify=diversify,
            maximize_hamming=maximize_hamming, variant_index=variant_index, n_variants=n_variants,
            scramble=scramble
        )
        # '*' (stop) is a legal residue with its own synonymous stop codons, so it is
        # no longer filtered out: the optimized ORF keeps the stop codon present in the
        # input. Unknown residues still fall through to "NNN" (surfaced as a failure).
        for aa in aa_seq
    )


def codon_index_range_for_hit(hit_start, hit_end, prefix_len, orf_len):
    rel_start = max(0, hit_start - prefix_len)
    rel_end = min(orf_len, hit_end - prefix_len)
    if rel_end <= 0 or rel_start >= orf_len:
        return []
    first = max(0, rel_start // 3)
    last = min((orf_len // 3) - 1, (rel_end - 1) // 3)
    return list(range(first, last + 1))


def score_full_sequence(full_seq, prefix_len, orf_len, compiled_patterns, gc_min=25, gc_max=64, local_gc_min=25, local_gc_max=75, gc_window=50, repeat_len=12):
    hits = find_pattern_hits(full_seq, compiled_patterns)
    actionable = [h for h in hits if codon_index_range_for_hit(h["start"], h["end"], prefix_len, orf_len)]
    penalty = 10000 * len(actionable)
    gc = 100 * ((full_seq.count("G") + full_seq.count("C")) / max(1, len(full_seq)))
    if gc < gc_min: penalty += (gc_min - gc) * 20
    if gc > gc_max: penalty += (gc - gc_max) * 20
    if gc_window and len(full_seq) >= gc_window:
        # Rolling GC. Track running min/max counts inline instead of materializing a
        # per-window list; this runs on every repair trial of every sequence.
        cur = sum(1 for b in full_seq[:gc_window] if b in "GC")
        lo_cnt = hi_cnt = cur
        for i in range(gc_window, len(full_seq)):
            if full_seq[i-gc_window] in "GC": cur -= 1
            if full_seq[i] in "GC": cur += 1
            if cur < lo_cnt: lo_cnt = cur
            elif cur > hi_cnt: hi_cnt = cur
        lo = 100 * lo_cnt / gc_window
        hi = 100 * hi_cnt / gc_window
        if lo < local_gc_min: penalty += (local_gc_min - lo) * 2
        if hi > local_gc_max: penalty += (hi - local_gc_max) * 2
    if repeat_len and repeat_len > 0 and len(full_seq) >= repeat_len:
        seen = set()
        reps = 0
        for i in range(0, len(full_seq)-repeat_len+1):
            k = full_seq[i:i+repeat_len]
            if k in seen:
                reps += 1
            else:
                seen.add(k)
        penalty += reps * 5
    return penalty, actionable


def _repair_objective(actionable, score):
    """Lexicographic repair objective: explicit REs first, then user motifs, then all hits."""
    re_hits = sum(1 for h in actionable if h.get("kind") == "restriction_enzyme")
    user_hits = sum(1 for h in actionable if h.get("kind") in {"restriction_enzyme", "user_motif"})
    return (re_hits, user_hits, len(actionable), score)


def _same_hit(a, b):
    return (
        str(a.get("name", "")).casefold() == str(b.get("name", "")).casefold()
        and a.get("start") == b.get("start")
        and a.get("end") == b.get("end")
    )


def repair_orf(prefix, orf, suffix, aa_seq, usage, compiled_patterns, rare_cutoff=0.09, method="match_codon_usage", max_rounds=250, gc_min=25, gc_max=64, local_gc_min=25, local_gc_max=75, gc_window=50, repeat_len=12, allow_rare_repair=False, scramble=False, parent_codons=None):
    prefix = clean_dna(prefix); suffix = clean_dna(suffix); orf = clean_dna(orf)
    codon_list = [orf[i:i+3] for i in range(0, len(orf), 3)]
    if len(codon_list) != len(aa_seq):
        aa_seq = translate_dna(orf)

    # Parent-match mode: when a codon inside a violation must change, prefer the
    # legal replacement nearest the aligned parent codon. Appended as the lowest-
    # priority tiebreak, so it only decides between options the repair objective
    # already rates equal -- RE/motif/GC removal always wins first. For normal
    # runs (parent_codons is None) this adds a constant 0 to every key, leaving
    # the existing ordering byte-identical.
    def _phd(ci, alt):
        if parent_codons is None:
            return 0
        pc = parent_codons[ci] if 0 <= ci < len(parent_codons) else None
        return codon_hamming(alt, pc) if pc else 0

    changed = 0
    unresolved = []
    visited = {"".join(codon_list)}

    for round_i in range(max_rounds):
        full = prefix + "".join(codon_list) + suffix
        base_score, actionable = score_full_sequence(
            full, len(prefix), len(codon_list)*3, compiled_patterns,
            gc_min, gc_max, local_gc_min, local_gc_max, gc_window, repeat_len
        )
        if not actionable:
            unresolved = []
            break

        # Explicit RE sites are always considered before broad host/context motifs.
        # This fixes the prior failure mode where an early splice/complexity motif
        # could consume all max_rounds and leave an easy downstream RE site untouched.
        hit = min(actionable, key=lambda h: (h.get("priority", 2), h["start"], h["end"], h["name"]))
        candidate_codons = codon_index_range_for_hit(hit["start"], hit["end"], len(prefix), len(codon_list)*3)
        base_obj = _repair_objective(actionable, base_score)
        best = None

        for ci in candidate_codons:
            aa = aa_seq[ci]
            # For explicit RE sites, rare-codon avoidance is a preference rather than
            # an absolute blocker: try allowed codons first, then all synonyms only if
            # needed to remove the requested RE site.
            option_sets = [codons_for_aa(aa, usage, rare_cutoff, method, allow_rare=(allow_rare_repair or scramble))]
            if hit.get("kind") == "restriction_enzyme" and not (allow_rare_repair or scramble):
                all_syn = codons_for_aa(aa, usage, rare_cutoff, method, allow_rare=True)
                if set(all_syn) != set(option_sets[0]):
                    option_sets.append(all_syn)

            for options in option_sets:
                if scramble:
                    options = list(options)
                    random.shuffle(options)
                for alt in options:
                    if alt == codon_list[ci]:
                        continue
                    trial_codons = codon_list.copy()
                    trial_codons[ci] = alt
                    trial_orf = "".join(trial_codons)
                    if trial_orf in visited:
                        continue
                    trial_full = prefix + trial_orf + suffix
                    trial_score, trial_actionable = score_full_sequence(
                        trial_full, len(prefix), len(codon_list)*3, compiled_patterns,
                        gc_min, gc_max, local_gc_min, local_gc_max, gc_window, repeat_len
                    )
                    target_still_present = any(_same_hit(hit, h) for h in trial_actionable)
                    obj = _repair_objective(trial_actionable, trial_score)
                    # First remove the selected high-priority hit, then minimize the
                    # global repair objective. Codon frequency is already reflected in
                    # option ordering, so ties keep the first (preferred) codon found.
                    key = (1 if target_still_present else 0,) + obj + (_phd(ci, alt),)
                    if best is None or key < best[0]:
                        best = (key, ci, alt, trial_actionable, trial_score, target_still_present)
                # If a non-rare option already removes an RE target, do not fall through
                # to rare synonyms unnecessarily.
                if best is not None and not best[5]:
                    break

        # Rare fallback can still fail for a recognition site spanning multiple codons.
        # For explicit REs only, try two synonymous codon changes within the hit before
        # declaring the target unresolved.
        if (best is None or best[5]) and hit.get("kind") == "restriction_enzyme" and len(candidate_codons) >= 2:
            for ix, ci in enumerate(candidate_codons):
                aa1 = aa_seq[ci]
                opts1 = codons_for_aa(aa1, usage, rare_cutoff, method, allow_rare=True)
                for cj in candidate_codons[ix+1:]:
                    aa2 = aa_seq[cj]
                    opts2 = codons_for_aa(aa2, usage, rare_cutoff, method, allow_rare=True)
                    for alt1 in opts1:
                        for alt2 in opts2:
                            if alt1 == codon_list[ci] and alt2 == codon_list[cj]:
                                continue
                            trial_codons = codon_list.copy()
                            trial_codons[ci] = alt1; trial_codons[cj] = alt2
                            trial_orf = "".join(trial_codons)
                            if trial_orf in visited:
                                continue
                            trial_full = prefix + trial_orf + suffix
                            trial_score, trial_actionable = score_full_sequence(
                                trial_full, len(prefix), len(codon_list)*3, compiled_patterns,
                                gc_min, gc_max, local_gc_min, local_gc_max, gc_window, repeat_len
                            )
                            target_still_present = any(_same_hit(hit, h) for h in trial_actionable)
                            obj = _repair_objective(trial_actionable, trial_score)
                            key = (1 if target_still_present else 0,) + obj + (_phd(ci, alt1) + _phd(cj, alt2),)
                            if best is None or key < best[0]:
                                # Encode the second codon update as a small tuple payload.
                                best = (key, (ci, cj), (alt1, alt2), trial_actionable, trial_score, target_still_present)

        if best is None:
            unresolved = actionable
            break

        # Do not wander through equal/worse states merely because rounds remain.
        # Accept a move when it removes the selected target, or improves the global
        # lexicographic repair objective. This prevents 100-round oscillation/churn.
        best_obj = best[0][1:]
        if best[5] and best_obj >= base_obj:
            unresolved = actionable
            break

        ci_payload, alt_payload = best[1], best[2]
        if isinstance(ci_payload, tuple):
            ci, cj = ci_payload
            alt1, alt2 = alt_payload
            codon_list[ci] = alt1; codon_list[cj] = alt2
            changed += 2
        else:
            codon_list[ci_payload] = alt_payload
            changed += 1
        visited.add("".join(codon_list))
    else:
        full = prefix + "".join(codon_list) + suffix
        _, unresolved = score_full_sequence(
            full, len(prefix), len(codon_list)*3, compiled_patterns,
            gc_min, gc_max, local_gc_min, local_gc_max, gc_window, repeat_len
        )

    return "".join(codon_list), changed, unresolved


def optimize_one_sequence(input_seq, prefix="", suffix="", taxid_or_table=None, usage=None, enzymes=None, extra_patterns=None,
                          rare_cutoff=0.09, cai=False, eukaryotic=False, bacterial=True,
                          his_tag=False, gc_min=25, gc_max=64, local_gc_min=25, local_gc_max=75, gc_window=50,
                          repeat_len=12, max_rounds=250, res_only=False, diversify=False, maximize_hamming=False, variant_index=0, n_variants=1, scramble=False, parent_orf=None):
    if usage is None:
        if taxid_or_table is None:
            raise ValueError("Missing validated Kazusa codon usage table")
        usage = load_codon_usage(taxid_or_table)
    method = "use_best_codon" if cai else "match_codon_usage"
    source = clean_seq(input_seq)
    if is_dna_sequence(source):
        dna = clean_dna(source)
        dna = dna[:len(dna)-(len(dna)%3)]
        aa_seq = translate_dna(dna)
    else:
        # Preserve an explicit trailing/internal '*' stop in amino-acid input too.
        dna = None
        aa_seq = source

    # Parent-ORF matching takes precedence over the normal seed (and over
    # res_only): the variant's codons are seeded from the aligned parent so the
    # DNA matches it as closely as the host and RE/complexity rules allow.
    parent_dna = validate_parent_orf(parent_orf) if parent_orf else None
    parent_track = parent_pairs = parent_codons_list = parent_aa = seed_stats = None
    if parent_dna is not None:
        orf, parent_track, parent_pairs, parent_codons_list, parent_aa, seed_stats = build_parent_matched_orf(
            aa_seq, parent_dna, usage, rare_cutoff, method, diversify=diversify,
            maximize_hamming=maximize_hamming, variant_index=variant_index,
            n_variants=n_variants, scramble=scramble)
    elif dna is not None and res_only:
        # Keep original codons except repairs.
        orf = dna
    else:
        orf = build_initial_orf(aa_seq, usage, rare_cutoff, method, diversify=diversify, maximize_hamming=maximize_hamming, variant_index=variant_index, n_variants=n_variants, scramble=scramble)
    compiled = compile_avoid_patterns(enzymes, extra_patterns, eukaryotic=eukaryotic, bacterial=bacterial, his_tag=his_tag)
    repaired, changes, unresolved = repair_orf(prefix, orf, suffix, aa_seq, usage, compiled, rare_cutoff=rare_cutoff, method=method, max_rounds=max_rounds, gc_min=gc_min, gc_max=gc_max, local_gc_min=local_gc_min, local_gc_max=local_gc_max, gc_window=gc_window, repeat_len=repeat_len, allow_rare_repair=((maximize_hamming and n_variants > 1) or scramble), scramble=scramble, parent_codons=parent_track)
    full = clean_dna(prefix) + repaired + clean_dna(suffix)
    final_aa = translate_dna(repaired)
    translation_ok = (final_aa == aa_seq)

    parent_match = None
    if parent_dna is not None:
        # Post-repair nucleotide identity to the parent over the aligned region.
        rep_codons = [repaired[i:i+3] for i in range(0, len(repaired), 3)]
        aligned_nt = 3 * len(parent_pairs)
        nt_match = 0
        for vi, pj in parent_pairs.items():
            if vi < len(rep_codons) and pj < len(parent_codons_list):
                nt_match += 3 - codon_hamming(rep_codons[vi], parent_codons_list[pj])
        parent_match = {
            "identity": round(100.0 * nt_match / aligned_nt, 1) if aligned_nt else 0.0,
            "reused": seed_stats["reused"],
            "substituted": seed_stats["substituted"],
            "inserted": seed_stats["inserted"],
            "deleted": seed_stats["deleted"],
        }

    # Achieved CAI of the final (post-repair) ORF against the host table. Computed
    # for every mode -- it is one log per codon, so the cost is negligible even on
    # thousands of sequences -- so the summary/results always report it. In scramble
    # mode a correspondingly low CAI is the expected, informative result.
    cai_value = codon_adaptation_index(repaired, usage)

    return {
        "final_orf": repaired,
        "full_sequence": full,
        "sequence_length": len(full),
        "aa_sequence": aa_seq,
        "translation_ok": translation_ok,
        "codon_changes_made_during_repair": changes,
        "unresolved_hits": unresolved,
        "unresolved_hit_count": len(unresolved),
        # Not written to any output column; skip the per-sequence computation.
        "rare_codons_used_percent": None,
        "method": method,
        "parent_match": parent_match,
        "cai": cai_value,
    }


def open_file_dialog():
    uploaded = files.upload()
    res = next(iter(uploaded))
    return res, io.BytesIO(uploaded[res])


def parse_custom_table(file_path):
    try:
        table_df = pd.read_excel(file_path, sheet_name="Custom Codon Table (optional)", header=0, usecols=["Triplet", "Amino acid", "Fraction"], keep_default_na=True).fillna("")
        if table_df.empty:
            return None
        table_df["Triplet"] = table_df["Triplet"].astype(str).str.upper().str.replace("U", "T")
        table_df["Amino acid"] = table_df["Amino acid"].astype(str).str.upper()
        table_df = table_df[(table_df["Triplet"].str.len() == 3) & (table_df["Amino acid"].str.len() == 1)]
        if table_df.empty:
            return None
        return table_df.groupby("Amino acid").apply(lambda x: dict(zip(x.Triplet, x.Fraction))).to_dict()
    except Exception:
        return None


def get_cell(row, col, default=""):
    return row[col] if col in row.index and pd.notna(row[col]) else default


def hamming_distance(seq_a, seq_b):
    a = clean_dna(seq_a)
    b = clean_dna(seq_b)
    if len(a) != len(b):
        return None
    return sum(x != y for x, y in zip(a, b))


def min_pairwise_hamming(seqs):
    clean = [clean_dna(s) for s in seqs if clean_dna(s)]
    if len(clean) < 2:
        return "N/A"
    lengths = {len(s) for s in clean}
    if len(lengths) != 1:
        return "N/A - unequal lengths"
    min_hd = None
    for i in range(len(clean)):
        for j in range(i + 1, len(clean)):
            hd = sum(a != b for a, b in zip(clean[i], clean[j]))
            if min_hd is None or hd < min_hd:
                min_hd = hd
    return min_hd



TEMPLATE_SEQUENCE_HEADERS = [
    "Name",
    "Fixed 5' DNA flank",
    "Sequence (AA or DNA)",
    "Fixed 3' DNA flank",
    "RE Sites to Avoid",
    "Organism of Expression",
    "Comments",
    "Preliminary Issues?",
    # Optional: when populated, the row is codon-matched to this parent DNA ORF
    # (amino-acid aligned, so length differences such as CDR3 indels are handled).
    "Parent DNA ORF",
]

def _header_key(value):
    """Case-insensitive header key with surrounding/repeated whitespace ignored."""
    return re.sub(r"\s+", " ", str(value)).strip().casefold()

def normalize_input_columns(df):
    """Validate row-1 headers against the supplied template and canonicalize case."""
    df = df.copy()
    raw_headers = [re.sub(r"\s+", " ", str(c)).strip() for c in df.columns]
    allowed_by_key = {_header_key(c): c for c in TEMPLATE_SEQUENCE_HEADERS}

    keys = [_header_key(c) for c in raw_headers]
    duplicate_keys = sorted({k for k in keys if keys.count(k) > 1})
    if duplicate_keys:
        duplicates = [c for c, k in zip(raw_headers, keys) if k in duplicate_keys]
        raise ValueError(
            "Blocking header error: duplicate header(s), ignoring case: "
            + ", ".join(repr(x) for x in duplicates)
        )

    unexpected = [c for c, k in zip(raw_headers, keys) if k not in allowed_by_key]
    if unexpected:
        raise ValueError(
            "Blocking header error: unexpected column header(s) on row 1: "
            + ", ".join(repr(x) for x in unexpected)
            + ". Allowed headers are: "
            + ", ".join(repr(x) for x in TEMPLATE_SEQUENCE_HEADERS)
        )

    df.columns = [allowed_by_key[k] for k in keys]
    return df

def split_re_site_entries(value):
    """Split restriction-enzyme names on commas, semicolons, or newlines."""
    if value is None:
        return []
    text = str(value).strip()
    if not text:
        return []
    return [x.strip() for x in re.split(r"[,;\n\r]+", text) if x.strip()]

def _restriction_reference_lookup():
    """Build a case-insensitive enzyme-name lookup from local and Biopython references."""
    lookup = {}
    for canonical, site in COMMON_RE_SITES.items():
        lookup[canonical.casefold()] = (canonical, str(site).upper())
    try:
        from Bio import Restriction
        for attr in dir(Restriction):
            if attr.startswith("_"):
                continue
            try:
                enz = getattr(Restriction, attr)
                site = getattr(enz, "site", None)
                if site and str(site) != "None":
                    lookup.setdefault(attr.casefold(), (attr, str(site).upper()))
            except Exception:
                continue
    except Exception:
        pass
    return lookup

_RESTRICTION_REFERENCE = None

def _enzyme_name_variants(name):
    """Yield the name and conservative NEB-variant simplifications to try in order.

    Commercial/engineered variants recognize the SAME site as their base enzyme:
      - high-fidelity suffixes:  NotI-HF -> NotI,  ScaI-HF -> ScaI
      - version suffixes:        BsmBI-v2 -> BsmBI, AleI-v2 -> AleI
      - nicking prefixes:        Nt.BbvCI / Nb.BbvCI -> BbvCI
    This keeps the authoritative reference site while accepting catalog variant names.
    """
    raw = str(name or "").strip()
    seen = []
    def _add(v):
        v = v.strip()
        if v and v not in seen:
            seen.append(v)
    _add(raw)
    base = raw
    # Strip nicking-enzyme prefixes (Nt. / Nb. / Nt- / Nb-).
    base = re.sub(r"^(?:N[tb])[.\-]\s*", "", base, flags=re.IGNORECASE)
    _add(base)
    # Strip trailing high-fidelity / version suffixes, repeatedly.
    stripped = re.sub(r"[-\s]*(?:HF|v\d+)\s*$", "", base, flags=re.IGNORECASE)
    while stripped != base:
        base = stripped
        _add(base)
        stripped = re.sub(r"[-\s]*(?:HF|v\d+)\s*$", "", base, flags=re.IGNORECASE)
    return seen


def resolve_reference_enzyme(enzyme_name):
    """Resolve an enzyme name case-insensitively against the reference.

    Falls back to conservative NEB-variant simplification (-HF, -v2, Nt./Nb. nicking),
    which share the base enzyme's recognition site. The returned canonical name is the
    base reference enzyme so the authoritative site is used for scanning/repair.
    """
    global _RESTRICTION_REFERENCE
    name = str(enzyme_name or "").strip()
    if not name:
        return None
    if _RESTRICTION_REFERENCE is None:
        _RESTRICTION_REFERENCE = _restriction_reference_lookup()
    for variant in _enzyme_name_variants(name):
        hit = _RESTRICTION_REFERENCE.get(variant.casefold())
        if hit is not None:
            return hit
    return None

def validate_re_sites_column(seq_list):
    """Block the run if any entered restriction enzyme is absent from the reference."""
    invalid = []
    canonical_rows = {}
    if "RE Sites to Avoid" not in seq_list.columns:
        return canonical_rows

    for idx, row in seq_list.iterrows():
        entries = split_re_site_entries(row.get("RE Sites to Avoid", ""))
        canonical = []
        for entry in entries:
            resolved = resolve_reference_enzyme(entry)
            if resolved is not None:
                canonical.append(resolved[0])
                continue
            # Accept a literal IUPAC DNA recognition sequence as a hard RE target.
            # This lets submission forms (and manual entries) specify a site directly,
            # e.g. when a catalog variant name is not in the reference.
            literal = str(entry or "").strip().upper()
            if re.fullmatch(r"[ACGTRYSWKMBDHVN]+", literal):
                canonical.append(literal)
            else:
                row_name = str(row.get("Name", f"Excel row {idx + 2}"))
                invalid.append((idx + 2, row_name, entry))
        canonical_rows[idx] = canonical

    if invalid:
        details = "; ".join(
            f"row {excel_row} ({name!r}): {entry!r}"
            for excel_row, name, entry in invalid[:25]
        )
        if len(invalid) > 25:
            details += f"; plus {len(invalid) - 25} additional invalid entries"
        raise ValueError(
            "Blocking restriction-site error: the following enzyme name(s) were not "
            "found in the restriction-enzyme reference. Names are case-insensitive, "
            f"but must otherwise match a referenced enzyme: {details}"
        )
    return canonical_rows


def codon_adaptation_index(orf, usage):
    """Standard Sharp-Li style CAI using each amino acid's most frequent codon as w=1."""
    dna = clean_dna(orf)
    log_weights = []
    for i in range(0, len(dna) - 2, 3):
        codon = dna[i:i+3]
        aa = CODON_TO_AA.get(codon)
        if not aa:
            continue
        aa_usage = usage.get(aa, {})
        max_freq = max([float(aa_usage.get(c, 0.0)) for c in AA_TO_CODONS.get(aa, [])] or [0.0])
        freq = float(aa_usage.get(codon, 0.0))
        if max_freq <= 0 or freq <= 0:
            continue
        log_weights.append(math.log(freq / max_freq))
    return None if not log_weights else math.exp(sum(log_weights) / len(log_weights))


def expected_cai_for_sampling(aa_seq, usage, rare_cutoff, method="match_codon_usage", diversify=False,
                              scramble=False, maximize_hamming=False, res_only_mode=False):
    """Expected CAI before sequence-context repair under the notebook's codon-selection logic.

    This is sequence specific. It conditions on the allowed codons after rare-codon filtering
    and uses the same sampling weights as choose_initial_codon(). It is intentionally N/A for
    res_only and max-Hamming modes, where there is no single random sampling distribution.
    """
    if res_only_mode or maximize_hamming:
        return None
    expected_logs = []
    for aa in str(aa_seq).replace('*', ''):
        codons = codons_for_aa(aa, usage, rare_cutoff, method, allow_rare=scramble)
        if not codons:
            continue
        aa_usage = usage.get(aa, {})
        max_freq = max([float(aa_usage.get(c, 0.0)) for c in AA_TO_CODONS.get(aa, [])] or [0.0])
        if max_freq <= 0:
            continue
        if scramble:
            probs = [1.0 / len(codons)] * len(codons)
        elif method == "use_best_codon" and not diversify:
            codons = [codons[0]]
            probs = [1.0]
        else:
            power = 2 if method == "use_best_codon" else 1
            weights = [max(float(aa_usage.get(c, 0.001)), 0.001) ** power for c in codons]
            denom = sum(weights)
            probs = [w / denom for w in weights]
        expected_log = 0.0
        valid = False
        for codon, p in zip(codons, probs):
            freq = float(aa_usage.get(codon, 0.0))
            if freq > 0:
                expected_log += p * math.log(freq / max_freq)
                valid = True
        if valid:
            expected_logs.append(expected_log)
    return None if not expected_logs else math.exp(sum(expected_logs) / len(expected_logs))


def specified_re_conflicts(unresolved_hits, enzymes):
    """Return unresolved user-specified RE hits that overlap the editable ORF or a junction.

    Hits entirely contained inside either fixed flank never appear in unresolved_hits because
    score_full_sequence() only returns actionable hits with at least one editable ORF codon.
    """
    requested = {str(e).casefold() for e in (enzymes or [])}
    return [h for h in (unresolved_hits or []) if str(h.get("name", "")).casefold() in requested]


def _safe_excel_cell(value):
    if isinstance(value, (list, dict, tuple, set)):
        return str(value)
    return value



# Host domain is determined automatically from the validated NCBI/Kazusa TaxID.
# The lookup is built once for the unique TaxIDs in the uploaded file and then
# reused for every sequence. There is no per-sequence network request.
_EMBEDDED_TAXID_DOMAIN = {
    # Bacteria
    274: "bacterial", 287: "bacterial", 562: "bacterial",
    1280: "bacterial", 1351: "bacterial", 1423: "bacterial",
    1582: "bacterial", 1590: "bacterial", 1639: "bacterial",
    1698: "bacterial", 1718: "bacterial", 1769: "bacterial",
    1773: "bacterial", 1902: "bacterial", 2104: "bacterial",
    83333: "bacterial", 115713: "bacterial", 155864: "bacterial",
    224308: "bacterial", 272634: "bacterial", 316407: "bacterial",
    511145: "bacterial",

    # Eukaryota
    3702: "eukaryotic", 3711: "eukaryotic", 3847: "eukaryotic",
    4530: "eukaryotic", 4577: "eukaryotic", 4896: "eukaryotic",
    4932: "eukaryotic", 4952: "eukaryotic", 5141: "eukaryotic",
    6239: "eukaryotic", 7165: "eukaryotic", 7227: "eukaryotic",
    7955: "eukaryotic", 8364: "eukaryotic", 9031: "eukaryotic",
    9544: "eukaryotic", 9606: "eukaryotic", 9823: "eukaryotic",
    9913: "eukaryotic", 10090: "eukaryotic", 10092: "eukaryotic",
    10116: "eukaryotic", 44689: "eukaryotic", 284812: "eukaryotic",
    559292: "eukaryotic",
    # CHO / Cricetulus griseus. Embedded so the offline CHO codon table (added in
    # v2.18) does not then stall on an NCBI taxonomy lookup for its domain.
    10029: "eukaryotic",
}

def _taxonomy_domain_from_record(record):
    lineage_names = {
        str(node.get("ScientificName", "")).strip().lower()
        for node in record.get("LineageEx", [])
    }
    lineage_names.add(str(record.get("ScientificName", "")).strip().lower())
    if "bacteria" in lineage_names:
        return "bacterial"
    if "eukaryota" in lineage_names:
        return "eukaryotic"
    return None


def build_taxid_domain_lookup(taxids):
    """Build one TaxID-to-domain lookup for all unique input hosts."""
    unique_taxids = sorted({int(t) for t in taxids})
    lookup = {
        taxid: _EMBEDDED_TAXID_DOMAIN[taxid]
        for taxid in unique_taxids
        if taxid in _EMBEDDED_TAXID_DOMAIN
    }
    missing = [taxid for taxid in unique_taxids if taxid not in lookup]
    errors = {}

    if not missing:
        return lookup, errors

    try:
        from Bio import Entrez
    except Exception as e:
        for taxid in missing:
            errors[taxid] = f"Biopython Entrez unavailable: {e}"
        return lookup, errors

    Entrez.email = "codon-optimizer@example.com"
    # NCBI can fail SSL validation on managed networks. Avoid multi-minute
    # Biopython retry sleeps and surface a per-host warning instead.
    # urllib (used by Entrez) otherwise has no default network timeout.
    import socket
    socket.setdefaulttimeout(10)
    Entrez.max_tries = 1
    Entrez.sleep_between_tries = 0
    batch_size = 200

    for offset in range(0, len(missing), batch_size):
        batch = missing[offset:offset + batch_size]
        try:
            with Entrez.efetch(
                db="taxonomy",
                id=",".join(map(str, batch)),
                retmode="xml",
            ) as handle:
                records = Entrez.read(handle)
        except Exception as e:
            message = f"NCBI Taxonomy lookup failed: {e}"
            for taxid in batch:
                errors[taxid] = message
            continue

        returned = set()
        for record in records:
            try:
                taxid = int(record["TaxId"])
            except Exception:
                continue
            returned.add(taxid)
            domain = _taxonomy_domain_from_record(record)
            if domain is None:
                errors[taxid] = (
                    "TaxID resolved, but its lineage is neither Bacteria nor Eukaryota"
                )
            else:
                lookup[taxid] = domain

        for taxid in batch:
            if taxid not in returned and taxid not in lookup:
                errors[taxid] = "TaxID was not returned by NCBI Taxonomy"

    return lookup, errors


def infer_host_context_mode(kazusa_taxid, taxid_domain_lookup, taxid_lookup_errors):
    if str(kazusa_taxid).lower() == "custom":
        raise ValueError(
            "Automatic bacterial/eukaryotic lookup is unavailable for a custom "
            "codon table because it has no validated TaxID."
        )

    taxid = int(kazusa_taxid)
    if taxid in taxid_domain_lookup:
        return taxid_domain_lookup[taxid]

    detail = taxid_lookup_errors.get(
        taxid, "No taxonomy-domain result was available"
    )
    raise ValueError(
        f"Could not classify Kazusa/NCBI TaxID {taxid} as bacterial or "
        f"eukaryotic: {detail}"
    )

def parse_and_validate_additional_motifs(value):
    text = str(value or "")
    entries = [x.strip().upper() for x in re.split(r"[,;\n]+", text) if x.strip()]
    invalid = [x for x in entries if not re.fullmatch(r"[ACGTRYSWKMBDHVN]+", x)]
    if invalid:
        raise ValueError(
            "Invalid complexities entry or entries: "
            + ", ".join(invalid)
            + ". Only IUPAC DNA characters ACGTRYSWKMBDHVN are allowed."
        )
    return entries


TEMPLATE_SEQUENCE_HEADERS = [
    "Name",
    "Fixed 5' DNA flank",
    "Sequence (AA or DNA)",
    "Fixed 3' DNA flank",
    "RE Sites to Avoid",
    "Organism of Expression",
    "Comments",
    "Preliminary Issues?",
    # Optional: when populated, the row is codon-matched to this parent DNA ORF
    # (amino-acid aligned, so length differences such as CDR3 indels are handled).
    "Parent DNA ORF",
]

def _header_key(value):
    """Case-insensitive header key with surrounding/repeated whitespace ignored."""
    return re.sub(r"\s+", " ", str(value)).strip().casefold()

# Only these explicit aliases are accepted. No fuzzy or substring matching.
HEADER_ALIASES = {
    "Sequence (AA, DNA, or RNA)": "Sequence (AA or DNA)",
    "Sites to Avoid   (required)": "RE Sites to Avoid",
    "Parent DNA ORF": "Parent DNA ORF",
    "parent_dna_orf": "Parent DNA ORF",
    "parent_orf": "Parent DNA ORF",
}
REQUIRED_SEQUENCE_HEADERS = ["Name", "Sequence (AA or DNA)", "Organism of Expression"]

def normalize_input_columns(df):
    """Map exact known labels (case/whitespace normalized); ignore extra columns."""
    allowed = {_header_key(c): c for c in TEMPLATE_SEQUENCE_HEADERS}
    allowed.update({_header_key(k): v for k, v in HEADER_ALIASES.items()})
    positions, names = [], []
    for i, label in enumerate(df.columns):
        canonical = allowed.get(_header_key(label))
        if canonical is None:
            continue
        if canonical in names:
            raise ValueError(f"Multiple columns map to {canonical!r}; keep only one.")
        positions.append(i)
        names.append(canonical)
    result = df.iloc[:, positions].copy()
    result.columns = names
    return result

def read_sequence_input(file_path, filename, worksheet_name=""):
    """Read CSV or a matching XLSX worksheet, without requiring a sheet name."""
    extension = os.path.splitext(filename)[1].lower()
    file_path.seek(0)
    selected = str(worksheet_name or "").strip()
    if extension == ".csv":
        raw = pd.read_csv(file_path, header=None, dtype=str,
                          keep_default_na=False, encoding="utf-8-sig")
        source = "CSV"
    elif extension == ".xlsx":
        with pd.ExcelFile(file_path, engine="openpyxl") as workbook:
            if selected:
                if selected not in workbook.sheet_names:
                    raise ValueError(f"Worksheet {selected!r} not found. Available: {workbook.sheet_names}")
                raw = workbook.parse(selected, header=None, dtype=str, keep_default_na=False)
                source = selected
            else:
                candidates = []
                for name in workbook.sheet_names:
                    preview = workbook.parse(name, header=None, nrows=1, dtype=str, keep_default_na=False)
                    if preview.empty:
                        continue
                    columns = normalize_input_columns(pd.DataFrame(columns=preview.iloc[0].tolist())).columns
                    if all(c in columns for c in REQUIRED_SEQUENCE_HEADERS):
                        candidates.append(name)
                if len(candidates) != 1:
                    raise ValueError(
                        f"Found {len(candidates)} matching worksheets: {candidates}. "
                        "Set input_worksheet to the worksheet to use. "
                        "Row 1 must contain Name, a supported Sequence header, and Organism of Expression."
                    )
                source = candidates[0]
                raw = workbook.parse(source, header=None, dtype=str, keep_default_na=False)
    else:
        raise ValueError("Upload an .xlsx or .csv file.")
    if raw.empty:
        raise ValueError("The selected input is empty.")
    frame = raw.iloc[1:].copy()
    frame.columns = raw.iloc[0].tolist()
    frame = normalize_input_columns(frame).fillna("")
    missing = [c for c in REQUIRED_SEQUENCE_HEADERS if c not in frame.columns]
    if missing:
        raise ValueError(f"Missing required row-1 headers: {missing}. No other headers are required.")
    frame = frame.loc[frame.apply(lambda row: any(str(v).strip() for v in row), axis=1)]
    source_rows = [int(i) + 1 for i in frame.index]
    frame = frame.reset_index(drop=True)
    frame.attrs["source_rows"] = source_rows
    if frame.empty:
        raise ValueError("The selected input contains no sequence rows.")
    print(f"Input source: {source}")
    return frame



import csv, json, time, traceback, argparse
from pathlib import Path

def _norm_header(s):
    return re.sub(r"\s+", " ", str(s)).strip().casefold()

ALIASES = {
    _norm_header("Name"): "Name",
    _norm_header("Fixed 5' DNA flank"): "Fixed 5' DNA flank",
    _norm_header("Sequence (AA or DNA)"): "Sequence (AA or DNA)",
    _norm_header("Sequence (AA, DNA, or RNA)"): "Sequence (AA or DNA)",
    _norm_header("Fixed 3' DNA flank"): "Fixed 3' DNA flank",
    _norm_header("RE Sites to Avoid"): "RE Sites to Avoid",
    _norm_header("Sites to Avoid   (required)"): "RE Sites to Avoid",
    _norm_header("Organism of Expression"): "Organism of Expression",
    _norm_header("Parent DNA ORF"): "Parent DNA ORF",
}

# Alternative input template (no custom codon table). Only these columns are read;
# any others in the file are ignored. Added to ALIASES so both the CSV reader and the
# XLSX->CSV sheet detection accept this format automatically.
NEW_FORMAT_ALIASES = {
    _norm_header("id"): "Name",
    _norm_header("organism"): "Organism of Expression",
    _norm_header("flank_five"): "Fixed 5' DNA flank",
    _norm_header("sequence"): "Sequence (AA or DNA)",
    _norm_header("flank_three"): "Fixed 3' DNA flank",
    _norm_header("patterns_to_avoid"): "RE Sites to Avoid",
    _norm_header("parent_dna_orf"): "Parent DNA ORF",
    _norm_header("parent_orf"): "Parent DNA ORF",
}
ALIASES.update(NEW_FORMAT_ALIASES)
REQ = {"Name", "Sequence (AA or DNA)", "Organism of Expression"}

def emit(status_path, **kw):
    tmp = str(status_path) + ".tmp"
    payload = {"updated": time.time(), **kw}
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(payload, f)
    os.replace(tmp, status_path)

def brief_error(e):
    s = str(e).replace("\n", " ").strip() or e.__class__.__name__
    return s if len(s) <= 250 else s[:247] + "..."


def compact_hit_names(hits, max_names=8):
    names = []
    for h in (hits or []):
        n = str(h.get("name", "")).strip()
        if n and n not in names:
            names.append(n)
    if not names:
        return ""
    text = ", ".join(names[:max_names])
    if len(names) > max_names:
        text += f" (+{len(names)-max_names} more)"
    return text


HOST_ALIASES = {
    "e coli": (155864, "E. coli"),
    "e. coli": (155864, "E. coli"),
    "ecoli": (155864, "E. coli"),
    "escherichia coli": (155864, "E. coli"),
    "s cerevisiae": (4932, "S. cerevisiae"),
    "s. cerevisiae": (4932, "S. cerevisiae"),
    "saccharomyces cerevisiae": (4932, "S. cerevisiae"),
    "human": (9606, "Homo sapiens"),
    "h sapiens": (9606, "Homo sapiens"),
    "h. sapiens": (9606, "Homo sapiens"),
    "homo sapiens": (9606, "Homo sapiens"),
    "mouse": (10090, "Mus musculus"),
    "m mouse": (10090, "Mus musculus"),
    "m musculus": (10090, "Mus musculus"),
    "m. musculus": (10090, "Mus musculus"),
    "mus musculus": (10090, "Mus musculus"),
    "cho": (10029, "CHO / Cricetulus griseus"),
    "chinese hamster ovary": (10029, "CHO / Cricetulus griseus"),
    "cricetulus griseus": (10029, "CHO / Cricetulus griseus"),
}

HOST_DISPLAY_OVERRIDES = {
    155864: "E. coli",
    4932: "S. cerevisiae",
    9606: "Homo sapiens",
    10090: "Mus musculus",
    10029: "CHO / Cricetulus griseus",
}

def normalize_host_input(value):
    """Accept numeric Kazusa IDs or a conservative set of exact common host aliases."""
    text = "" if value is None else str(value).strip()
    if re.fullmatch(r"\d+(?:\.0+)?", text):
        taxid = int(float(text))
        return taxid, HOST_DISPLAY_OVERRIDES.get(taxid)
    key = re.sub(r"\s+", " ", text.casefold()).strip()
    hit = HOST_ALIASES.get(key)
    if hit:
        return hit
    raise ValueError(
        f"Unrecognized Organism of Expression '{text}'. Use a numeric Kazusa ID or a supported host name."
    )

def host_display_name(kazusa_host_name, taxid):
    try:
        tid = int(float(str(taxid)))
    except Exception:
        tid = None
    if tid in HOST_DISPLAY_OVERRIDES:
        return HOST_DISPLAY_OVERRIDES[tid]
    name = str(kazusa_host_name or "").strip()
    return name if name else str(taxid)

def count_csv_rows(path):
    # Count logical CSV records, not newline bytes. The last row may lack a
    # trailing newline and quoted fields may contain embedded newlines.
    # csv.reader streams records without loading the file into memory.
    with open(path, "r", encoding="utf-8-sig", newline="") as f:
        reader = csv.reader(f)
        if next(reader, None) is None:
            return 0
        return sum(1 for _ in reader)


def load_custom_codon_usage(xlsx_path):
    """Strictly validate all 64 codons in columns A-C of worksheet 2."""
    from openpyxl import load_workbook
    wb = load_workbook(xlsx_path, read_only=True, data_only=True)
    try:
        if len(wb.worksheets) < 2:
            raise ValueError("Custom host requires a second worksheet with Triplet, Amino acid, Fraction")
        rows = wb.worksheets[1].iter_rows(min_col=1, max_col=3, values_only=True)
        header = next(rows, ())
        if tuple(str(v).strip().casefold() for v in header) != ("triplet", "amino acid", "fraction"):
            raise ValueError("Custom codon table columns A-C must be Triplet, Amino acid, Fraction")
        found = {}
        for index, (codon, aa, fraction) in enumerate(rows, 2):
            if all(v is None or str(v).strip() == "" for v in (codon, aa, fraction)):
                continue
            codon = str(codon or "").strip().upper().replace("U", "T")
            aa = str(aa or "").strip().upper()
            if codon not in CODON_TO_AA or CODON_TO_AA[codon] != aa:
                raise ValueError(f"Custom table row {index}: invalid codon/amino acid mapping {codon}/{aa}")
            if codon in found:
                raise ValueError(f"Custom table has duplicate codon {codon}")
            try: value = float(fraction)
            except (TypeError, ValueError): raise ValueError(f"Custom table row {index}: Fraction must be numeric")
            if not math.isfinite(value) or not 0 <= value <= 1:
                raise ValueError(f"Custom table row {index}: Fraction must be between 0 and 1")
            found[codon] = value
        if set(found) != set(CODON_TO_AA):
            raise ValueError(f"Custom table requires all 64 codons; found {len(found)}")
        usage = {aa: {c: found[c] for c in codons} for aa, codons in AA_TO_CODONS.items()}
        for aa, codons in usage.items():
            if abs(sum(codons.values()) - 1) > 0.025:
                raise ValueError(f"Custom codon fractions for {aa} must sum to approximately 1")
        return usage
    finally: wb.close()


# ---------------------------------------------------------------------------
# Twist submission-form adapters (added v2.18)
#
# Two multi-tab Twist order forms are accepted in addition to the flat
# Name/Sequence/Organism templates:
#
#   * Multiplexed Gene Fragments (MGF): one global 5'/3' constant flank on the
#     "Order design and details" tab, variant sequences (DNA or AA) on the
#     "Sequence Input" tab. Flanks are always applied as fixed prefix/suffix.
#
#   * Gene Pools: AA input only (DNA input is rejected -- it cannot be codon
#     optimized). Per-row 5'/3' flanks live on the "AA Sequence Input" tab
#     (ORF in the AA column); the flank cells on the order tab are ignored.
#
# Both carry host + up to 5 restriction sites once, on the order tab. The adapter
# normalizes either form into the canonical flat columns the engine already reads.
# ---------------------------------------------------------------------------

CANON_SUBMISSION_HEADERS = [
    "Name", "Fixed 5' DNA flank", "Sequence (AA or DNA)",
    "Fixed 3' DNA flank", "RE Sites to Avoid", "Organism of Expression",
]
_UNUSABLE_HOSTS = {"", "n/a", "na", "n.a.", "none", "other", "select", "select one"}


def _norm_label(value):
    return re.sub(r"\s+", " ", str(value or "")).strip().casefold()


def _sheet_by_name(wb, *contains):
    """First worksheet whose name contains ALL the given substrings (case-insensitive)."""
    for ws in wb.worksheets:
        name = ws.title.casefold()
        if all(c.casefold() in name for c in contains):
            return ws
    return None


def _grid(ws, max_row=80, max_col=8):
    """Read the top-left block of an order tab into a list-of-lists (1-based padded)."""
    rows = []
    for r in ws.iter_rows(min_row=1, max_row=max_row, min_col=1, max_col=max_col, values_only=True):
        rows.append(list(r))
    return rows


def _find_value_by_label(grid, label_contains, label_col=1, value_col=3):
    """Return the value_col cell of the first row whose label_col contains the phrase."""
    key = label_contains.casefold()
    for row in grid:
        if len(row) > label_col and _norm_label(row[label_col]).find(key) != -1:
            return row[value_col] if len(row) > value_col else None
    return None


def _detect_submission_form(wb):
    """Classify an open workbook as 'mgf', 'genepools', or None."""
    order = _sheet_by_name(wb, "order design")
    if order is None:
        return None
    title = _norm_label(next(order.iter_rows(min_row=1, max_row=1, max_col=1, values_only=True), (None,))[0])
    if "multiplexed gene fragment" in title or _sheet_by_name(wb, "sequence input") and "gene fragment" in title:
        return "mgf"
    if "gene pool" in title:
        return "genepools"
    # Fallback on tab structure if the title cell was altered.
    if _sheet_by_name(wb, "aa sequence input") and _sheet_by_name(wb, "dna sequence input"):
        return "genepools"
    if _sheet_by_name(wb, "sequence input"):
        return "mgf"
    return None


def _resolve_form_re_sites(order_grid):
    """Capture up to 5 restriction sites from the order tab's RE block.

    Prefers the enzyme NAME (resolved against the authoritative reference, with
    -HF/-v2/Nt./Nb. variant handling); falls back to the literal recognition
    sequence in the adjacent cell when a name cannot be resolved. Never silently
    drops a populated entry -- an unresolvable name with no valid sequence blocks.
    """
    # Locate the "RESTRICTION SITES TO AVOID" section, then its Enzyme/Sequence header.
    start = None
    for i, row in enumerate(order_grid):
        if _norm_label(row[1] if len(row) > 1 else "").find("restriction sites to avoid") != -1:
            start = i
            break
    if start is None:
        return []
    header = None
    for i in range(start, min(start + 6, len(order_grid))):
        if _norm_label(order_grid[i][1] if len(order_grid[i]) > 1 else "") == "enzyme":
            header = i
            break
    if header is None:
        return []
    captured, errors = [], []
    for row in order_grid[header + 1: header + 1 + 5]:
        name = str(row[1]).strip() if len(row) > 1 and row[1] is not None else ""
        site = str(row[3]).strip() if len(row) > 3 and row[3] is not None else ""
        if _norm_label(name) in ("", "none") and _norm_label(site) in ("", "none"):
            continue
        resolved = resolve_reference_enzyme(name) if name else None
        if resolved is not None:
            token = resolved[0]
        elif re.fullmatch(r"[ACGTRYSWKMBDHVN]+", site.upper() or "X"):
            token = site.upper()
        else:
            errors.append(name or site)
            continue
        if token not in captured:
            captured.append(token)
    if errors:
        raise ValueError(
            "Blocking restriction-site error: could not resolve these order-tab RE entries "
            "to a known enzyme or a valid IUPAC DNA site: " + ", ".join(repr(e) for e in errors)
        )
    return captured


def _host_from_form(order_grid):
    host = _find_value_by_label(order_grid, "organism of expression")
    host = str(host or "").strip()
    if _norm_label(host) in _UNUSABLE_HOSTS:
        raise ValueError(
            "Blocking host error: 'Organism of Expression' is "
            f"{host!r} on the order tab. Select a specific host (E. coli, Human, CHO, "
            "Mouse, or S. cerevisiae), or enter a numeric Kazusa TaxID. "
            "'N/A' and 'Other' cannot be codon optimized."
        )
    return host


def _adapt_submission_form(path, output_csv):
    """If the XLSX is an MGF or Gene Pools order form, write the canonical CSV and
    return its path. Otherwise return None so normal flat-sheet handling proceeds."""
    from openpyxl import load_workbook
    wb = load_workbook(path, read_only=True, data_only=True)
    try:
        kind = _detect_submission_form(wb)
        if kind is None:
            return None
        order = _sheet_by_name(wb, "order design")
        order_grid = _grid(order)
        host = _host_from_form(order_grid)
        re_sites = _resolve_form_re_sites(order_grid)
        re_text = ", ".join(re_sites)
        seq_type = _norm_label(_find_value_by_label(order_grid, "dna or aa"))

        rows_out = []
        if kind == "mgf":
            up = str(_find_value_by_label(order_grid, "upstream constant flank") or "").strip()
            dn = str(_find_value_by_label(order_grid, "downstream constant flank") or "").strip()
            ws = _sheet_by_name(wb, "sequence input")
            if ws is None:
                raise ValueError("MGF form: 'Sequence Input' tab not found.")
            # Find the Name/Sequence header row, then read data below it.
            header_row = None
            for r in ws.iter_rows(min_row=1, max_row=5, min_col=1, max_col=2, values_only=True):
                if _norm_label(r[1] if len(r) > 1 else "") == "sequence":
                    header_row = r
                    break
            data_start = 3 if header_row is not None else 2
            blanks = 0
            for rec in ws.iter_rows(min_row=data_start, min_col=1, max_col=2, values_only=True):
                name = str(rec[0]).strip() if rec[0] is not None else ""
                seq = str(rec[1]).strip() if len(rec) > 1 and rec[1] is not None else ""
                if not seq:
                    if not name:
                        blanks += 1
                        if blanks >= 50:
                            break  # Stop at the trailing empty region (inflated sheet dimension).
                    continue
                blanks = 0
                rows_out.append([name, up, seq, dn, re_text, host])
        else:  # genepools -- AA only
            if seq_type == "dna":
                raise ValueError(
                    "Gene Pools DNA input cannot be optimized. Only AA (reverse-translation) "
                    "is supported. Set 'DNA or AA VARIANT SEQUENCES?' to AA and use the "
                    "'AA Sequence Input' tab."
                )
            ws = _sheet_by_name(wb, "aa sequence input")
            if ws is None:
                raise ValueError("Gene Pools form: 'AA Sequence Input' tab not found.")
            blanks = 0
            for rec in ws.iter_rows(min_row=2, min_col=1, max_col=4, values_only=True):
                name = str(rec[0]).strip() if rec[0] is not None else ""
                flank5 = str(rec[1]).strip() if len(rec) > 1 and rec[1] is not None else ""
                orf = str(rec[2]).strip() if len(rec) > 2 and rec[2] is not None else ""
                flank3 = str(rec[3]).strip() if len(rec) > 3 and rec[3] is not None else ""
                if not orf:
                    if not name and not flank5 and not flank3:
                        blanks += 1
                        if blanks >= 50:
                            break
                    continue
                blanks = 0
                rows_out.append([name, flank5, orf, flank3, re_text, host])

        if not rows_out:
            raise ValueError(f"{kind} form: no sequence rows found on the sequence tab.")
        with open(output_csv, "w", newline="", encoding="utf-8") as dest:
            writer = csv.writer(dest)
            writer.writerow(CANON_SUBMISSION_HEADERS)
            writer.writerows(rows_out)
        print(f"Input source: {kind} submission form ({len(rows_out)} sequences; "
              f"host={host!r}; RE={re_text or 'none'})")
        return output_csv
    finally:
        wb.close()


def input_to_csv(path, output_csv):
    """Stream first sequence worksheet of XLSX to CSV; preserve the workbook for custom table."""
    from openpyxl import load_workbook
    if path.suffix.lower() == '.csv':
        return path
    if path.suffix.lower() != '.xlsx':
        raise ValueError("Input must be CSV or XLSX")
    adapted = _adapt_submission_form(path, output_csv)
    if adapted is not None:
        return adapted
    wb = load_workbook(path, read_only=True, data_only=True)
    try:
        sheet = None
        for candidate in wb.worksheets:
            first = next(candidate.iter_rows(min_row=1, max_row=1, values_only=True), ())
            keys = {_norm_header(v) for v in first if v is not None}
            canon = {ALIASES[k] for k in keys if k in ALIASES}
            if REQ.issubset(canon):
                if sheet is not None:
                    raise ValueError("Multiple sequence worksheets found; keep one matching input worksheet")
                sheet = candidate
        if sheet is None:
            raise ValueError("No worksheet with required Name, Sequence and Organism headers")
        with open(output_csv, 'w', newline='', encoding='utf-8') as dest:
            writer = csv.writer(dest)
            for row in sheet.iter_rows(values_only=True):
                writer.writerow(['' if v is None else str(v) for v in row])
    finally: wb.close()
    return output_csv


def _mgf_data_start_row(ws):
    """Row index of the first MGF 'Sequence Input' data row (just below the
    Name/Sequence header). Mirrors the detection in _adapt_submission_form."""
    for r in ws.iter_rows(min_row=1, max_row=5, min_col=1, max_col=2):
        b = r[1] if len(r) > 1 else None
        if b is not None and _norm_label(b.value) == "sequence":
            return b.row + 1
    return 2


def _write_submission_form_output(original_path, kind, captures, out_path):
    """Write a filled copy of the original MGF / Gene Pools order form.

    This is an *additional* output (the CSV/XLSX results and list are unchanged).
    It reproduces the submitted form with the optimized DNA dropped in:

      * MGF        -- the 'Sequence Input' tab Sequence column (B) is replaced,
                      row-for-row, with each variant's Optimized ORF (DNA only;
                      the constant flanks stay in their order-tab cells). The
                      order tab's 'DNA or AA VARIANT SEQUENCES?' field is set to
                      'DNA' since the list is now DNA.
      * Gene Pools -- the (previously empty) 'DNA Sequence Input' tab is filled
                      with Name + the full construct 5' flank + optimized ORF +
                      3' flank. The 'AA Sequence Input' tab is left intact.

    `captures` is one record per input sequence row, in input order, each a dict
    with keys name/full/orf/failed. Rows that failed optimization get a blank
    sequence cell (the name/position is preserved; the failure is reported in the
    main results). Returns the number of sequence rows written.
    """
    from openpyxl import load_workbook
    wb = load_workbook(original_path)  # full load preserves every other tab + formatting
    try:
        n = len(captures)
        written = 0
        if kind == "mgf":
            ws = _sheet_by_name(wb, "sequence input")
            if ws is None:
                raise ValueError("MGF form: 'Sequence Input' tab not found for output.")
            data_start = _mgf_data_start_row(ws)
            k = blanks = 0
            r = data_start
            while k < n:
                name = ws.cell(row=r, column=1).value
                seq = ws.cell(row=r, column=2).value
                name_s = "" if name is None else str(name).strip()
                seq_s = "" if seq is None else str(seq).strip()
                if not seq_s:
                    if not name_s:
                        blanks += 1
                        if blanks >= 50:
                            break
                    r += 1
                    continue
                blanks = 0
                cap = captures[k]; k += 1
                ws.cell(row=r, column=2).value = "" if cap["failed"] else cap["orf"]
                written += 1
                r += 1
            # The list is now DNA; reflect that on the order tab's designator cell.
            order = _sheet_by_name(wb, "order design")
            if order is not None:
                for row in order.iter_rows(min_row=1, max_row=80, min_col=2, max_col=4):
                    if _norm_label(row[0].value).find("dna or aa") != -1:
                        row[2].value = "DNA"  # column D holds the value
                        break
        elif kind == "genepools":
            ws_aa = _sheet_by_name(wb, "aa sequence input")
            ws_dna = _sheet_by_name(wb, "dna sequence input")
            if ws_aa is None or ws_dna is None:
                raise ValueError("Gene Pools form: AA/DNA Sequence Input tab not found for output.")
            ws_dna.cell(row=1, column=1).value = "Name"
            ws_dna.cell(row=1, column=2).value = "Sequence"
            k = blanks = 0
            r = 2        # AA tab data starts at row 2
            out_r = 2    # DNA tab data starts at row 2
            while k < n:
                name = ws_aa.cell(row=r, column=1).value
                flank5 = ws_aa.cell(row=r, column=2).value
                orf = ws_aa.cell(row=r, column=3).value
                flank3 = ws_aa.cell(row=r, column=4).value
                name_s = "" if name is None else str(name).strip()
                orf_s = "" if orf is None else str(orf).strip()
                f5s = "" if flank5 is None else str(flank5).strip()
                f3s = "" if flank3 is None else str(flank3).strip()
                if not orf_s:
                    if not name_s and not f5s and not f3s:
                        blanks += 1
                        if blanks >= 50:
                            break
                    r += 1
                    continue
                blanks = 0
                cap = captures[k]; k += 1
                ws_dna.cell(row=out_r, column=1).value = name
                ws_dna.cell(row=out_r, column=2).value = "" if cap["failed"] else cap["full"]
                out_r += 1
                written += 1
                r += 1
        else:
            raise ValueError(f"Unknown submission form kind: {kind!r}")
        wb.save(out_path)
        return written
    finally:
        wb.close()


def complexity_diagnostics(seq, cfg):
    """Return penalty and explicit violations for full-length DNA (including flanks)."""
    issues = []
    n = len(seq)
    if not n: return 1e8, ["empty sequence"]
    gc = 100 * (seq.count('G') + seq.count('C')) / n
    score = 0.0
    for bound, val, bad in [('global GC minimum',float(cfg['global_gc_min']),gc < float(cfg['global_gc_min'])),
                            ('global GC maximum',float(cfg['global_gc_max']),gc > float(cfg['global_gc_max']))]:
        if bad:
            issues.append(f'{bound} ({gc:.1f}%)')
            score += abs(gc-val)*100
    window = int(cfg['set_gc_window'])
    if window > 0 and n >= window:
        count = sum(x in 'GC' for x in seq[:window]); lo=hi=count
        for i in range(window,n):
            count += (seq[i] in 'GC') - (seq[i-window] in 'GC')
            lo=min(lo,count);hi=max(hi,count)
        lo=100*lo/window;hi=100*hi/window
        if lo < float(cfg['local_gc_min']):
            issues.append(f'local GC minimum ({lo:.1f}%)');score+=(float(cfg['local_gc_min'])-lo)*20
        if hi > float(cfg['local_gc_max']):
            issues.append(f'local GC maximum ({hi:.1f}%)');score+=(hi-float(cfg['local_gc_max']))*20
    repeat = int(cfg['repeat_length'])
    if repeat > 0 and n >= repeat:
        seen=set();dup=0
        for i in range(n-repeat+1):
            sub=seq[i:i+repeat]
            if sub in seen: dup+=1
            seen.add(sub)
        if dup: issues.append(f'repeated {repeat}-mers ({dup})');score+=dup*10
    # Existing homopolymer limits: polyA/T >=9, polyG/C >=6.
    for base, minimum in [('A',9),('T',9),('G',6),('C',6)]:
        hits=list(re.finditer(base+'{'+str(minimum)+',}',seq))
        if hits:
            issues.append(f'{base} homopolymer ({len(hits)})')
            score+=100*len(hits)
    return score, issues


def optimize_with_force(input_seq, prefix, suffix, usage, enzymes, motifs, params, force, cfg):
    """Keep the best legal synonymous sequence across up to 20 extra independent starts."""
    best=None; best_key=None
    attempts = 1 + (20 if force else 0)
    for attempt in range(attempts):
        trial = optimize_one_sequence(input_seq=input_seq, prefix=prefix, suffix=suffix,
             usage=usage, enzymes=enzymes, extra_patterns=motifs, **dict(params, diversify=(params['diversify'] or attempt>0)))
        if not trial['translation_ok']:
            continue
        conflicts=specified_re_conflicts(trial['unresolved_hits'], enzymes)
        if conflicts: continue
        score, issues=complexity_diagnostics(trial['full_sequence'],cfg)
        # Other explicitly supplied motifs remain hard requirements.
        motif_hits=[h for h in trial['unresolved_hits'] if h.get('kind') == 'user_motif']
        if motif_hits: continue
        key=(len(issues),score)
        if best is None or key<best_key:
            best,best_key=trial,key
            best['complexity_issues']=issues
        if not issues: break
    if best is None:
        # Caller must still fail unresolved RE or user motifs, rather than passing them.
        return trial if 'trial' in locals() else None
    return best


# ---------------------------------------------------------------------------
# Parallel per-row processing.
#
# The optimizer is CPU-bound pure Python, so a single large file is otherwise
# limited to one core. We process rows across a multiprocessing pool while the
# main process does all file writing in input order, so output is byte-identical
# to the serial path. Seeding uses the global row index, so results are also
# reproducible regardless of worker count.
# ---------------------------------------------------------------------------
REQUIRED_SETTINGS = [
    "res_only", "CAI", "his_tag", "rare_codon_threshold", "rare_codon_policy",
    "set_gc_window", "global_gc_min", "global_gc_max", "local_gc_min", "local_gc_max",
    "repeat_length", "complexities", "max_repair_rounds", "num_optimizations",
    "max_hamming_distance_mode", "scramble_mode", "random_seed",
]

_CTX = {}
_usage_cache = {}
_host_cache = {}
_re_cache = {}
_CUSTOM_USAGE = None


def _init_worker(cfg, ctx):
    """Initialize per-process settings globals and empty caches (pool initializer)."""
    global _CTX, _usage_cache, _host_cache, _re_cache, _CUSTOM_USAGE
    globals().update({k: cfg[k] for k in REQUIRED_SETTINGS})
    # Bound every network operation (Kazusa codon-table fetch, NCBI taxonomy) so a
    # slow/stalled read can never hang the whole run. urlopen's own read() is otherwise
    # unbounded once connected.
    import socket
    try:
        socket.setdefaulttimeout(float(cfg.get("network_timeout", 15) or 15))
    except Exception:
        socket.setdefaulttimeout(15)
    ctx = dict(ctx)
    ctx["cfg"] = cfg
    _CTX = ctx
    _usage_cache = {}
    _host_cache = {}
    _re_cache = {}
    _CUSTOM_USAGE = None


def _resolve_host(org):
    global _CUSTOM_USAGE
    if org in _host_cache:
        cached = _host_cache[org]
        # Negative caching: a host that failed to resolve (e.g. unreachable Kazusa
        # TaxID) is remembered so it fails fast once instead of re-hitting the network
        # on every row -- the previous behavior that made a bad host look "stuck".
        if isinstance(cached, Exception):
            raise cached
        return cached
    try:
        if org.casefold() == "custom":
            original_xlsx = _CTX.get("original_xlsx")
            if original_xlsx is None:
                raise ValueError("Custom organism requires XLSX with codon table in second worksheet")
            if _CUSTOM_USAGE is None:
                _CUSTOM_USAGE = load_custom_codon_usage(original_xlsx)
            _host_cache[org] = ("custom", _CUSTOM_USAGE, "unknown", "Custom codon table")
        else:
            taxid, alias_display = normalize_host_input(org)
            kazusa_taxid, taxid_or_table, kazusa_host_name = resolve_kazusa_input(taxid, None)
            # An embedded offline table is a dict (unhashable); key the usage cache by
            # the numeric TaxID in that case, otherwise by the package table key.
            usage_key = kazusa_taxid if isinstance(taxid_or_table, dict) else taxid_or_table
            if usage_key not in _usage_cache:
                _usage_cache[usage_key] = load_codon_usage(taxid_or_table)
            domain_lookup, domain_errors = build_taxid_domain_lookup([taxid])
            host_mode = infer_host_context_mode(kazusa_taxid, domain_lookup, domain_errors)
            display_host = alias_display or host_display_name(kazusa_host_name, taxid)
            _host_cache[org] = (taxid_or_table, _usage_cache[usage_key], host_mode, display_host)
    except Exception as e:
        _host_cache[org] = e
        raise
    return _host_cache[org]


def _process_row(task):
    """Pure per-row worker. Returns structured records; the main process writes them.

    Mirrors the serial per-row logic exactly, including per-row/-variant error
    handling, so parallel and serial runs produce identical output.
    """
    i, raw = task
    cfg = _CTX["cfg"]
    mapping = _CTX["mapping"]
    visible_keys = _CTX["visible_keys"]
    force_complexity = _CTX["force_complexity"]
    motifs = _CTX["motifs"]
    emit_parent = _CTX.get("emit_parent_stats", False)
    row = {mapping[k]: (v or "") for k, v in raw.items() if k in mapping}
    name = str(row.get("Name") or f"Sequence_{i}")
    input_seq = str(row.get("Sequence (AA or DNA)", ""))
    prefix = str(row.get("Fixed 5' DNA flank", ""))
    suffix = str(row.get("Fixed 3' DNA flank", ""))
    org = str(row.get("Organism of Expression", "")).strip()
    re_text = str(row.get("RE Sites to Avoid", "")).strip()
    parent_orf = str(row.get("Parent DNA ORF", "")).strip()
    n_opts = max(1, int(num_optimizations))
    out_inputs = [raw.get(h, "") for h in visible_keys]
    records = []

    # Trailing parent-match stat columns. Present only when the input file has a
    # "Parent DNA ORF" column; blank for rows that failed or did not use it, so
    # every record keeps the same width as result_headers.
    def _ptail(pm=None):
        if not emit_parent:
            return []
        if not pm:
            return ["", "", "", "", ""]
        return [pm["identity"], pm["reused"], pm["substituted"],
                pm["inserted"], pm["deleted"]]
    try:
        if re_text not in _re_cache:
            tmpdf = pd.DataFrame([{"Name": name, "RE Sites to Avoid": re_text}])
            _re_cache[re_text] = validate_re_sites_column(tmpdf).get(0, [])
        enzymes = _re_cache[re_text]
        taxid_or_table, usage, inferred_host_context, display_host = _resolve_host(org)

        for opt_i in range(1, n_opts + 1):
            try:
                if int(random_seed) >= 0:
                    random.seed(int(random_seed) + i * 100000 + opt_i)
                params = dict(
                    rare_cutoff=float(rare_codon_threshold), cai=bool(CAI),
                    eukaryotic=(inferred_host_context == "eukaryotic"),
                    bacterial=(inferred_host_context == "bacterial"),
                    his_tag=bool(his_tag), gc_min=float(global_gc_min), gc_max=float(global_gc_max),
                    local_gc_min=float(local_gc_min), local_gc_max=float(local_gc_max),
                    gc_window=int(set_gc_window), repeat_len=int(repeat_length),
                    max_rounds=int(max_repair_rounds), res_only=bool(res_only),
                    diversify=(n_opts > 1),
                    maximize_hamming=(bool(max_hamming_distance_mode) and n_opts > 1),
                    variant_index=(opt_i - 1), n_variants=n_opts,
                    scramble=bool(scramble_mode),
                    parent_orf=(parent_orf or None),
                )
                result = optimize_with_force(input_seq, prefix, suffix, usage, enzymes,
                                             motifs, params, force_complexity, cfg)
                if result is None:
                    raise ValueError("No valid synonymous optimization candidate")
                if not result.get("translation_ok", False):
                    raise ValueError("Optimized ORF does not back-translate to the input protein")
                conflicts = specified_re_conflicts(result["unresolved_hits"], enzymes)
                if conflicts:
                    names = []
                    for h in conflicts:
                        nm = str(h.get("name", "RE site"))
                        if nm not in names:
                            names.append(nm)
                    msg = "Unresolved specified RE site" + ("s" if len(conflicts) != 1 else "")
                    if names:
                        msg += ": " + ", ".join(names[:5])
                    records.append({"values": out_inputs + [display_host, "", "", "", "FAILURE", msg] + _ptail(),
                                    "failed": True, "re_conflict": True})
                else:
                    if "complexity_issues" in result:
                        issues = result["complexity_issues"]
                    else:
                        issues = complexity_diagnostics(result["full_sequence"], cfg)[1]
                    status = "PASS - COMPLEXITY EXCEPTION" if force_complexity and issues else "SUCCESS"
                    reason = "; ".join(issues) if status != "SUCCESS" else ""
                    _cai = result.get("cai")
                    _cai_cell = round(_cai, 3) if isinstance(_cai, (int, float)) else ""
                    vals = out_inputs + [display_host, result["full_sequence"], result["final_orf"], _cai_cell, status, reason] + _ptail(result.get("parent_match"))
                    records.append({
                        "values": vals, "failed": False, "cai": _cai,
                        "list_seq": result["full_sequence"], "oligo": len(result["full_sequence"]),
                        "complexity_exception": status != "SUCCESS",
                        "complexity_values": (vals + [reason]) if status != "SUCCESS" else None,
                        "unresolved_other": any(h.get("priority", 2) != 0
                                                for h in (result.get("unresolved_hits", []) or [])),
                        "repair_changes": int(result.get("codon_changes_made_during_repair", 0) or 0),
                    })
            except Exception as e:
                records.append({"values": out_inputs + ["", "", "", "", "FAILURE", brief_error(e)] + _ptail(), "failed": True})
    except Exception as e:
        for opt_i in range(1, n_opts + 1):
            records.append({"values": out_inputs + ["", "", "", "FAILURE", brief_error(e)] + _ptail(), "failed": True})
    return {"i": i, "records": records, "requested_variants": n_opts}


def run_job(input_csv, out_dir, status_path, settings_path, output_stem):
    # Explicitly load every user-configurable optimizer setting.
    with open(settings_path, "r", encoding="utf-8") as f:
        cfg = json.load(f)
    required_settings = [
        "res_only","CAI","his_tag","rare_codon_threshold","rare_codon_policy",
        "set_gc_window","global_gc_min","global_gc_max","local_gc_min","local_gc_max",
        "repeat_length","complexities","max_repair_rounds","num_optimizations",
        "max_hamming_distance_mode","scramble_mode","random_seed"
    ]
    missing = [k for k in required_settings if k not in cfg]
    if missing:
        raise ValueError("Missing optimizer setting(s): " + ", ".join(missing))
    globals().update({k: cfg[k] for k in required_settings})

    input_csv = Path(input_csv)
    force_complexity = bool(cfg.get("force_complexity", False))
    original_xlsx = input_csv if input_csv.suffix.lower() == ".xlsx" else None
    custom_usage = None
    form_kind = None  # 'mgf' / 'genepools' when the input is a Twist order form
    if original_xlsx:
        converted = input_csv.with_name(input_csv.stem + "_sequence_input.csv")
        input_csv = input_to_csv(input_csv, converted)
        try:
            from openpyxl import load_workbook as _lwb
            _wbk = _lwb(original_xlsx, read_only=True, data_only=True)
            try:
                form_kind = _detect_submission_form(_wbk)
            finally:
                _wbk.close()
        except Exception:
            form_kind = None
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    total = count_csv_rows(input_csv)
    emit(status_path, state="running", current=0, total=total, message="Starting")

    # Output files carry the input file name plus "_optimized".
    list_path = out_dir / f"{output_stem}_optimized_list.xlsx"
    summary_path = out_dir / f"{output_stem}_optimized.xlsx"
    parquet_path = out_dir / f"{output_stem}_optimized.parquet"
    export_parquet = bool(cfg.get("export_parquet", False))

    success = failed = 0
    min_oligo_length = None
    max_oligo_length = None
    cai_values = []  # achieved CAI of every successful optimized ORF, for the summary
    start = time.time()

    # Resolve optional additional motifs once per job. In the notebook this value
    # came from a Colab UI variable; the local app may not define it.
    local_complexities = globals().get("complexities", "")
    validated_additional_motifs = parse_and_validate_additional_motifs(local_complexities)

    # ---- Read header and build column mapping (cheap; before forking) ----
    src = open(input_csv, "r", encoding="utf-8-sig", newline="")
    reader = csv.DictReader(src)
    if reader.fieldnames is None:
        raise ValueError("CSV has no header row.")
    mapping = {}
    for h in reader.fieldnames:
        canon = ALIASES.get(_norm_header(h))
        if canon:
            if canon in mapping.values():
                raise ValueError(f"Multiple columns map to {canon!r}.")
            mapping[h] = canon
    present = set(mapping.values())
    missing = sorted(REQ - present)
    if missing:
        raise ValueError(f"Missing required headers: {missing}")

    # Results sheet columns. visible_keys are raw header names used to pull row
    # values; visible_labels are the output column titles.
    original_headers = list(reader.fieldnames)
    is_new_format = any(_norm_header(h) in NEW_FORMAT_ALIASES for h in original_headers)
    if is_new_format:
        canon_order = ["Name", "Fixed 5' DNA flank", "Sequence (AA or DNA)",
                       "Fixed 3' DNA flank", "RE Sites to Avoid"]
        rev = {}
        for rawh, canon in mapping.items():
            rev.setdefault(canon, rawh)
        visible_labels = [c for c in canon_order if c in rev]
        visible_keys = [rev[c] for c in visible_labels]
    else:
        visible_labels = original_headers[:5] + original_headers[8:]
        visible_keys = visible_labels
    result_headers = visible_labels + [
        "Kazusa Host Organism", "Optimized Sequence", "Optimized ORF", "CAI",
        "Success/Failure", "Reason for Failure",
    ]
    # Parent-ORF matching: only add the stat columns when the input actually has
    # a "Parent DNA ORF" column, so ordinary runs keep their existing schema.
    has_parent = "Parent DNA ORF" in set(mapping.values())
    if has_parent:
        result_headers += [
            "Parent DNA Identity (%)", "Parent Codons Reused",
            "Parent Codons Substituted", "Residues Inserted vs Parent",
            "Residues Deleted vs Parent",
        ]

    # Order-form echo output: collect one optimized DNA per input row (in order)
    # so we can re-emit the submitted MGF / Gene Pools form filled with DNA.
    form_captures = [] if form_kind in ("mgf", "genepools") else None
    if form_captures is not None:
        _idx_name = result_headers.index("Name") if "Name" in result_headers else None
        _idx_full = result_headers.index("Optimized Sequence")
        _idx_orf = result_headers.index("Optimized ORF")

    # ---- Set up worker context, then create the pool EARLY (before output
    # workbooks exist) so forked children never inherit openpyxl temp files. ----
    import multiprocessing as _mp
    ctx_dict = {
        "mapping": mapping, "visible_keys": visible_keys,
        "force_complexity": force_complexity,
        "motifs": validated_additional_motifs,
        "original_xlsx": str(original_xlsx) if original_xlsx else None,
        "emit_parent_stats": has_parent,
    }
    _init_worker(cfg, ctx_dict)  # configures the main process too (serial path / small jobs)

    # Available cores. Prefer the scheduling affinity (respects SLURM/cgroup/taskset
    # allocations on shared servers) over the machine's total logical CPU count.
    try:
        cpu = max(1, len(os.sched_getaffinity(0)))
    except (AttributeError, OSError):
        cpu = os.cpu_count() or 1
    try:
        requested_workers = int(cfg.get("max_workers", 0) or 0)
    except Exception:
        requested_workers = 0
    # requested_workers <= 0 means "auto": use all available cores. A positive value
    # is an explicit cap and is never exceeded (also clamped to what is available).
    n_workers = max(1, min(requested_workers, cpu)) if requested_workers > 0 else cpu
    # Pool startup costs ~a second; only worth it past a few hundred rows.
    use_pool = n_workers > 1 and total >= 400
    pool = None
    if use_pool:
        try:
            pool = _mp.get_context("fork").Pool(n_workers, initializer=_init_worker,
                                                initargs=(cfg, ctx_dict))
        except Exception as e:
            print(f"WARNING: parallel pool unavailable ({e}); running single-process.")
            pool = None
            use_pool = False
    emit(status_path, state="running", current=0, total=total,
         message=f"Starting ({'parallel x'+str(n_workers) if use_pool else 'single-process'})")

    # ---- Output workbooks (created after the fork) ----
    from openpyxl import Workbook
    wb = Workbook(write_only=True)
    ws_summary = wb.create_sheet("Summary")
    ws_details = wb.create_sheet("Results")
    ws_complexity = None  # Created only if Force Complexity actually yields exceptions
    parquet_writer = None
    parquet_batch = []
    parquet_columns = None
    if export_parquet:
        import pyarrow as pa
        import pyarrow.parquet as pq
        parquet_columns = (pa, pq)

    summary_metrics = {
        "Input sequences": total, "Requested output variants": 0,
        "Successful": 0, "Passed with complexity exceptions": 0, "Failed": 0, "Specified RE conflicts": 0,
        "Unresolved other avoid motifs": 0, "Sequences requiring RE repair": 0,
        "Total RE repair codon changes": 0,
        # Filled in after the run from cai_values (always reported, every mode).
        "Mean CAI (optimized)": "N/A", "Min CAI (optimized)": "N/A", "Max CAI (optimized)": "N/A",
    }

    wb_list = Workbook(write_only=True)
    ws_list = wb_list.create_sheet("List")
    ws_list.append(["sequence"])
    ws_details.append(result_headers)

    def flush_parquet():
        nonlocal parquet_writer, parquet_batch
        if not parquet_batch:
            return
        pa, pq = parquet_columns
        schema = pa.schema([pa.field(h, pa.string()) for h in result_headers])
        table = pa.Table.from_pylist(parquet_batch, schema=schema)
        if parquet_writer is None:
            parquet_writer = pq.ParquetWriter(str(parquet_path), schema, compression="zstd")
        parquet_writer.write_table(table)
        parquet_batch.clear()

    def append_result(values):
        nonlocal parquet_writer, parquet_batch
        ws_details.append(values)
        if export_parquet:
            parquet_batch.append(dict(zip(result_headers, ["" if v is None else str(v) for v in values])))
            if len(parquet_batch) >= 5000:
                flush_parquet()

    def _consume(res):
        nonlocal success, failed, min_oligo_length, max_oligo_length, ws_complexity
        if form_captures is not None:
            # One form row per input row: prefer the first successful variant.
            chosen = None
            for rec in res["records"]:
                if not rec["failed"]:
                    chosen = rec
                    break
            if chosen is None and res["records"]:
                chosen = res["records"][0]
            if chosen is not None:
                v = chosen["values"]
                form_captures.append({
                    "name": (v[_idx_name] if _idx_name is not None else ""),
                    "full": v[_idx_full],
                    "orf": v[_idx_orf],
                    "failed": bool(chosen["failed"]),
                })
        for rec in res["records"]:
            append_result(rec["values"])
            if rec["failed"]:
                failed += 1
                summary_metrics["Failed"] += 1
                if rec.get("re_conflict"):
                    summary_metrics["Specified RE conflicts"] += 1
            else:
                ws_list.append([rec["list_seq"]])
                ol = rec["oligo"]
                min_oligo_length = ol if min_oligo_length is None else min(min_oligo_length, ol)
                max_oligo_length = ol if max_oligo_length is None else max(max_oligo_length, ol)
                success += 1
                summary_metrics["Successful"] += 1
                _c = rec.get("cai")
                if isinstance(_c, (int, float)):
                    cai_values.append(_c)
                if rec["complexity_exception"]:
                    if ws_complexity is None:
                        ws_complexity = wb.create_sheet("Complexity Exceptions")
                        ws_complexity.append(result_headers + ["Complexity violations"])
                    ws_complexity.append(rec["complexity_values"])
                    summary_metrics["Passed with complexity exceptions"] += 1
                if rec["unresolved_other"]:
                    summary_metrics["Unresolved other avoid motifs"] += 1
                if rec["repair_changes"]:
                    summary_metrics["Sequences requiring RE repair"] += 1
                    summary_metrics["Total RE repair codon changes"] += rec["repair_changes"]
        summary_metrics["Requested output variants"] += res["requested_variants"]

    def _tasks():
        for i, raw in enumerate(reader, 1):
            row = {mapping[k]: (v or "") for k, v in raw.items() if k in mapping}
            # Skip fully blank rows (common trailing rows in spreadsheet exports).
            if not any(str(v).strip() for v in row.values()):
                continue
            yield (i, raw)

    processed = 0
    results_iter = (pool.imap(_process_row, _tasks(), chunksize=200)
                    if use_pool else map(_process_row, _tasks()))
    step = 500 if use_pool else 100
    try:
        for res in results_iter:
            processed += 1
            _consume(res)
            i = res["i"]
            if i <= 5 or i % step == 0:
                elapsed = max(time.time() - start, 1e-9)
                emit(status_path, state="running", current=i, total=total,
                     success=success, failed=failed, rate=i / elapsed,
                     elapsed=elapsed, message=f"{i:,}/{total:,}")
    finally:
        if pool is not None:
            pool.close()
            pool.join()
        src.close()
    # Report the number of non-blank rows actually processed, not the raw row count.
    summary_metrics["Input sequences"] = processed
    wb_list.save(list_path)
    if export_parquet:
        flush_parquet()
        if parquet_writer is not None:
            parquet_writer.close()
        else:
            pa, pq = parquet_columns
            pq.write_table(pa.table({h: pa.array([], type=pa.string()) for h in result_headers}), str(parquet_path), compression="zstd")
    summary_metrics["Minimum oligo length (bp)"] = min_oligo_length if min_oligo_length is not None else "N/A"
    summary_metrics["Maximum oligo length (bp)"] = max_oligo_length if max_oligo_length is not None else "N/A"
    summary_metrics["Oligo length variation (%)"] = (1 - min_oligo_length / max_oligo_length) if max_oligo_length else "N/A"
    if cai_values:
        summary_metrics["Mean CAI (optimized)"] = round(sum(cai_values) / len(cai_values), 3)
        summary_metrics["Min CAI (optimized)"] = round(min(cai_values), 3)
        summary_metrics["Max CAI (optimized)"] = round(max(cai_values), 3)

    # Write the run-level Summary sheet last. Write-only mode preserves low RAM.
    ws_summary.append(["JSDT Optimization Summary", "Value"])
    from openpyxl.styles import numbers
    for k, v in summary_metrics.items():
        if k == "Oligo length variation (%)" and isinstance(v, (int, float)):
            from openpyxl.cell import WriteOnlyCell
            value_cell = WriteOnlyCell(ws_summary, value=v)
            value_cell.number_format = "0.00%"
            ws_summary.append([k, value_cell])
        else:
            ws_summary.append([k, v])
    ws_summary.append([])
    ws_summary.append(["Restriction-site handling",
        "Specified RE sites are hard-priority repair targets; unresolved specified sites are failures."])
    ws_summary.append(["Other avoid motifs",
        "Residual generic/user avoid motifs are summarized separately from specified RE conflicts."])
    ws_summary.append(["Results columns",
        "Original inputs + translated Kazusa host + optimized sequence + one success/failure column + failure reason."])
    ws_summary.append(["CAI (optimized)",
        "Sharp-Li codon adaptation index of each optimized ORF against the host table "
        "(1.0 = the most-frequent codon everywhere). Reported per row and aggregated above "
        "for every mode; Scramble intentionally yields a low CAI."])
    if has_parent:
        ws_summary.append(["Parent-ORF matching",
            "Rows with a 'Parent DNA ORF' are codon-matched to it (amino-acid aligned, so "
            "length differences such as CDR3 indels are handled). Conserved residues reuse the "
            "parent codon; substitutions use the nearest legal synonymous codon; RE/motif/GC "
            "rules still override. Per-row identity and reuse/substitution/indel counts are in "
            "the trailing columns."])
    wb.save(summary_path)

    # Additional output: the submitted order form, re-emitted with optimized DNA.
    form_file = None
    if form_captures:
        form_path = out_dir / f"{output_stem}_optimized_form.xlsx"
        try:
            n_written = _write_submission_form_output(
                str(original_xlsx), form_kind, form_captures, str(form_path))
            form_file = str(form_path)
            print(f"Filled {form_kind} order form written: {form_path.name} "
                  f"({n_written} sequences)")
        except Exception as e:
            print(f"WARNING: could not write filled {form_kind} order form: {brief_error(e)}")
            form_file = None

    elapsed = time.time() - start
    emit(status_path, state="done", current=success+failed, total=total,
         success=success, failed=failed, rate=(success+failed)/max(elapsed,1e-9),
         elapsed=elapsed, list_file=str(list_path), summary_file=str(summary_path),
         parquet_file=str(parquet_path) if export_parquet else None,
         form_file=form_file,
         message="Complete")

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--status", required=True)
    ap.add_argument("--settings", required=True)
    ap.add_argument("--output-stem", required=True)
    args = ap.parse_args()
    try:
        run_job(args.input, args.out, args.status, args.settings, args.output_stem)
    except Exception as e:
        emit(args.status, state="error", current=0, total=0,
             message=brief_error(e), traceback=traceback.format_exc())
        raise
