"""Baja UNA vez la TRM de las fechas del caso y la guarda en datos/trm_cache.csv.

Fuente: conjunto 32sa-8pi3 de datos.gov.co, «Tasa de Cambio Representativa del
Mercado- TRM», publicado por la Superintendencia Financiera de Colombia bajo
licencia CC BY-SA 4.0. El archivo que se genera hereda esa licencia
(ver datos/LICENCIA_TRM.md).

Uso:  py -3.12 datos/bajar_trm.py
Solo biblioteca estándar.
"""
from __future__ import annotations

import csv
import datetime as dt
import json
import sys
import urllib.request
from pathlib import Path

CONJUNTO = "32sa-8pi3 Tasa de Cambio Representativa del Mercado- TRM"
PUBLICA = "Superintendencia Financiera de Colombia (datos.gov.co)"
LICENCIA = "CC BY-SA 4.0"

# Mismo filtro que usa el flujo (config.ejemplo.txt, clave url_trm).
# El registro del 28-nov-2026 cubre hasta el lunes 30-nov: por eso el filtro
# arranca antes de la semana del caso (30-nov a 4-dic).
URL = (
    "https://www.datos.gov.co/resource/32sa-8pi3.json"
    "?$where=vigenciadesde%20between%20%272026-11-26T00:00:00%27%20and%20%272026-12-04T00:00:00%27"
    "&$order=vigenciadesde%20ASC"
)

COLUMNAS = ["vigenciadesde", "vigenciahasta", "valor", "unidad",
            "conjunto", "publica", "licencia", "url_consulta", "consultado"]


def main() -> int:
    destino = Path(__file__).resolve().parent / "trm_cache.csv"
    req = urllib.request.Request(URL, headers={"User-Agent": "pad-conciliacion-recaudos/1.0"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        datos = json.loads(resp.read().decode("utf-8"))
    if not datos:
        print("La API no devolvió registros: no se escribe nada.")
        return 1
    consultado = dt.datetime.now().astimezone().isoformat(timespec="seconds")
    with destino.open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, delimiter=";", lineterminator="\r\n")
        w.writerow(COLUMNAS)
        for r in datos:
            w.writerow([r["vigenciadesde"], r["vigenciahasta"], r["valor"], r["unidad"],
                        CONJUNTO, PUBLICA, LICENCIA, URL, consultado])
    print(f"{len(datos)} registros guardados en {destino.name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
