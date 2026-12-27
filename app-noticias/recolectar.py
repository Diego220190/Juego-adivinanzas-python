"""Junta las notas recientes de los medios de recolector.json.

Uso: python recolectar.py --horas 48 --ya-publicadas ediciones.jsonl --salida trabajo

Deja trabajo/notas.json (todo) y trabajo/notas.txt (una línea por nota, para leer).
Los medios que fallan quedan en "fallas": la app los muestra, no se reemplazan.
"""
import argparse
import calendar
import json
import re
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urljoin, urlsplit, urlunsplit

import feedparser
from bs4 import BeautifulSoup

from probar_fuentes import Falla, bajar, fecha, texto

SEGUIMIENTO = re.compile(r"^(utm_|at_|mod$|smid$|traffic_source$)")
MAX_POR_PORTADA = 25


def limpiar(url):
    p = urlsplit(url.strip())
    q = [(k, v) for k, v in parse_qsl(p.query) if not SEGUIMIENTO.match(k)]
    return urlunsplit((p.scheme, p.netloc, p.path, urlencode(q), ""))


def excluida(titulo, url, patrones):
    return any(x in (titulo + " " + url).lower() for x in patrones)


def leer_feed(medio, url):
    f = feedparser.parse(bajar(url, {}).content)
    if not f.version:
        raise Falla("no devolvió un feed")
    for e in f.entries:
        t = e.get("published_parsed") or e.get("updated_parsed")
        if t and e.get("link"):
            yield {"medio": medio, "titulo": texto(e.get("title", "")),
                   "bajada": texto(e.get("summary", ""))[:500],
                   "ts": calendar.timegm(t), "url": limpiar(e.link)}


def leer_portada(medio, url, vistas, patrones):
    robots = {}
    r = bajar(url, robots)
    sopa = BeautifulSoup(r.content, "html.parser")
    links = {}
    for a in sopa.find_all("a", href=True):
        h = a.find(["h1", "h2", "h3", "h4"]) or a.find_parent(["h1", "h2", "h3", "h4"])
        t = (h or a).get_text(" ", strip=True)
        u = limpiar(urljoin(r.url, a["href"]))
        if ((h and len(t) > 20) or "/noticias/" in u or "/news/" in u) and len(t) > 12:
            if urlsplit(u).netloc == urlsplit(r.url).netloc and not excluida(t, u, patrones):
                links.setdefault(u, " ".join(t.split()))
    if not links:
        raise Falla("no se encontraron notas en la portada")
    for u, t in [x for x in links.items() if x[0] not in vistas][:MAX_POR_PORTADA]:
        time.sleep(0.5)
        nota = {"medio": medio, "titulo": t[:200], "bajada": "", "ts": None, "url": u}
        try:
            s = BeautifulSoup(bajar(u, robots).content, "html.parser")
        except Falla:
            yield nota
            continue
        m = s.find("meta", property="og:description") or s.find("meta", attrs={"name": "description"})
        parrafos = [p.get_text(" ", strip=True) for p in s.find_all("p")]
        cuerpo = " ".join(p for p in parrafos if len(p) > 70)
        nota["bajada"] = " ".join(((m and m.get("content")) or cuerpo[:300]).split())[:400]
        if "dólar" in t.lower():
            nota["bajada"] += " / " + cuerpo[:900]
        nota["fecha_pagina"] = fecha_de(s)
        yield nota


def fecha_de(sopa):
    m = sopa.find("meta", property="article:published_time")
    if m and m.get("content"):
        return m["content"][:16]
    m = re.search(r'"datePublished"\s*:\s*"([^"]{10,25})', str(sopa))
    if m:
        return m.group(1)[:16]
    t = sopa.find("time")
    return (t.get("datetime") or t.get_text(" ", strip=True))[:25] if t else ""


def main():
    aqui = Path(__file__).parent
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--horas", type=float, default=48)
    ap.add_argument("--ya-publicadas", type=Path)
    ap.add_argument("--salida", type=Path, default=aqui / "trabajo")
    args = ap.parse_args()
    cfg = json.loads((aqui / "recolector.json").read_text(encoding="utf-8"))
    vistas = set()
    if args.ya_publicadas:
        vistas = {limpiar(u) for u in re.findall(r'https://[^"\\\s]+', args.ya_publicadas.read_text())}
    desde = time.time() - args.horas * 3600

    def tarea(x):
        medio, url, f = x
        try:
            return medio, url, list(f(medio, url)), None
        except Falla as e:
            return medio, url, [], str(e)

    tareas = [(m, u, leer_feed) for m, u in cfg["feeds"]]
    tareas += [(m, u, lambda a, b: leer_portada(a, b, vistas, cfg["excluir"])) for m, u in cfg["portadas"]]
    with ThreadPoolExecutor(12) as ex:
        res = list(ex.map(tarea, tareas))

    notas, fallas = {}, []
    for medio, url, lista, falla in res:
        if falla:
            fallas.append({"medio": medio, "url": url, "motivo": falla})
        for n in lista:
            if n["url"] in vistas or n["url"] in notas or not n["titulo"]:
                continue
            if (n["ts"] and n["ts"] < desde) or excluida(n["titulo"], n["url"], cfg["excluir"]):
                continue
            notas[n["url"]] = n
    lista = list(notas.values())
    for i, n in enumerate(lista, 1):
        n["n"] = i
    args.salida.mkdir(parents=True, exist_ok=True)
    (args.salida / "notas.json").write_text(json.dumps({"notas": lista, "fallas": fallas}, ensure_ascii=False, indent=1))
    lineas, medio = [], None
    for n in lista:
        if n["medio"] != medio:
            medio = n["medio"]
            lineas.append(f"## {medio}")
        cuando = fecha(n["ts"])[:16] if n["ts"] else n.get("fecha_pagina") or "sin fecha"
        largo = 1300 if " / " in n["bajada"] else 230
        lineas.append(f"{n['n']}| {cuando} | {n['titulo']} | {n['bajada'][:largo]}")
    (args.salida / "notas.txt").write_text("\n".join(lineas))
    print(f"{len(lista)} notas de {len({n['medio'] for n in lista})} medios")
    for f in fallas:
        print("FALLÓ", f["medio"], f["motivo"], f["url"])


if __name__ == "__main__":
    main()
