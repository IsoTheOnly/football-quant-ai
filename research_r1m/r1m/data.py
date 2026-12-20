"""Chargement et normalisation des données football-data.co.uk (gratuites).

Une ligne par match : identité, coup d'envoi UTC, résultat, statistiques, cotes 1N2 / plus-moins 2,5 avant-match et clôture
pour chaque bookmaker présent, et l'heure estimée de relevé des cotes d'avant-match (documentation du fournisseur :
« Friday afternoons for weekend games, Tuesday afternoons for midweek games ») — aucun horodatage n'est inventé :
l'heure de relevé est une hypothèse documentée, et le backtest est marqué « approximation causale ».
"""
from __future__ import annotations
import os, io, urllib.request
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
import numpy as np
import pandas as pd

LEAGUES = {"E0": "PL", "E1": "ELC", "SP1": "PD", "I1": "SA", "D1": "BL1", "F1": "FL1", "N1": "DED"}
SEASONS = ["2122", "2223", "2324", "2425", "2526"]
ROLE = {"2122": "init", "2223": "init", "2324": "dev", "2425": "dev", "2526": "test"}
BASE = "https://football-data.co.uk/mmz4281/{s}/{d}.csv"
LON, PAR, UTC = ZoneInfo("Europe/London"), ZoneInfo("Europe/Paris"), ZoneInfo("UTC")
# bookmakers « 1N2 » susceptibles d'apparaître selon les saisons
BOOKS_1X2 = ["B365", "BW", "IW", "PS", "WH", "VC", "BFD", "BMGM", "BV", "CL", "LB", "1XB", "BFE"]
SOFT_BOOKS = ["B365", "BW", "WH"]  # gros bookmakers grand public présents sur toute la période (WH jusqu'en 2024-25)


def fetch(cache: str) -> dict:
    os.makedirs(cache, exist_ok=True)
    out = {}
    for s in SEASONS:
        for d in LEAGUES:
            p = os.path.join(cache, f"mmz4281_{s}_{d}.csv")
            if not os.path.exists(p) or os.path.getsize(p) < 1000:
                with urllib.request.urlopen(BASE.format(s=s, d=d), timeout=60) as r:
                    open(p, "wb").write(r.read())
            out[(s, d)] = p
    return out


def _num(x):
    v = pd.to_numeric(x, errors="coerce")
    return v.where(v > 1.0)


def collection_time(ko_utc: datetime) -> datetime:
    """Heure estimée du relevé des cotes d'avant-match : vendredi 16:00 (Londres) pour un match du vendredi au lundi,
    mardi 16:00 pour un match du mardi au jeudi (dernier relevé précédant le match). Hypothèse documentée du fournisseur."""
    lo = ko_utc.astimezone(LON)
    wd = lo.weekday()  # 0 lundi … 6 dimanche
    back = {4: 0, 5: 1, 6: 2, 0: 3, 1: 0, 2: 1, 3: 2}[wd]
    day = (lo - timedelta(days=back)).date()
    c = datetime(day.year, day.month, day.day, 16, 0, tzinfo=LON)
    if c >= lo:  # match du vendredi / mardi avant 16:00 : relevé de la veille au plus tard (prudence)
        c = c - timedelta(days=1)
    return c.astimezone(UTC)


def load(cache: str) -> pd.DataFrame:
    files = fetch(cache)
    rows = []
    for (s, d), p in files.items():
        df = pd.read_csv(p, encoding="utf-8-sig", on_bad_lines="skip")
        df = df[df["HomeTeam"].notna() & df["Date"].notna()].copy()
        df["season"], df["div"], df["comp"], df["role"] = s, d, LEAGUES[d], ROLE[s]
        df["src_row"] = np.arange(len(df))
        rows.append(df)
    raw = pd.concat(rows, ignore_index=True, sort=False)
    m = pd.DataFrame({"season": raw["season"], "comp": raw["comp"], "role": raw["role"], "home": raw["HomeTeam"].str.strip(), "away": raw["AwayTeam"].str.strip()})
    dt = pd.to_datetime(raw["Date"], dayfirst=True, errors="coerce")
    tm = raw["Time"].fillna("15:00") if "Time" in raw else pd.Series("15:00", index=raw.index)
    kos = []
    for d0, t0 in zip(dt, tm):
        h, mi = (str(t0).split(":") + ["0"])[:2]
        loc = datetime(d0.year, d0.month, d0.day, int(h), int(mi), tzinfo=LON)
        kos.append(loc.astimezone(UTC))
    m["ko"] = pd.to_datetime(kos, utc=True)
    m["time_missing"] = raw["Time"].isna().values if "Time" in raw else True
    m["date"] = m["ko"].dt.tz_convert(LON).dt.date.astype(str)
    m["fthg"], m["ftag"] = pd.to_numeric(raw["FTHG"], errors="coerce"), pd.to_numeric(raw["FTAG"], errors="coerce")
    m["res"] = raw["FTR"].map({"H": 0, "D": 1, "A": 2})
    for c in ["HS", "AS", "HST", "AST", "HC", "AC", "HF", "AF", "HY", "AY", "HR", "AR"]:
        m[c.lower()] = pd.to_numeric(raw.get(c), errors="coerce")
    for b in BOOKS_1X2 + ["Max", "Avg"]:
        for k, suf in [("pre", ""), ("cl", "C")]:
            cols = [f"{b}{suf}H", f"{b}{suf}D", f"{b}{suf}A"]
            if all(c in raw for c in cols):
                for i, c in enumerate(cols):
                    m[f"o_{b}_{k}_{i}"] = _num(raw[c])
    ou = {"B365": ("B365>2.5", "B365<2.5", "B365C>2.5", "B365C<2.5"), "PS": ("P>2.5", "P<2.5", "PC>2.5", "PC<2.5"),
          "Max": ("Max>2.5", "Max<2.5", "MaxC>2.5", "MaxC<2.5"), "Avg": ("Avg>2.5", "Avg<2.5", "AvgC>2.5", "AvgC<2.5"),
          "BFE": ("BFE>2.5", "BFE<2.5", "BFEC>2.5", "BFEC<2.5")}
    for b, (a, u, ac, uc) in ou.items():
        for k, (x, y) in [("pre", (a, u)), ("cl", (ac, uc))]:
            if x in raw and y in raw:
                m[f"ou_{b}_{k}_0"], m[f"ou_{b}_{k}_1"] = _num(raw[x]), _num(raw[y])
    m["collect"] = pd.to_datetime([collection_time(k.to_pydatetime()) for k in m["ko"]], utc=True)
    m = m.sort_values(["ko", "comp", "home"]).reset_index(drop=True)
    m["mid"] = np.arange(len(m))
    return m


def col(m, b, k, i, kind="o"):
    c = f"{kind}_{b}_{k}_{i}"
    return m[c] if c in m else pd.Series(np.nan, index=m.index)
