/* Campagne de recherche Simulation Claude (20/12/2026) — étape 3 : audit des drivers du modèle de production.
   Drivers : modèle de buts (Dixon-Coles), tirs cadrés (sot), buts implicites des cotes passées (odds), calibration, mélange au marché.
   Entrée : data/research/model_rows.json (walk-forward, sans fuite). Sortie : data/research/drivers_audit.json.
   Apprentissage 2023-24, validation 2024-25, test 2025-26 (lu seulement pour les mesures finales, aucun réglage). */
process.chdir(require("path").join(__dirname, "..", ".."));
const fs = require("fs"), path = require("path");
for (const f of ["engine.js", "standings.js", "core.js", "autopilot.js", "etl2.js", "train2.js"]) require(path.join(process.cwd(), "src", f));
const MR = JSON.parse(fs.readFileSync("data/research/model_rows.json", "utf8"));
const R = MR.rows.filter((r) => Number.isFinite(r.lh0) && r.pK3 && r.pK3.every(Number.isFinite));
const r4 = (x) => (Number.isFinite(x) ? Math.round(x * 1e4) / 1e4 : null);
const mean = (a) => (a.length ? a.reduce((x, y) => x + y, 0) / a.length : null);
const ll3 = (p, k) => -Math.log(Math.max(1e-9, p[k]));
function boot(a, n) { if (a.length < 8) return null; let seed = 3; const rnd = () => ((seed = (seed * 1103515245 + 12345) % 2147483648) / 2147483648); const m = []; for (let i = 0; i < (n || 1500); i++) { let t = 0; for (let j = 0; j < a.length; j++) t += a[Math.floor(rnd() * a.length)]; m.push(t / a.length); } m.sort((x, y) => x - y); return [r4(m[Math.floor(0.025 * m.length)]), r4(m[Math.floor(0.975 * m.length)])]; }
const p3Of = (lh, la, rho) => { const mk = FQ.marketsFromMatrix(FQ.scoreMatrix(lh, la, rho || 0, 10)); return [mk.p1, mk.pN, mk.p2]; };
function probs(r, w) { const c = FQ.combineLambdas(r.lh0, r.la0, r.dl || {}, w); return c ? p3Of(c[0], c[1], r.rho) : p3Of(r.lh0, r.la0, r.rho); }
function ece(rows, pf) { const bins = Array.from({ length: 10 }, () => ({ n: 0, p: 0, y: 0 })); for (const r of rows) { const p = pf(r); for (let i = 0; i < 3; i++) { const b = bins[Math.min(9, Math.floor(p[i] * 10))]; b.n++; b.p += p[i]; b.y += r.k === i ? 1 : 0; } } const N = bins.reduce((a, b) => a + b.n, 0); return r4(bins.reduce((a, b) => a + (b.n ? (b.n / N) * Math.abs(b.p / b.n - b.y / b.n) : 0), 0)); }
const sets = { appr: R.filter((r) => r.set === "train"), valid: R.filter((r) => r.set === "val"), test: R.filter((r) => r.set === "test") };
const halves = (rows) => { const s = rows.slice().sort((a, b) => a.date.localeCompare(b.date)), h = Math.floor(s.length / 2); return [s.slice(0, h), s.slice(h)]; };
function evalP(name, pf) {
  const o = { name };
  for (const [k, rows] of Object.entries(sets)) {
    const d = rows.map((r) => ll3(pf(r), r.k) - ll3(r.pK3, r.k));
    o[k] = { n: rows.length, ll: r4(mean(rows.map((r) => ll3(pf(r), r.k)))), ecartMarche: r4(mean(d)), ic: boot(d), ece: ece(rows, pf), moities: halves(rows).map((h) => r4(mean(h.map((r) => ll3(pf(r), r.k) - ll3(r.pK3, r.k))))) };
  }
  return o;
}
const W = MR.drivers.w, out = { poidsAppris: W, accepteEnProduction: MR.drivers.accepted, couverture: MR.drivers.coverage, configs: [] };
const cfgs = [
  ["Marché seul (Pinnacle / cote d'avant-match sans marge)", (r) => r.pK3],
  ["Modèle de buts seul (Dixon-Coles)", (r) => p3Of(r.lh0, r.la0, r.rho)],
  ["Tirs cadrés seuls", (r) => probs(r, { goals: 0, sot: 1, odds: 0 })],
  ["Buts implicites des cotes passées seuls", (r) => probs(r, { goals: 0, sot: 0, odds: 1 })],
  ["Buts + tirs cadrés (50/50)", (r) => probs(r, { goals: 0.5, sot: 0.5, odds: 0 })],
  ["Buts + cotes passées (poids appris)", (r) => probs(r, W)],
  ["Les trois (1/3 chacun)", (r) => probs(r, { goals: 1 / 3, sot: 1 / 3, odds: 1 / 3 })],
  ["Production finale (drivers + calibration + mélange au marché)", (r) => r.p3],
];
for (const [n, f] of cfgs) out.configs.push(evalP(n, f));
// ablation : retirer chaque famille des poids appris (renormalisés)
out.ablation = [];
for (const fam of ["goals", "sot", "odds"]) { const w = Object.assign({}, W); w[fam] = 0; if (!(w.goals + w.sot + w.odds > 0)) continue; out.ablation.push(Object.assign({ retire: fam }, evalP(`Sans ${fam}`, (r) => probs(r, w)))); }
// redondance : corrélation des écarts de force (log λ dom. − log λ ext.) entre familles
const diff = (r, fam) => (fam === "goals" ? Math.log(r.lh0 / r.la0) : r.dl && r.dl[fam] ? Math.log(r.dl[fam][0] / r.dl[fam][1]) : null), mk = (r) => Math.log(r.pK3[0] / r.pK3[2]);
const corr = (a, b) => { const xs = R.map(a), ys = R.map(b), ok = xs.map((x, i) => Number.isFinite(x) && Number.isFinite(ys[i])); const X = xs.filter((_, i) => ok[i]), Y = ys.filter((_, i) => ok[i]); const mx = mean(X), my = mean(Y); let sxy = 0, sx = 0, sy = 0; X.forEach((x, i) => { sxy += (x - mx) * (Y[i] - my); sx += (x - mx) ** 2; sy += (Y[i] - my) ** 2; }); return { n: X.length, r: r4(sxy / Math.sqrt(sx * sy)) }; };
out.redondance = { "buts~tirs": corr((r) => diff(r, "goals"), (r) => diff(r, "sot")), "buts~cotes passées": corr((r) => diff(r, "goals"), (r) => diff(r, "odds")), "tirs~cotes passées": corr((r) => diff(r, "sot"), (r) => diff(r, "odds")), "cotes passées~marché": corr((r) => diff(r, "odds"), mk), "buts~marché": corr((r) => diff(r, "goals"), mk) };
// apport face au marché : poids optimal de chaque famille dans un mélange avec le marché (appris sur l'apprentissage, mesuré ensuite)
const mix = (a, b, w) => a.map((x, i) => (1 - w) * b[i] + w * x);
out.melangeMarche = [];
for (const [n, f] of cfgs.slice(1, 6)) {
  let best = { w: 0, l: Infinity }; for (let w = 0; w <= 0.6001; w += 0.05) { const l = mean(sets.appr.map((r) => ll3(mix(f(r), r.pK3, w), r.k))); if (l < best.l) best = { w: r4(w), l }; }
  const meas = (rows) => { const d = rows.map((r) => ll3(mix(f(r), r.pK3, best.w), r.k) - ll3(r.pK3, r.k)); return { ecart: r4(mean(d)), ic: boot(d) }; };
  out.melangeMarche.push({ driver: n, poidsAppris: best.w, valid: meas(sets.valid), test: meas(sets.test) });
}
// nouveau driver candidat (justification : fatigue / rotation) : écart de jours de repos, en plus du marché, régression logistique sur l'apprentissage
{
  const last = new Map(), rest = new Map();
  for (const r of R.slice().sort((a, b) => a.date.localeCompare(b.date))) { const [c, d, h, a] = r.key.split("|"); const rd = (t) => (last.has(c + t) ? Math.min(14, (Date.parse(d) - Date.parse(last.get(c + t))) / 864e5) : null); rest.set(r.key, [rd(h), rd(a)]); last.set(c + h, d); last.set(c + a, d); }
  const feat = (r) => { const x = rest.get(r.key); return x && Number.isFinite(x[0]) && Number.isFinite(x[1]) ? x[0] - x[1] : null; };
  const lg = (p) => Math.log(p / (1 - p)), sg = (z) => 1 / (1 + Math.exp(-z));
  const fit = (rows) => { let b = 0; for (let it = 0; it < 200; it++) { let g = 0, h = 0; for (const r of rows) { const x = feat(r); if (x === null) continue; const p = sg(lg(r.pK3[0]) + b * x); g += ((r.k === 0 ? 1 : 0) - p) * x; h += p * (1 - p) * x * x; } if (!h) break; b += g / h; } return b; };
  const b = fit(sets.appr);
  const adj = (r) => { const x = feat(r); if (x === null) return r.pK3; const ph = sg(lg(r.pK3[0]) + b * x), s = (1 - ph) / (r.pK3[1] + r.pK3[2]); return [ph, r.pK3[1] * s, r.pK3[2] * s]; };
  const meas = (rows) => { const d = rows.map((r) => ll3(adj(r), r.k) - ll3(r.pK3, r.k)); return { ecart: r4(mean(d)), ic: boot(d) }; };
  out.nouveauDriverRepos = { justification: "fatigue / rotation : jours de repos (championnat seulement, coupes absentes des données)", coef: r4(b), valid: meas(sets.valid), test: meas(sets.test) };
}
fs.writeFileSync("data/research/drivers_audit.json", JSON.stringify(out, null, 1));
console.log(JSON.stringify(out, null, 1));
