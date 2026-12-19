/* Backtest « bookmaker en retard sur la cote juste » et « jouer tôt ou tard » (demande d'Iso du 19/12/2026).
   Données : football-data.co.uk, 7 championnats européens, saisons 2022-23 à 2025-26.
   Cotes d'avant-match relevées par football-data le vendredi (mardi pour les matchs de semaine), cotes de clôture juste avant le coup d'envoi.
   Cote juste = cote Pinnacle sans marge (normalisation proportionnelle). Paris à 1 u.
   Seuil choisi sur 2022-23 → 2024-25, mesuré une seule fois sur 2025-26.
   Usage : node tools/backtest_sharp.js [dossier_cache] */
const fs = require("fs"), path = require("path");
const cache = process.argv[2] || "/tmp/fdcache";
const SEASONS = ["2223", "2324", "2425", "2526"], DIVS = { E0: "PL", E1: "ELC", SP1: "PD", I1: "SA", D1: "BL1", F1: "FL1", N1: "DED" };
const BIG = ["B365", "BW", "WH"]; // les plus gros bookmakers présents dans les fichiers (Bet 365, Bwin, William Hill)
const OUT = ["H", "D", "A"];

function parse(file) {
  const txt = fs.readFileSync(file, "utf8").replace(/^\uFEFF/, "");
  const lines = txt.split(/\r?\n/).filter(Boolean), head = lines[0].split(",");
  return lines.slice(1).map((l) => { const c = l.split(","), o = {}; head.forEach((h, i) => (o[h] = c[i])); return o; });
}
const num = (x) => { const v = parseFloat(x); return Number.isFinite(v) && v > 1 ? v : null; };
const tri = (r, p) => { const v = OUT.map((k) => num(r[p + k])); return v.every(Boolean) ? v : null; };
const fair = (o) => { const s = o.reduce((a, x) => a + 1 / x, 0); return o.map((x) => 1 / x / s); };

const rows = [];
for (const s of SEASONS) for (const [d, comp] of Object.entries(DIVS)) {
  const f = path.join(cache, `mmz4281_${s}_${d}.csv`); if (!fs.existsSync(f)) continue;
  for (const r of parse(f)) {
    const k = OUT.indexOf(r.FTR); if (k < 0) continue;
    // référence : Pinnacle ; à défaut (football-data ne relève plus Pinnacle après début janvier 2026) la bourse Betfair
    const ps = tri(r, "PS") || tri(r, "BFE"), psc = tri(r, "PSC") || tri(r, "BFEC"); if (!ps || !psc) continue;
    const ref = tri(r, "PS") ? "Pinnacle" : "Betfair";
    const books = {}, close = {};
    for (const b of BIG) { const o = tri(r, b), c = tri(r, b + "C"); if (o) books[b] = o; if (c) close[b] = c; }
    if (!Object.keys(books).length) continue;
    rows.push({ s, comp, k, ref, pPre: fair(ps), pClose: fair(psc), ps, books, close });
  }
}
const r3 = (x) => (Number.isFinite(x) ? Math.round(x * 1000) / 1000 : null);
const mean = (a) => (a.length ? a.reduce((x, y) => x + y, 0) / a.length : null);
function boot(a, n = 2000) { if (a.length < 8) return null; let seed = 7; const rnd = () => ((seed = (seed * 1103515245 + 12345) % 2147483648) / 2147483648); const m = []; for (let i = 0; i < n; i++) { let t = 0; for (let j = 0; j < a.length; j++) t += a[Math.floor(rnd() * a.length)]; m.push(t / a.length); } m.sort((x, y) => x - y); return [r3(m[Math.floor(0.025 * n)]), r3(m[Math.floor(0.975 * n)])]; }

/** Stratégie : pour chaque issue, meilleure cote parmi les gros bookmakers ; parier si cote × probabilité juste Pinnacle − 1 ≥ seuil */
function strat(R, thr, maxOdds) {
  const pl = [], clv = [], byComp = {}; let won = 0, exp = 0, odds = 0;
  for (const r of R) for (let i = 0; i < 3; i++) {
    let best = 0; for (const o of Object.values(r.books)) best = Math.max(best, o[i]);
    if (best > maxOdds || best * r.pPre[i] - 1 < thr) continue;
    const p = r.k === i ? best - 1 : -1; pl.push(p); won += r.k === i ? 1 : 0; exp += r.pPre[i]; odds += best; clv.push(best * r.pClose[i] - 1);
    const b = (byComp[r.comp] = byComp[r.comp] || { paris: 0, u: 0 }); b.paris++; b.u += p;
  }
  return { paris: pl.length, parMatch: r3(pl.length / R.length), gagnes: won, attendus: r3(exp), coteMoy: r3(odds / (pl.length || 1)), unites: r3(pl.reduce((a, x) => a + x, 0)),
    roi: r3(mean(pl)), roiIC: boot(pl), clv: r3(mean(clv)), clvIC: boot(clv), clvPositifs: clv.filter((x) => x > 0).length,
    parChampionnat: Object.fromEntries(Object.entries(byComp).map(([c, b]) => [c, { paris: b.paris, u: r3(b.u), roi: r3(b.u / b.paris) }])) };
}
const past = rows.filter((r) => r.s !== "2526"), test = rows.filter((r) => r.s === "2526");
const grid = [];
for (const thr of [0, 0.01, 0.02, 0.03, 0.05]) for (const maxOdds of [3, 5, 1000]) grid.push({ thr, maxOdds, passe: strat(past, thr, maxOdds) });
// choix sur le passé : meilleur rendement parmi les variantes à au moins 200 paris
const chosen = grid.filter((g) => g.passe.paris >= 200).sort((a, b) => b.passe.roi - a.passe.roi)[0];
const res = { matchs: { passe: past.length, test: test.length, testRefBetfair: test.filter((r) => r.ref === "Betfair").length },
  grille: grid.map((g) => ({ seuil: g.thr, coteMax: g.maxOdds === 1000 ? "toutes" : g.maxOdds, paris: g.passe.paris, unites: g.passe.unites, roi: g.passe.roi, roiIC: g.passe.roiIC, clv: g.passe.clv })),
  retenu: { seuil: chosen.thr, coteMax: chosen.maxOdds, passe: chosen.passe, test: strat(test, chosen.thr, chosen.maxOdds) },
  testToutesVariantes: grid.map((g) => ({ seuil: g.thr, coteMax: g.maxOdds === 1000 ? "toutes" : g.maxOdds, ...(({ paris, unites, roi, roiIC, clv }) => ({ paris, unites, roi, roiIC, clv }))(strat(test, g.thr, g.maxOdds)) })) };

/* ---------------- jouer tôt (cote du vendredi) ou tard (cote de clôture) ? ---------------- */
// Pour chaque gros bookmaker et chaque issue : espérance à la cote d'avant-match et à la cote de clôture, toutes deux jugées à la probabilité juste de clôture.
const bucket = (o) => (o < 1.6 ? "cote < 1,60" : o < 2.5 ? "1,60–2,50" : o < 4 ? "2,50–4" : "≥ 4");
const T = {};
for (const r of rows) for (const b of BIG) {
  const o = r.books[b], c = r.close[b]; if (!o || !c) continue;
  for (let i = 0; i < 3; i++) {
    const key = `${["domicile", "nul", "extérieur"][i]} · ${bucket(o[i])}`;
    const t = (T[key] = T[key] || { n: 0, tot: 0, tard: 0, monte: 0 });
    t.n++; t.tot += o[i] * r.pClose[i] - 1; t.tard += c[i] * r.pClose[i] - 1; t.monte += c[i] > o[i] ? 1 : 0;
  }
}
res.moment = Object.fromEntries(Object.entries(T).sort().map(([k, t]) => [k, { cotes: t.n, espTot: r3(t.tot / t.n), espTard: r3(t.tard / t.n), mieuxTard: r3(t.tard / t.n - t.tot / t.n), coteMonte: r3(t.monte / t.n) }]));
// et pour le favori de chaque match (ce que joue surtout l'outil)
{ let n = 0, tot = 0, tard = 0; const sea = {};
  for (const r of rows) { const b = r.books.B365 ? "B365" : Object.keys(r.books)[0], o = r.books[b], c = r.close[b]; if (!c) continue;
    const i = r.pPre.indexOf(Math.max(...r.pPre)); n++; const a = o[i] * r.pClose[i] - 1, z = c[i] * r.pClose[i] - 1; tot += a; tard += z;
    const e = (sea[r.s] = sea[r.s] || { n: 0, tot: 0, tard: 0 }); e.n++; e.tot += a; e.tard += z; }
  res.momentFavori = { cotes: n, espTot: r3(tot / n), espTard: r3(tard / n), parSaison: Object.fromEntries(Object.entries(sea).map(([s, e]) => [s, { tot: r3(e.tot / e.n), tard: r3(e.tard / e.n) }])) }; }
fs.writeFileSync(path.join(cache, "backtest_sharp.json"), JSON.stringify(res, null, 1));
console.log(JSON.stringify(res, null, 1));
