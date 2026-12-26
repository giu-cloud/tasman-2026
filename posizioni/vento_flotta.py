#!/usr/bin/env python3
"""Quale modello ci azzecca adesso, letto dalle barche.

Quando una barca stramba o vira passa da una rotta all'altra ai due lati del vento: la bisettrice delle due rotte è la direzione
del vento vero, senza bisogno della polare. Qui si trovano le strambate e le virate di tutta la flotta, se ne ricava il vento e
si confronta con quello di ogni modello nello stesso posto e alla stessa ora.
Limiti: solo direzione, non forza; una manovra sola sbaglia anche di 15-20 gradi, quindi si guarda la mediana di almeno 6 barche;
la corrente di traverso sposta la bisettrice di qualche grado. Vale lì e in quelle ore: non cambia i pesi della rotta ideale.
Ogni manovra si confronta una volta sola, con le corse che c'erano quando è stata vista: le corse uscite dopo non la correggono.
Uso: vento_flotta.py tracce.json flotta.json CARTELLA_ROTTE prima.json dopo.json"""
import json, math, os, re, sys
VIA = 1798250400
SEGUITE = ["Challenge", "Navy One", "Wings", "Sticky"]
MODELLI = ["ecmwf", "aifs", "gfs", "icon", "ukmo", "gem"]
ORE, MIGLIA, MINIMO, VICINO = 3, 25, 6, 5
D = lambda a, b: (a - b + 180) % 360 - 180
med = lambda v: (sorted(v)[(len(v) - 1) // 2] + sorted(v)[len(v) // 2]) / 2


def vento(w, la, lo, t):
    o = w["ore"]; k = next((i for i in range(len(o) - 1) if o[i] <= t <= o[i + 1]), None)
    y, x = (la - w["lat0"]) / w["passo"], (lo - w["lon0"]) / w["passo"]; i, j = int(y), int(x)
    if k is None or not (0 <= y < w["nlat"] - 1 and 0 <= x < w["nlon"] - 1): return None
    u = v = 0; ft = (t - o[k]) / (o[k + 1] - o[k])
    for kk, p in ((k, 1 - ft), (k + 1, ft)):
        for ii, q in ((i, 1 - y + i), (i + 1, y - i)):
            for jj, r in ((j, 1 - x + j), (j + 1, x - j)):
                z = 2 * (ii * w["nlon"] + jj); d, f = w["dir_forza"][kk][z:z + 2]
                if d is None: return None
                u += p * q * r * f * math.sin(math.radians(d)); v += p * q * r * f * math.cos(math.radians(d))
    return round(math.degrees(math.atan2(u, v)) % 360), round(math.hypot(u, v), 1)


def tratto(a, b):
    c = math.cos(math.radians((a[1] + b[1]) / 2)); x, y = (b[2] - a[2]) * c * 60, (b[1] - a[1]) * 60
    return math.degrees(math.atan2(x, y)) % 360, math.hypot(x, y) / ((b[0] - a[0]) / 3600)


def manovre(nome, t, atteso):
    """Le strambate e le virate di una traccia: quaranta minuti dritti prima, quaranta dopo, velocità simili."""
    out = []
    for i in range(4, len(t) - 4):
        if t[i - 4][0] < VIA + 3600 or any(not 500 <= t[j + 1][0] - t[j][0] <= 1300 for j in range(i - 4, i + 4)): continue
        a, b, c, d, e = t[i - 4], t[i - 1], t[i], t[i + 1], t[i + 4]; p, q = tratto(a, b), tratto(d, e)
        if min(p[1], q[1]) < 4 or max(p[1], q[1]) / min(p[1], q[1]) > 1.35: continue
        if abs(D(tratto(a, t[i - 2])[0], tratto(t[i - 2], b)[0])) > 14 or abs(D(tratto(d, t[i + 2])[0], tratto(t[i + 2], e)[0])) > 14: continue
        g = D(q[0], p[0]); ang = abs(g); asse = (p[0] + g / 2) % 360; w = atteso(c)
        if not 45 <= ang <= 105 or w is None: continue
        # l'asse punta sottovento (strambata) o controvento (virata): lo dice la mediana dei modelli, che qui serve solo a questo
        di_poppa = abs(D(asse + 180, w)) < 90; twd = (asse + 180) % 360 if di_poppa else asse
        if abs(D(twd, w)) > 60 or (not di_poppa and ang < 65): continue
        x = {"t": c[0], "barca": nome, "lat": c[1], "lon": c[2], "vento": round(twd), "angolo": round(ang), "manovra": "strambata" if di_poppa else "virata"}
        if out and x["t"] - out[-1]["t"] < 2400:
            if x["angolo"] > out[-1]["angolo"]: out[-1] = x
        else: out.append(x)
    return out


def main():
    tr, fl, cart, prima, dopo = json.load(open(sys.argv[1])), json.load(open(sys.argv[2]))["barche"], *sys.argv[3:6]
    W = {m: json.load(open(p)) for m in MODELLI if os.path.exists(p := os.path.join(cart, f"vento_{m}.json"))}
    if not W: sys.exit("nessun vento")
    vecchie = json.load(open(prima))["manovre"] if os.path.exists(prima) else []

    def atteso(c):
        v = [z[0] for w in W.values() if (z := vento(w, *c[1:3], c[0]))]
        if not v: return None
        return math.degrees(math.atan2(sum(math.sin(math.radians(z)) for z in v), sum(math.cos(math.radians(z)) for z in v))) % 360
    tutte = list(vecchie); viste = [(x["barca"], x["t"]) for x in vecchie]
    for nome, t in tr.items():
        if re.search(r"No\.? ?2$", nome): continue                 # secondo trasmettitore della stessa barca
        for x in manovre(nome, t, atteso):
            if any(n == nome and abs(z - x["t"]) < 2400 for n, z in viste): continue
            x["modelli"] = {m: v for m, w in W.items() if (v := vento(w, x["lat"], x["lon"], x["t"]))}; x["corse"] = {m: w["corsa"] for m, w in W.items()}
            tutte.append(x)
    tutte.sort(key=lambda x: x["t"]); ora = max(b["t"] for b in fl)

    def conto(v):
        r = {"barche": len({x["barca"] for x in v}), "manovre": len(v)}
        if r["barche"] < MINIMO: return r
        rif = v[-1]["vento"]; s = [D(x["vento"], rif) for x in v]; c = med(s)
        r["vento"] = round((rif + c) % 360); r["incerto"] = max(3, round(1.86 * med([abs(z - c) for z in s]) / math.sqrt(len(s))))
        r["scarti"] = {m: round(med([D(x["modelli"][m][0], x["vento"]) for x in v if m in x["modelli"]])) for m in W if sum(m in x["modelli"] for x in v) >= len(v) * .8}
        lim = max(VICINO, r["incerto"]); r["combaciano"] = sorted((m for m, z in r["scarti"].items() if abs(z) <= lim), key=lambda m: abs(r["scarti"][m]))
        r["ventaglio"] = max(r["scarti"].values()) - min(r["scarti"].values()) if r["scarti"] else 0
        return r
    rec = [x for x in tutte if x["t"] >= ora - ORE * 3600 - 2400]
    zone = {}
    for n in SEGUITE:
        b = next((b for b in fl if b["nome"] == n), None)
        if b: zone[n] = conto([x for x in rec if math.hypot((x["lat"] - b["lat"]) * 60, (x["lon"] - b["lon"]) * 60 * math.cos(math.radians(b["lat"]))) <= MIGLIA])
    # la storia, a blocchi di tre ore: a fine regata dice se chi combacia adesso combacia anche dopo
    storia = [{"da": VIA + k * 10800, **conto([x for x in tutte if (x["t"] - VIA) // 10800 == k])} for k in sorted({(x["t"] - VIA) // 10800 for x in tutte})]
    json.dump({"ora": ora, "ore": ORE, "miglia": MIGLIA, "zone": zone, "flotta": conto(rec), "storia": storia, "manovre": tutte}, open(dopo, "w"), ensure_ascii=False, separators=(",", ":"))
    print(len(tutte), "manovre;", json.dumps(zone, ensure_ascii=False))


main()
