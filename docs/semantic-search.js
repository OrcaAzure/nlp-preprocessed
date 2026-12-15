// Pure helpers for embedding retrieval (no DOM, no model). Vectors are unit length, so dot = cosine.
export const clean = t => (t || "").replace(/\s*\|\s*/g, "; ").replace(/\s+/g, " ").trim(); // same as 05_build_embeddings.py
export function decodeEmbeddings(j) {
  const bin = atob(j.vectors_int8_b64), v = new Float32Array(bin.length);
  for (let i = 0; i < bin.length; i++) { let x = bin.charCodeAt(i); if (x > 127) x -= 256; v[i] = x / j.scale; }
  return { rowIds: j.row_ids, dim: j.dim, vecs: v };
}
export function rank(q, emb, { minScore, topK }) {
  const { dim, vecs, rowIds } = emb, r = [];
  for (let i = 0; i < rowIds.length; i++) {
    let s = 0; const o = i * dim;
    for (let k = 0; k < dim; k++) s += vecs[o + k] * q[k];
    if (s >= minScore) r.push({ rowId: rowIds[i], score: s });
  }
  return r.sort((a, b) => b.score - a.score).slice(0, topK);
}
