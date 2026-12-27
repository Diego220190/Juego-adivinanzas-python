# Al día

Lector personal de noticias. Cada edición tiene hasta 20 notas principales y hasta 20 más.

1. `python recolectar.py --horas 48 --ya-publicadas ediciones.jsonl` junta las notas de los medios de `recolector.json`.
2. Se eligen las notas en `trabajo/seleccion.json`. `python leer.py 12 45` muestra el texto de las elegidas: el resumen solo dice lo que dice la fuente.
3. `python armar_edicion.py` valida la selección y arma `trabajo/edicion.json`. Sin fuente con link, no hay noticia.
4. La edición se guarda en la base de la página como `ediciones/<fecha>`. La página está en `pagina/index.html`.

Los votos quedan en la base (`votos/<nota>` y `ajustes/gustos`), nunca en este repositorio.
`probar_fuentes.py` prueba qué medios responden. `trabajo/` no se sube.
