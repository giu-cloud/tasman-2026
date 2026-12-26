#!/usr/bin/env python3
"""Le rotte della Hobart: quattro barche della flotta, ognuna su ogni modello e con la rotta ideale, più la barca virtuale.

Uso: rotte.py POSIZIONI PRIMA USCITA GRIBS "comando java"
Scrive in USCITA: rotte.json (ultimo calcolo), stato.json (memoria tra un giro e l'altro), storico/<ora>.json (tutti i
calcoli, mai cancellati), gpx/*.gpx, vento_<modello>.json.
"""
import datetime as dt, glob, json, math, os, re, shutil, subprocess, sys

VIA_ = 1798250400                                   # 26/12/2026 02:00 UTC
LINEA = (-33.8555, 151.2585)
BOE = [("Mark X", -33.8295, 151.28033), ("Mark Y", -33.837, 151.30233), ("Tasman Island", -43.25, 148.0), ("Iron Pot", -43.05833, 147.41667), ("John Garrow Light", -42.91333, 147.36667), ("Finish", -42.88667, 147.34167)]
BARCHE = [("Challenge", "Challenge", "challenge.json"), ("Navy One", "Navy One", "navy_one.json"), ("Wings", "Wings", "wings.json"), ("Sticky", "Sticky", "sticky.json")]
VIRTUALE = "Virtual 40"
MODELLI = ["ecmwf", "gfs", "icon", "ukmo", "gem", "aifs"]
USCITA_ORE = {m: 9 for m in MODELLI} | {"gfs": 5}   # dopo quante ore una corsa si considera disponibile a bordo
QUI = os.path.dirname(os.path.abspath(__file__))
POS, PRIMA, OUT, GRIBS, JAVA = sys.argv[1:6]
ADESSO = int(os.environ.get("ADESSO") or dt.datetime.now(dt.timezone.utc).timestamp())


def leggi(p, vuoto):
    return json.load(open(p)) if os.path.exists(p) else vuoto


def miglia(a, b):
    f1, f2, dl = math.radians(a[0]), math.radians(b[0]), math.radians(b[1] - a[1])
    h = math.sin((f2 - f1) / 2) ** 2 + math.cos(f1) * math.cos(f2) * math.sin(dl / 2) ** 2
    return 3440.065 * 2 * math.asin(min(1, math.sqrt(h)))


def restano(la, lo, fatte):
    """Miglia all'arrivo passando per le boe che restano."""
    p = [(la, lo)] + [(b[1], b[2]) for b in BOE[fatte:]]
    return sum(miglia(p[i], p[i + 1]) for i in range(len(p) - 1))


def boe_fatte(traccia, gia=0):
    """Quante boe ha girato una barca, in ordine, dalla sua traccia."""
    prove = [lambda a, o: o > 151.281, lambda a, o: o > 151.300 or a < -33.90, lambda a, o: a < -43.05 and o < 148.0,
             lambda a, o: a > -43.058 and o < 147.60, lambda a, o: a > -42.9133 and o < 147.45]
    k = gia
    for x in traccia:
        while x[0] >= VIA_ and k < 5 and prove[k](x[1], x[2]):
            k += 1
    return k


def dove(punti, t):
    """Punto della rotta all'ora t."""
    if t <= punti[0][0]: return punti[0][1:3]
    for a, b in zip(punti, punti[1:]):
        if t <= b[0]:
            f = (t - a[0]) / max(1, b[0] - a[0])
            return [a[1] + f * (b[1] - a[1]), a[2] + f * (b[2] - a[2])]
    return punti[-1][1:3]


def corse():
    out = []
    for f in glob.glob(os.path.join(GRIBS, "*.grb2")):
        m = re.match(r"(ecmwf|gfs|icon|ukmo|gem|aifs)_(\d{10})\.grb2$", os.path.basename(f))
        if m:
            r = int(dt.datetime.strptime(m[2], "%Y%m%d%H").replace(tzinfo=dt.timezone.utc).timestamp())
            out.append({"modello": m[1], "corsa": r, "file": f, "da": r + USCITA_ORE[m[1]] * 3600})
    return sorted(out, key=lambda c: c["corsa"])


def calcola(lavori):
    """lavori: ("ideale", id, polare, GRIB, lat, lon, ora, boe fatte, GRIB in cui navigare, corrente) -> {id: {modelli, ideale, navigata}}"""
    tmp = os.path.join(OUT, "tmp"); os.makedirs(tmp, exist_ok=True)
    righe = []
    for k, x in enumerate(lavori):
        righe.append("\t".join(map(str, x if x[0] in ("vento", "flusso") else (*x, os.path.join(tmp, f"{k}.json")))))
    p = os.path.join(tmp, "lavori.tsv"); open(p, "w").write("\n".join(righe))
    r = subprocess.run(JAVA.split() + [p, os.environ["MAPPA"]], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
    print(r.stdout.strip() or "calcolo finito", flush=True)
    res = {}
    for k, x in enumerate(lavori):
        f = os.path.join(tmp, f"{k}.json")
        if x[0] not in ("vento", "flusso") and os.path.exists(f): res[x[1]] = json.load(open(f))
    shutil.rmtree(tmp)
    return res


def gpx(nome, punti, tipo):
    ora = lambda t: dt.datetime.fromtimestamp(t, dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    a, b, c = ("<trk><name>%s</name><trkseg>", "trkpt", "</trkseg></trk>") if tipo == "trk" else ("<rte><name>%s</name>", "rtept", "</rte>")
    return '<?xml version="1.0" encoding="UTF-8"?>\n<gpx version="1.1" creator="tasman-2026" xmlns="http://www.topografix.com/GPX/1/1">' + a % nome + "".join(f'<{b} lat="{x[1]}" lon="{x[2]}"><time>{ora(x[0])}</time></{b}>' for x in punti) + c + "</gpx>\n"


def scenari(cs, t=None):
    """I GRIB per la rotta ideale: l'ultima corsa di ogni modello e, per i tre principali, anche quella di circa 12 ore prima
    (uno scenario in più, che Shift pesa meno). Con t: solo quelle già uscite all'ora t."""
    out = []
    for m in MODELLI:
        v = [c for c in cs if c["modello"] == m and (t is None or c["da"] <= t)]
        if not v or (v[-1]["corsa"] < max(c["corsa"] for c in cs if t is None or c["da"] <= t) - 30 * 3600): continue
        out.append(v[-1])
        if m in ("ecmwf", "gfs", "icon"):
            p = [c for c in v if c["corsa"] <= v[-1]["corsa"] - 12 * 3600 and c["corsa"] >= v[-1]["corsa"] - 24 * 3600]
            if p: out.append(p[-1])
    return out


def corrente(t):
    """L'ultima corrente uscita all'ora t che copre almeno i tre giorni e mezzo dopo; - se non c'è."""
    v = []
    for f in glob.glob(os.path.join(GRIBS, "corrente_*.grb2")):
        r = int(dt.datetime.strptime(os.path.basename(f)[9:19], "%Y%m%d%H").replace(tzinfo=dt.timezone.utc).timestamp())
        if r <= t < r + 150 * 3600 - 84 * 3600: v.append((r, f))
    return max(v)[1] if v else "-"


def elenco(l):
    return ",".join(os.path.basename(c["file"])[:-5] + "=" + c["file"] for c in l)


def virtuale(st, cs, polare):
    """La barca virtuale: il suo piano è la rotta ideale su tutti i modelli usciti fino a quel momento, navigata nel vento
    ECMWF (GFS se manca). Rifà il piano due volte al giorno, quando sono uscite le corse delle 00 e delle 12."""
    def piano(t, la, lo, fatte):
        s = scenari(cs, t); v = [c for c in s if c["modello"] == "ecmwf"] or [c for c in s if c["modello"] == "gfs"]
        if not v: return None
        r = calcola([("ideale", "v", polare, elenco(s), la, lo, t, fatte, v[0]["file"], corrente(t))]).get("v")
        if not r: return None
        n = r.get("navigata"); ripiego = r["modelli"][os.path.basename(v[0]["file"])[:-5]]
        if not n or not n["arriva"]: n = ripiego
        if not n["arriva"]: return None
        i = r.get("ideale") or {}
        return {**n, "modello": v[0]["modello"], "modelli": [os.path.basename(c["file"])[:-5] for c in s], "scelta": i.get("scelta"), "titolo": i.get("titolo"), "eta_ideale": i.get("eta")}
    if ADESSO < VIA_:
        return {"prova": True, "tratti": [], "piano": piano(VIA_, *LINEA, 0), "fatte": 0}
    if st.get("prova", True): st = {"prova": False, "tratti": [], "piano": None, "fatte": 0}
    if st["piano"] is None:
        st["piano"] = piano(VIA_, *LINEA, 0)
        if st["piano"] is None: return st
    for t in range(VIA_ - VIA_ % 43200 - 43200 + 9 * 3600, ADESSO + 1, 43200):
        p = st["piano"]
        if t <= p["da"][0] or t >= p["eta"]: continue
        if len({c["modello"] for c in cs if c["corsa"] == t - 9 * 3600}) < 5 and ADESSO < t + 3 * 3600: break    # aspetta gli altri modelli
        la, lo = dove(p["punti"], t); fatti = [x for x in p["punti"] if x[0] < t]
        fatte = max(st["fatte"], boe_fatte(fatti, p["boe_fatte"]))
        n = piano(t, round(la, 5), round(lo, 5), fatte)
        if not n or n["corsa"] <= p["corsa"]:
            print("virtuale: niente piano nuovo, tiene quello di prima"); continue
        st["tratti"].append({"modello": p["modello"], "corsa": p["corsa"], "scelta": p.get("scelta"), "titolo": p.get("titolo"), "modelli": p.get("modelli"), "eta": p["eta"],
                             "punti": fatti + [[t, round(la, 4), round(lo, 4), None, None, None]]})
        st["piano"] = n; st["fatte"] = fatte
    return st


def main():
    if os.path.isdir(PRIMA): shutil.copytree(PRIMA, OUT, dirs_exist_ok=True, ignore=shutil.ignore_patterns(".git"))
    os.makedirs(os.path.join(OUT, "storico"), exist_ok=True); os.makedirs(os.path.join(OUT, "gpx"), exist_ok=True)
    st = leggi(os.path.join(OUT, "stato.json"), {"fatte": {}, "lepri": {}, "ultime": {}, "virtuale": {}})
    flotta = {b["nome"]: b for b in leggi(os.path.join(POS, "flotta.json"), {"barche": []})["barche"]}
    tracce = leggi(os.path.join(POS, "tracce.json"), {})
    # Il 26/12 si è visto che gli orari lungo la rotta ideale del 25/12 22:22 erano quelli del solo GFS: stessa rotta e stesso
    # arrivo, orari rifatti in media tra i modelli (lo storico resta com'era).
    for nome, punti in leggi(os.path.join(QUI, "lepri_ideali.json"), {}).items():
        l = st["lepri"].get(f"{nome}|ideale")
        if l: l["punti"] = punti
    cs = corse(); ultime = {c["modello"]: c for c in cs}
    if not ultime: sys.exit("nessun GRIB")
    lavori = [("vento", c["file"], os.path.join(OUT, f"vento_{m}.json")) for m, c in ultime.items()]
    if corrente(max(ADESSO, VIA_)) != "-":
        c = corrente(max(ADESSO, VIA_)); r = int(dt.datetime.strptime(os.path.basename(c)[9:19], "%Y%m%d%H").replace(tzinfo=dt.timezone.utc).timestamp())
        lavori.append(("flusso", c, os.path.join(OUT, "corrente.json"), r))
    print("scenari:", [os.path.basename(c["file"])[:-5] for c in scenari(cs)])
    info = {}
    for nome, yb, pol in BARCHE:
        b = flotta.get(yb)
        if not b: info[nome] = {"nota": "non è nel tracker"}; continue
        prima_del_via = b["t"] < VIA_
        if prima_del_via and ADESSO > VIA_ + 3600: info[nome] = {"nota": "nessuna posizione dopo il via"}; continue
        fatte = 0 if prima_del_via else boe_fatte(tracce.get(yb, []), st["fatte"].get(nome, 0))
        st["fatte"][nome] = fatte
        la, lo, t = (*LINEA, VIA_) if prima_del_via else (b["lat"], b["lon"], b["t"])
        info[nome] = {"t": t, "lat": la, "lon": lo, "fatte": fatte, "restano": round(restano(la, lo, fatte), 1), "dtf_yb": b["dtf"], "stato": b.get("stato")}
        if str(b.get("stato", "")).upper() in ("RETIRED", "DNF", "RTD", "DNS", "FINISHED") or (not prima_del_via and fatte == 5 and (b["dtf"] == 0 or miglia((la, lo), BOE[5][1:]) < 0.4)):
            info[nome]["nota"] = "arrivata o ritirata"; continue
        lavori.append(("ideale", nome, os.path.join(QUI, "polari", pol), elenco(scenari(cs)), la, lo, t, fatte, "-", corrente(t)))
    res = calcola(lavori)
    barche = []
    for nome, x in info.items():
        voce = {"nome": nome, **x, "rotte": {}}
        fatto = res.get(nome) or {"modelli": {}}
        rotte = {m: fatto["modelli"].get(os.path.basename(c["file"])[:-5]) for m, c in ultime.items()}
        if fatto.get("ideale"): rotte["ideale"] = {**fatto["ideale"], "corsa": max(c["corsa"] for c in ultime.values()), "modelli": list(fatto["modelli"])}
        for m, r in rotte.items():
            if not r: continue
            k = f"{nome}|{m}"
            if x["t"] == VIA_: st["lepri"][k] = r                           # la lepre è l'ultima rotta calcolata prima del via
            v = st["ultime"].get(k)
            if v and v["corsa"] < r["corsa"]:
                com = [p for p in r["punti"] if v["punti"][0][0] <= p[0] <= v["punti"][-1][0]]
                r["scarto"] = {"miglia_max": round(max((miglia(p[1:3], dove(v["punti"], p[0])) for p in com), default=0), 1),
                               "eta_ore": round((r["eta"] - v["eta"]) / 3600, 1) if r["eta"] and v["eta"] else None, "corsa_prima": v["corsa"]}
            elif v: r["scarto"] = v.get("scarto")
            l = st["lepri"].get(k)
            if l and x["t"] > VIA_:
                g, bf = None, l["boe_fatte"]
                for p in l["punti"]:
                    bf = boe_fatte([p], bf)
                    if restano(p[1], p[2], bf) <= x["restano"]: g = p; break
                r["lepre"] = {"posizione": [round(z, 4) for z in dove(l["punti"], x["t"])], "ore_avanti": round((g[0] - x["t"]) / 3600, 1) if g else None}
            st["ultime"][k] = r; voce["rotte"][m] = r
        barche.append(voce)
    st["virtuale"] = virtuale(st["virtuale"], cs, os.environ["POLARE_VIRTUALE"])
    v = st["virtuale"]
    d = {"calcolato": ADESSO, "corse": {m: c["corsa"] for m, c in ultime.items()}, "corrente": os.path.basename(corrente(max(ADESSO, VIA_)))[9:19] or None, "boe": [list(b) for b in BOE], "linea": LINEA, "barche": barche,
         "virtuale": {"nome": VIRTUALE, "prova": v["prova"], "tratti": v["tratti"], "piano": v["piano"]}}
    testo = json.dumps(d, ensure_ascii=False, separators=(",", ":"))
    open(os.path.join(OUT, "rotte.json"), "w").write(testo)
    open(os.path.join(OUT, "storico", dt.datetime.fromtimestamp(ADESSO, dt.timezone.utc).strftime("%Y%m%d%H%M") + ".json"), "w").write(testo)
    json.dump(st, open(os.path.join(OUT, "stato.json"), "w"), ensure_ascii=False, separators=(",", ":"))
    for b in barche:
        for m, r in b["rotte"].items():
            open(os.path.join(OUT, "gpx", f"{b['nome'].replace(' ', '_')}_{m}.gpx"), "w").write(gpx(f"{b['nome']} {m}", r["punti"], "rte"))
    if v["piano"]:
        open(os.path.join(OUT, "gpx", "Virtual_40_piano.gpx"), "w").write(gpx(VIRTUALE, v["piano"]["punti"], "rte"))
        fatti = [p for t in v["tratti"] for p in t["punti"]] + ([p for p in v["piano"]["punti"] if p[0] <= ADESSO] if not v["prova"] else [])
        if fatti: open(os.path.join(OUT, "gpx", "Virtual_40_traccia.gpx"), "w").write(gpx(VIRTUALE, fatti, "trk"))
    ora = lambda t: dt.datetime.fromtimestamp(t, dt.timezone.utc).strftime("%d/%m %H:%M") if t else "-"
    for b in barche:
        print(b["nome"], b.get("nota", ""), {m: (ora(r["eta"]), r.get("messaggio") or r.get("scelta"), (r.get("lepre") or {}).get("ore_avanti")) for m, r in b["rotte"].items()})
    print(VIRTUALE, "prova" if v["prova"] else f"{len(v['tratti'])} piani già rifatti", v["piano"] and (v["piano"]["modello"], ora(v["piano"]["corsa"]), ora(v["piano"]["eta"])))
    attese = sum(1 for x in lavori if x[0] not in ("vento", "flusso"))
    if len(res) < attese: sys.exit(f"rotte riuscite {len(res)} su {attese}")


main()
