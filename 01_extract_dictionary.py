#!/usr/bin/env python3
"""
STEP 1 - Extract every entry of Constantino's Ilokano Dictionary (1971) from the PDF.

Input : the PDF (digital text layer, no OCR needed)
Output: data/dictionary_extracted.csv   one row per sense block (see COLUMNS)
        data/dictionary_audit.csv       one row per entry: page numbers + source text
        data/hyphen_review.csv          line-break hyphens decided by a fallback rule

Rule-based only (no machine learning). Library: PyMuPDF (pip install pymupdf).

HOW THE PDF IS READ
  * Entries start on an INDENTED line (x ~ 72); continuation lines are flush left (x ~ 54).
    Headwords are usually bold, but not always, so indentation is the anchor, not boldness.
  * A raised digit before a headword marks a homograph (1AMIN, 2AMIN); it is dropped.
  * A new indented paragraph that starts with a part-of-speech token (v., adj., ...) is
    another block of the SAME entry.
  * Page headers (y < 45) and page-number footers (y > 590) are removed.

ONE ROW = ONE SENSE BLOCK
  An entry can have several part-of-speech blocks and several affix slots
  (e.g. AMMO has n. and v.; AMBING has /AG-, -UM-/ and /-UM-:-AN/). Each gets its own row,
  with entry_id and headword repeated, so every definition stays paired with its affixes.

COLUMNS
  entry_id, headword, pos, affix, definition, examples,
  synonyms, antonyms, variants, see_also
  - affix     : kept exactly as printed, e.g. "/MANG-:-EN/"
  - examples  : Ilokano sentence(s) + English translation(s), kept together as one string
  - synonyms  : targets of "--syn."   antonyms: "--ant."   variants: "--var."
  - see_also  : targets of "--see" and "--cf."
  - list columns are joined with "; "
  Text such as "pl. of AMA" or "see under LIMOS" has no "--" marker, so it stays in the
  definition exactly as printed.  Bracketed etymology/pronunciation directly after the
  headword (e.g. [f. Sp.]) is not a column; it is preserved in dictionary_audit.csv.

Usage:
  python 01_extract_dictionary.py --pdf CONSTANTINO-IlokanoDictionary-1971.pdf --out data
"""
import argparse
import collections
import csv
import os
import re
import warnings

warnings.filterwarnings("ignore")
import pymupdf  # PyMuPDF

COLUMNS = ["entry_id", "headword", "pos", "affix", "definition", "examples",
           "synonyms", "antonyms", "variants", "see_also"]

# Part-of-speech abbreviations that actually occur in the dictionary (tallied from the data).
POS = {"n.", "v.", "adj.", "adv.", "conj.", "pron.", "prep.", "interj.", "inter.",
       "num.", "dem.", "art.", "interr."}
POS_ALT = "|".join(re.escape(p[:-1]) for p in sorted(POS))

BODY_START_PDF_PAGE = 12   # first page with entries (earlier pages are title/intro/contents)
HEADER_Y, FOOTER_Y = 45, 590
INDENT_X = 58              # a row starting at x >= 58 begins a new paragraph

# ---------------------------------------------------------------- 1. layout -> paragraphs
def read_paragraphs(pdf_path, start_page):
    """Return (paragraphs, printed_page_by_pdf_page)."""
    doc = pymupdf.open(pdf_path)
    paras, printed = [], {}
    cur = None
    for pno in range(start_page - 1, len(doc)):
        d = doc[pno].get_text("dict")
        lines = []
        for b in d["blocks"]:
            if b["type"] != 0:
                continue
            for l in b["lines"]:
                if l["spans"]:
                    lines.append({"y": l["bbox"][1], "x": l["bbox"][0], "spans": l["spans"]})
        lines.sort(key=lambda l: (l["y"], l["x"]))
        # merge fragments that sit on the same visual row
        rows = []
        for l in lines:
            if rows and abs(l["y"] - rows[-1]["y"]) <= 3:
                rows[-1]["lines"].append(l)
            else:
                rows.append({"y": l["y"], "lines": [l]})
        for r in rows:
            r["lines"].sort(key=lambda l: l["x"])
            r["x"] = r["lines"][0]["x"]
            first = r["lines"][0]["spans"]
            # drop the raised homograph digit at the start of a row
            if len(first) > 1 and first[0]["size"] < 9 and first[0]["text"].strip().isdigit():
                r["lines"][0]["spans"] = first[1:]
            text = " ".join("".join(s["text"] for s in l["spans"]).strip() for l in r["lines"])
            r["text"] = re.sub(r"\s+", " ", text).strip()
        for r in rows:
            if not r["text"]:
                continue
            if r["y"] > FOOTER_Y:
                if r["text"].isdigit():
                    printed[pno + 1] = int(r["text"])
                continue
            if r["y"] < HEADER_Y:
                continue
            if r["x"] >= INDENT_X or cur is None:
                cur = {"pdf_page": pno + 1, "rows": [r["text"]]}
                paras.append(cur)
            else:
                cur["rows"].append(r["text"])
    return paras, printed


# ---------------------------------------------------------------- 2. line-break hyphens
PUNCT = " .,;:?!()\"'“”‘’[]"

def build_vocab(paras):
    """Words seen in the middle of a row (never split by a line break)."""
    v = collections.Counter()
    for p in paras:
        for row in p["rows"]:
            toks = row.split()
            for t in toks[:-1] if row.endswith("-") else toks:
                v[t.strip(PUNCT).lower()] += 1
    return v

def join_rows(rows, vocab, review, ctx):
    """Join rows into one string, resolving hyphens that were only line-break artefacts.
    'in-' + 'solent'      -> 'insolent'     (typographic hyphen, removed)
    'umam-' + 'ambing'    -> 'umam-ambing'  (real hyphen: reduplication, kept)
    'NAKAAM-' + 'AMES'    -> 'NAKAAM-AMES'  (upper-case targets keep their hyphen)
    '/MANGI-' + ': I-/'   -> '/MANGI-: I-/' (affix slot split across lines)
    Decision order: (1) text that continues with : / , ; is glued as is; (2) whichever form
    (hyphenated vs joined) occurs more often elsewhere in the dictionary wins; (3) upper-case
    pairs keep the hyphen; (4) otherwise a fallback guess, logged to hyphen_review.csv.
    """
    out = rows[0]
    for nxt in rows[1:]:
        if out.endswith("-") and not out.endswith("--") and len(out) > 1:
            left = out.split(" ")[-1][:-1]
            right = nxt.split(" ")[0]
            rcore = right.strip(PUNCT)
            if right and right[0] in ":/,;":
                out = out + nxt                                   # ': I-/' etc.
                continue
            lw, rw = left.strip(PUNCT).lower(), rcore.lower()
            hy, jn = vocab[lw + "-" + rw], vocab[lw + rw]
            if hy > jn:
                out = out + nxt                                   # seen hyphenated elsewhere
            elif jn > 0:
                out = out[:-1] + nxt                              # seen joined elsewhere
            elif left.isupper() and right[:1].isupper():
                out = out + nxt                                   # upper-case: keep hyphen
            else:                                                 # unseen either way: fallback
                redup = len(lw) >= 2 and rw.startswith(lw[-2:])
                review.append({"entry": ctx, "left": left, "right": right,
                               "decision": "kept hyphen (reduplication-like)" if redup
                               else "joined (default)"})
                out = (out + nxt) if redup else (out[:-1] + nxt)
        else:
            out = out + " " + nxt
    return re.sub(r"\s+", " ", out).strip()


# ---------------------------------------------------------------- 3. entry parsing
def is_head_token(core):
    """Upper-case token (accented capitals allowed), e.g. AMBING, -UM-, AG--INN-AK, PAY?, ÍNA."""
    return (bool(core) and all(c.isupper() or c.isdigit() or c in "'’-?().+~" for c in core)
            and any(c.isupper() or c.isdigit() for c in core) and not re.fullmatch(r"\d+\.", core))

def split_headword(text):
    """Return (headword, rest_after_headword_and_bracket).
    Handles 'AMES; NAKAAM-AMES', 'AMMOK PAY?, AMMOK KADI?', 'ABRILATA or ABRILLATA'."""
    toks = text.split(" ")
    i, head = 0, []
    while i < len(toks):
        core = toks[i].rstrip(",;")
        after_comma = bool(head) and head[-1].endswith((",", ";"))
        if is_head_token(core) and not (after_comma and len(core) < 2):
            head.append(toks[i]); i += 1
        elif (toks[i] == "or" and head and not head[-1].endswith((",", ";")) and i + 1 < len(toks)
              and is_head_token(toks[i + 1].rstrip(",;")) and len(toks[i + 1].rstrip(",;")) >= 3):
            head.append("or"); i += 1
        else:
            break
    headword = " ".join(head).rstrip(",; ")
    # bracketed etymology / pronunciation right after the headword
    if i < len(toks) and toks[i].startswith("["):
        while i < len(toks) and not re.search(r"\]\W*$", toks[i]):
            i += 1
        i += 1
    rest = " ".join(toks[i:]).lstrip(", ").strip()
    return headword, rest

MID_POS = re.compile(r"(?<=[.?!)])\s+(?=(?:%s)\.\s+(?:/|[a-z(\[0-9]))" % POS_ALT)
SLOT = re.compile(r"/(?=[A-Z(\-~])(?=[^/]*[-–])[A-Za-z0-9()\-–:;,+~\s]{1,45}/")
XREF = re.compile(r"--\s*(syn|ant|var|see|cf)\b\.?,?\s*")
XREF_END = re.compile(r"\.(?=\s+(?:\d+\.\s|[A-Z][a-z]|--|¶|$))|\.\s*$|(?=--)")
EX_START = re.compile(r"[A-Z\"“‘]")
NUMBERED = re.compile(r"\d+\.(\s|$)")
SENT_SPLIT = re.compile(r"(?<=[.?!])\s+(?=[A-Z0-9\"“‘(\[])|(?<=[.?!][”\"’)])\s+(?=[A-Z0-9\"“‘(\[])")

def pull_xrefs(text):
    """Remove --syn/--ant/--var/--see/--cf markers; return (clean_text, dict of target lists)."""
    found = {"syn": [], "ant": [], "var": [], "see": [], "cf": []}
    out, pos = [], 0
    while True:
        m = XREF.search(text, pos)
        if not m:
            out.append(text[pos:]); break
        out.append(text[pos:m.start()])
        e = XREF_END.search(text, m.end())
        end = e.start() if e else len(text)
        value = text[m.end():end]
        found[m.group(1)] += [t.strip() for t in re.split(r"\s*[,;]\s*", value) if t.strip()]
        pos = e.end() if e and text[e.start()] == "." else end
    return re.sub(r"\s+", " ", " ".join(out)).strip(), found

def split_def_examples(text):
    """Definition = leading text up to the first capitalised sentence; the rest = examples.
    Numbered senses ('2. a coat ...') that appear later are kept in the definition."""
    text = text.strip()
    if not text:
        return "", ""
    sents = SENT_SPLIT.split(text)
    defs, exs, state = [sents[0]], [], "DEF"
    for s in sents[1:]:
        if NUMBERED.match(s):
            defs.append(s); state = "DEF"
        elif state == "DEF" and not EX_START.match(s):
            defs.append(s)
        elif state == "DEF":
            state = "EX"; exs.append(s)
        else:
            exs.append(s)
    definition = " ".join(defs).strip()
    if not re.search(r"\w", definition):      # e.g. "." left over after a cross-reference was removed
        definition = ""
    return definition, " ".join(exs).strip()

def parse_block(block):
    """One POS block -> list of row dicts (pos, affix, definition, examples, xrefs...)."""
    block = block.strip()
    toks = block.split(" ", 1)
    pos, rest = "", block
    if toks and toks[0] in POS:
        pos, rest = toks[0], (toks[1] if len(toks) > 1 else "")
    slots = list(SLOT.finditer(rest))
    pieces = []   # (affix, text)
    if not slots:
        pieces.append(("", rest))
    else:
        if rest[:slots[0].start()].strip():
            pieces.append(("", rest[:slots[0].start()]))
        for k, m in enumerate(slots):
            end = slots[k + 1].start() if k + 1 < len(slots) else len(rest)
            pieces.append((m.group(0), rest[m.end():end]))
    merged = []   # a slot directly followed by another slot shares the next row
    carry = ""
    for affix, text in pieces:
        if affix and not text.strip():
            carry = (carry + " " + affix).strip(); continue
        merged.append(((carry + " " + affix).strip(), text)); carry = ""
    if carry:
        merged.append((carry, ""))
    rows = []
    for affix, text in merged:
        text, xr = pull_xrefs(text)
        definition, examples = split_def_examples(text)
        rows.append({"pos": pos, "affix": affix, "definition": definition, "examples": examples,
                     "synonyms": xr["syn"], "antonyms": xr["ant"], "variants": xr["var"],
                     "see_also": xr["see"] + xr["cf"]})
    return rows

def parse_entry(first_para, extra_paras):
    headword, rest = split_headword(first_para)
    body = " ¶ ".join([rest] + extra_paras)
    blocks = []
    for chunk in body.split(" ¶ "):
        blocks += MID_POS.split(chunk)
    rows = []
    for b in blocks:
        rows += parse_block(b)
    return headword, rows


# ---------------------------------------------------------------- 4. main
def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--pdf", default="CONSTANTINO-IlokanoDictionary-1971.pdf")
    ap.add_argument("--out", default="data")
    ap.add_argument("--start-page", type=int, default=BODY_START_PDF_PAGE)
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)

    paras, printed = read_paragraphs(a.pdf, a.start_page)
    vocab = build_vocab(paras)
    review = []

    # group paragraphs into entries: a paragraph that starts with a POS token continues the previous entry
    entries = []
    for p in paras:
        first = p["rows"][0].split(" ")[0]
        joined = join_rows(p["rows"], vocab, review, p["rows"][0][:30])
        if first in POS and entries:
            entries[-1]["extra"].append(joined)          # another POS block of the same entry
        elif entries and not split_headword(joined)[0]:
            # indented paragraph with no headword (affix notes, example overflow): glue it on
            tail = entries[-1]["extra"] if entries[-1]["extra"] else None
            if tail:
                tail[-1] += " " + joined
            else:
                entries[-1]["first"] += " " + joined
        else:
            entries.append({"pdf_page": p["pdf_page"], "first": joined, "extra": []})

    n_rows = 0
    with open(os.path.join(a.out, "dictionary_extracted.csv"), "w", newline="", encoding="utf-8-sig") as f_main, \
         open(os.path.join(a.out, "dictionary_audit.csv"), "w", newline="", encoding="utf-8-sig") as f_aud:
        w = csv.DictWriter(f_main, fieldnames=COLUMNS); w.writeheader()
        wa = csv.DictWriter(f_aud, fieldnames=["entry_id", "headword", "pdf_page", "printed_page", "source_text"])
        wa.writeheader()
        for k, e in enumerate(entries, start=1):
            eid = "ilo-%05d" % k
            headword, rows = parse_entry(e["first"], e["extra"])
            wa.writerow({"entry_id": eid, "headword": headword, "pdf_page": e["pdf_page"],
                         "printed_page": printed.get(e["pdf_page"], e["pdf_page"] - 10),
                         "source_text": " ".join([e["first"]] + e["extra"])})
            if not rows:
                rows = [{"pos": "", "affix": "", "definition": "", "examples": "",
                         "synonyms": [], "antonyms": [], "variants": [], "see_also": []}]
            for r in rows:
                rec = {"entry_id": eid, "headword": headword}
                for c in COLUMNS[2:]:
                    v = r[c]
                    rec[c] = "; ".join(v) if isinstance(v, list) else v
                w.writerow(rec); n_rows += 1

    with open(os.path.join(a.out, "hyphen_review.csv"), "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=["entry", "left", "right", "decision"]); w.writeheader()
        w.writerows(review)

    print("entries: %d | rows (sense blocks): %d | fallback hyphen decisions: %d" % (len(entries), n_rows, len(review)))
    print("written to:", os.path.abspath(a.out))

if __name__ == "__main__":
    main()
