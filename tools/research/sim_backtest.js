/* Campagne de recherche Simulation Claude (20/12/2026) — étape 2 : rejouer la simulation sur l'historique.
   - Matchs, résultats, cotes : football-data.co.uk (7 championnats européens, 2023-24 → 2025-26).
   - Probabilités : modèle de production rejoué sans fuite (data/research/model_rows.json, tools/research/model_rows.js).
   - Sélection : la fonction de production buildTicket (src/autopilot.js), mêmes règles que la Simulation Claude.
   - Parcours : mêmes règles que updateClaudeSim (100 €, tout misé, 50 % au coffre jusqu'à 400 €, perte = nouveau parcours).
   Usage : node tools/research/sim_backtest.js <dossier_cache_csv> → data/research/sim_results.json */
process.chdir(require("path").join(__dirname, "..", ".."));
const fs = require("fs"), path = require("path");
for (const f of ["engine.js", "standings.js", "core.js", "autopilot.js", "etl2.js", "train2.js"]) require(path.join(process.cwd(), "src", f));
const P = FQ.P, cache = process.argv[2] || "/tmp/fdcache";
const DIVS = { E0: "PL", E1: "ELC", SP1: "PD", I1: "SA", D1: "BL1", F1: "FL1", N1: "DED" };
const SEASONS = ["2324", "2425", "2526"], BOOKS = ["B365", "BW", "WH"];
const MR = JSON.parse(fs.readFileSync("data/research/model_rows.json", "utf8"));
const KAPPA = JSON.parse(fs.readFileSync("data/trained.json", "utf8")).tickets.kappa || 0; // κ de production
const rowsByKey = new Map(MR.rows.map((r) => [r.key, r]));

/* ------------------------------------------------------------------ données */
const num = (x) => { const v = parseFloat(x); return Number.isFinite(v) && v > 1 ? v : null; };
const tri = (r, p) => { const v = ["H", "D", "A"].map((k) => num(r[p + k])); return v.every(Boolean) ? v : null; };
const duo = (r, o, u) => { const a = num(r[o]), b = num(r[u]); return a && b ? [a, b] : null; };
const fair = (o) => { const s = o.reduce((a, x) => a + 1 / x, 0); return o.map((x) => 1 / x / s); };
function parseCsv(file) {
  const L = fs.readFileSync(file, "utf8").replace(/^\uFEFF/, "").split(/\r?\n/).filter(Boolean), H = L[0].split(",");
  return L.slice(1).map((l) => { const c = l.split(","), o = {}; H.forEach((h, i) => (o[h] = c[i])); return o; });
}
function ukToUtc(dateIso, hhmm) { // heure anglaise → UTC (heure d'été britannique : dernier dimanche de mars → dernier dimanche d'octobre)
  const [y, mo, d] = dateIso.split("-").map(Number), [h, mi] = (hhmm || "15:00").split(":").map(Number);
  const lastSun = (m) => { const x = new Date(Date.UTC(y, m + 1, 0)); return x.getUTCDate() - x.getUTCDay(); };
  const t = Date.UTC(y, mo - 1, d, h, mi), s = Date.UTC(y, 2, lastSun(2), 1), e = Date.UTC(y, 9, lastSun(9), 1);
  return t >= s && t < e ? t - 3600e3 : t;
}
const M = [];
for (const s of SEASONS) for (const [div, comp] of Object.entries(DIVS)) {
  const f = path.join(cache, `mmz4281_${s}_${div}.csv`); if (!fs.existsSync(f)) continue;
  for (const r of parseCsv(f)) {
    if (!r.Date || !r.FTR) continue;
    const [dd, mm, yy] = r.Date.split("/"), date = `${yy.length === 2 ? "20" + yy : yy}-${mm}-${dd}`;
    const k = { H: 0, D: 1, A: 2 }[r.FTR]; if (k === undefined) continue;
    const row = rowsByKey.get(`${comp}|${date}|${r.HomeTeam}|${r.AwayTeam}`); if (!row) continue;
    const sh = tri(r, "PS") || tri(r, "BFE"), shc = tri(r, "PSC") || tri(r, "BFEC"); if (!sh) continue;
    const ouSh = duo(r, "P>2.5", "P<2.5") || duo(r, "BFE>2.5", "BFE<2.5") || duo(r, "Avg>2.5", "Avg<2.5");
    const ouShC = duo(r, "PC>2.5", "PC<2.5") || duo(r, "BFEC>2.5", "BFEC<2.5") || duo(r, "AvgC>2.5", "AvgC<2.5");
    const books = {}; for (const b of BOOKS) { const o = tri(r, b); if (o) books[b] = { x: o, ou: b === "B365" ? duo(r, "B365>2.5", "B365<2.5") : null }; }
    if (!Object.keys(books).length) continue;
    M.push({ id: M.length, set: row.set, season: s, comp, date, ko: ukToUtc(date, r.Time), home: r.HomeTeam, away: r.AwayTeam, k, goals: +r.FTHG + +r.FTAG, hg: +r.FTHG, ag: +r.FTAG,
      p3: row.p3, pM3: row.pM3 || row.p3, pO: row.pO, pK: fair(sh), pKc: shc ? fair(shc) : null, pOK: ouSh ? fair(ouSh) : null, pOKc: ouShC ? fair(ouShC) : null, books });
  }
}
M.sort((a, b) => a.ko - b.ko); M.forEach((m, i) => (m.id = i));
console.error(`matchs : ${M.length} (${["train", "val", "test"].map((s) => s + " " + M.filter((m) => m.set === s).length).join(", ")})`);

/* ------------------------------------------------------------------ sélections candidates (comme ticketCandidates) */
const LBL = { "1N2|1": "1", "1N2|N": "N", "1N2|2": "2", "DC|1N": "1N", "DC|12": "12", "DC|N2": "N2", "Buts|+2.5": "+2.5", "Buts|-2.5": "-2.5" };
function legsOf(m, book, cfg) {
  const b = m.books[book]; if (!b) return [];
  const pp = cfg.prob === "market" ? m.pK : m.p3, pm = m.pM3, pk = m.pK, hc = cfg.haircut || 0, out = [];
  const add = (market, sel, odds, p, pMo, pMk, pFair, pClose, won) => {
    if (!(odds > 1) || !Number.isFinite(p)) return;
    odds = Math.floor(odds * (1 - hc) * 100) / 100;
    const pS = Math.max(0.01, Math.min(0.99, p * (cfg.pShrink ? 1 - cfg.pShrink : 1)));
    out.push({ matchId: m.id, comp: m.comp, date: m.date, market, sel, p: pS, pR: P.robustP(pS, { mo: pMo, mk: pMk }, market, KAPPA), odds, pFair, pClose, won, ev: pS * odds - 1, top: false });
  };
  const won1 = (i) => m.k === i;
  for (let i = 0; i < 3; i++) add("1N2", ["1", "N", "2"][i], b.x[i], pp[i], pm[i], pk[i], m.pK[i], m.pKc ? m.pKc[i] : null, won1(i));
  const dc = P.dcOdds({ h: b.x[0], d: b.x[1], a: b.x[2] }, 1), pair = { "1N": [0, 1], "12": [0, 2], N2: [1, 2] };
  for (const [s, [i, j]] of Object.entries(pair)) add("DC", s, dc[s], pp[i] + pp[j], pm[i] + pm[j], pk[i] + pk[j], m.pK[i] + m.pK[j], m.pKc ? m.pKc[i] + m.pKc[j] : null, won1(i) || won1(j));
  if (b.ou && m.pOK) { // buts : production = marché (poids du modèle 0)
    add("Buts", "+2.5", b.ou[0], cfg.prob === "market" ? m.pOK[0] : m.pOK[0], m.pO, m.pOK[0], m.pOK[0], m.pOKc ? m.pOKc[0] : null, m.goals > 2.5);
    add("Buts", "-2.5", b.ou[1], m.pOK[1], 1 - m.pO, m.pOK[1], m.pOK[1], m.pOKc ? m.pOKc[1] : null, m.goals < 2.5);
  }
  return out.filter((c) => (!cfg.markets || cfg.markets.includes(c.market)) && P.legOk(cfg.sc, c) && (!cfg.edge && cfg.edge !== 0 || c.odds * c.pFair - 1 >= cfg.edge));
}

/* ------------------------------------------------------------------ rejeu chronologique */
const SLOTS_H = [5.9, 17.9]; // cycles 06:54 / 18:54 Paris ≈ 05:54 / 17:54 UTC
function* slots(fromMs, toMs) { const d0 = new Date(fromMs); d0.setUTCHours(0, 0, 0, 0); for (let t = d0.getTime(); t < toMs; t += 864e5) for (const h of SLOTS_H) { const s = t + h * 3600e3; if (s >= fromMs && s < toMs) yield s; } }
function pickTicket(cands, cfg) {
  let best = null;
  for (const b of BOOKS) {
    const c = cands.filter((x) => x.book === b); if (!c.length) continue;
    const tk = P.buildTicket(c, cfg.sc, { pool: 120, beam: 300, objective: cfg.objective });
    if (!tk) continue; tk.book = b;
    if (!best || tk.pRobust > best.pRobust * 1.1 || (tk.pRobust >= best.pRobust * 0.9 && tk.pRobust * tk.totalOdds > best.pRobust * best.totalOdds)) best = tk;
  }
  return best;
}
function replay(cfg, from, to, opt) {
  const o = opt || {}, list = M.filter((m) => m.ko >= from - 4 * 864e5 && m.ko < to + 4 * 864e5 && (!o.compsOut || !o.compsOut.includes(m.comp)));
  const tickets = []; let busyUntil = from, i0 = 0;
  for (const s of slots(from, to)) {
    if (s < busyUntil) continue;
    const today = new Date(s).toISOString().slice(0, 10), lim = Date.parse(today + "T00:00:00Z") + (3 + 1) * 864e5; // date ≤ aujourd'hui + 3 jours
    while (i0 < list.length && list[i0].ko <= s + 30 * 60e3) i0++;
    const cands = [];
    for (let i = i0; i < list.length && list[i].ko < lim; i++) for (const b of BOOKS) for (const c of legsOf(list[i], b, cfg)) { c.book = b; cands.push(c); }
    if (!cands.length) continue;
    const tk = pickTicket(cands, cfg); if (!tk) continue;
    const legs = tk.legs.map((l) => l), won = legs.every((l) => l.won), end = Math.max(...legs.map((l) => M[l.matchId].ko)) + 2 * 3600e3;
    const pClose = legs.every((l) => Number.isFinite(l.pClose)) ? legs.reduce((a, l) => a * l.pClose, 1) : null;
    const pFair = legs.reduce((a, l) => a * l.pFair, 1);
    tickets.push({ at: s, end, n: legs.length, odds: tk.totalOdds, p: tk.pJoint, pR: tk.pRobust, pFair, pClose, won, book: tk.book,
      evFair: pFair * tk.totalOdds - 1, evClose: pClose !== null ? pClose * tk.totalOdds - 1 : null, comps: [...new Set(legs.map((l) => l.comp))], markets: legs.map((l) => l.market + "|" + l.sel), legOdds: legs.map((l) => l.odds) });
    busyUntil = end;
  }
  return tickets;
}

/* ------------------------------------------------------------------ parcours (règles de updateClaudeSim) */
const C = P.CLAUDE_SIM, MIL = [500, 1000, 5000, 10000, 50000, 100000, 1e6];
const r2 = (x) => Math.round(x * 100) / 100;
function parcours(seq) { // seq : [{won, odds}]
  let cap = C.start, runSafe = 0, safe = 0, injected = C.start, peak = cap, streak = 0, best = 0, runs = [{ peak: cap, wins: 0, safeFull: false }];
  for (const t of seq) {
    const R = runs[runs.length - 1];
    if (t.won) {
      const pay = r2(cap * t.odds), ts = runSafe < C.safeTarget ? Math.min(r2(pay * C.safeShare), r2(C.safeTarget - runSafe)) : 0;
      runSafe = r2(runSafe + ts); safe = r2(safe + ts); cap = r2(pay - ts); R.peak = Math.max(R.peak, cap); R.wins++; R.safeFull = runSafe >= C.safeTarget; peak = Math.max(peak, cap); streak++; best = Math.max(best, streak);
      if (cap >= C.goal) { R.goal = true; cap = C.start; runSafe = 0; injected += C.start; runs.push({ peak: cap, wins: 0, safeFull: false }); streak = 0; } // objectif atteint : nouveau parcours
    } else { cap = C.start; runSafe = 0; injected += C.start; runs.push({ peak: cap, wins: 0, safeFull: false }); streak = 0; }
  }
  const net = r2(safe + cap - injected);
  return { tickets: seq.length, runs: runs.length, safesFull: runs.filter((r) => r.safeFull).length, safe, injected, capitalEnd: cap, net, roi: r2(net / injected), peak, bestStreak: best,
    milestones: Object.fromEntries(MIL.map((x) => [x, runs.filter((r) => r.peak >= x).length])) };
}
const mean = (a) => (a.length ? a.reduce((x, y) => x + y, 0) / a.length : null);
const r3 = (x) => (Number.isFinite(x) ? Math.round(x * 1000) / 1000 : null);
function boot(a, n) { if (a.length < 8) return null; let seed = 11; const rnd = () => ((seed = (seed * 1103515245 + 12345) % 2147483648) / 2147483648); const m = []; for (let i = 0; i < (n || 2000); i++) { let t = 0; for (let j = 0; j < a.length; j++) t += a[Math.floor(rnd() * a.length)]; m.push(t / a.length); } m.sort((x, y) => x - y); return [r3(m[Math.floor(0.025 * m.length)]), r3(m[Math.floor(0.975 * m.length)])]; }
function summary(T) {
  const roi = T.map((t) => (t.won ? t.odds - 1 : -1)), ec = T.map((t) => t.evClose).filter(Number.isFinite), ef = T.map((t) => t.evFair);
  return { tickets: T.length, gagnes: T.filter((t) => t.won).length, attendusModele: r3(T.reduce((a, t) => a + t.p, 0)), attendusMarche: r3(T.reduce((a, t) => a + t.pFair, 0)),
    taux: r3(mean(T.map((t) => (t.won ? 1 : 0)))), coteMoy: r3(mean(T.map((t) => t.odds))), selMoy: r3(mean(T.map((t) => t.n))),
    roiTicket: r3(mean(roi)), roiIC: boot(roi), evAvantMatch: r3(mean(ef)), evCloture: r3(mean(ec)), evClotureIC: boot(ec), parcours: parcours(T) };
}
/* Probabilité qu'un parcours atteigne chaque palier, à partir de la chance et de la cote des tickets (analytique, tickets tirés au hasard dans la liste) */
function milestoneOdds(T, mode) {
  const q = mode === "close" ? mean(T.map((t) => (Number.isFinite(t.pClose) ? t.pClose : t.pFair))) : mean(T.map((t) => (t.won ? 1 : 0))), o = Math.exp(mean(T.map((t) => Math.log(t.odds))));
  let cap = C.start, rs = 0, n = 0; const need = {};
  while (cap < C.goal && n < 400) { const pay = cap * o, ts = rs < C.safeTarget ? Math.min(pay * C.safeShare, C.safeTarget - rs) : 0; rs += ts; cap = pay - ts; n++; for (const x of MIL) if (cap >= x && !need[x]) need[x] = n; }
  return { chanceTicket: r3(q), coteGeo: r3(o), gainsNecessaires: need, probaParParcours: Object.fromEntries(MIL.map((x) => [x, need[x] ? Number(Math.pow(q, need[x]).toPrecision(3)) : 0])) };
}
/* Bootstrap par blocs de tickets consécutifs (ne suppose pas l'indépendance) : distribution des parcours sur une saison */
function blockBoot(T, n, block) {
  let seed = 5; const rnd = () => ((seed = (seed * 1103515245 + 12345) % 2147483648) / 2147483648);
  const nets = [], peaks = [], runsN = [], full = []; const mil = Object.fromEntries(MIL.map((x) => [x, 0]));
  for (let it = 0; it < n; it++) {
    const seq = []; while (seq.length < T.length) { const s = Math.floor(rnd() * T.length); for (let j = 0; j < block && seq.length < T.length; j++) seq.push(T[(s + j) % T.length]); }
    const p = parcours(seq); nets.push(p.net); peaks.push(p.peak); runsN.push(p.runs); full.push(p.safesFull);
    for (const x of MIL) if (p.peak >= x) mil[x]++;
  }
  const q = (a, f) => { const s = a.slice().sort((x, y) => x - y); return s[Math.floor(f * (s.length - 1))]; };
  return { tirages: n, bloc: block, net: { p05: q(nets, 0.05), median: q(nets, 0.5), p95: q(nets, 0.95), probaPositif: r3(nets.filter((x) => x > 0).length / n) }, parcoursMedian: q(runsN, 0.5), coffresPleinsMedian: q(full, 0.5),
    capitalMaxMedian: q(peaks, 0.5), probaSaisonAtteint: Object.fromEntries(MIL.map((x) => [x, r3(mil[x] / n)])) };
}

/* ------------------------------------------------------------------ variantes (définies avant tout test) */
const SC0 = Object.assign({}, C.sc);
const V = {
  B0: { name: "Baseline actuelle (favoris nets ≥ 60 %, cote ≤ 1,60 par sélection)", sc: SC0 },
  B1: { name: "Version des parcours 1 à 3 (chance ≥ 40 %, cote ≤ 50 par sélection)", sc: Object.assign({}, SC0, { maxLegOdds: 50, legPMin: 0.4 }) },
  M0: { name: "Baseline, probabilités du marché seul (sans le modèle)", sc: SC0, prob: "market" },
};
const GRID = [];
for (const maxLegs of [1, 2, 3]) GRID.push({ fam: "L", id: `L${maxLegs}`, name: `Baseline limitée à ${maxLegs} sélection(s)`, sc: Object.assign({}, SC0, { maxLegs, maxLegOdds: maxLegs === 1 ? 50 : maxLegs === 2 ? 3 : 2.2, legPMin: maxLegs === 1 ? 0.3 : 0.45 }) });
for (const e of [0, 0.01, 0.02, 0.03]) for (const mx of [1.6, 2.5, 5]) for (const pm of [0.3, 0.45, 0.6]) GRID.push({ fam: "E", id: `E${e}_${mx}_${pm}`, name: `Bons prix : cote ≥ cote juste +${100 * e} %, cote ≤ ${mx}, chance ≥ ${100 * pm} %`, edge: e, sc: Object.assign({}, SC0, { maxLegOdds: mx, legPMin: pm }) });
for (const pm of [0.45, 0.6, 0.7]) for (const mx of [1.6, 2.5]) GRID.push({ fam: "X", id: `X${pm}_${mx}`, name: `Espérance maximale (chance ≥ ${100 * pm} %, cote ≤ ${mx})`, objective: "ev", sc: Object.assign({}, SC0, { maxLegOdds: mx, legPMin: pm }) });
for (const mk of [["1N2"], ["1N2", "DC"]]) GRID.push({ fam: "K", id: `K${mk.join("+")}`, name: `Baseline, marchés ${mk.join(" + ")} seulement`, markets: mk, sc: SC0 });

const T0 = Date.parse("2023-07-01T00:00:00Z"), T1 = Date.parse("2024-07-01T00:00:00Z"), T2 = Date.parse("2025-07-01T00:00:00Z"), T3 = Date.parse("2026-07-01T00:00:00Z");
// mode exploratoire (hors protocole, n'écrit rien) : node sim_backtest.js <cache> explore ID…  → résultats 2025-26 de configurations NON retenues, pour information
if (process.argv[3] === "explore") {
  for (const id of process.argv.slice(4)) { const cfg = GRID.find((g) => g.id === id) || V[id]; const T = replay(cfg, T2, T3); const S = summary(T); console.log(id, JSON.stringify(Object.assign({}, S, { parcours: undefined })), JSON.stringify(S.parcours)); }
  process.exit(0);
}
const res = { protocole: { appr: "2023-07 → 2024-06", valid: "2024-07 → 2025-06", test: "2025-07 → 2026-06 (ouvert une seule fois, après gel)", kappa: KAPPA,
  critere: "fixé avant le test : espérance moyenne des tickets à la cote juste de clôture (Pinnacle, Betfair après janvier 2026), au moins 60 tickets sur les deux années ; départage : rendement réalisé" }, dev: {}, wf: {} };
const t0 = Date.now();
for (const [id, cfg] of Object.entries(V)) { const T = replay(cfg, T0, T2); res.dev[id] = Object.assign({ name: cfg.name }, summary(T)); console.error(id, Math.round((Date.now() - t0) / 1000) + " s"); }
for (const cfg of GRID) {
  const Ta = replay(cfg, T0, T1), Tb = replay(cfg, T1, T2);
  res.dev[cfg.id] = Object.assign({ name: cfg.name, fam: cfg.fam }, summary(Ta.concat(Tb)));
  res.wf[cfg.id] = { appr: summary(Ta), valid: summary(Tb) };
  console.error(cfg.id, res.dev[cfg.id].tickets, res.dev[cfg.id].evCloture, Math.round((Date.now() - t0) / 1000) + " s");
}
// choix figé avant le test : meilleur de chaque famille puis champion global (critère pré-enregistré)
const elig = (id) => res.dev[id].tickets >= 60 && Number.isFinite(res.dev[id].evCloture);
const byFam = {};
for (const g of GRID) if (elig(g.id) && (!byFam[g.fam] || res.dev[g.id].evCloture > res.dev[byFam[g.fam]].evCloture || (res.dev[g.id].evCloture === res.dev[byFam[g.fam]].evCloture && res.dev[g.id].roiTicket > res.dev[byFam[g.fam]].roiTicket))) byFam[g.fam] = g.id;
// walk-forward : le choix fait sur 2023-24 seul tient-il en 2024-25 ?
const wfPick = {}; for (const g of GRID) if (res.wf[g.id].appr.tickets >= 30 && (!wfPick[g.fam] || res.wf[g.id].appr.evCloture > res.wf[wfPick[g.fam]].appr.evCloture)) wfPick[g.fam] = g.id;
res.walkForward = Object.fromEntries(Object.entries(wfPick).map(([f, id]) => [f, { choisiSur2023_24: id, appr: res.wf[id].appr.evCloture, valid2024_25: res.wf[id].valid.evCloture, roiValid: res.wf[id].valid.roiTicket, ticketsValid: res.wf[id].valid.tickets }]));
const champion = Object.values(byFam).sort((a, b) => res.dev[b].evCloture - res.dev[a].evCloture)[0];
res.gel = { at: new Date().toISOString(), meilleursParFamille: byFam, champion, configChampion: GRID.find((g) => g.id === champion) };
fs.writeFileSync("data/research/sim_freeze.json", JSON.stringify(res.gel, null, 1)); // gel écrit AVANT l'ouverture de 2025-26
console.error("gel :", JSON.stringify(res.gel.meilleursParFamille), "champion", champion);

/* ------------------------------------------------------------------ test final 2025-26 (une seule fois) */
const finalists = { B0: V.B0, B1: V.B1, M0: V.M0 }; for (const id of new Set(Object.values(byFam))) finalists[id] = GRID.find((g) => g.id === id);
res.test = {}; const testT = {};
for (const [id, cfg] of Object.entries(finalists)) { testT[id] = replay(cfg, T2, T3); res.test[id] = Object.assign({ name: cfg.name }, summary(testT[id])); }

/* ------------------------------------------------------------------ parcours : paliers, bootstrap, date de départ */
res.paliers = {}; res.bootstrap = {}; res.depart = {};
for (const id of Object.keys(finalists)) {
  const Tall = replay(finalists[id], T0, T2).concat(testT[id]);
  res.paliers[id] = { realise: milestoneOdds(Tall, "real"), coteJusteCloture: milestoneOdds(Tall, "close") };
  res.bootstrap[id] = blockBoot(testT[id], 4000, 5);
  // sensibilité à la date de départ : un départ chaque semaine de 2025-26
  const outs = []; for (let s = T2; s < T3 - 30 * 864e5; s += 7 * 864e5) outs.push(parcours(testT[id].filter((t) => t.at >= s)));
  res.depart[id] = { departs: outs.length, netMin: Math.min(...outs.map((x) => x.net)), netMedian: outs.map((x) => x.net).sort((a, b) => a - b)[Math.floor(outs.length / 2)], netMax: Math.max(...outs.map((x) => x.net)), partPositif: r3(outs.filter((x) => x.net > 0).length / outs.length), meilleurPalier: Math.max(...outs.map((x) => x.peak)) };
}

/* ------------------------------------------------------------------ contre-tests (sur le test 2025-26) */
res.contre = {};
for (const id of Object.keys(finalists)) {
  const cfg = finalists[id], out = {};
  for (const hc of [0.03, 0.05]) out[`cotes −${100 * hc} % (marges françaises)`] = summary(replay(Object.assign({}, cfg, { haircut: hc }), T2, T3));
  out["probabilités surestimées de 5 %"] = summary(replay(Object.assign({}, cfg, { pShrink: 0.05 }), T2, T3));
  const Tt = testT[id], half = Tt.filter((t) => t.at < Date.parse("2026-01-01")), half2 = Tt.filter((t) => t.at >= Date.parse("2026-01-01"));
  out["1re moitié de saison"] = summary(half); out["2e moitié de saison"] = summary(half2);
  const top = Tt.filter((t) => t.won).sort((a, b) => b.odds - a.odds).slice(0, Math.ceil(0.05 * Tt.length)); out["sans les 5 % de gains les plus élevés"] = summary(Tt.filter((t) => !top.includes(t)));
  for (const c of Object.values(DIVS)) out[`sans ${c}`] = (({ tickets, taux, roiTicket, evCloture }) => ({ tickets, taux, roiTicket, evCloture }))(summary(replay(cfg, T2, T3, { compsOut: [c] })));
  res.contre[id] = out;
}
res.nbConfigsTestees = Object.keys(V).length + GRID.length;
res.secondes = Math.round((Date.now() - t0) / 1000);
fs.writeFileSync("data/research/sim_results.json", JSON.stringify(res, null, 1));
console.error("terminé en", res.secondes, "s");
