#!/usr/bin/env python3
"""
Convert the (manually verified) ilokano_dictionary_food.csv into JSON for the website.

- List columns become arrays:  pos, affixes, definition, examples, plural_form, synonyms,
                               antonyms, variants, see_also, food_category
- id/page/sense_count/homonym_no become numbers (empty -> null)
- headwords and cross-references are lowercased (the dictionary prints them in ALL CAPS);
  ALL-CAPS words inside definitions (e.g. "(INABRAW)") are lowercased too
- `definition` is renamed `definitions` (it is a list, one item per sense);
  `is_food_related` is dropped (always "yes"); raw_entry is kept untouched

Usage: python csv_to_json.py [input.csv] [output.json]
"""
import re, sys, csv, json

PIPE = re.compile(r"\s*\|\s*")      # separates senses / examples / affixes
SEMI = re.compile(r"\s*;\s*")       # separates pos, synonyms, categories, etc.
CAPS = re.compile(r"\b[A-ZÑ][A-ZÑ'\-]+\b")

PIPE_FIELDS = ("affixes", "definition", "examples")
SEMI_FIELDS = ("pos", "plural_form", "synonyms", "antonyms", "variants", "see_also", "food_category")
LOWER_FIELDS = ("synonyms", "antonyms", "variants", "see_also", "plural_form", "affixes")
INT_FIELDS = ("entry_id", "homonym_no", "sense_count", "page")


def split(value, rx):
    return [x for x in rx.split(value.strip()) if x] if value and value.strip() else []


def convert(row):
    out = dict(row)
    out.pop("is_food_related", None)
    for k in PIPE_FIELDS:
        out[k] = split(row.get(k, ""), PIPE)
    for k in SEMI_FIELDS:
        out[k] = split(row.get(k, ""), SEMI)
    for k in INT_FIELDS:
        v = (row.get(k) or "").strip()
        out[k] = int(v) if v.isdigit() else None
    out["headword"] = row["headword"].lower()
    for k in LOWER_FIELDS:
        out[k] = [x.lower() for x in out[k]]
    out["definition"] = [CAPS.sub(lambda m: m.group(0).lower(), d) for d in out["definition"]]
    for k in ("origin_language", "pronunciation", "food_confidence", "entry_type"):
        out[k] = (row.get(k) or "").strip() or None
    out["definitions"] = out.pop("definition")
    return out


def main(inp="ilokano_dictionary_food.csv", out="ilokano_dictionary_food.json"):
    with open(inp, newline="", encoding="utf-8-sig") as f:
        entries = [convert(r) for r in csv.DictReader(f)]
    with open(out, "w", encoding="utf-8") as f:
        json.dump(entries, f, ensure_ascii=False, indent=2)
    print(f"Wrote {len(entries)} entries to {out}")


if __name__ == "__main__":
    main(*sys.argv[1:3])
