"""Convierte trabajo/seleccion.json en trabajo/edicion.json, lista para la página.

La selección nombra las fuentes por número de nota: el link sale siempre de lo
que leyó recolectar.py, nunca se escribe a mano. Si algo no cumple, no arma nada.
"""
import json
import sys
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path

T = Path(__file__).parent / "trabajo"
TEMAS = {"Empresas uruguayas", "Economía uruguaya", "IA", "Mercados", "Peñarol",
         "Política uruguaya", "Mundo", "Uruguay"}
MESES = "ene feb mar abr may jun jul ago set oct nov dic".split()


def cuando(n):
    if n["ts"]:
        d = datetime.fromtimestamp(n["ts"], timezone(timedelta(hours=-3)))
        return f"{d.day} {MESES[d.month - 1]}, {d.hour}:{d.minute:02}"
    try:
        d = datetime.fromisoformat(n.get("fecha_pagina", "")[:10])
    except ValueError:
        return ""
    return f"{d.day} {MESES[d.month - 1]}"


def main():
    leido = json.loads((T / "notas.json").read_text(encoding="utf-8"))
    sel = json.loads((T / "seleccion.json").read_text(encoding="utf-8"))
    notas = {n["n"]: n for n in leido["notas"]}
    errores, vistas = [], set()

    def fuentes(x):
        if not x.get("s") or any(i not in notas for i in x["s"]):
            errores.append(f"sin fuente válida: {x.get('h') or x.get('l')}")
            return []
        return [[notas[i]["medio"], notas[i]["url"]] for i in x["s"]]

    def nota(x, i):
        f = fuentes(x)
        if x["t"] not in TEMAS:
            errores.append(f"tema desconocido: {x['t']}")
        for _, u in f:
            if not u.startswith("https://") or u in vistas:
                errores.append(f"link repetido o sin https: {u}")
            vistas.add(u)
        if len(x["r"]) > 260:
            errores.append(f"resumen largo ({len(x['r'])}): {x['h']}")
        d = {"id": f"{sel['fecha']}-{i:02}", "t": x["t"], "h": x["h"], "r": x["r"],
             "f": cuando(notas[x["s"][0]]) if f else "", "s": f, "e": x.get("e", [])}
        return d | {k: x[k] for k in ("disc", "b") if k in x}

    todas = [nota(x, i) for i, x in enumerate(sel["principales"] + sel["mas"], 1)]
    n = len(sel["principales"])
    if n > 20 or len(sel["mas"]) > 20:
        errores.append("más de 20 principales o más de 20 extra")
    ed = {"fecha": sel["fecha"], "leidas": len(notas), "principales": todas[:n], "mas": todas[n:],
          "numeros": [[x["v"], x["l"], *fuentes(x)[0]] for x in sel["numeros"] if fuentes(x)],
          "maronas": sel.get("maronas"),
          "fallas": sorted({f["medio"] for f in leido["fallas"]})}
    if errores:
        sys.exit("\n".join(errores))
    (T / "edicion.json").write_text(json.dumps(ed, ensure_ascii=False, indent=1), encoding="utf-8")
    print(dict(Counter(d["t"] for d in ed["principales"])), "+", len(ed["mas"]))


if __name__ == "__main__":
    main()
