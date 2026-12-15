// Browser-only: loads the sentence model lazily and gets gloss vectors.
import { clean, decodeEmbeddings } from "./semantic-search.js";
const VER = "2.17.2", MODEL = "Xenova/all-MiniLM-L6-v2";
let ext;
export async function loadModel(onP) {
  if (!ext) {
    const { pipeline, env } = await import(`https://cdn.jsdelivr.net/npm/@xenova/transformers@${VER}`);
    env.allowLocalModels = false;
    ext = await pipeline("feature-extraction", MODEL, { progress_callback: onP });
  }
  return ext;
}
export async function embedQuery(q, onP) { return (await (await loadModel(onP))(q, { pooling: "mean", normalize: true })).data; }

const idb = (mode, fn) => new Promise((res, rej) => {
  const r = indexedDB.open("taraon", 1);
  r.onupgradeneeded = () => r.result.createObjectStore("kv");
  r.onerror = () => rej(r.error);
  r.onsuccess = () => { const q = fn(r.result.transaction("kv", mode).objectStore("kv")); q.onsuccess = () => res(q.result); q.onerror = () => rej(q.error); };
});

// Prefers docs/embeddings.json (from 05_build_embeddings.py). If it is missing, embeds the glosses
// in the browser once and caches them in IndexedDB (slower the first time only).
export async function getEmbeddings(data, onStatus) {
  try { const r = await fetch("embeddings.json"); if (r.ok) { const j = await r.json(); if (j.count) return decodeEmbeddings(j); } } catch {}
  const id = `${data.metadata.sense_count}-${MODEL}`;
  try { const c = await idb("readonly", s => s.get(id)); if (c) return c; } catch {}
  const x = await loadModel(), rows = data.entries.flatMap(e => e.senses), dim = 384, vecs = new Float32Array(rows.length * dim);
  for (let i = 0; i < rows.length; i += 16) {
    onStatus(`Indexing definitions… ${Math.min(i + 16, rows.length)} / ${rows.length} (first time only)`);
    const b = rows.slice(i, i + 16), t = b.map(s => clean(s.definition));
    const o = (await x(t, { pooling: "mean", normalize: true })).data;
    b.forEach((_, j) => { if (t[j]) vecs.set(o.subarray(j * dim, (j + 1) * dim), (i + j) * dim); });
  }
  const emb = { rowIds: rows.map(s => s.row_id), dim, vecs };
  try { await idb("readwrite", s => s.put(emb, id)); } catch {}
  return emb;
}
