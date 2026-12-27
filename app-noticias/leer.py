"""Muestra el texto de las notas elegidas, para resumir solo lo que dicen.

Uso: python leer.py 12 45 103 [--largo 1500]
"""
import argparse
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from bs4 import BeautifulSoup

from probar_fuentes import Falla, bajar


def leer(nota, largo):
    try:
        sopa = BeautifulSoup(bajar(nota["url"], {}).content, "html.parser")
    except Falla as e:
        return f"[no se pudo abrir: {e}] {nota['bajada']}"
    caja = sopa.find("article") or sopa.find("main") or sopa
    parrafos = [" ".join(p.get_text(" ", strip=True).split()) for p in caja.find_all(["p", "li"])]
    cuerpo = " ".join(dict.fromkeys(p for p in parrafos if len(p) > 60))
    return cuerpo[:largo] or "[sin texto] " + nota["bajada"]


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("n", type=int, nargs="+")
    ap.add_argument("--largo", type=int, default=1500)
    ap.add_argument("--notas", type=Path, default=Path(__file__).parent / "trabajo" / "notas.json")
    args = ap.parse_args()
    notas = {n["n"]: n for n in json.loads(args.notas.read_text(encoding="utf-8"))["notas"]}
    elegidas = [notas[i] for i in args.n]
    with ThreadPoolExecutor(8) as ex:
        for n, t in zip(elegidas, ex.map(lambda x: leer(x, args.largo), elegidas)):
            print(f"\n### {n['n']} {n['medio']} | {n['titulo']}\n{n['url']}\n{t}")


if __name__ == "__main__":
    main()
