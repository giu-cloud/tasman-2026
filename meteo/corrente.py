#!/usr/bin/env python3
"""Corrente di superficie (maree comprese) lungo la costa del NSW e della Tasmania, da Open-Meteo Marine, una volta al giorno.
Uso: corrente.py CARTELLA have.txt"""
import os, sys, time, datetime as dt
import numpy as np, eccodes as ec, requests
OUT, HAVE = sys.argv[1], {x.strip() for x in open(sys.argv[2])}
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


LATS, LONS = np.arange(-33, -44.1, -.25), np.arange(147, 155.1, .25)
oggi = dt.datetime.now(dt.timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0, tzinfo=None)
nome = f"corrente_{oggi:%Y%m%d%H}.grb2"
if nome in HAVE: print("corrente: di oggi già presa"); sys.exit()
os.makedirs(OUT, exist_ok=True)
punti = [(a, o) for a in LATS for o in LONS]; serie = []; ore = None
for k in range(0, len(punti), 50):
    p = punti[k:k + 50]
    q = {"latitude": ",".join(f"{a:g}" for a, _ in p), "longitude": ",".join(f"{o:g}" for _, o in p), "hourly": "ocean_current_velocity,ocean_current_direction",
         "wind_speed_unit": "ms", "timeformat": "unixtime", "timezone": "GMT", "cell_selection": "sea", "forecast_days": 7}
    j = chiedi("https://marine-api.open-meteo.com/v1/marine", q); j = j if isinstance(j, list) else [j]
    if len(j) != len(p): sys.exit("corrente: punti mancanti")
    for x in j:
        f = {"km/h": 1 / 3.6, "m/s": 1.0, "kn": .514444, "mp/h": .44704}[x["hourly_units"]["ocean_current_velocity"]]
        n = lambda l: np.array([np.nan if z is None else z for z in l], float)
        v, d = n(x["hourly"]["ocean_current_velocity"]) * f, np.radians(n(x["hourly"]["ocean_current_direction"]))
        ore = x["hourly"]["time"]; serie.append((v * np.sin(d), v * np.cos(d)))        # direzione verso cui va
    time.sleep(5.5)
S = np.array(serie); print("corrente: punti con dati", int((~np.isnan(S[:, 0, 0])).sum()), "su", len(punti))
t0 = int(oggi.replace(tzinfo=dt.timezone.utc).timestamp()); msg = []; n = 0
for i, t in enumerate(ore):
    s = (t - t0) // 3600
    if s < 0 or s > 150: continue
    if np.isnan(S[:, 0, i]).mean() > .5: break
    n = s
    for c, num in ((0, 2), (1, 3)):
        h = ec.codes_grib_new_from_samples("regular_ll_sfc_grib2")
        for a, b in {"discipline": 10, "centre": 85, "dataDate": int(oggi.strftime("%Y%m%d")), "dataTime": 0, "Ni": len(LONS), "Nj": len(LATS),
                     "latitudeOfFirstGridPointInDegrees": float(LATS[0]), "latitudeOfLastGridPointInDegrees": float(LATS[-1]), "longitudeOfFirstGridPointInDegrees": float(LONS[0]),
                     "longitudeOfLastGridPointInDegrees": float(LONS[-1]), "iDirectionIncrementInDegrees": .25, "jDirectionIncrementInDegrees": .25,
                     "productDefinitionTemplateNumber": 0, "parameterCategory": 1, "parameterNumber": num, "typeOfFirstFixedSurface": 160, "scaleFactorOfFirstFixedSurface": 0,
                     "scaledValueOfFirstFixedSurface": 0, "typeOfSecondFixedSurface": 255, "indicatorOfUnitOfTimeRange": 1, "forecastTime": s, "bitmapPresent": 1, "missingValue": 9999, "bitsPerValue": 12}.items():
            ec.codes_set(h, a, b)
        ec.codes_set_values(h, np.where(np.isnan(S[:, c, i]), 9999, S[:, c, i])); msg.append(ec.codes_get_message(h)); ec.codes_release(h)
if n < 100: sys.exit(f"corrente: arriva solo a +{n} h")
open(os.path.join(OUT, nome), "wb").write(b"".join(msg))
m = np.nanmean(S[:, :, :120], axis=2); f = np.hypot(m[:, 0], m[:, 1]) / .514444; k = int(np.nanargmax(f))
print(f"{nome}: {len(msg)} campi, fino a +{n} h; media su 5 giorni al massimo {f[k]:.1f} nodi a {punti[k]}, verso {np.degrees(np.arctan2(m[k, 0], m[k, 1])) % 360:.0f} gradi")
