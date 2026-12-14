#!/usr/bin/env python3
"""Inter-annotator agreement (Cohen's kappa) for two annotation files.

Usage (from any folder, or with the Run button in your editor):
  python adjudication/compare_annotators.py
Reads annotations/annotator1.csv and annotator2.csv. Once output/tiebreaks.csv exists,
it is picked up automatically.

Needs:  pip install pandas scikit-learn matplotlib
Writes (in adjudication/output/):
        confusion_matrix.png, agreement_per_label.png
        disagreements.csv   rows where the two differ (for review)
        consensus.csv       only after tiebreaking: the final label for every row both labeled
                            (agreed label, or the tiebreaker's label where they disagreed)
"""
import argparse
import os
import sys

import pandas as pd
from sklearn.metrics import cohen_kappa_score, confusion_matrix

HERE = os.path.dirname(os.path.abspath(__file__))       # <project>/adjudication
ROOT = os.path.dirname(HERE)                            # <project>
OUTPUT = os.path.join(HERE, "output")

NONE = "Non-culinary"
CATS = ["Food Ingredients", "Prepared Foods and Drinks", "Food Preparation and Cooking",
        "Kitchen Tools and Equipment", "Eating and Drinking", "Food Characteristics",
        "Food Production and Harvesting"]
LABELS = CATS + [NONE]


def load(path):
    df = pd.read_csv(path, dtype=str, keep_default_na=False)
    missing = {"row_id", "is_culinary", "category"} - set(df.columns)
    if missing:
        sys.exit("%s is missing columns: %s" % (path, ", ".join(sorted(missing))))
    if df["row_id"].duplicated().any():
        sys.exit("%s has duplicate row_id values." % path)
    df["label"] = df["category"].where(df["is_culinary"] == "yes", NONE)
    odd = ~df["label"].isin(LABELS)
    if odd.any():
        print("WARNING: %d rows in %s have an unknown category and are ignored." % (odd.sum(), path))
        df = df[~odd]
    return df


def kappa(x, y):
    """Cohen's kappa, or None when it is undefined (e.g. only one label was ever used)."""
    if len(x) == 0 or pd.concat([x, y]).nunique() < 2:
        return None
    return cohen_kappa_score(x, y)


def describe(k):
    if k is None:
        return "n/a"
    for top, word in [(0, "poor (worse than chance)"), (0.2, "slight"), (0.4, "fair"),
                      (0.6, "moderate"), (0.8, "substantial"), (1.0001, "almost perfect")]:
        if k < top or top == 1.0001:
            return "%.3f (%s)" % (k, word)
    return "%.3f" % k


def plot(la, lb, table, folder):
    """Save the confusion-matrix heatmap and the per-label agreement chart as PNG files."""
    try:
        import matplotlib
        matplotlib.use("Agg")               # write files, open no window
        import matplotlib.pyplot as plt
    except ImportError:
        print("\nGraphs skipped. To get them: pip install matplotlib")
        return

    cm = confusion_matrix(la, lb, labels=LABELS)
    totals = cm.sum(axis=1, keepdims=True)
    share = cm / totals.clip(min=1)         # colour by row share, so Non-culinary does not drown the rest
    fig, ax = plt.subplots(figsize=(10, 8.5))
    im = ax.imshow(share, cmap="Blues", vmin=0, vmax=1)
    for i in range(len(LABELS)):
        for j in range(len(LABELS)):
            ax.text(j, i, "%d" % cm[i, j], ha="center", va="center",
                    color="white" if share[i, j] > 0.5 else "black")
    ax.set_xticks(range(len(LABELS)), LABELS, rotation=40, ha="right")
    ax.set_yticks(range(len(LABELS)), LABELS)
    ax.set_xlabel("Annotator 2")
    ax.set_ylabel("Annotator 1")
    ax.set_title("Confusion matrix (number of rows; colour = share of annotator 1's label)")
    fig.colorbar(im, ax=ax, shrink=0.7)
    fig.tight_layout()
    fig.savefig(os.path.join(folder, "confusion_matrix.png"), dpi=300)
    plt.close(fig)

    t = table.dropna().sort_values("agreement (2*both/(n1+n2))")
    fig, ax = plt.subplots(figsize=(9, 5))
    bars = ax.barh(t["label"], t["agreement (2*both/(n1+n2))"], color="#3b75af")
    ax.bar_label(bars, fmt="%.3f", padding=3)
    ax.set_xlim(0, 1.1)
    ax.set_xlabel("Specific agreement, 2*both / (n1 + n2)")
    ax.set_title("Agreement per label before tiebreaking")
    ax.spines[["top", "right"]].set_visible(False)
    fig.tight_layout()
    fig.savefig(os.path.join(folder, "agreement_per_label.png"), dpi=300)
    plt.close(fig)
    print("\nSaved confusion_matrix.png and agreement_per_label.png to %s" % folder)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("annotator1", nargs="?", default=os.path.join(ROOT, "annotations", "annotator1.csv"))
    ap.add_argument("annotator2", nargs="?", default=os.path.join(ROOT, "annotations", "annotator2.csv"))
    ap.add_argument("--tiebreak", help="tiebreaker's annotation file (from tiebreak.py) to build a consensus")
    ap.add_argument("--errors", default=os.path.join(OUTPUT, "disagreements.csv"))
    ap.add_argument("--consensus", default=os.path.join(OUTPUT, "consensus.csv"))
    a = ap.parse_args()
    saved = os.path.join(OUTPUT, "tiebreaks.csv")
    if not a.tiebreak and os.path.exists(saved):
        a.tiebreak = saved              # tiebreaking has started, so build the consensus too
    os.makedirs(OUTPUT, exist_ok=True)

    A, B = load(a.annotator1), load(a.annotator2)
    m = A.merge(B, on="row_id", suffixes=("_a", "_b"))
    print("Rows labeled by annotator 1: %d | annotator 2: %d | both: %d" % (len(A), len(B), len(m)))
    if m.empty:
        sys.exit("The two files share no rows.")
    if "definition_start_a" in m and "definition_start_b" in m:
        bad = (m["definition_start_a"].str.strip() != m["definition_start_b"].str.strip()).sum()
        if bad:
            print("WARNING: %d shared rows have different definitions in the two files (re-ordered data?)." % bad)

    la, lb = m["label_a"], m["label_b"]
    ca, cb = m["is_culinary_a"] == "yes", m["is_culinary_b"] == "yes"
    agree = la == lb

    print("\n=== Agreement ===")
    print("Exact agreement on the full label (7 categories + non-culinary): %d of %d (%.1f%%)"
          % (agree.sum(), len(m), 100 * agree.mean()))
    print("Cohen's kappa, full label (8 classes):          %s" % describe(kappa(la, lb)))
    print("Cohen's kappa, culinary vs non-culinary only:   %s" % describe(kappa(ca, cb)))
    print("  both said culinary: %d | both said not: %d | disagree: %d"
          % ((ca & cb).sum(), (~ca & ~cb).sum(), (ca != cb).sum()))
    both = ca & cb
    print("Cohen's kappa, category (rows both called culinary, %d rows): %s"
          % (both.sum(), describe(kappa(m.loc[both, "label_a"], m.loc[both, "label_b"]))))
    print("  (kappa is harsh when one class is rare - read it next to the raw agreement above)")

    rows = []
    for lab in LABELS:
        both_n = ((la == lab) & (lb == lab)).sum()
        na, nb = (la == lab).sum(), (lb == lab).sum()
        rows.append({"label": lab, "annotator 1": na, "annotator 2": nb, "both": both_n,
                     "agreement (2*both/(n1+n2))": round(2 * both_n / (na + nb), 3) if na + nb else None})
    print("\n=== Agreement per label ===")
    table = pd.DataFrame(rows)
    print(table.to_string(index=False))

    cm = pd.DataFrame(confusion_matrix(la, lb, labels=LABELS), index=["A1: " + l for l in LABELS],
                      columns=[str(i + 1) for i in range(len(LABELS))])
    print("\n=== Confusion matrix (rows = annotator 1, columns = annotator 2) ===")
    print("Columns: " + ", ".join("%d=%s" % (i + 1, l) for i, l in enumerate(LABELS)))
    print(cm.to_string())

    plot(la, lb, table, OUTPUT)

    dis = m[~agree].copy()
    out = pd.DataFrame({
        "row_id": dis["row_id"],
        "headword": dis.get("headword_a", ""), "pos": dis.get("pos_a", ""),
        "definition_start": dis.get("definition_start_a", ""),
        "annotator1": dis["label_a"], "annotator2": dis["label_b"],
        "kind": ["culinary vs not" if x != y else "category" for x, y in zip(ca[~agree], cb[~agree])],
        "note1": dis.get("note_a", ""), "note2": dis.get("note_b", ""),
    })
    out.to_csv(a.errors, index=False, encoding="utf-8-sig")
    print("\nSaved %d disagreements to %s" % (len(out), a.errors))

    if a.tiebreak:
        T = load(a.tiebreak).set_index("row_id")
        keep = ["is_culinary", "category", "annotator", "unsure", "note", "timestamp"]
        recs, src = [], []
        for _, r in m.iterrows():
            base = {c[:-2]: r[c] for c in m.columns if c.endswith("_a") and c[:-2] not in keep + ["label"]}
            base["row_id"] = r["row_id"]
            if r["label_a"] == r["label_b"]:
                pick, s = {k: r[k + "_a"] for k in keep if k + "_a" in r}, "agreed"
            elif r["row_id"] in T.index:
                pick, s = {k: T.at[r["row_id"], k] for k in keep if k in T.columns}, "tiebreak"
            else:
                continue
            recs.append({**base, **pick})
            src.append(s)
        final = pd.DataFrame(recs)
        final["consensus_source"] = src
        final.to_csv(a.consensus, index=False, encoding="utf-8-sig")
        left = (~agree).sum() - src.count("tiebreak")
        print("\nConsensus: %d rows (%d agreed, %d from the tiebreaker). Still unresolved and left out: %d"
              % (len(final), src.count("agreed"), src.count("tiebreak"), left))
        print("Saved to %s" % a.consensus)


if __name__ == "__main__":
    main()