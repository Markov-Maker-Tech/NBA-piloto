import json, os, time, math, urllib.request
from itertools import combinations
from datetime import datetime, timedelta, timezone, date
from statistics import mean, pstdev

API = "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/"
TZ = timezone(timedelta(hours=-5))  # Colombia
INICIO = date(2026, 10, 19)
PAGA = .92  # BetPlay paga cerca de 92% de la cuota justa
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
                **{k: int(str(v.get(k, "0")).split("-")[0] or 0) for k in [*STATS, "MIN"]}}
    return g

def cargar(hoy):
    cache = leer("datos.json", {})
    # vuelve a descargar lo guardado sin minutos
    cache = {i: g for i, g in cache.items() if all("MIN" in j for j in g["jug"].values())}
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

def jugadores(juegos, equipo, fuera, bajo=1.6, alto=2.4, todas=False):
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
            for n in range(60):
                q = .6 * (sum(x[k] > n + .5 for x in u) + 1) / (len(u) + 2) \
                  + .4 * (sum(x[k] > n + .5 for x in h) + 1) / (len(h) + 2)
                if q < PAGA / alto: break
                if q > PAGA / bajo: continue
                linea = n + .5
                ops.append({"id": i, "cat": k, "n": h[-1]["n"], "m": f"{h[-1]['n']}: más de {linea} {nombre.lower()} (cuota BetPlay ≈{PAGA / q:.2f})",
                    "linea": linea, "p": round(q, 4), "prom": round(prom, 1),
                    "rac": f"{sum(x[k] > linea for x in u)}/{len(u)}",
                    "rac4": f"{sum(x[k] > linea for x in h[-4:])}/{len(h[-4:])}"})
                if not todas: break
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

def totales(juegos, h, a):  # totales para la escalera, cuota 1.4 a 1.9
    ops = []
    for cat, n, nombre in (("Q1T", 1, "1er cuarto"), ("H1T", 2, "1ª mitad")):
        val = lambda g: sum(g["qh"][:n]) + sum(g["qa"][:n])
        x, y = ([val(g) for g in juegos if t in (g["h"], g["a"])][-10:] for t in (h, a))
        if len(x) < 5 or len(y) < 5: continue
        mu, sd = mean(x + y), pstdev([val(g) for g in juegos]) or 8
        mejor = None
        for linea in (math.floor(mu) + d + .5 for d in range(-15, 16)):
            for sentido in ("más", "menos"):
                sale = lambda v: (v > linea) == (sentido == "más")
                modelo = 1 - normal(linea - mu, sd)
                if sentido == "menos": modelo = 1 - modelo
                p = .5 * modelo + .5 * (sum(map(sale, x + y)) + 1) / (len(x + y) + 2)
                if not PAGA / 1.9 <= p <= PAGA / 1.4 or (mejor and p <= mejor["p"]): continue
                cuenta = lambda k: f"local {sum(map(sale, x[-k:]))}/{len(x[-k:])}, visita {sum(map(sale, y[-k:]))}/{len(y[-k:])}"
                mejor = {"id": cat, "cat": cat, "n": "", "linea": linea, "sentido": sentido, "p": round(p, 4), "prom": round(mu, 1),
                    "m": f"Total {nombre}: {sentido} de {linea} puntos (cuota BetPlay ≈{PAGA / p:.2f})",
                    "rac": cuenta(10), "rac4": cuenta(4)}
        if mejor: ops.append(mejor)
    return ops

def notas(juegos, equipo, nombre_eq, bajas, hoy):
    propios = [g for g in juegos if equipo in (g["h"], g["a"])]
    if not propios: return []
    local = lambda g: datetime.fromisoformat(g["fecha"].replace("Z", "+00:00")).astimezone(TZ).date()
    seguidos = (hoy - local(propios[-1])).days == 1
    res = [f"{nombre_eq} jugó ayer: puede haber descansos o menos minutos."] if seguidos else []
    jug = {i: j for g in propios[-10:] for i, j in g["jug"].items() if j["t"] == equipo}
    mins = {i: mean(g["jug"][i]["MIN"] for g in propios[-10:] if i in g["jug"]) for i in jug}
    estado = dict(bajas)
    orden = sorted(jug, key=lambda i: -mins[i])
    for x in orden[:6]:
        n = jug[x]["n"]
        if not (n in estado or (seguidos and mins[x] >= 32)): continue
        sin = [g for g in propios if g["jug"].get(x, {}).get("MIN", 0) < 20]
        con = [g for g in propios if g["jug"].get(x, {}).get("MIN", 0) >= 20]
        motivo = estado.get(n, "juegos seguidos")
        suben = []
        if len(sin) >= 2 and con:
            for k, etiqueta, minimo in (("PTS", "puntos", 2), ("REB", "rebotes", 1), ("AST", "asistencias", 1)):
                mejor = None
                for i in orden:
                    a = [g["jug"][i][k] for g in sin if i in g["jug"]]
                    b = [g["jug"][i][k] for g in con if i in g["jug"]]
                    if i == x or jug[i]["n"] in estado and estado[jug[i]["n"]] == "Out" or len(a) < 2 or not b: continue
                    d = mean(a) - mean(b)
                    if d >= minimo and (mejor is None or d > mejor[0]): mejor = (d, jug[i]["n"])
                if mejor: suben.append(f"{mejor[1]} +{mejor[0]:.1f} {etiqueta}")
        if suben:
            res.append(f"Si {n} ({motivo}) descansa o juega menos, podrían subir: {', '.join(suben)} (según {len(sin)} partidos sin él o con pocos minutos).")
        else:
            otros = [jug[i]["n"] for i in orden[5:] if i != x and estado.get(jug[i]["n"]) != "Out"][:2]
            res.append(f"Si {n} ({motivo}) descansa, podrían ganar minutos: {', '.join(otros)}. Es especulación, sin muestra suficiente.")
    return res

def soniadoras(ops):
    res, usados = [], set()
    orden = sorted(ops, key=lambda o: -o["p"])
    for _ in range(2):  # 2 soñadoras por nivel, sin repetir jugador
        for nombre, meta in (("Sueño ligero", 3), ("Sueño medio", 4), ("Sueño pesado", 5)):
            libres = [o for o in orden if o["id"] not in usados]
            libres = libres[::max(1, math.ceil(len(libres) / 30))]
            for k in (5, 4, 3, 2):  # primero la que tenga más picks
                mejor = None
                for sel in combinations(libres, k):
                    cuota = math.prod(PAGA / o["p"] for o in sel)
                    if abs(cuota - meta) > .4 or len({o["id"] for o in sel}) < k: continue
                    nota = (-round(abs(cuota - meta), 1), math.prod(o["p"] for o in sel))
                    if mejor is None or nota > mejor[0]:
                        mejor = (nota, cuota, sel)
                if mejor:
                    usados.update(o["id"] for o in mejor[2])
                    res.append({"n": nombre, "cuota": round(mejor[1], 2), "picks": list(mejor[2])})
                    break
    return sorted(res, key=lambda r: r["n"])

def calificar(hist, juegos):
    for dia in hist:
        for o in dia["picks"] + dia.get("esc", []) + [p for s in dia.get("son", []) for p in s["picks"]]:
            if o.get("r"): continue
            g = next((g for g in juegos if g["h"] == o["h"] and g["fecha"] == o["fecha"]), None)
            if g and o["cat"] in ("Q1T", "H1T"):
                n = 1 if o["cat"] == "Q1T" else 2
                v = sum(g["qh"][:n]) + sum(g["qa"][:n])
                o["r"] = "salio" if (v > o["linea"]) == (o["sentido"] == "más") else "no"
            elif g:
                j = g["jug"].get(o["id"])
                o["r"] = "anulado" if not j else "salio" if j[o["cat"]] > o["linea"] else "no"

def main():
    ahora = datetime.now(TZ); hoy = ahora.date()
    juegos = cargar(hoy)
    hist = leer("historial.json", [])
    calificar(hist, juegos)
    partidos, todas, picks, esc = [], [], [], []
    for ev in get(f"scoreboard?dates={hoy:%Y%m%d}").get("events", []):
        h, a = lados(ev)
        hi, ai = h["team"]["id"], a["team"]["id"]
        try: lesion = get("summary?event=" + ev["id"]).get("injuries", [])
        except Exception: lesion = []
        bajas = [(i["athlete"]["displayName"], i.get("status", "")) for t in lesion for i in t.get("injuries", [])]
        fuera = {n for n, s in bajas if s.lower() in ("out", "doubtful")}
        ops = jugadores(juegos, hi, fuera) + jugadores(juegos, ai, fuera)
        ops.sort(key=lambda o: (-o["p"], -o["prom"]))
        dudas = {n for n, s in bajas if s.lower() not in ("out", "doubtful")}
        cansados = {t for t in (hi, ai) for g in juegos if t in (g["h"], g["a"])
                    and (hoy - datetime.fromisoformat(g["fecha"].replace("Z", "+00:00")).astimezone(TZ).date()).days == 1}
        def marcar(t, lista):
            for o in lista:
                al = (["jugador en duda"] if o["n"] in dudas else []) + (["su equipo jugó ayer"] if t in cansados else [])
                o.update(al=", ".join(al), h=hi, fecha=ev["date"])
            return lista
        pool, escalera = [], []
        for t in (hi, ai):
            pool += marcar(t, jugadores(juegos, t, fuera, 1.4, 2.2, True))
            escalera += marcar(t, jugadores(juegos, t, fuera, 1.4, 1.9))
        for o in totales(juegos, hi, ai):
            o.update(al="un equipo jugó ayer" if cansados else "", h=hi, fecha=ev["date"])
            escalera.append(o)
        # favorito: sin alerta primero, luego probabilidad y promedio
        escalera.sort(key=lambda o: (bool(o["al"]), -o["p"], -o["prom"]))
        escalera = list({o["id"]: o for o in reversed(escalera)}.values())[::-1][:6]
        esc += escalera[:1]
        cats = {v[0]: [o for o in ops if o["cat"] == k][:3] for k, v in STATS.items()}
        todas += pool
        for c in cats.values():
            picks += [{**o, "h": hi, "fecha": ev["date"]} for o in c[:1]]
        odds = (ev["competitions"][0].get("odds") or [{}])[0] or {}
        hora = datetime.fromisoformat(ev["date"].replace("Z", "+00:00")).astimezone(TZ)
        partidos.append({"local": h["team"]["displayName"], "visita": a["team"]["displayName"],
            "hora": f"{hora:%I:%M %p}", "esc": escalera, "eq": equipos(juegos, hi, ai), "cats": cats,
            "spread": odds.get("spread"), "detalle": odds.get("details"), "bajas": bajas,
            "notas": notas(juegos, hi, h["team"]["displayName"], bajas, hoy)
                   + notas(juegos, ai, a["team"]["displayName"], bajas, hoy)})
    son = soniadoras(todas)
    hist = [d for d in hist if d["dia"] != str(hoy)] + [{"dia": str(hoy), "picks": picks, "son": son, "esc": esc}]
    guardar("historial.json", hist[-30:])
    D = {"act": f"{ahora:%d/%m %I:%M %p}", "n": len(juegos), "partidos": partidos,
         "son": son, "hist": hist[-30:][::-1]}
    html = open("plantilla.html", encoding="utf-8").read()
    open("index.html", "w", encoding="utf-8").write(
        html.replace("/*DATOS*/null", json.dumps(D, ensure_ascii=False).replace("</", "<\\/")))

if __name__ == "__main__":
    main()
