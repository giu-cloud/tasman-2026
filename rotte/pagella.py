#!/usr/bin/env python3
"""La pagella dei modelli: quanto la flotta vera è andata lontano dalle rotte calcolate, modello per modello.

Per ogni calcolo salvato dopo il quale ci sono almeno 6 ore di tracce, confronta le miglia guadagnate verso l'arrivo dalla barca vera e quelle previste con
quel modello. Il segno più vuol dire che il modello prometteva troppo. Dentro ci sono anche gli errori delle polari e le scelte
degli equipaggi: conta la differenza tra un modello e l'altro, non il numero da solo.
Uso: pagella.py tracce.json CARTELLA_STORICO [ore ...]"""
import glob, json, math, os, sys
VIA = 1798250400
ARRIVO = [(-43.25, 148.0), (-43.05833, 147.41667), (-42.88667, 147.34167)]


def miglia(a, b):
    f1, f2, dl = math.radians(a[0]), math.radians(b[0]), math.radians(b[1] - a[1])
    h = math.sin((f2 - f1) / 2) ** 2 + math.cos(f1) * math.cos(f2) * math.sin(dl / 2) ** 2
    return 3440.065 * 2 * math.asin(min(1, math.sqrt(h)))


def dove(p, t):
    for a, b in zip(p, p[1:]):
        if a[0] <= t <= b[0]:
            f = (t - a[0]) / max(1, b[0] - a[0]); return a[1] + f * (b[1] - a[1]), a[2] + f * (b[2] - a[2])


tr = json.load(open(sys.argv[1])); ore = [int(x) for x in sys.argv[3:]] or [6, 12, 24]
files = sorted(glob.glob(os.path.join(sys.argv[2], "*.json"))); dati = [json.load(open(f)) for f in files]
prima = [d for d in dati if d["calcolato"] < VIA][-1:]; visti = set()
for d in prima + [d for d in dati if d["calcolato"] >= VIA]:
    for o in ore:
        riga = {}
        for b in d["barche"]:
            for m, r in b["rotte"].items():
                p = r["punti"]; t0 = p[0][0]; t1 = t0 + o * 3600; x0, x1, y1 = dove(tr[b["nome"]], t0), dove(tr[b["nome"]], t1), dove(p, t1)
                if not (x0 and x1 and y1) or x1[0] < -42.9 or y1[0] < -42.9: continue
                # solo prima di Tasman Island: di là le miglia in linea d'aria non valgono più
                riga.setdefault(m, []).append((miglia(x0, ARRIVO[0]) - miglia(x1, ARRIVO[0]), miglia(p[0][1:3], ARRIVO[0]) - miglia(y1, ARRIVO[0]), miglia(x1, y1)))
        if riga:
            n = len(next(iter(riga.values()))); print(f"calcolo {os.path.basename(files[dati.index(d)])[:-5]}, dopo {o} ore, {n} barche; vere: {sum(x[0] for x in riga['ecmwf'])/n:.0f} mn guadagnate")
            for m, v in sorted(riga.items(), key=lambda z: sum(x[2] for x in z[1])): print(f"  {m:7s} previste {sum(x[1] for x in v)/len(v):5.0f}  in più {sum(x[1]-x[0] for x in v)/len(v):+6.1f}  lontane {sum(x[2] for x in v)/len(v):5.1f} mn")
