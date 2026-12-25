#!/usr/bin/env python3
"""Le rotte della Hobart: quattro barche della flotta su ogni modello, più la barca virtuale.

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
USCITA_ORE = {"ecmwf": 8, "gfs": 5}                 # dopo quante ore una corsa è disponibile a bordo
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
        m = re.match(r"(ecmwf|gfs)_(\d{10})\.grb2$", os.path.basename(f))
        if m:
            r = int(dt.datetime.strptime(m[2], "%Y%m%d%H").replace(tzinfo=dt.timezone.utc).timestamp())
            out.append({"modello": m[1], "corsa": r, "file": f, "da": r + USCITA_ORE[m[1]] * 3600})
    return sorted(out, key=lambda c: c["corsa"])


def calcola(lavori):
    """lavori: (id, polare, file grib, lat, lon, ora, boe fatte) -> {id: rotta}"""
    tmp = os.path.join(OUT, "tmp"); os.makedirs(tmp, exist_ok=True)
    righe = []
    for k, x in enumerate(lavori):
        righe.append("\t".join(map(str, x if x[0] == "vento" else (*x, os.path.join(tmp, f"{k}.json")))))
    p = os.path.join(tmp, "lavori.tsv"); open(p, "w").write("\n".join(righe))
    r = subprocess.run(JAVA.split() + [p, os.environ["MAPPA"]], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
    print(r.stdout.strip() or "calcolo finito", flush=True)
    res = {}
    for k, x in enumerate(lavori):
        f = os.path.join(tmp, f"{k}.json")
        if x[0] != "vento" and os.path.exists(f): res[x[0]] = json.load(open(f))
    shutil.rmtree(tmp)
    return res


def gpx(nome, punti, tipo):
    ora = lambda t: dt.datetime.fromtimestamp(t, dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    a, b, c = ("<trk><name>%s</name><trkseg>", "trkpt", "</trkseg></trk>") if tipo == "trk" else ("<rte><name>%s</name>", "rtept", "</rte>")
    return '<?xml version="1.0" encoding="UTF-8"?>\n<gpx version="1.1" creator="tasman-2026" xmlns="http://www.topografix.com/GPX/1/1">' + a % nome + "".join(f'<{b} lat="{x[1]}" lon="{x[2]}"><time>{ora(x[0])}</time></{b}>' for x in punti) + c + "</gpx>\n"


def virtuale(st, cs, polare):
    """La barca virtuale: segue il suo piano e lo rifà quando arriva una corsa nuova. Se si è in ritardo recupera i giri."""
    def scelta(t):
        """La corsa che ha a bordo all'ora t: l'ultima ECMWF uscita, GFS se ECMWF manca da più di un giorno."""
        e = [c for c in cs if c["modello"] == "ecmwf" and c["da"] <= t and t - c["corsa"] < 26 * 3600]
        g = [c for c in cs if c["modello"] == "gfs" and c["da"] <= t]
        return (e or g or [None])[-1]
    if ADESSO < VIA_:
        c = scelta(ADESSO)
        r = calcola([("v", polare, c["file"], *LINEA, VIA_, 0)]).get("v") if c else None
        return {"prova": True, "tratti": [], "piano": r and {**r, "modello": c["modello"]}, "fatte": 0}
    if st.get("prova", True): st = {"prova": False, "tratti": [], "piano": None, "fatte": 0}
    if st["piano"] is None:
        c = scelta(VIA_)
        r = calcola([("v", polare, c["file"], *LINEA, VIA_, 0)]).get("v") if c else None
        if not r: return st
        st["piano"] = {**r, "modello": c["modello"]}
    ultimo = lambda: st["piano"]
    for t in sorted({c["da"] for c in cs if VIA_ < c["da"] <= ADESSO}):
        p = ultimo(); c = scelta(t)
        if t <= p["da"][0] or (p["eta"] and t >= p["eta"]) or not c or c["corsa"] <= p["corsa"] and c["modello"] == p["modello"]: continue
        if c["modello"] != p["modello"] and c["corsa"] <= p["corsa"]: continue
        la, lo = dove(p["punti"], t)
        fatte = p["boe_fatte"] + sum(1 for b in p["boe"][:5 - p["boe_fatte"]] if b and b <= t)
        fatte = max(fatte, st["fatte"])
        r = calcola([("v", polare, c["file"], round(la, 5), round(lo, 5), t, fatte)]).get("v")
        if not r or not r["arriva"]:
            print("virtuale: piano nuovo non arrivato, tiene quello di prima"); continue
        st["tratti"].append({"modello": p["modello"], "corsa": p["corsa"], "punti": [x for x in p["punti"] if x[0] < t] + [[t, round(la, 4), round(lo, 4), None, None, None]]})
        st["piano"] = {**r, "modello": c["modello"]}; st["fatte"] = fatte
    return st


def main():
    if os.path.isdir(PRIMA): shutil.copytree(PRIMA, OUT, dirs_exist_ok=True, ignore=shutil.ignore_patterns(".git"))
    os.makedirs(os.path.join(OUT, "storico"), exist_ok=True); os.makedirs(os.path.join(OUT, "gpx"), exist_ok=True)
    st = leggi(os.path.join(OUT, "stato.json"), {"fatte": {}, "lepri": {}, "ultime": {}, "virtuale": {}})
    flotta = {b["nome"]: b for b in leggi(os.path.join(POS, "flotta.json"), {"barche": []})["barche"]}
    tracce = leggi(os.path.join(POS, "tracce.json"), {})
    cs = corse(); ultime = {c["modello"]: c for c in cs}
    if not ultime: sys.exit("nessun GRIB")
    lavori = [("vento", c["file"], os.path.join(OUT, f"vento_{m}.json")) for m, c in ultime.items()]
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
        for m, c in ultime.items():
            lavori.append((f"{nome}|{m}", os.path.join(QUI, "polari", pol), c["file"], la, lo, t, fatte))
    res = calcola(lavori)
    barche = []
    for nome, x in info.items():
        voce = {"nome": nome, **x, "rotte": {}}
        for m in ultime:
            r = res.get(f"{nome}|{m}")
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
                g = next((p for p in l["punti"] if restano(p[1], p[2], boe_lepre(l, p[0])) <= x["restano"]), None)
                r["lepre"] = {"posizione": [round(z, 4) for z in dove(l["punti"], x["t"])], "ore_avanti": round((g[0] - x["t"]) / 3600, 1) if g else None}
            st["ultime"][k] = r; voce["rotte"][m] = r
        barche.append(voce)
    st["virtuale"] = virtuale(st["virtuale"], cs, os.environ["POLARE_VIRTUALE"])
    v = st["virtuale"]
    d = {"calcolato": ADESSO, "corse": {m: c["corsa"] for m, c in ultime.items()}, "boe": [list(b) for b in BOE], "linea": LINEA, "barche": barche,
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
        print(b["nome"], b.get("nota", ""), {m: (ora(r["eta"]), r["messaggio"], r.get("lepre", {}).get("ore_avanti")) for m, r in b["rotte"].items()})
    print(VIRTUALE, "prova" if v["prova"] else f"{len(v['tratti'])} piani già rifatti", v["piano"] and (v["piano"]["modello"], ora(v["piano"]["corsa"]), ora(v["piano"]["eta"])))
    attese = sum(1 for x in lavori if x[0] != "vento")
    if len(res) < attese: sys.exit(f"rotte riuscite {len(res)} su {attese}")


def boe_lepre(l, t):
    return l["boe_fatte"] + sum(1 for b in l["boe"][:5 - l["boe_fatte"]] if b and b <= t)


main()
