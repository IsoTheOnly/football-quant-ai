/* Campagne de recherche Simulation Claude (20/12/2026) — étape 1 : probabilités du modèle de production rejoué sans fuite.
   Repris de tools/backtest_saison.js. Sortie : data/research/model_rows.json (une ligne par match noté).
   Backtest sur une saison complète (demande d'Iso du 19/12/2026).
   Données : football-data.co.uk, saisons 2022-23 à 2025-26 (championnats européens) et historiques Brésil / Japon / Suisse.
   Protocole chronologique : 2022-23 = historique de départ (non noté) ; apprentissage 07/2023 → 06/2024 ; validation 07/2024 → 06/2025
   (les deux années d'entraînement) ; test 07/2025 → 06/2026 (une année complète, mesurée une seule fois).
   Pour chaque date, seuls les matchs antérieurs servent au calcul (walk-forward).
   Paris à 1 u, cote Bet 365 d'avant-match ; CLV = cote prise × probabilité juste de clôture (Pinnacle sans marge, sinon moyenne) − 1.
   Usage : node tools/backtest_saison.js [dossier_cache] */
process.chdir(require("path").join(__dirname, "..", ".."));
const fs = require("fs"), path = require("path"), cp = require("child_process");
for (const f of ["engine.js", "standings.js", "core.js", "autopilot.js", "etl2.js", "train2.js"]) require(path.join(__dirname, "..", "..", "src", f));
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


const r4 = (x) => (Number.isFinite(x) ? Math.round(x * 1e4) / 1e4 : null);
const key = (m) => `${m.comp}|${m.date}|${m.home}|${m.away}`;
const pre = {}; for (const set of ["train", "val", "test"]) for (const r of out._raw[set]) pre[r.id] = r;
const rowsOut = [];
for (const set of ["train", "val", "test"]) for (const r of out._rows[set]) {
  const m = byId.get(r.id), q = pre[r.id] || {};
  rowsOut.push({ set, key: key(m), comp: r.comp, date: m.date, k: r.k, p3: r.p3.map(r4), pM3: r.pM3 && r.pM3.map(r4), pK3: r.pK3 && r.pK3.map(r4), pO: r4(r.pO), pB: r4(r.pB),
    lh: r4(r.lh), la: r4(r.la), lh0: r4(q.lh), la0: r4(q.la), rho: r4(q.rho), dl: q.dl || null, hg: m.hg, ag: m.ag });
}
fs.writeFileSync("data/research/model_rows.json", JSON.stringify({ protocol: { warmup: "2022-23", train: "2023-07 → 2024-06", val: "2024-07 → 2025-06", test: "2025-07 → 2026-06" },
  drivers: out.drivers, blend: out.blend, blendGoals: out.blendGoals, calibration: out.calibration, tickets: out.tickets && { kappa: out.tickets.kappa }, rows: rowsOut }));
console.error("lignes :", rowsOut.length);
