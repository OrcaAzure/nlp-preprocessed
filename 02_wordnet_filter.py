#!/usr/bin/env python3
"""
STEP 2 - Flag culinary CANDIDATES by matching WordNet seed words against the English definitions.

Input : data/dictionary_extracted.csv        (output of step 1)
Output: data/dictionary_filtered.csv         every input row + two columns:
            category       categories whose seed words occur in the definition, joined with "; "
                           (EMPTY = not a candidate; nothing is deleted)
            matched_terms  the seed words that matched, e.g. "rice [food]; boil [cooking_process]"
        data/seed_list.csv                   every seed word, its category, the WordNet root(s) it
                                             came from, and its sense share (full provenance)

This file only PROPOSES candidates. The gold culinary labels come from the two human annotators;
this filter is later scored against them (precision / recall). Nothing here decides what is culinary.

HOW IT WORKS
  1. SEED_ROOTS maps each category to WordNet root synsets. All hyponyms of each root (the whole
     subtree) are collected; every lemma becomes a seed word under that category.
  2. Sense-share guard: a seed word is kept only if at least MIN_SENSE_SHARE of its WordNet senses
     lie inside the seed subtree. This removes generic words that WordNet lists as synonyms of
     cooking verbs ("make", "down", "cut", "piece") while keeping words like "rice" or "boil".
     Set MIN_SENSE_SHARE = 0 to switch the guard off.
  3. Definitions are lower-cased and lemmatised with WordNet's morphy (eggs -> egg, boiled -> boil)
     and matched as whole words / word sequences. Matching is by WORD, not by sense.
  4. Only the `definition` column is searched (not headwords, not example sentences).

!! BEFORE YOU RUN FOR REAL !!
  SEED_ROOTS below is a STARTER SET. Replace it with the roots your frozen codebook calls for,
  and fix MIN_SENSE_SHARE before looking at any gold labels. Report both in the methodology.
  WordNet has no Philippine-specific food vocabulary; that gap is a stated limitation.

Requires: nltk  (pip install nltk).  WordNet is downloaded automatically on first run (v3.0).
Usage:    python 02_wordnet_filter.py --input data/dictionary_extracted.csv --out data
"""
import argparse
import collections
import csv
import os
import re
from functools import lru_cache

import nltk
from nltk.corpus import wordnet as wn

# ============================================================ CONFIG (edit to match the codebook)
SEED_ROOTS = {
    # category name        : WordNet root synsets (the root and ALL its hyponyms become seeds)
    # WordNet splits food into two separate trees: food.n.01 (foodstuff: rice, egg, salt, sugar,
    # soup, sauce ...) and food.n.02 (solid food: pork, fish, coconut, onion ...). Use both.
    "food":                  ["food.n.01", "food.n.02"],
    "beverage":              ["beverage.n.01"],
    "meal":                  ["meal.n.01"],
    "cooking_process":       ["cooking.n.01", "cook.v.02", "cook.v.03"],
    "eating_drinking":       ["eat.v.01", "eat.v.02", "drink.v.01"],
    "utensil_cookware":      ["kitchen_utensil.n.01", "cookware.n.01", "tableware.n.01"],
    "seasoning_condiment":   ["condiment.n.01", "flavorer.n.01"],
    "taste":                 ["taste_property.n.01"],
}
MIN_SENSE_SHARE = 0.10   # see "Sense-share guard" above; 0 disables it
MIN_SINGLE_WORD_LEN = 3  # ignore 1-2 letter seed words
MATCH_COLUMN = "definition"
# =============================================================================================

OUT_COLUMNS = ["category", "matched_terms"]

def ensure_wordnet():
    try:
        wn.synset("food.n.01")
    except LookupError:
        nltk.download("wordnet", quiet=True)
        nltk.download("omw-1.4", quiet=True)

@lru_cache(maxsize=None)
def norm_word(w):
    """Lemmatise one lower-case word with WordNet morphy (noun first, then verb)."""
    return wn.morphy(w, wn.NOUN) or wn.morphy(w, wn.VERB) or w

def lemma_words(lemma_name):
    return re.findall(r"[a-z]+", lemma_name.lower().replace("_", " ").replace("-", " "))

def tokenize(text):
    text = text.lower().replace("’", "'")
    text = re.sub(r"'s\b", "", text)
    return [norm_word(w) for w in re.findall(r"[a-z]+", text)]

def build_seeds():
    """Return {normalised word tuple: {category: {"roots": set, "lemmas": set}}}."""
    found = collections.defaultdict(lambda: collections.defaultdict(lambda: {"roots": set(), "senses": set(), "lemmas": set()}))
    for cat, roots in SEED_ROOTS.items():
        for root_name in roots:
            root = wn.synset(root_name)
            for syn in [root] + list(root.closure(lambda s: s.hyponyms())):
                for lem in syn.lemmas():
                    key = tuple(norm_word(w) for w in lemma_words(lem.name()))
                    if not key or (len(key) == 1 and len(key[0]) < MIN_SINGLE_WORD_LEN):
                        continue
                    d = found[key][cat]
                    d["roots"].add(root_name); d["senses"].add(syn.name()); d["lemmas"].add(lem.name())
    seeds, rows = {}, []
    for key, cats in found.items():
        for cat, d in cats.items():
            total = sum(len(wn.synsets(l)) for l in d["lemmas"])          # all senses, all POS
            share = len(d["senses"]) / max(total, 1)
            if share < MIN_SENSE_SHARE:
                continue
            seeds.setdefault(key, []).append(cat)
            rows.append({"term": " ".join(key), "category": cat,
                         "wordnet_roots": "; ".join(sorted(d["roots"])), "sense_share": round(share, 3)})
    order = list(SEED_ROOTS)
    for key in seeds:
        seeds[key].sort(key=order.index)
    return seeds, sorted(rows, key=lambda r: (r["category"], r["term"]))

def match(definition, seeds, max_len):
    toks = tokenize(definition)
    hits, seen = [], set()
    for n in range(1, max_len + 1):
        for i in range(len(toks) - n + 1):
            key = tuple(toks[i:i + n])
            if key in seeds:
                for cat in seeds[key]:
                    if (key, cat) not in seen:
                        seen.add((key, cat)); hits.append((" ".join(key), cat))
    return hits

def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--input", default="data/dictionary_extracted.csv")
    ap.add_argument("--out", default="data")
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    ensure_wordnet()

    seeds, seed_rows = build_seeds()
    max_len = max(len(k) for k in seeds)
    with open(os.path.join(a.out, "seed_list.csv"), "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=["term", "category", "wordnet_roots", "sense_share"])
        w.writeheader(); w.writerows(seed_rows)

    with open(a.input, newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        fields = reader.fieldnames + [c for c in OUT_COLUMNS if c not in reader.fieldnames]
        rows = list(reader)

    flagged_rows, entry_flag = 0, collections.defaultdict(bool)
    cat_counts, term_counts = collections.Counter(), collections.Counter()
    order = {c: i for i, c in enumerate(SEED_ROOTS)}
    for r in rows:
        hits = match(r.get(MATCH_COLUMN, ""), seeds, max_len)
        cats = sorted({c for _, c in hits}, key=order.get)
        r["category"] = "; ".join(cats)
        r["matched_terms"] = "; ".join("%s [%s]" % h for h in hits)
        entry_flag[r["entry_id"]] |= bool(cats)
        if cats:
            flagged_rows += 1
            cat_counts.update(cats); term_counts.update(t for t, _ in hits)

    with open(os.path.join(a.out, "dictionary_filtered.csv"), "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader(); w.writerows(rows)

    print("WordNet %s | seed words kept: %d | MIN_SENSE_SHARE = %s" % (wn.get_version(), len(seeds), MIN_SENSE_SHARE))
    print("rows flagged as candidates : %d / %d" % (flagged_rows, len(rows)))
    print("entries with >=1 candidate : %d / %d" % (sum(entry_flag.values()), len(entry_flag)))
    print("rows per category          :", dict(cat_counts))
    print("most frequent matched terms:", [t for t, _ in term_counts.most_common(20)])
    print("written to:", os.path.abspath(a.out))

if __name__ == "__main__":
    main()
