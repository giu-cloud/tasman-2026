#!/usr/bin/env python3
"""Posizioni della flotta della Sydney Hobart 2026 dal tracker YB.

Uso: posizioni.py CARTELLA_PRIMA CARTELLA_USCITA
Legge la classifica in testo di YB (yb.tl/l/<codice>), pensata per i programmi di navigazione, e i dati delle barche
(RaceSetup). Se si lascia leggere, usa anche il file con tutte le posizioni, ma solo se torna con la classifica.
Scrive flotta.json (ultima posizione), tracce.json (tutte le posizioni viste) e stato.json (che cosa ha risposto).
Se la fonte non risponde restano i dati di prima, e stato.json lo dice.
"""
import datetime as dt, json, math, os, struct, sys, urllib.request, urllib.error

CODICI = [c for c in os.environ.get("YB_CODICI", "rolexs2h2026,rshyr2026,s2h2026,sydneyhobart2026,rsh2026,rolexsydneyhobart2026").split(",") if c]
UA = {"User-Agent": "Mozilla/5.0 (compatible; tasman-2026; personal, non-commercial)"}
RIQ = (-46.0, -31.0, 143.0, 160.0)          # fuori di qui una posizione non è di questa regata


def prendi(url, prove):
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=30) as r:
            b = r.read()
            prove.append({"url": url, "esito": r.status, "byte": len(b)})
            return b
    except urllib.error.HTTPError as e:
        prove.append({"url": url, "esito": e.code})
    except Exception as e:
        prove.append({"url": url, "esito": type(e).__name__})
    return None


def num(s):
    try:
        v = float(str(s).strip())
        return v if math.isfinite(v) else None
    except ValueError:
        return None


def coord(s):
    """'033 50.16S', '33.83S' o '-33.83' in gradi decimali."""
    t = s.strip()
    if not t:
        return None
    e = t[-1].upper()
    corpo = t[:-1].strip() if e.isalpha() else t
    p = corpo.split()
    v = num(corpo) if len(p) == 1 else (None if num(p[0]) is None or num(p[1]) is None else num(p[0]) + num(p[1]) / 60)
    return None if v is None else (-v if e in "SW" else v)


def ora(s):
    try:
        return int(dt.datetime.strptime(s.strip(), "%d/%m/%Y %H:%M:%S").replace(tzinfo=dt.timezone.utc).timestamp())
    except ValueError:
        return None


def dentro(la, lo):
    return RIQ[0] <= la <= RIQ[1] and RIQ[2] <= lo <= RIQ[3]


def classifica(testo):
    """Le righe della classifica: gli ultimi otto campi sono fissi (tcf, ora, lat, lon, rotta, velocità, vmg, miglia)."""
    out, classe = {}, ""
    for riga in testo.splitlines():
        r = riga.strip()
        if not r or r.upper().startswith(("THESE RESULTS", "RANK,")):
            continue
        f = r.split(",")
        if len(f) < 10:
            if "," not in r:
                classe = r
            continue
        nome, t, la, lo = ",".join(f[1:-8]).strip(), ora(f[-7]), coord(f[-6]), coord(f[-5])
        if not nome or t is None or la is None or lo is None:
            continue
        b = out.setdefault(nome, {"nome": nome, "classi": {}})
        b["classi"][classe] = f[0].strip()
        b.update(t=t, lat=round(la, 5), lon=round(lo, 5), rotta=num(f[-4]), vel=num(f[-3]), dtf=num(f[-1]))
    return out


def tutte(b):
    """Il file binario con tutte le posizioni: {id: [[t, lat, lon, dtf], ...]}. Formato non documentato: il chiamante controlla."""
    fl, rif = struct.unpack_from(">BI", b, 0)
    alt, dtf, giro, pc = fl & 1, fl & 2, fl & 4, fl & 8
    c, out = 5, {}
    while c < len(b):
        ident, n = struct.unpack_from(">HH", b, c); c += 4
        t = la = lo = d = 0; righe = []
        for _ in range(n):
            if b[c] & 0x80:
                w, a, o = struct.unpack_from(">Hhh", b, c); c += 6
                t -= w & 0x7FFF; la += a; lo += o
                if alt: c += 2
                if dtf: d += struct.unpack_from(">h", b, c)[0]; c += 2
                if giro: c += 1
                if pc: c += 2
            else:
                w, la, lo = struct.unpack_from(">Iii", b, c); c += 12
                t = rif + w
                if alt: c += 2
                if dtf: d = struct.unpack_from(">i", b, c)[0]; c += 4
                if giro: c += 1
                if pc: c += 4
            righe.append([t, round(la / 1e5, 5), round(lo / 1e5, 5), round(d / 1852, 2) if dtf else None])
        out[ident] = righe
    return out


def leggi(p, vuoto):
    try:
        return json.load(open(p))
    except Exception:
        return vuoto


def main():
    prima, uscita = sys.argv[1], sys.argv[2]
    os.makedirs(uscita, exist_ok=True)
    adesso = int(dt.datetime.now(dt.timezone.utc).timestamp())
    vecchio = leggi(os.path.join(prima, "stato.json"), {})
    flotta = leggi(os.path.join(prima, "flotta.json"), {"barche": []})
    tracce = leggi(os.path.join(prima, "tracce.json"), {})
    prove, note, righe, codice, setup = [], [], {}, None, None
    noto = vecchio.get("codice")
    for c in ([noto] if noto else CODICI):
        b = prendi(f"https://yb.tl/l/{c}", prove)
        righe = classifica(b.decode("utf-8", "replace")) if b else {}
        for host in ("https://yb.tl", "https://cf.yb.tl"):
            j = prendi(f"{host}/JSON/{c}/RaceSetup", prove)
            try:
                setup = json.loads(j) if j else None
            except ValueError:
                setup = None
            if setup and setup.get("teams"):
                break
            setup = None
        if righe or setup:
            codice = c
            break
    squadre = (setup or {}).get("teams", [])
    etichette = {g.get("id"): g.get("name") for g in (setup or {}).get("tags", [])}
    per_nome = {str(s.get("name", "")).strip().lower(): s for s in squadre}
    if codice and squadre:
        b = prendi(f"https://yb.tl/BIN/{codice}/AllPositions3", prove) or prendi(f"https://cf.yb.tl/BIN/{codice}/AllPositions3", prove)
        try:
            pos = tutte(b) if b else {}
        except Exception as e:
            pos = {}; note.append(f"file con tutte le posizioni non letto: {type(e).__name__}")
        # vale solo se quasi tutte le posizioni recenti stanno nel mare giusto e i nomi si ritrovano
        ultime = [max(r) for r in ([x for x in v if x[0] <= adesso + 600] for v in pos.values()) if r]
        buone = [x for x in ultime if dentro(x[1], x[2])]
        if ultime and len(buone) >= 0.8 * len(ultime):
            nomi = {s.get("id"): str(s.get("name", "")).strip() for s in squadre}
            for ident, v in pos.items():
                if ident not in nomi:
                    continue
                tr = {x[0]: x for x in tracce.get(nomi[ident], [])}
                for x in v:
                    if dentro(x[1], x[2]) and x[0] <= adesso + 600:
                        tr.setdefault(x[0], x)
                tracce[nomi[ident]] = sorted(tr.values())
                if tracce[nomi[ident]] and nomi[ident] not in righe:
                    x = tracce[nomi[ident]][-1]
                    righe[nomi[ident]] = {"nome": nomi[ident], "classi": {}, "t": x[0], "lat": x[1], "lon": x[2], "rotta": None, "vel": None, "dtf": x[3]}
        elif ultime:
            note.append("file con tutte le posizioni scartato: fuori zona")
    for n, b in righe.items():
        s = per_nome.get(n.lower(), {})
        b["vela"] = s.get("sail"); b["tipo"] = s.get("model") or s.get("type")
        b["gruppi"] = [etichette[g] for g in s.get("tags", []) if g in etichette]
        if s.get("status"):
            b["stato"] = s["status"]
        if dentro(b["lat"], b["lon"]) and all(x[0] != b["t"] for x in tracce.get(n, [])):
            tracce[n] = sorted(tracce.get(n, []) + [[b["t"], b["lat"], b["lon"], b["dtf"]]])
    if righe:
        flotta = {"letto": adesso, "barche": sorted(righe.values(), key=lambda b: b["dtf"] if b["dtf"] is not None else 9e9)}
    nuova = max((b["t"] for b in flotta["barche"]), default=None)
    stato = {"giro": adesso, "codice": codice or noto, "letto": flotta.get("letto"), "barche": len(flotta["barche"]),
             "iscritte_yb": len(squadre) or vecchio.get("iscritte_yb"), "ultima_posizione": nuova,
             "posizioni_in_tutto": sum(len(v) for v in tracce.values()), "riuscito": bool(righe), "note": note, "prove": prove}
    for nome, d in (("flotta.json", flotta), ("tracce.json", tracce), ("stato.json", stato)):
        with open(os.path.join(uscita, nome), "w") as f:
            json.dump(d, f, ensure_ascii=False, separators=(",", ":") if nome == "tracce.json" else None, indent=None if nome == "tracce.json" else 1)
    print(json.dumps(stato, indent=1))


main()
