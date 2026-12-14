#!/usr/bin/env python3
"""
STEP 4 - Build the website's JSON from the adjudicated annotations.

Run from the project root (or with your editor's Run button):
    python 04_build_site_data.py

Reads   data/dictionary_extracted.csv            never changed
        adjudication/output/consensus.csv        final labels
          (if it does not exist yet: annotations/annotator1.csv and annotator2.csv,
           keeping only rows BOTH marked culinary - a preview, not the final data)
        corrections.json                         optional, later community fixes:
          {"ilo-00029-1": {"definition": "cover, lid."}}
        03_csv_to_json.py                        for the source and license metadata
Writes  docs/culinary.json

Standard library only.
"""
import csv
import importlib.util
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
path = lambda *p: os.path.join(ROOT, *p)
LIST_FIELDS = ("synonyms", "antonyms", "variants", "see_also")
EDITABLE = {"headword", "pos", "affixes", "definition", "examples", "category", *LIST_FIELDS}

# Apparent OCR slips in affix strings. CHECK these against the printed dictionary.
AFFIX_TYPOS = {"-BN": "-EN", "-EH": "-EN", "-AM": "-AN", "AC-": "AG-", "MA NG-": "MANG-"}


def read_csv(file):
    with open(file, newline="", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def parse_affixes(raw):
    """'/AG-, MANG-:-EN/' -> [['AG-'], ['MANG-', '-EN']]"""
    s = raw.strip().strip("/").replace("~", "-").replace("\u2013", "-").upper()
    for wrong, right in AFFIX_TYPOS.items():
        s = s.replace(wrong, right)
    groups = []
    for group in re.split(r"[,;]", s):
        parts = [re.sub(r"\s*\+\s*", " + ", p).strip() for p in group.split(":")]
        parts = [p for p in parts if p]
        if parts:
            groups.append(parts)
    return groups


def load_rows():
    rows, count = [], {}
    for r in read_csv(path("data", "dictionary_extracted.csv")):
        eid = r["entry_id"]
        count[eid] = count.get(eid, 0) + 1          # same row ids as annotate.py
        r["row_id"] = "%s-%d" % (eid, count[eid])
        r["affixes"] = parse_affixes(r.pop("affix"))
        r["definition"] = r["definition"].lstrip(" ,;:")
        for k in LIST_FIELDS:
            r[k] = [v.strip() for v in r[k].split(";") if v.strip()]
        rows.append(r)
    return rows


def load_labels():
    """Return ({row_id: category} for culinary rows, is_final)."""
    consensus = path("adjudication", "output", "consensus.csv")
    if os.path.exists(consensus):
        data = read_csv(consensus)
        ties = path("adjudication", "output", "tiebreaks.csv")
        if os.path.exists(ties) and os.path.getmtime(ties) > os.path.getmtime(consensus):
            sys.exit("tiebreaks.csv is newer than consensus.csv. Run compare_annotators.py again.")
        total = len(read_csv(path("data", "dictionary_extracted.csv")))
        if len(data) < total:
            print("WARNING: %d rows have no final label yet." % (total - len(data)))
        labels = {r["row_id"]: r["category"] for r in data if r["is_culinary"] == "yes"}
        return labels, len(data) == total
    print("PREVIEW: no consensus.csv yet, using only rows both annotators marked culinary.")
    a, b = ({r["row_id"]: r["category"] for r in read_csv(path("annotations", n))
             if r["is_culinary"] == "yes"} for n in ("annotator1.csv", "annotator2.csv"))
    # where they agree it is culinary but not on the category, the category stays empty
    return {k: (v if v == b[k] else "") for k, v in a.items() if k in b}, False


def merge_split_rows(rows, labels):
    """Fold each definition-less 'or' row into the next row of the same entry."""
    merged, carry, review, n = [], None, [], 0
    for i, r in enumerate(rows):
        nxt = rows[i + 1] if i + 1 < len(rows) else None
        if (r["definition"].lower().rstrip(". ") in ("or", "and") and nxt
                and nxt["entry_id"] == r["entry_id"] and nxt["pos"] == r["pos"]):
            carry = (carry or []) + [r]
            n += 1
            continue
        if carry:
            groups = [g for c in carry for g in c["affixes"]] + r["affixes"]
            r["affixes"] = [g for j, g in enumerate(groups) if g not in groups[:j]]
            for c in carry:
                if c["row_id"] in labels and r["row_id"] not in labels:
                    review.append((c["row_id"], r["row_id"], r["headword"]))
            carry = None
        merged.append(r)
    print("Merged %d split rows." % n)
    if review:
        print("CHECK: the 'or' row was marked culinary but its definition row was not:")
        for junk, real, hw in review:
            print("   %-14s (labeled)  ->  %-14s %s" % (junk, real, hw))
    return merged


def apply_corrections(rows):
    file = path("corrections.json")
    if not os.path.exists(file):
        return
    with open(file, encoding="utf-8") as f:
        fixes = json.load(f)
    by_id = {r["row_id"]: r for r in rows}
    for row_id, change in fixes.items():
        if row_id not in by_id or set(change) - EDITABLE:
            sys.exit("corrections.json: unknown row id or field at %s" % row_id)
        by_id[row_id].update(change)
    print("Applied %d corrections." % len(fixes))


def main():
    spec = importlib.util.spec_from_file_location("step3", path("03_csv_to_json.py"))
    step3 = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(step3)

    labels, final = load_labels()
    rows = merge_split_rows(load_rows(), labels)
    for r in rows:
        r["category"] = labels.get(r["row_id"], "")
    apply_corrections(rows)

    entries = {}
    for r in rows:
        if r["row_id"] not in labels:
            continue
        e = entries.setdefault(r["entry_id"], {"entry_id": r["entry_id"],
                                               "headword": r["headword"], "senses": []})
        e["senses"].append({k: r[k] for k in ("row_id", "pos", "affixes", "definition",
                                              "examples", *LIST_FIELDS, "category")})
    senses = sum(len(e["senses"]) for e in entries.values())
    meta = dict(step3.METADATA, title="Diksyonaryo ti Taraon", final=final,
                entry_count=len(entries), sense_count=senses)
    os.makedirs(path("docs"), exist_ok=True)
    with open(path("docs", "culinary.json"), "w", encoding="utf-8") as f:
        json.dump({"metadata": meta, "entries": list(entries.values())}, f,
                  ensure_ascii=False, indent=1)
    print("Wrote docs/culinary.json: %d entries, %d senses%s"
          % (len(entries), senses, "" if final else " (NOT final)"))


if __name__ == "__main__":
    main()
