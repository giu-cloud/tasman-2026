#!/usr/bin/env python3
"""Altri modelli globali sul mar di Tasman, solo vento a 10 m, corse 00 e 12 UTC.
- aifs: ECMWF AIFS, dai dati aperti ECMWF, 0,25 gradi, ogni 6 ore;
- icon, ukmo, gem: da Open-Meteo (corsa scelta con run=), presi a maglia di 0,5 gradi, ogni 3 ore.
Uso: altri.py CARTELLA have.txt     Un modello che non risponde non ferma gli altri.
"""
import datetime as dt, json, math, os, sys, time
import numpy as np, eccodes as ec, requests

OUT, HAVE = sys.argv[1], {x.strip() for x in open(sys.argv[2])}
LA0, LA1, LO0, LO1 = -46, -32, 144, 158
OM = {"icon": ("icon_global", 78), "ukmo": ("ukmo_global_deterministic_10km", 74), "gem": ("gem_global", 54)}
UA = {"User-Agent": "tasman-2026 (personal, non-commercial)"}
os.makedirs(OUT, exist_ok=True)


def chiedi(url, q):
    """Una richiesta a Open-Meteo, con pazienza: se scade o è occupato riprova (la corsa appena uscita a volte risponde piano)."""
    err = "?"
    for tent in range(5):
        try:
            r = requests.get(url, params=q, headers={"User-Agent": "tasman-2026 (personal, non-commercial)"}, timeout=150)
            if r.status_code == 200: return r.json()
            err = f"HTTP {r.status_code}: {r.text[:160]}"
            if r.status_code not in (429, 500, 502, 503, 504): break
            time.sleep(62 if r.status_code == 429 else 20)
        except requests.RequestException as e:
            err = type(e).__name__; print("  riprovo:", err, flush=True); time.sleep(15)
    raise IOError(err)


def corse(n=3):
    t = dt.datetime.now(dt.timezone.utc).replace(minute=0, second=0, microsecond=0, tzinfo=None)
    t -= dt.timedelta(hours=t.hour % 12)
    return [t - dt.timedelta(hours=12 * k) for k in range(n)]


def campo(nome, centro, run, step, lats, lons, val):
    """Un messaggio GRIB2 su griglia regolare, da nord a sud."""
    h = ec.codes_grib_new_from_samples("regular_ll_sfc_grib2")
    try:
        d = {"centre": centro, "dataDate": int(run.strftime("%Y%m%d")), "dataTime": run.hour * 100, "significanceOfReferenceTime": 1,
             "Ni": len(lons), "Nj": len(lats), "latitudeOfFirstGridPointInDegrees": float(lats[0]), "latitudeOfLastGridPointInDegrees": float(lats[-1]),
             "longitudeOfFirstGridPointInDegrees": float(lons[0]), "longitudeOfLastGridPointInDegrees": float(lons[-1]),
             "iDirectionIncrementInDegrees": abs(float(lons[1] - lons[0])), "jDirectionIncrementInDegrees": abs(float(lats[1] - lats[0])),
             "productDefinitionTemplateNumber": 0, "discipline": 0, "parameterCategory": 2, "parameterNumber": 2 if nome == "u" else 3,
             "typeOfFirstFixedSurface": 103, "scaleFactorOfFirstFixedSurface": 0, "scaledValueOfFirstFixedSurface": 10,
             "typeOfSecondFixedSurface": 255, "indicatorOfUnitOfTimeRange": 1, "forecastTime": step, "bitsPerValue": 12}
        for k, v in d.items(): ec.codes_set(h, k, v)
        ec.codes_set_values(h, np.asarray(val, float).ravel())
        return ec.codes_get_message(h)
    finally:
        ec.codes_release(h)


def openmeteo(nome, run):
    api, centro = OM[nome]
    lats, lons = np.arange(LA1, LA0 - .1, -.5), np.arange(LO0, LO1 + .1, .5)
    punti = [(a, o) for a in lats for o in lons]; serie = []; ore = None
    for k in range(0, len(punti), 50):
        p = punti[k:k + 50]
        q = {"latitude": ",".join(f"{a:g}" for a, _ in p), "longitude": ",".join(f"{o:g}" for _, o in p), "hourly": "wind_speed_10m,wind_direction_10m",
             "models": api, "wind_speed_unit": "ms", "timeformat": "unixtime", "timezone": "GMT", "cell_selection": "nearest", "run": run.strftime("%Y-%m-%dT%H:00"), "forecast_days": 7}
        j = chiedi("https://single-runs-api.open-meteo.com/v1/forecast", q); j = j if isinstance(j, list) else [j]
        if len(j) != len(p): raise IOError("punti mancanti")
        for x in j:
            h = x["hourly"]; v = [z for z in h if z.startswith("wind_speed_10m")][0]; d = [z for z in h if z.startswith("wind_direction_10m")][0]
            ore = h["time"]; serie.append((h[v], h[d]))
        time.sleep(5.5)                                      # sotto i 600 punti al minuto
    t0 = int(run.replace(tzinfo=dt.timezone.utc).timestamp()); msg, ultimo = [], -1
    for i, t in enumerate(ore):
        s = (t - t0) // 3600
        if s < 0 or s % 3 or s > 144: continue
        w = np.array([z[0][i] if z[0][i] is not None else np.nan for z in serie], float); g = np.radians([z[1][i] if z[1][i] is not None else np.nan for z in serie])
        if np.isnan(w).any() or np.isnan(g).any():
            if msg: break
            continue
        forma = (len(lats), len(lons)); ultimo = s
        msg += [campo("u", centro, run, s, lats, lons, (-w * np.sin(g)).reshape(forma)), campo("v", centro, run, s, lats, lons, (-w * np.cos(g)).reshape(forma))]
    if ultimo < 120: raise IOError(f"arriva solo a +{ultimo} h")
    return msg


def aifs(run):
    msg = []
    for s in range(0, 145, 6):
        b = f"https://data.ecmwf.int/forecasts/{run:%Y%m%d}/{run:%H}z/aifs-single/0p25/oper/{run:%Y%m%d%H}0000-{s}h-oper-fc"
        r = requests.get(b + ".index", headers=UA, timeout=60)
        if r.status_code != 200: raise IOError(f"indice +{s} h: HTTP {r.status_code}")
        f = {}
        for riga in r.text.splitlines():
            x = json.loads(riga)
            if x.get("param") in ("10u", "10v"):
                a, n = int(x["_offset"]), int(x["_length"])
                g = requests.get(b + ".grib2", headers={**UA, "Range": f"bytes={a}-{a + n - 1}"}, timeout=90); g.raise_for_status()
                h = ec.codes_new_from_message(g.content)
                ni, nj = ec.codes_get(h, "Ni"), ec.codes_get(h, "Nj"); la, lo = ec.codes_get(h, "latitudeOfFirstGridPointInDegrees"), ec.codes_get(h, "longitudeOfFirstGridPointInDegrees")
                v = ec.codes_get_values(h).reshape(nj, ni); ec.codes_release(h)
                lats, lons = la - np.arange(nj) * .25, (lo + np.arange(ni) * .25) % 360
                jj = np.where((lats >= LA0) & (lats <= LA1))[0]; ii = np.where((lons >= LO0) & (lons <= LO1))[0]; ii = ii[np.argsort(lons[ii])]
                f[x["param"]] = (lats[jj], lons[ii], v[np.ix_(jj, ii)])
        for p, c in (("10u", "u"), ("10v", "v")): msg.append(campo(c, 98, run, s, *f[p]))
    return msg


for nome in ("aifs", "icon", "ukmo", "gem"):
    for run in corse():
        n = f"{nome}_{run:%Y%m%d%H}.grb2"
        if n in HAVE:
            print(nome, f"{run:%d/%m %H}Z già presa"); break     # le corse più vecchie non si riprendono
        try:
            m = aifs(run) if nome == "aifs" else openmeteo(nome, run)
            open(os.path.join(OUT, n), "wb").write(b"".join(m)); print(nome, f"{run:%d/%m %H}Z presa, {len(m)} campi")
            if run != corse()[0] or any(x.startswith(nome + "_") for x in HAVE): break
        except Exception as e:
            print(nome, f"{run:%d/%m %H}Z non riuscita: {str(e)[:200]}", flush=True)
