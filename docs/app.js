import { buildIndex, search, key } from "./affix-search.js";
import { rank, clean } from "./semantic-search.js";
import { embedQuery, getEmbeddings } from "./model.js";
import { CFG } from "./config.js";
const $ = id => document.getElementById(id);
const esc = s => String(s).replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const COL = { "Food Ingredients": "#5aa02c", "Prepared Foods and Drinks": "#9a5cc0", "Food Preparation and Cooking": "#e0801f", "Kitchen Tools and Equipment": "#7b8494", "Eating and Drinking": "#3f8f5f", "Food Characteristics": "#d9543f", "Food Production and Harvesting": "#2a8fa8" };
const dot = c => `<span class="dot" style="--c:${COL[c] || "#888"}"></span>`;
const title = h => h.charAt(0) + h.slice(1).toLowerCase();
const HINT = { word: "Type an Ilokano word, even an inflected one. Try <i>abrawem</i> or <i>agluto</i>.", mean: "Describe a meaning in English. Try <i>to boil</i> or <i>sour fruit</i>. First use downloads a small language model." };
let D, CATS, IX, ENTRIES, BYROW, mode = "word", q = "", cats = new Set(), affix = "", run = 0, EMB, timer;

const [data, catDefs, rules] = await Promise.all(["culinary.json", "categories.json", "affix_rules.json"].map(f => fetch(f).then(r => r.json())));
D = data; CATS = catDefs;
ENTRIES = D.entries.slice().sort((a, b) => key(a.headword).localeCompare(key(b.headword)));
IX = buildIndex(ENTRIES, rules);
BYROW = new Map(); ENTRIES.forEach(e => e.senses.forEach(s => BYROW.set(s.row_id, { e, s })));
const counts = {}; D.entries.forEach(e => e.senses.forEach(s => counts[s.category] = (counts[s.category] || 0) + 1));
$("cats").innerHTML = CATS.map(c => `<button class="chip" data-c="${esc(c.name)}" aria-pressed="false" title="${esc(c.definition)}">${dot(c.name)}${esc(c.name)}<small>${counts[c.name] || 0}</small></button>`).join("");
const groups = new Map(); ENTRIES.forEach(e => e.senses.forEach(s => s.affixes.forEach(g => groups.set(g.join("|"), g.join(" … ")))));
$("aff").innerHTML += [...groups].sort((a, b) => a[1].localeCompare(b[1])).map(([v, l]) => `<option value="${esc(v)}">${esc(l)}</option>`).join("");
const letters = [...new Set(ENTRIES.map(e => /[a-z]/.test(key(e.headword)[0]) ? key(e.headword)[0].toUpperCase() : "#"))];
$("jump").innerHTML = letters.map(l => `<a href="#l-${l}">${l}</a>`).join("");

const pass = e => (!cats.size || e.senses.some(s => cats.has(s.category))) && (!affix || e.senses.some(s => s.affixes.some(g => g.join("|") === affix)));
const link = (l, a) => a.length ? `<span><b>${l}</b> ${a.map(w => `<button class="link" data-w="${esc(w)}">${esc(w)}</button>`).join(", ")}</span>` : "";
function entryHTML(r) {
  const e = r.entry, first = COL[e.senses[0].category];
  const why = r.ops ? `<span class="why">matched as ${esc(r.ops.join(" + "))} → ${esc(r.base)}</span>` : "";
  const sc = r.score != null ? `<span class="bar2" title="similarity ${r.score.toFixed(2)}"><i style="width:${Math.min(100, Math.round(r.score * 100))}%"></i></span>` : "";
  const senses = e.senses.map((s, i) => `<div class="sense" ${r.rowId === s.row_id ? 'style="background:var(--hl)"' : ""}>
    ${s.pos ? `<span class="pos">${esc(s.pos)}</span>` : ""}${e.senses.length > 1 ? `${i + 1}. ` : ""}${esc(s.definition || "(no definition)")}
    ${s.examples ? `<p class="ex">${esc(s.examples)}</p>` : ""}
    <div class="meta">${s.affixes.length ? `<span><b>Affixes</b> ${s.affixes.map(g => `<span class="tag">${esc(g.join(" … "))}</span>`).join(" ")}</span>` : ""}
    ${link("Synonyms", s.synonyms)}${link("Antonyms", s.antonyms)}${link("Variants", s.variants)}${link("See also", s.see_also)}
    <span class="cat">${dot(s.category)}${esc(s.category)}</span></div></div>`).join("");
  return `<article class="entry" style="--c1:${first || "transparent"}"><div><h2>${esc(title(e.headword))}</h2>${why}${sc}</div><div>${senses}</div></article>`;
}
function show(items, status) {
  $("jump").style.display = q ? "none" : "flex";
  $("status").textContent = status || `${items.length} entr${items.length === 1 ? "y" : "ies"}`;
  if (!items.length) { $("list").innerHTML = `<div class="empty">No matches. Try the ${mode === "word" ? "English meaning" : "Ilokano word"} mode, or clear filters.</div>`; return; }
  let out = "", last = "";
  for (const r of items) {
    const k = key(r.entry.headword), L = /[a-z]/.test(k[0]) ? k[0].toUpperCase() : "#";
    if (!q && L !== last) { out += `<div class="letter" id="l-${L}">${L}</div>`; last = L; }
    out += entryHTML(r);
  }
  $("list").innerHTML = out;
}
async function update() {
  const id = ++run, all = () => ENTRIES.filter(pass).map(entry => ({ entry }));
  $("hint").innerHTML = HINT[mode];
  try { history.replaceState(null, "", q && mode === "word" ? "#" + encodeURIComponent(q) : location.pathname + location.search); } catch {}
  if (!q.trim()) return show(all());
  if (mode === "word") return show(search(IX, q).filter(r => pass(r.entry)));
  try {
    $("status").textContent = "Loading language model…";
    const prog = p => { if (id === run && p.status === "progress") $("status").textContent = `Downloading language model… ${Math.round(p.progress)}%`; };
    const qv = await embedQuery(q, prog);
    EMB = EMB || await getEmbeddings(D, t => { if (id === run) $("status").textContent = t; });
    if (id !== run) return;
    const best = new Map();
    for (const h of rank(qv, EMB, { minScore: CFG.SEMANTIC_MIN_SCORE, topK: CFG.SEMANTIC_TOP_K * 4 })) {
      const { e } = BYROW.get(h.rowId); if (pass(e) && !best.has(e.entry_id)) best.set(e.entry_id, { entry: e, score: h.score, rowId: h.rowId });
    }
    show([...best.values()].slice(0, CFG.SEMANTIC_TOP_K), `${best.size ? Math.min(best.size, CFG.SEMANTIC_TOP_K) : 0} closest entries by meaning`);
  } catch (err) {
    if (id !== run) return;
    const t = key(q), hits = ENTRIES.filter(e => pass(e) && e.senses.some(s => clean(s.definition).toLowerCase().includes(q.trim().toLowerCase()))).map(entry => ({ entry }));
    show(hits, `Semantic search is unavailable (model could not load); showing keyword matches in definitions instead. ${hits.length} found.`);
  }
}
function setMode(m) { mode = m; $("m-word").setAttribute("aria-pressed", m === "word"); $("m-mean").setAttribute("aria-pressed", m === "mean"); $("q").placeholder = m === "word" ? "Search an Ilokano word…" : "Search by English meaning…"; update(); }
$("m-word").onclick = () => setMode("word"); $("m-mean").onclick = () => setMode("mean");
$("q").addEventListener("input", e => { q = e.target.value; clearTimeout(timer); timer = setTimeout(update, mode === "mean" ? 350 : 0); });
$("cats").addEventListener("click", e => { const b = e.target.closest(".chip"); if (!b) return; const c = b.dataset.c; cats.has(c) ? cats.delete(c) : cats.add(c); b.setAttribute("aria-pressed", cats.has(c)); update(); });
$("aff").onchange = e => { affix = e.target.value; update(); };
$("list").addEventListener("click", e => { const b = e.target.closest(".link"); if (!b) return; $("q").value = q = b.dataset.w; mode = "word"; setMode("word"); scrollTo({ top: 0 }); });
$("jump").addEventListener("click", e => { const a = e.target.closest("a"); if (!a) return; e.preventDefault(); document.getElementById(a.getAttribute("href").slice(1))?.scrollIntoView({ behavior: "smooth" }); });
$("rand").onclick = () => { const e = ENTRIES[Math.floor(Math.random() * ENTRIES.length)]; $("q").value = q = e.headword.toLowerCase(); setMode("word"); scrollTo({ top: 0 }); };
addEventListener("scroll", () => $("top").classList.toggle("show", scrollY > 700), { passive: true });
$("top").onclick = () => scrollTo({ top: 0, behavior: "smooth" });
$("foot").innerHTML = `${D.metadata.entry_count} entries · ${D.metadata.sense_count} senses · Data: ${esc(D.metadata.source.author)}, <i>${esc(D.metadata.source.title)}</i> (${D.metadata.source.year}), <a href="${esc(D.metadata.license_url)}">${esc(D.metadata.license)}</a>. <a href="about.html">About &amp; credits</a>`;
try { q = decodeURIComponent(location.hash.slice(1)); $("q").value = q; } catch {}
setMode("word");
