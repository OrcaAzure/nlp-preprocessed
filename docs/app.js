import { buildIndex, search, key } from "./affix-search.js?v=3";
import { CFG } from "./config.js?v=3";
const $ = id => document.getElementById(id);
const esc = s => String(s).replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const rx = s => s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
const COL = { "Food Ingredients": "#5aa02c", "Prepared Foods and Drinks": "#9a5cc0", "Food Preparation and Cooking": "#e0801f", "Kitchen Tools and Equipment": "#7b8494", "Eating and Drinking": "#3f8f5f", "Food Characteristics": "#d9543f" };
const TIERS = { 1: "Exact match", 2: "Related forms", 3: "Starts with", 4: "Similar spellings" };
const HINT = { word: "Type an Ilokano word, even an inflected one. Affixes are stripped and checked against the headwords.", def: "Keyword search in the English definitions. Every word you type must appear." };
const TRY = { word: ["abrawem", "agadobo", "umadobo", "ab-aban"], def: ["rice", "to cook", "fish", "sour"] };
const STOP = new Set(["a", "an", "the", "of", "to", "or", "and", "in", "on", "for", "with", "is", "it"]);
const dot = c => `<span class="dot" style="--c:${COL[c] || "#888"}"></span>`;
const lower = h => h.toLowerCase();
let mode = "word", q = "", cats = new Set(), affix = "", target = "";

const [D, CATS, RULES] = await Promise.all(["culinary.json", "categories.json", "affix_rules.json"].map(f => fetch(f).then(r => r.json())));
const ENTRIES = D.entries.slice().sort((a, b) => key(a.headword).localeCompare(key(b.headword)));
const IX = buildIndex(ENTRIES, RULES);
const REPO = CFG.REPO_URL || (location.hostname.endsWith(".github.io") && location.pathname.split("/")[1] ? `https://github.com/${location.hostname.split(".")[0]}/${location.pathname.split("/")[1]}` : "");

$("stats").innerHTML = [[D.metadata.entry_count, "entries"], [D.metadata.sense_count, "senses"], [CATS.length, "categories"]].map(([n, l]) => `<div><dt>${n}</dt><dd>${l}</dd></div>`).join("");
const counts = {}; ENTRIES.forEach(e => e.senses.forEach(s => counts[s.category] = (counts[s.category] || 0) + 1));
$("cats").innerHTML = CATS.map(c => `<button class="chip" data-c="${esc(c.name)}" aria-pressed="false" title="${esc(c.definition)}">${dot(c.name)}${esc(c.name)}<small>${counts[c.name] || 0}</small></button>`).join("");
const groups = new Map(); ENTRIES.forEach(e => e.senses.forEach(s => s.affixes.forEach(g => groups.set(g.join("|"), g.join(" … ")))));
$("aff").innerHTML += [...groups].sort((a, b) => a[1].localeCompare(b[1])).map(([v, l]) => `<option value="${esc(v)}">${esc(l)}</option>`).join("");
const letterOf = e => { const k = key(e.headword)[0]; return /[a-z]/.test(k) ? k.toUpperCase() : "#"; };
$("jump").innerHTML = [...new Set(ENTRIES.map(letterOf))].map(l => `<a href="#l-${l}">${l}</a>`).join("");
$("foot").innerHTML = `Data: ${esc(D.metadata.source.author)}, <i>${esc(D.metadata.source.title)}</i> (${D.metadata.source.year}), <a href="${esc(D.metadata.license_url)}">${esc(D.metadata.license)}</a>. <a href="about.html">About &amp; credits</a>`;

const pass = e => (!cats.size || e.senses.some(s => cats.has(s.category))) && (!affix || e.senses.some(s => s.affixes.some(g => g.join("|") === affix)));
const mark = (text, re) => re ? text.split(re).map((p, i) => i % 2 ? `<mark>${esc(p)}</mark>` : esc(p)).join("") : esc(text);

function defSearch(text) {
  let toks = text.toLowerCase().split(/[^a-z']+/).filter(t => t.length > 1);
  const kept = toks.filter(t => !STOP.has(t)); if (kept.length) toks = kept;
  if (!toks.length) return { items: [], re: null };
  const out = [];
  for (const e of ENTRIES) {
    if (!pass(e)) continue;
    let best = null;
    for (const s of e.senses) {
      const words = (s.definition || "").toLowerCase().split(/[^a-z']+/); let score = 0, ok = true;
      for (const t of toks) { const w = words.includes(t) ? 2 : words.some(x => x.startsWith(t)) ? 1 : 0; if (!w) { ok = false; break; } score += w; }
      if (ok) { score -= words.length / 100; if (!best || score > best.score) best = { entry: e, rowId: s.row_id, score }; }
    }
    if (best) out.push(best);
  }
  return { items: out.sort((a, b) => b.score - a.score), re: new RegExp("(\\b(?:" + toks.map(rx).join("|") + ")[a-z']*)", "gi") };
}

function entryHTML(r, re) {
  const e = r.entry, hw = lower(e.headword), ql = q.trim().toLowerCase();
  const hwHTML = (r.tier === 1 || r.tier === 3) && ql && hw.startsWith(ql) ? `<mark>${esc(hw.slice(0, ql.length))}</mark>${esc(hw.slice(ql.length))}` : esc(hw);
  const why = r.ops ? `<span class="why"><b>matched as</b> ${esc(r.ops.join(" + "))} → ${esc(r.base)}</span>` : "";
  const link = (l, a) => a.length ? `<span><b>${l}</b> ${a.map(w => `<button class="link" data-w="${esc(w)}">${esc(w)}</button>`).join(", ")}</span>` : "";
  const senses = e.senses.map((s, i) => `<div class="sense${r.rowId === s.row_id ? " hit" : ""}">
    ${s.pos ? `<span class="pos">${esc(s.pos)}</span>` : ""}<span class="def">${e.senses.length > 1 ? i + 1 + ". " : ""}${s.definition ? mark(s.definition, r.rowId === s.row_id ? re : null) : "(no definition)"}</span>
    ${s.examples ? `<p class="ex">${esc(s.examples)}</p>` : ""}
    <div class="meta">${s.affixes.length ? `<span><b>Affixes</b> ${s.affixes.map(g => `<span class="tag">${esc(g.join(" … "))}</span>`).join(" ")}</span>` : ""}
    ${link("Synonyms", s.synonyms)}${link("Antonyms", s.antonyms)}${link("Variants", s.variants)}${link("See also", s.see_also)}
    <span class="cat" style="--c:${COL[s.category] || "#888"}"><i class="dot"></i>${esc(s.category)}</span></div></div>`).join("");
  const issue = REPO ? `<a class="act" target="_blank" rel="noopener" href="${REPO}/issues/new?title=${encodeURIComponent(`Correction: ${hw} (${e.entry_id})`)}&body=${encodeURIComponent(`Entry: ${hw} (${e.entry_id})\nRows: ${e.senses.map(s => s.row_id).join(", ")}\n\nWhat should be corrected?\n`)}">Suggest correction</a>` : "";
  return `<article class="entry" id="e-${esc(e.entry_id)}" style="--c1:${COL[e.senses[0].category] || "var(--line)"}"><div class="eh"><h2>${hwHTML}</h2><div class="acts"><button class="act" data-copy="${esc(e.entry_id)}">Copy link</button>${issue}</div></div>${why}${senses}</article>`;
}
function show(items, re, note) {
  $("jump").style.display = q.trim() ? "none" : "flex";
  const n = items.length;
  $("status").textContent = note || `${n} entr${n === 1 ? "y" : "ies"}`;
  if (!n) { $("list").innerHTML = `<div class="empty">No matches.<br>Try the ${mode === "word" ? "English definition" : "Ilokano word"} search, or clear the filters.</div>`; return; }
  let out = "", last = "";
  for (const r of items) {
    if (!q.trim()) { const L = letterOf(r.entry); if (L !== last) { out += `<div class="letter" id="l-${L}">${L}</div>`; last = L; } }
    else if (mode === "word" && r.tier !== last) { out += `<h3 class="tier">${TIERS[r.tier]}<span>${items.filter(x => x.tier === r.tier).length}</span></h3>`; last = r.tier; }
    out += entryHTML(r, re);
  }
  $("list").innerHTML = out;
}
function setHash() { try { history.replaceState(null, "", q.trim() ? "#q=" + encodeURIComponent(q.trim()) : location.pathname + location.search); } catch {} }
function update() {
  $("hint").textContent = HINT[mode];
  $("q").placeholder = mode === "word" ? "Search an Ilokano word…" : "Search English definitions…";
  $("tries").innerHTML = "Try: " + TRY[mode].map(t => `<button class="try" data-t="${esc(t)}">${esc(t)}</button>`).join("");
  setHash();
  if (!q.trim()) { show(ENTRIES.filter(pass).map(entry => ({ entry }))); if (target) focusEntry(); return; }
  if (mode === "word") return show(search(IX, q).filter(r => pass(r.entry)));
  const { items, re } = defSearch(q); show(items, re);
}
function focusEntry() {
  const el = document.getElementById("e-" + target); target = ""; if (!el) return;
  el.scrollIntoView({ block: "center" }); el.classList.add("flash");
}
function setMode(m) { mode = m; $("m-word").setAttribute("aria-pressed", m === "word"); $("m-def").setAttribute("aria-pressed", m === "def"); update(); }
function go(text, m) { q = text; $("q").value = text; setMode(m || mode); }

$("m-word").onclick = () => setMode("word"); $("m-def").onclick = () => setMode("def");
$("q").addEventListener("input", e => { q = e.target.value; update(); });
$("tries").addEventListener("click", e => { const b = e.target.closest(".try"); if (b) go(b.dataset.t); });
$("cats").addEventListener("click", e => { const b = e.target.closest(".chip"); if (!b) return; const c = b.dataset.c; cats.has(c) ? cats.delete(c) : cats.add(c); b.setAttribute("aria-pressed", cats.has(c)); update(); });
$("aff").onchange = e => { affix = e.target.value; update(); };
$("list").addEventListener("click", async e => {
  const l = e.target.closest(".link"); if (l) { go(l.dataset.w, "word"); scrollTo({ top: 0 }); return; }
  const c = e.target.closest("[data-copy]"); if (!c) return;
  try { await navigator.clipboard.writeText(location.origin + location.pathname + "#entry=" + c.dataset.copy); c.textContent = "Copied!"; } catch { c.textContent = "Copy failed"; }
  setTimeout(() => c.textContent = "Copy link", 1500);
});
$("jump").addEventListener("click", e => { const a = e.target.closest("a"); if (!a) return; e.preventDefault(); document.getElementById(a.getAttribute("href").slice(1))?.scrollIntoView({ behavior: "smooth" }); });
$("rand").onclick = () => { go(lower(ENTRIES[Math.floor(Math.random() * ENTRIES.length)].headword), "word"); scrollTo({ top: 0 }); };
addEventListener("keydown", e => { if (e.key === "/" && !/INPUT|SELECT|TEXTAREA/.test(document.activeElement.tagName)) { e.preventDefault(); $("q").focus(); } });
addEventListener("scroll", () => $("top").classList.toggle("show", scrollY > 700), { passive: true });
$("top").onclick = () => scrollTo({ top: 0, behavior: "smooth" });

let h = ""; try { h = decodeURIComponent(location.hash.slice(1)); } catch {}
if (h.startsWith("entry=")) target = h.slice(6); else if (h.startsWith("q=")) q = h.slice(2); else if (h && !h.startsWith("l-")) q = h;
$("q").value = q; setMode("word");
