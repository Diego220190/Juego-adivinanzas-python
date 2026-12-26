"""Paso 1: prueba las fuentes de fuentes.json e informa cuáles sirven.

Uso:  python probar_fuentes.py [--fuentes fuentes.json] [--salida resultados]

Respeta robots.txt, no saltea bloqueos y hace un solo intento por dirección.
Si la dirección es una página web, busca en ella feeds y prueba los del mismo sitio.
"""
import argparse
import calendar
import json
import re
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urljoin, urlsplit

import feedparser
import requests
from bs4 import BeautifulSoup
from protego import Protego

AGENTE = "LectorNoticiasPersonal/0.1"
ESPERA = 20
MAX_FEEDS_POR_PAGINA = 8
MONTEVIDEO = timezone(timedelta(hours=-3))


class Falla(Exception):
    """La fuente no se pudo leer; el mensaje es el estado que ve el usuario."""


def pedir(url):
    try:
        return requests.get(url, headers={"User-Agent": AGENTE}, timeout=ESPERA,
                            allow_redirects=False)
    except requests.exceptions.ProxyError as e:
        if "403" in str(e):
            raise Falla(f"sin probar: la red de este equipo bloquea {urlsplit(url).hostname}")
        raise Falla("sin probar: falló el proxy de este equipo")
    except requests.exceptions.Timeout:
        raise Falla("no respondió a tiempo")
    except requests.exceptions.RequestException as e:
        raise Falla(f"error de conexión ({type(e).__name__})")


def leer_robots(origen):
    url = origen + "/robots.txt"
    for _ in range(5):
        r = pedir(url)
        if not r.is_redirect:
            break
        url = urljoin(url, r.headers["location"])
    if r.status_code >= 500:
        raise Falla(f"robots.txt no disponible (HTTP {r.status_code})")
    # Un 4xx equivale a no tener reglas (RFC 9309).
    return Protego.parse(r.text if r.status_code == 200 else "")


def bajar(url, robots):
    """Baja una URL y sigue redirecciones, con control de robots.txt en cada salto."""
    for _ in range(6):
        p = urlsplit(url)
        origen = f"{p.scheme}://{p.netloc}"
        if origen not in robots:
            robots[origen] = leer_robots(origen)
        if not robots[origen].can_fetch(url, AGENTE):
            raise Falla("robots.txt no lo permite")
        r = pedir(url)
        if not r.is_redirect:
            if r.status_code != 200:
                raise Falla(f"HTTP {r.status_code}")
            return r
        url = urljoin(url, r.headers["location"])
    raise Falla("demasiadas redirecciones")


def analizar_feed(contenido, cabeceras=None):
    """Devuelve los datos del feed, o None si el contenido no es un feed."""
    f = feedparser.parse(contenido, response_headers=cabeceras or {})
    if not f.version:
        return None
    fechas = []
    for e in f.entries:
        t = e.get("published_parsed") or e.get("updated_parsed")
        if t:
            fechas.append(calendar.timegm(t))
    con_bajada = sum(1 for e in f.entries if texto(e.get("summary", "")))
    return {
        "notas": len(f.entries),
        "con_bajada": con_bajada,
        "ultima": max(fechas) if fechas else None,
        "ejemplo": texto(f.entries[0].get("title", "")) if f.entries else "",
    }


def texto(html):
    return " ".join(re.sub(r"<[^>]+>", " ", html).split())


def buscar_feeds(html, base):
    """Feeds declarados en la página y links que parecen feeds, del mismo sitio."""
    sopa = BeautifulSoup(html, "html.parser")
    declarados = [l.get("href") for l in sopa.find_all("link")
                  if re.search(r"rss|atom", l.get("type") or "", re.I)]
    links = [a["href"] for a in sopa.find_all("a", href=True)
             if re.search(r"rss|feed|\.xml|atom", a["href"], re.I)]
    sitio = (urlsplit(base).hostname or "").removeprefix("www.")
    vistos = []
    for href in declarados + links:
        if not href:
            continue
        u = urljoin(base, href.strip()).split("#")[0]
        p = urlsplit(u)
        host = p.hostname or ""
        if (p.scheme in ("http", "https") and u != base and u not in vistos
                and (host == sitio or host.endswith("." + sitio))):
            vistos.append(u)
    return vistos


def titulares(html):
    """Cantidad aproximada de titulares con link (portadas sin feed)."""
    sopa = BeautifulSoup(html, "html.parser")
    vistos = set()
    for h in sopa.find_all(["h1", "h2", "h3", "h4"]):
        a = h.find("a", href=True) or h.find_parent("a", href=True)
        if a and len(h.get_text(strip=True)) > 20:
            vistos.add(a["href"])
    return len(vistos)


def estado_feed(d, ahora):
    if not d["notas"]:
        return "feed vacío"
    if d["ultima"] is None:
        return "feed sin fechas"
    if ahora - d["ultima"] > 7 * 86400:
        return "feed desactualizado"
    return "OK"


def probar(fuente, ahora):
    robots = {}
    base = {**fuente, "notas": None, "con_bajada": None, "ultima": None, "ejemplo": ""}
    try:
        r = bajar(fuente["url"], robots)
    except Falla as e:
        return [{**base, "estado": str(e)}]
    d = analizar_feed(r.content, dict(r.headers))
    if d:
        return [{**base, **d, "estado": estado_feed(d, ahora)}]

    filas = []
    fallidos = 0
    candidatos = buscar_feeds(r.content, r.url)
    for u in candidatos[:MAX_FEEDS_POR_PAGINA]:
        time.sleep(1)
        try:
            rf = bajar(u, robots)
            d = analizar_feed(rf.content, dict(rf.headers))
        except Falla:
            d = None
        if d:
            filas.append({**base, **d, "url": u, "medio": fuente["medio"] + " → feed hallado",
                          "estado": estado_feed(d, ahora)})
        else:
            fallidos += 1
    n = titulares(r.content)
    estado = f"página web, {n} titulares con link; {len(filas)} feeds hallados"
    if fallidos:
        estado += f", {fallidos} links no eran feeds legibles"
    if len(candidatos) > MAX_FEEDS_POR_PAGINA:
        estado += f", {len(candidatos) - MAX_FEEDS_POR_PAGINA} sin probar"
    return [{**base, "estado": estado}] + filas


def tabla(filas, ahora):
    lineas = [f"Prueba del {fecha(ahora)} (hora de Montevideo)"]
    grupo = None
    for f in filas:
        if f["grupo"] != grupo:
            grupo = f["grupo"]
            lineas += ["", f"## {grupo}", "",
                       "| Medio | Estado | Notas | Con bajada | Última | URL |",
                       "|---|---|---|---|---|---|"]
        celdas = [f["medio"], f["estado"], num(f["notas"]), num(f["con_bajada"]),
                  fecha(f["ultima"]) if f["ultima"] else "-", f["url"]]
        lineas.append("| " + " | ".join(c.replace("|", "%7C") for c in celdas) + " |")
    return "\n".join(lineas) + "\n"


def num(n):
    return "-" if n is None else str(n)


def fecha(ts):
    return datetime.fromtimestamp(ts, MONTEVIDEO).strftime("%d/%m/%Y %H:%M")


def main():
    aqui = Path(__file__).parent
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--fuentes", type=Path, default=aqui / "fuentes.json")
    ap.add_argument("--salida", type=Path, default=aqui / "resultados")
    args = ap.parse_args()

    fuentes = json.loads(args.fuentes.read_text(encoding="utf-8"))
    ahora = time.time()
    with ThreadPoolExecutor(8) as ex:
        filas = [f for grupo in ex.map(lambda x: probar(x, ahora), fuentes) for f in grupo]

    informe = tabla(filas, ahora)
    args.salida.mkdir(parents=True, exist_ok=True)
    (args.salida / "fuentes.md").write_text(informe, encoding="utf-8")
    (args.salida / "fuentes.json").write_text(
        json.dumps(filas, ensure_ascii=False, indent=1), encoding="utf-8")
    print(informe)


if __name__ == "__main__":
    main()
