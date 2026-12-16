// Rule-based affix stripping with lexicon verification: a derived base is accepted
// only if it is an existing headword. No DOM access, importable from Node.
import { CFG } from "./config.js?v=3";
export const norm = s => (s || "").normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase().trim();
export const key = s => norm(s).replace(/[\s\-']+/g, "");

// "MANG-" -> prefix, "-EN" -> suffix, "-UM-" -> infix, "MA--AN" -> prefix ma + suffix an
export function parseAffix(a) {
  const t = a.toLowerCase().replace(/\s+/g, "");
  const parts = t.includes("--") ? t.split("--").map((p, i) => (i ? "-" + p : p + "-")) : [t];
  return parts.map(p => {
    if (!/^-?[a-z]+-?$/.test(p)) return null;
    const pre = p.endsWith("-"), suf = p.startsWith("-"), f = p.replace(/-/g, "");
    return pre && suf ? { type: "infix", f } : pre ? { type: "prefix", f } : suf ? { type: "suffix", f } : null;
  }).filter(Boolean);
}

export function buildIndex(entries, rules) {
  const map = new Map();
  for (const e of entries) { const k = key(e.headword); if (!map.has(k)) map.set(k, []); map.get(k).push(e); }
  const sets = { prefix: new Set(rules.extra_prefixes), suffix: new Set(rules.extra_suffixes), infix: new Set(rules.infixes) };
  for (const e of entries) for (const s of e.senses) for (const g of s.affixes) for (const a of g) parseAffix(a).forEach(x => sets[x.type].add(x.f));
  const byLen = s => [...s].sort((a, b) => b.length - a.length);
  return { map, prefixes: byLen(sets.prefix), suffixes: byLen(sets.suffix), infixes: [...sets.infix],
           enclitics: byLen(new Set(rules.enclitics)), nasal: rules.nasal, sorted: [...map.keys()].sort() };
}

function derive(q, ix) {
  const found = new Map(), seen = new Set([q]);
  let level = [{ w: q, ops: [] }];
  for (let d = 0; d < CFG.AFFIX_MAX_OPS; d++) {
    const next = [];
    const push = (b, ops) => {
      if (b.length < CFG.AFFIX_MIN_BASE || seen.has(b)) return;
      seen.add(b); next.push({ w: b, ops });
      if (ix.map.has(b) && !found.has(b)) found.set(b, ops);
    };
    for (const { w, ops } of level) {
      for (const p of ix.prefixes) if (w.startsWith(p)) push(w.slice(p.length), [...ops, "prefix " + p + "-"]);
      for (const s of ix.suffixes) if (w.endsWith(s)) push(w.slice(0, -s.length), [...ops, "suffix -" + s]);
      for (const c of ix.enclitics) if (w.endsWith(c)) push(w.slice(0, -c.length), [...ops, "enclitic -" + c]);
      if (w.endsWith("em")) push(w.slice(0, -2) + "en", [...ops, "enclitic -m (after -en)"]);
      for (const i of ix.infixes) for (const pos of [0, 1])
        if (w.startsWith(i, pos) && (pos === 0 || !/[aeiou]/.test(w[0]))) push(w.slice(0, pos) + w.slice(pos + i.length), [...ops, "infix -" + i + "-"]);
      for (const n of [2, 3]) {
        const u = w.slice(0, n);
        if (/^[^aeiou][aeiou]/.test(u) && (n === 2 || !/[aeiou]/.test(u[2])) && w.startsWith(u, n)) push(w.slice(n), [...ops, "reduplication " + u]);
      }
      for (const [np, cs] of Object.entries(ix.nasal)) if (w.startsWith(np)) for (const c of cs) push(c + w.slice(np.length), [...ops, "nasal " + np + "-"]);
    }
    level = next;
  }
  return found;
}

// tier 1 exact headword, 2 affix-derived (with explanation), 3 starts-with, 4 similar spelling
export function search(ix, query) {
  const q = key(query);
  if (!q || q.length > 40) return [];
  const out = [], seen = new Set();
  const add = (e, tier, extra) => { if (!seen.has(e.entry_id)) { seen.add(e.entry_id); out.push({ entry: e, tier, ...extra }); } };
  (ix.map.get(q) || []).forEach(e => add(e, 1, {}));
  [...derive(q, ix)].sort((a, b) => a[1].length - b[1].length).slice(0, CFG.AFFIX_MAX_DERIVED)
    .forEach(([base, ops]) => ix.map.get(base).forEach(e => add(e, 2, { base, ops })));
  let n = 0;
  for (const k of ix.sorted) if (k.startsWith(q) && n++ < 30) ix.map.get(k).forEach(e => add(e, 3, {}));
  // tier 4: only when nothing else matched; headwords within one edit (substitution, insertion, deletion, swap)
  if (!out.length && q.length >= 5) { n = 0; for (const k of ix.sorted) if (n < 8 && within1(q, k)) { n++; ix.map.get(k).forEach(e => add(e, 4, {})); } }
  return out;
}

export function within1(a, b) {
  if (a === b) return true;
  const la = a.length, lb = b.length;
  if (Math.abs(la - lb) > 1) return false;
  let i = 0; while (i < la && i < lb && a[i] === b[i]) i++;
  if (la === lb) return a.slice(i + 1) === b.slice(i + 1) || (a[i] === b[i + 1] && a[i + 1] === b[i] && a.slice(i + 2) === b.slice(i + 2));
  return la > lb ? a.slice(i + 1) === b.slice(i) : b.slice(i + 1) === a.slice(i);
}
