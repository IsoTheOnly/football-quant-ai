/* Backtest sur une saison complète (demande d'Iso du 19/12/2026).
   Données : football-data.co.uk, saisons 2022-23 à 2025-26 (championnats européens) et historiques Brésil / Japon / Suisse.
   Protocole chronologique : 2022-23 = historique de départ (non noté) ; apprentissage 07/2023 → 06/2024 ; validation 07/2024 → 06/2025
   (les deux années d'entraînement) ; test 07/2025 → 06/2026 (une année complète, mesurée une seule fois).
   Pour chaque date, seuls les matchs antérieurs servent au calcul (walk-forward).
   Paris à 1 u, cote Bet 365 d'avant-match ; CLV = cote prise × probabilité juste de clôture (Pinnacle sans marge, sinon moyenne) − 1.
   Usage : node tools/backtest_saison.js [dossier_cache] */
process.chdir(require("path").join(__dirname, ".."));
const fs = require("fs"), path = require("path"), cp = require("child_process");
for (const f of ["engine.js", "standings.js", "core.js", "autopilot.js", "etl2.js", "train2.js"]) require(path.join(__dirname, "..", "src", f));
const E = FQ.ETL;
const cache = process.argv[2] || "/tmp/fdcache"; fs.mkdirSync(cache, { recursive: true });
const files = [];
for (const s of ["2223", "2324", "2425", "2526"]) for (const d of ["E0", "E1", "SP1", "I1", "D1", "F1", "N1"]) files.push(`mmz4281/${s}/${d}.csv`);
files.push("new/BRA.csv", "new/JPN.csv", "new/SWZ.csv");
const got = {};
for (const k of files) {
  const p = path.join(cache, k.replace(/\//g, "_"));
  if (!fs.existsSync(p)) cp.execFileSync("curl", ["-s", "-m", "60", "-o", p, E.fdUrl(k)]);
  got[k] = fs.readFileSync(p, "utf8");
}
const raw = E.emptyRaw(); E.mergeFD(raw, got, "2026-12-19T00:00:00Z");
// pas d'historique ESPN aussi ancien : chaque ligne football-data devient aussi la rencontre de base (statut F, saison déduite de la date),
// puis la jointure habituelle y rattache les cotes d'avant-match et de clôture (mêmes noms d'équipes, même score)
{ let n = 0; const seasonOf = (d) => { const y = +d.slice(0, 4), m = +d.slice(5, 7); const a = m >= 7 ? y : y - 1; return `${a}-${String((a + 1) % 100).padStart(2, "0")}`; };
  for (const [k, rows] of Object.entries(raw.fd)) { if (/SWZ|fixtures/.test(k)) continue;
    for (const r of rows) { if (r[5] === null) continue; const comp = E.FD_FILES[r[0]]; if (!comp || comp === "SSL") continue;
      const st = (raw.espn[comp] = raw.espn[comp] || {}); const id = "fd" + (++n);
      st[id] = [id, r[1] + "T" + ((r[2] || "15:00") + ":00").slice(0, 5) + ":00Z", r[3], r[4], r[5], r[6], "F", 0, seasonOf(r[1]) + "-fd", null, null, null, null, null]; } } }
const M = FQ.buildMatches(E.build(raw), "2026-07-01").filter((m) => m.date < "2026-07-01");
const byId = new Map(M.map((m) => [m.id, m]));
const comps = ["PL", "PD", "FL1", "SA", "BL1", "DED", "ELC", "BSA", "J1", "SSL"];
console.error("matchs joués :", M.filter((m) => m.hg !== null).length);
const out = FQ.T.run(M, { trainFrom: "2023-07-01", valFrom: "2024-07-01", trainTo: "2025-07-01", testTo: "2026-07-01", comps, grid: true, keepRows: true, onLog: (t) => console.error(t) });

/* ------------------------------------------------------------ évaluation */
const r3 = (x) => (Number.isFinite(x) ? Math.round(x * 1000) / 1000 : null);
const mean = (a) => (a.length ? a.reduce((x, y) => x + y, 0) / a.length : null);
const ci = (a) => (a.length >= 8 ? FQ.T.bootRoi(a, 1000).map(r3) : null);
const ll = (p, k) => -Math.log(Math.max(1e-9, p[k]));
const fair = (o) => { const s = 1 / o[0] + 1 / o[1] + 1 / o[2]; return o.map((x) => 1 / x / s); };
function closeFair(r) { const m = byId.get(r.id); const c = (m && m.closeRef) || (m && m.close) || null; if (!c) return r.c ? fair(r.c) : null; return fair([c.h, c.d, c.a]); }
function evalSet(rows) {
  const R = rows.filter((r) => r.o && !r.oIsClose);
  const res = {};
  res.n = R.length;
  res.ll = { final: r3(mean(R.map((r) => ll(r.p3, r.k)))), marche: r3(mean(R.map((r) => ll(r.pK3, r.k)))), modeleSeul: r3(mean(R.map((r) => ll(r.pM3, r.k)))) };
  const dl = R.map((r) => ll(r.p3, r.k) - ll(r.pK3, r.k)); res.ll.ecartVsMarche = { moy: r3(mean(dl)), ic: FQ.T.bootRoi(dl, 1000).map((x) => Math.round(x * 1e4) / 1e4) };
  res.reussiteFavori = r3(mean(R.map((r) => (r.p3.indexOf(Math.max(...r.p3)) === r.k ? 1 : 0))));
  const strat = {
    "favori (issue la plus probable)": (r) => [r.p3.indexOf(Math.max(...r.p3))],
    "favori ≥ 55 %": (r) => { const i = r.p3.indexOf(Math.max(...r.p3)); return r.p3[i] >= 0.55 ? [i] : []; },
    "favori ≥ 65 %": (r) => { const i = r.p3.indexOf(Math.max(...r.p3)); return r.p3[i] >= 0.65 ? [i] : []; },
    "value ≥ 2 % (cote ≤ 4)": (r) => [0, 1, 2].filter((i) => r.p3[i] * r.o[i] - 1 >= 0.02 && r.o[i] <= 4),
    "value ≥ 5 % (cote ≤ 4)": (r) => [0, 1, 2].filter((i) => r.p3[i] * r.o[i] - 1 >= 0.05 && r.o[i] <= 4),
    "value ≥ 5 % (toutes cotes)": (r) => [0, 1, 2].filter((i) => r.p3[i] * r.o[i] - 1 >= 0.05),
    "value ≥ 10 % (toutes cotes)": (r) => [0, 1, 2].filter((i) => r.p3[i] * r.o[i] - 1 >= 0.1),
  };
  res.strategies = {};
  for (const [name, f] of Object.entries(strat)) {
    const pl = [], clv = [], byComp = {}; let won = 0, exp = 0, odds = 0;
    for (const r of R) for (const i of f(r)) {
      const p = r.k === i ? r.o[i] - 1 : -1; pl.push(p); won += r.k === i ? 1 : 0; exp += r.p3[i]; odds += r.o[i];
      const cf = closeFair(r); if (cf) clv.push(r.o[i] * cf[i] - 1);
      const b = (byComp[r.comp] = byComp[r.comp] || { paris: 0, u: 0 }); b.paris++; b.u += p;
    }
    res.strategies[name] = { paris: pl.length, gagnes: won, attendus: r3(exp), coteMoy: r3(odds / (pl.length || 1)), unites: r3(pl.reduce((a, x) => a + x, 0)), roi: r3(mean(pl)), roiIC: ci(pl),
      clv: r3(mean(clv)), clvIC: ci(clv), clvPositifs: clv.filter((x) => x > 0).length,
      parChampionnat: Object.fromEntries(Object.entries(byComp).map(([c, b]) => [c, { paris: b.paris, u: r3(b.u), roi: r3(b.u / b.paris) }])) };
  }
  return res;
}
const rows = out._rows;
const report = { protocole: { historique: "2022-23 (non noté)", apprentissage: "07/2023 → 06/2024", validation: "07/2024 → 06/2025", test: "07/2025 → 06/2026" },
  poidsModele: { global: out.blend.w, accepte: out.blend.accepted, parChampionnat: out.blend.byComp },
  apprentissage: evalSet(rows.train), validation: evalSet(rows.val), test: evalSet(rows.test), secondes: out.summary.seconds };
fs.writeFileSync(path.join(cache, "backtest_saison.json"), JSON.stringify(report, null, 1));
console.log(JSON.stringify(report, null, 1));
