import json, os, time, math, urllib.request
from datetime import datetime, timedelta, timezone, date
from statistics import mean, pstdev

API = "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/"
TZ = timezone(timedelta(hours=-5))  # Colombia
INICIO = date(2026, 10, 19)
STATS = {"PTS": ("Puntos", 8), "REB": ("Rebotes", 3), "AST": ("Asistencias", 2),
         "3PT": ("Triples", 1), "BLK": ("Bloqueos", .7), "STL": ("Robos", .7)}

def get(ruta):
    for i in range(3):
        try:
            req = urllib.request.Request(API + ruta, headers={"User-Agent": "Mozilla/5.0"})
            return json.load(urllib.request.urlopen(req, timeout=30))
        except Exception:
            if i == 2:
                print("fallo la consulta:", API + ruta)
                raise
            time.sleep(3)

def leer(f, x):
    return json.load(open(f, encoding="utf-8")) if os.path.exists(f) else x

def guardar(f, x):
    json.dump(x, open(f, "w", encoding="utf-8"), ensure_ascii=False)

def lados(ev):
    c = {x["homeAway"]: x for x in ev["competitions"][0]["competitors"]}
    return c["home"], c["away"]

def detalle(ev):
    s = get("summary?event=" + ev["id"])
    h, a = lados(ev)
    g = {"fecha": ev["date"], "h": h["team"]["id"], "a": a["team"]["id"],
         "qh": [int(q["value"]) for q in h["linescores"]],
         "qa": [int(q["value"]) for q in a["linescores"]],
         "fh": int(h["score"]), "fa": int(a["score"]), "c25": None, "jug": {}}
    for p in s.get("plays", []):
        if max(p.get("homeScore", 0), p.get("awayScore", 0)) >= 25:
            g["c25"] = g["h"] if p["homeScore"] >= 25 else g["a"]
            break
    for t in s["boxscore"]["players"]:
        bloque = t["statistics"][0]
        nombres = bloque.get("names") or bloque.get("labels")
        for x in bloque["athletes"]:
            if x.get("didNotPlay") or not x.get("stats"): continue
            v = dict(zip(nombres, x["stats"]))
            g["jug"][x["athlete"]["id"]] = {"n": x["athlete"]["displayName"], "t": t["team"]["id"],
                **{k: int(str(v.get(k, "0")).split("-")[0] or 0) for k in STATS}}
    return g

def cargar(hoy):
    cache = leer("datos.json", {})
    d = INICIO
    while d < hoy:
        r = get(f"scoreboard?dates={d:%Y%m%d}")
        for ev in r.get("events", []):
            if ev["season"]["type"] not in (2, 3, 5) or ev["id"] in cache: continue
            if not ev["status"]["type"]["completed"]: continue
            try: cache[ev["id"]] = detalle(ev)
            except Exception as e: print("sin datos", ev["id"], e)
        d += timedelta(days=1)
    print("partidos cargados:", len(cache))
    guardar("datos.json", cache)
    return sorted(cache.values(), key=lambda g: g["fecha"])

def normal(x, s):  # probabilidad de quedar por debajo de x
    return .5 * (1 + math.erf(x / (s * math.sqrt(2))))

def jugadores(juegos, equipo, fuera):
    propios = [g for g in juegos if equipo in (g["h"], g["a"])]
    recientes = {i for g in propios[-3:] for i, j in g["jug"].items() if j["t"] == equipo}
    ops = []
    for i in recientes:
        h = [g["jug"][i] for g in propios if i in g["jug"]]
        if len(h) < 5 or h[-1]["n"] in fuera: continue
        u = h[-10:]
        for k, (nombre, minimo) in STATS.items():
            prom = .6 * mean(x[k] for x in u) + .4 * mean(x[k] for x in h)
            if prom < minimo: continue
            linea, p = None, 0
            for n in range(60):
                q = .6 * (sum(x[k] > n + .5 for x in u) + 1) / (len(u) + 2) \
                  + .4 * (sum(x[k] > n + .5 for x in h) + 1) / (len(h) + 2)
                if q < .62: break
                linea, p = n + .5, q
            if linea is None: continue
            ops.append({"id": i, "cat": k, "n": h[-1]["n"], "m": f"{h[-1]['n']}: más de {linea} {nombre.lower()}",
                "linea": linea, "p": round(p, 3), "prom": round(prom, 1),
                "rac": f"{sum(x[k] > linea for x in u)}/{len(u)}"})
    return ops

def equipos(juegos, h, a):
    def datos(t):
        r = []
        for g in [g for g in juegos if t in (g["h"], g["a"])][-15:]:
            yo, el = ("h", "a") if g["h"] == t else ("a", "h")
            r.append((g["q" + yo][0], g["q" + el][0], g["f" + yo] - g["f" + el], g["c25"] == t, g["c25"] is not None))
        return r
    x, y = datos(h), datos(a)
    if len(x) < 5 or len(y) < 5: return None
    qh = (mean(r[0] for r in x) + mean(r[1] for r in y)) / 2 + .4
    qa = (mean(r[0] for r in y) + mean(r[1] for r in x)) / 2 - .4
    tot = [g["qh"][0] + g["qa"][0] for g in juegos]
    s = pstdev(tot) or 8
    linea = math.floor(qh + qa) + .5
    pg = 1 - normal(-(qh - qa), 8)
    tasa = lambda z: (sum(r[3] for r in z) + 1) / (sum(r[4] for r in z) + 2)
    c = tasa(x) / (tasa(x) + tasa(y))
    margen = (mean(r[2] for r in x) - mean(r[2] for r in y)) / 2 + 2.5
    return {"q1": round(qh + qa, 1), "linea": linea, "pmas": 1 - normal(linea - qh - qa, s),
            "pq1": pg, "c25": c, "margen": round(margen, 1)}

def soniadoras(ops):
    res = []
    cand = sorted([o for o in ops if .5 <= o["p"] <= .83], key=lambda o: -o["p"])
    for nombre, meta in (("Sueño ligero", 3), ("Sueño medio", 4), ("Sueño pesado", 5)):
        sel, cuota, usados = [], 1, set()
        for o in cand:
            if o["id"] in usados or cuota / o["p"] > meta + .4: continue
            sel.append(o); usados.add(o["id"]); cuota /= o["p"]
            if cuota >= meta - .4:
                res.append({"n": nombre, "cuota": round(cuota, 2), "ev": [s["m"] for s in sel]})
                break
    return res

def calificar(hist, juegos):
    for dia in hist:
        for o in dia["picks"]:
            if o.get("r"): continue
            g = next((g for g in juegos if g["h"] == o["h"] and g["fecha"] == o["fecha"]), None)
            if g:
                j = g["jug"].get(o["id"])
                o["r"] = "anulado" if not j else "salio" if j[o["cat"]] > o["linea"] else "no"

def main():
    ahora = datetime.now(TZ); hoy = ahora.date()
    juegos = cargar(hoy)
    hist = leer("historial.json", [])
    calificar(hist, juegos)
    partidos, todas, picks = [], [], []
    for ev in get(f"scoreboard?dates={hoy:%Y%m%d}").get("events", []):
        h, a = lados(ev)
        hi, ai = h["team"]["id"], a["team"]["id"]
        try: lesion = get("summary?event=" + ev["id"]).get("injuries", [])
        except Exception: lesion = []
        bajas = [(i["athlete"]["displayName"], i.get("status", "")) for t in lesion for i in t.get("injuries", [])]
        fuera = {n for n, s in bajas if s.lower() in ("out", "doubtful")}
        ops = jugadores(juegos, hi, fuera) + jugadores(juegos, ai, fuera)
        ops.sort(key=lambda o: (-o["p"], -o["prom"]))
        cats = {v[0]: [o for o in ops if o["cat"] == k][:3] for k, v in STATS.items()}
        todas += ops
        for c in cats.values():
            picks += [{**o, "h": hi, "fecha": ev["date"]} for o in c[:1]]
        odds = (ev["competitions"][0].get("odds") or [{}])[0] or {}
        hora = datetime.fromisoformat(ev["date"].replace("Z", "+00:00")).astimezone(TZ)
        partidos.append({"local": h["team"]["displayName"], "visita": a["team"]["displayName"],
            "hora": f"{hora:%I:%M %p}", "eq": equipos(juegos, hi, ai), "cats": cats,
            "spread": odds.get("spread"), "detalle": odds.get("details"), "bajas": bajas})
    hist = [d for d in hist if d["dia"] != str(hoy)] + [{"dia": str(hoy), "picks": picks}]
    guardar("historial.json", hist[-30:])
    D = {"act": f"{ahora:%d/%m %I:%M %p}", "n": len(juegos), "partidos": partidos,
         "son": soniadoras(todas), "hist": hist[-10:][::-1]}
    html = open("plantilla.html", encoding="utf-8").read()
    open("index.html", "w", encoding="utf-8").write(
        html.replace("/*DATOS*/null", json.dumps(D, ensure_ascii=False).replace("</", "<\\/")))

if __name__ == "__main__":
    main()
