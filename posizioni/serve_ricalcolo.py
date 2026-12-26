#!/usr/bin/env python3
"""Dice se serve rifare le rotte anche senza una corsa nuova: esce con 0 (serve) o 1 (no).
Serve se una barca seguita è a più di 10 miglia dalla sua rotta ideale, o più di 2 ore avanti o indietro, e l'ultimo calcolo ha
più di 2 ore; oppure al primo giro dopo il via. Uso: serve_ricalcolo.py flotta.json rotte.json"""
import json, math, sys, time
VIA = 1798250400; ORA = time.time()
F = {b["nome"]: b for b in json.load(open(sys.argv[1]))["barche"]}; R = json.load(open(sys.argv[2]))
if ORA < VIA + 1800 or ORA > VIA + 9 * 86400: sys.exit(1)


def miglia(a, b):
    c = math.cos(math.radians((a[0] + b[0]) / 2)); return 60 * math.hypot(a[0] - b[0], (a[1] - b[1]) * c)


motivi = []
for q in R["barche"]:
    b = F.get(q["nome"]); r = q["rotte"].get("ideale")
    if not b or not r or b["t"] < VIA or ORA - b["t"] > 5400 or b["vel"] in (None, 0) or miglia((b["lat"], b["lon"]), (-42.88667, 147.34167)) < 3: continue
    if R["calcolato"] < VIA: motivi.append(f"{q['nome']}: prima posizione dopo il via"); continue
    d, t = min((miglia((b["lat"], b["lon"]), p[1:3]), p[0]) for p in r["punti"])
    if d > 10: motivi.append(f"{q['nome']}: a {d:.0f} mn dalla rotta ideale")
    elif abs(t - b["t"]) > 7200: motivi.append(f"{q['nome']}: {abs(t - b['t']) / 3600:.1f} ore {'avanti' if t > b['t'] else 'indietro'}")
print("; ".join(motivi) or "nessun motivo per ricalcolare")
sys.exit(0 if motivi and ORA - R["calcolato"] > 7200 or motivi and R["calcolato"] < VIA else 1)
