"""Genera los datos FICTICIOS del caso y la verdad de referencia.

Distribuidora Páramo Alto S.A.S. es una empresa inventada. Todo lo que sale de
aquí (clientes, NIT, facturas, movimientos y bancos) es FICTICIO y lo dice en el
nombre de cada archivo y en la columna `origen`.

Uso:  py -3.12 datos/generar.py --semilla 2026

Escribe:
  datos/ejemplo/cartera/cartera_abierta.csv
  datos/ejemplo/entrada/BANCO_*_FICTICIO_*.csv   (18 extractos, 3 formatos)
  esperado/conciliacion_esperada.csv              (escenario limpio)
  esperado/casos.csv                              (las 13 fallas sembradas y 3 controles)
  esperado/resumen_esperado.json                  (conteos del escenario limpio)

La verdad de referencia sale de la INTENCIÓN con que se generó cada fila, no de
leer los archivos: el oráculo (verificar.py) los lee por su cuenta y las pruebas
comprueban que los dos caminos dan lo mismo.
Solo biblioteca estándar.
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import math
import random
import re
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
DATOS = RAIZ / "datos"
EJEMPLO = DATOS / "ejemplo"
ESPERADO = RAIZ / "esperado"

FECHAS = [dt.date(2026, 11, 30) + dt.timedelta(days=i) for i in range(5)]  # lun 30-nov a vie 4-dic

# Formatos de cada banco ficticio (la misma tabla está en docs/formatos_bancos.md).
BANCOS = {
    "BANCO_UNO": {
        "sep": ";", "encoding": "utf-8-sig", "letra": "U",
        "encabezado": ["fecha", "valor", "moneda", "referencia", "id_transaccion", "descripcion", "origen"],
    },
    "BANCO_DOS": {
        "sep": ",", "encoding": "utf-8", "letra": "D",
        "encabezado": ["Fecha Movimiento", "Monto", "Divisa", "Ref Pago", "Numero Operacion", "Concepto", "origen"],
    },
    "BANCO_TRES": {
        "sep": "\t", "encoding": "cp1252", "letra": "T",
        "encabezado": ["FECHA", "IMPORTE", "MON", "REFERENCIA", "COMPROBANTE", "DETALLE", "origen"],
    },
}

TIPOS = ["Ferretería", "Depósito", "Ferreléctricos", "Tornillería", "Materiales"]
NOMBRES = ["La Bisagra Azul", "El Nivel Torcido", "Tuerca Mansa", "El Clavo Dormido", "La Llave Inglesa Roja",
           "Martillo Quieto", "El Taladro Paciente", "La Escuadra Chueca", "Tubo y Codo", "El Candado Verde",
           "La Brocha Seca", "El Serrucho Alegre"]
CIUDADES = ["Tunja", "Sogamoso", "Duitama", "Zipaquirá", "Facatativá"]

DESC = {
    "BANCO_UNO": ["Transferencia recibida", "Pago PSE recibido", "Abono por transferencia"],
    "BANCO_DOS": ["Deposito en efectivo", "Transferencia ACH", "Pago recibido"],
    # Banco Tres manda en Windows-1252 y con tildes: es la falla «archivo en ANSI».
    "BANCO_TRES": ["Consignación en sucursal", "Abono ferretería año 2026", "Transferencia de compañía"],
}


def leer_config(ruta: Path) -> dict[str, str]:
    cfg: dict[str, str] = {}
    for linea in ruta.read_text(encoding="utf-8").splitlines():
        if linea.strip() and not linea.lstrip().startswith("#") and "=" in linea:
            k, v = linea.split("=", 1)
            cfg.setdefault(k.strip(), v.strip())
    return cfg


def leer_trm_cache() -> list[tuple[dt.date, dt.date, str]]:
    filas = []
    with (DATOS / "trm_cache.csv").open(encoding="utf-8", newline="") as f:
        for r in csv.DictReader(f, delimiter=";"):
            filas.append((dt.date.fromisoformat(r["vigenciadesde"][:10]),
                          dt.date.fromisoformat(r["vigenciahasta"][:10]), r["valor"]))
    return filas


def trm_de(fecha: dt.date, trm: list) -> str:
    # La TRM de una fecha es la del registro con vigenciadesde <= fecha <= vigenciahasta.
    for desde, hasta, valor in trm:
        if desde <= fecha <= hasta:
            return valor
    raise ValueError(f"Sin TRM vigente para {fecha}")


# ---------- formato de montos y fechas por banco ----------

def _miles(entero: int) -> str:
    return f"{entero:,}".replace(",", ".")


def fmt_monto(banco: str, monto: Decimal, miles_falla: bool = False) -> str:
    neg = monto < 0
    m = abs(monto).quantize(Decimal("0.01"))
    entero, dec = divmod(int(m * 100), 100)
    signo = "-" if neg else ""
    if banco == "BANCO_UNO":
        return f"{signo}{_miles(entero)},{dec:02d}"
    if banco == "BANCO_DOS":
        if miles_falla:  # falla sembrada: punto de miles en un banco de punto decimal
            return f"{signo}{_miles(entero)}"
        return f"{signo}{entero}.{dec:02d}"
    return f"{signo}{entero},{dec:02d}"


def fmt_fecha(banco: str, fecha: dt.date) -> str:
    if banco == "BANCO_UNO":
        return fecha.strftime("%d/%m/%Y")
    if banco == "BANCO_DOS":
        return fecha.isoformat()
    return fecha.strftime("%d-%m-%Y")


def canon(monto: Decimal) -> str:
    m = monto.quantize(Decimal("0.01"))
    entero, dec = divmod(int(m * 100), 100)
    return f"{entero},{dec:02d}"


def a_cop(monto: Decimal, moneda: str, trm: str | None) -> int:
    # Misma cuenta que el SQL (Int(monto * tasa + 0.5)) en doble precisión.
    tasa = float(trm) if moneda == "USD" else 1.0
    return math.floor(float(monto) * tasa + 0.5)


def generar(semilla: int) -> None:
    rng = random.Random(semilla)
    cfg = leer_config(RAIZ / "config.ejemplo.txt")
    tol_cop = float(cfg["tolerancia_cop"])
    tol_pct = float(cfg["tolerancia_usd_pct"])
    trm = leer_trm_cache()

    # ---------- clientes y cartera ----------
    clientes = []
    for i in range(60):
        nombre = f"{rng.choice(TIPOS)} {rng.choice(NOMBRES)} {rng.choice(CIUDADES)} (ficticia)"
        clientes.append((nombre, f"NIT-FICT-{i + 1:04d}"))
    facturas = []
    for n in range(1, 401):
        cli = rng.choice(clientes)
        emision = dt.date(2026, 10, 1) + dt.timedelta(days=rng.randrange(0, 58))
        saldo = rng.randrange(150_000, 9_000_000, 100)
        facturas.append({"factura": f"FAC-{n:06d}", "cliente": cli[0], "nit": cli[1],
                         "emision": emision, "vence": emision + dt.timedelta(days=30), "saldo": saldo})
    por_factura = {f["factura"]: f for f in facturas}

    idx = list(range(400))
    rng.shuffle(idx)
    cortes = {"exacta_1": 240, "usd": 20, "dos_partes": 60, "tres_partes": 10,
              "parcial_1": 20, "parcial_2": 5, "sobrepago": 15, "sin_pago": 30}
    categoria: dict[str, str] = {}
    pos = 0
    for cat, n in cortes.items():
        for i in idx[pos:pos + n]:
            categoria[facturas[i]["factura"]] = cat
        pos += n
    assert pos == 400

    movs: list[dict] = []

    def mov(banco, fecha, moneda, monto, ref, intento, **extra):
        d = {"banco": banco, "fecha": fecha, "moneda": moneda, "monto": Decimal(monto),
             "ref_texto": ref, "intento": intento, "fecha_texto": None, "monto_texto": None,
             "moneda_texto": moneda, "rechazo": None, "caso": None}
        d.update(extra)
        movs.append(d)
        return d

    bancos = list(BANCOS)

    def partes(total: int, k: int) -> list[int]:
        cortes_ = sorted(rng.sample(range(100, total // 100), k - 1))
        trozos, prev = [], 0
        for c in cortes_ + [total // 100]:
            trozos.append((c - prev) * 100)
            prev = c
        trozos[-1] += total - sum(trozos)
        return trozos

    usd_forzado = False
    for f in facturas:
        cat, s, ref = categoria[f["factura"]], f["saldo"], f["factura"]
        if cat == "exacta_1":
            mov(rng.choice(bancos), rng.choice(FECHAS), "COP", s, ref, "pago")
        elif cat == "usd":
            fecha = FECHAS[0] if not usd_forzado else rng.choice(FECHAS)
            caso = None
            if not usd_forzado:
                usd_forzado, caso = True, "trm_fin_de_semana"
            t = Decimal(trm_de(fecha, trm))
            e = Decimal(rng.uniform(-0.004, 0.004)).quantize(Decimal("0.00001"))
            usd = (Decimal(s) / t * (1 + e)).quantize(Decimal("0.01"), ROUND_HALF_UP)
            mov(rng.choice(bancos), fecha, "USD", usd, ref, "pago", caso=caso)
        elif cat in ("dos_partes", "tres_partes"):
            for p in partes(s, 2 if cat == "dos_partes" else 3):
                mov(rng.choice(bancos), rng.choice(FECHAS), "COP", p, ref, "pago")
        elif cat == "parcial_1":
            mov(rng.choice(bancos), rng.choice(FECHAS), "COP",
                int(s * rng.uniform(0.4, 0.9)) // 100 * 100, ref, "pago")
        elif cat == "parcial_2":
            total = int(s * rng.uniform(0.5, 0.9)) // 100 * 100
            for p in partes(total, 2):
                mov(rng.choice(bancos), rng.choice(FECHAS), "COP", p, ref, "pago")
        elif cat == "sobrepago":
            mov(rng.choice(bancos), rng.choice(FECHAS), "COP", s + rng.randrange(5_000, 300_000, 100), ref, "pago")

    # Sin referencia: 25 vacías y 20 con una factura que no existe en la cartera.
    for i in range(25):
        mov(rng.choice(bancos), rng.choice(FECHAS), "COP", rng.randrange(80_000, 3_000_000, 100), "", "sin_ref")
    for i in range(20):
        mov(rng.choice(bancos), rng.choice(FECHAS), "COP", rng.randrange(80_000, 3_000_000, 100),
            f"FAC-{900 + i * 7:06d}", "sin_ref")

    # ---------- fallas a nivel de fila ----------
    pagos_simples = [m for m in movs if m["intento"] == "pago" and m["moneda"] == "COP"
                     and categoria[m["ref_texto"]] == "exacta_1"]
    rng.shuffle(pagos_simples)
    # Referencia con espacios o en minúscula (debe normalizarse y conciliar EXACTA).
    variantes = ["  {r}  ", "{l}", " {l} ", "{p} {n}", "{lp}- {n}"]
    for i, m in enumerate(pagos_simples[:15]):
        r = m["ref_texto"]
        m["ref_texto"] = variantes[i % 5].format(r=r, l=r.lower(), p="FAC-", n=r[4:], lp="fac")
        m["caso"] = "referencia_espacios_minuscula"
    # Punto de miles en Banco Dos (5 filas).
    dos = [m for m in pagos_simples[15:] if m["banco"] == "BANCO_DOS"][:5]
    for m in dos:
        m["miles_falla"] = True
        m["caso"] = "monto_punto_miles"
    # Duplicados: 12 movimientos que el banco manda dos veces.
    duplicar = [m for m in pagos_simples[40:] if not m.get("miles_falla")][:12]
    for m in duplicar:
        m["caso"] = "movimiento_duplicado_original"

    # Filas que se deben rechazar.
    def rechazo(banco, fecha, motivo, caso=None, **k):
        d = mov(banco, fecha, k.pop("moneda", "COP"), k.pop("monto", rng.randrange(50_000, 900_000, 100)),
                k.pop("ref", f"FAC-{rng.randrange(1, 401):06d}"), "rechazo", caso=caso, **k)
        d["rechazo"] = motivo
        return d

    rechazo("BANCO_UNO", FECHAS[1], "fecha_invalida", caso="fecha_31_02", fecha_texto="31/02/2026")
    rechazo("BANCO_UNO", FECHAS[2], "fecha_invalida", fecha_texto="32/12/2026")
    rechazo("BANCO_DOS", FECHAS[3], "fecha_invalida", fecha_texto="2026-13-01")
    rechazo("BANCO_TRES", FECHAS[4], "fecha_invalida", fecha_texto="00-12-2026")
    for b in bancos:
        rechazo(b, rng.choice(FECHAS), "monto_cero", monto=0)
        rechazo(b, rng.choice(FECHAS), "monto_invalido", monto=-rng.randrange(50_000, 900_000, 100))
    rechazo("BANCO_UNO", FECHAS[0], "monto_invalido", monto_texto="")
    rechazo("BANCO_TRES", FECHAS[3], "monto_invalido", monto_texto="1.2O0,00")
    for b in bancos + ["BANCO_UNO"]:
        rechazo(b, rng.choice(FECHAS), "moneda_invalida", moneda_texto="EUR")
    for i, txt in enumerate(["PAGO 123", "FAC-12345", "FACT-000123", "F-000045", "FAC-0001234",
                             "FAC_000077", "000088", "FAC-00A010", "ANTICIPO", "FAC--000099"]):
        rechazo(bancos[i % 3], rng.choice(FECHAS), "referencia_invalida", ref=txt)

    # ---------- armar los archivos ----------
    archivos: dict[str, list[dict]] = {}
    for b in bancos:
        for f in FECHAS:
            archivos[f"{b}_FICTICIO_{f:%Y%m%d}.csv"] = []
    for m in movs:
        archivos[f"{m['banco']}_FICTICIO_{m['fecha']:%Y%m%d}.csv"].append(m)
    contador = {b: 0 for b in bancos}
    for nombre in sorted(archivos):
        filas = archivos[nombre]
        rng.shuffle(filas)
        b = filas[0]["banco"] if filas else nombre.split("_FICTICIO_")[0]
        for m in filas:
            contador[b] += 1
            m["id"] = f"{BANCOS[b]['letra']}26-{contador[b]:06d}"
            m["descripcion"] = rng.choice(DESC[b])
        for m in [x for x in filas if x["caso"] == "movimiento_duplicado_original"]:
            copia = dict(m)
            copia["caso"] = "movimiento_duplicado"
            copia["es_duplicado"] = True
            filas.append(copia)

    # Pago en USD sin TRM vigente: el extracto del lunes 30-nov trae, tarde, un pago en dólares del
    # miércoles 25-nov. Ningún registro de la TRM lo cubre (ni el caché ni la consulta de url_trm, que
    # empiezan el 26-nov): se rechaza esa fila con el motivo «sin_trm» y la corrida sigue.
    # Va al final del archivo y sin usar el generador aleatorio, para que el resto de los datos no cambie.
    fac_sin_trm = [f for f in facturas if categoria[f["factura"]] == "sin_pago"][6]
    archivos["BANCO_DOS_FICTICIO_20261130.csv"].append({
        "banco": "BANCO_DOS", "fecha": dt.date(2026, 11, 25), "moneda": "USD", "moneda_texto": "USD",
        "monto": Decimal("1250.00"), "ref_texto": fac_sin_trm["factura"], "fecha_texto": None, "monto_texto": None,
        "id": "D26-900001", "descripcion": "Transferencia ACH", "intento": "rechazo", "caso": "usd_sin_trm",
        "rechazo": "sin_trm"})

    entrada = EJEMPLO / "entrada"
    entrada.mkdir(parents=True, exist_ok=True)
    for viejo in entrada.glob("*.csv"):
        viejo.unlink()

    def fila_texto(m: dict) -> list[str]:
        b = m["banco"]
        fecha = m["fecha_texto"] if m["fecha_texto"] is not None else fmt_fecha(b, m["fecha"])
        monto = m["monto_texto"] if m["monto_texto"] is not None else fmt_monto(b, m["monto"], m.get("miles_falla", False))
        return [fecha, monto, m["moneda_texto"], m["ref_texto"], m["id"], m["descripcion"], "FICTICIO"]

    def escribir(nombre: str, banco: str, filas: list[dict], encabezado=None, orden=None):
        conf = BANCOS[banco]
        cab = encabezado or conf["encabezado"]
        lineas = [conf["sep"].join(cab)]
        for i, m in enumerate(filas, start=1):
            m.setdefault("archivo", nombre)
            m.setdefault("linea", i)
            t = fila_texto(m)
            if orden:
                t = [t[j] for j in orden]
            lineas.append(conf["sep"].join(t))
        data = ("\r\n".join(lineas) + "\r\n").encode(conf["encoding"])
        (entrada / nombre).write_bytes(data)

    for nombre, filas in archivos.items():
        escribir(nombre, filas[0]["banco"] if filas else nombre.split("_FICTICIO_")[0], filas)

    # Archivo repetido: el banco reenvía el extracto del 1-dic, idéntico byte a byte.
    original = "BANCO_UNO_FICTICIO_20261201.csv"
    (entrada / "BANCO_UNO_FICTICIO_20261201reenvio.csv").write_bytes((entrada / original).read_bytes())
    # Archivo vacío (0 bytes).
    (entrada / "BANCO_DOS_FICTICIO_20261203_02.csv").write_bytes(b"")
    # Columnas cambiadas: Banco Tres manda IMPORTE antes que FECHA. Paga facturas que
    # quedan sin pago en la verdad, porque el archivo entero va a cuarentena.
    sin_pago = [f for f in facturas if categoria[f["factura"]] == "sin_pago"][:6]
    cambiadas = []
    for k, f in enumerate(sin_pago, start=1):
        cambiadas.append({"banco": "BANCO_TRES", "fecha": FECHAS[2], "moneda": "COP", "moneda_texto": "COP",
                          "monto": Decimal(f["saldo"]), "ref_texto": f["factura"], "fecha_texto": None,
                          "monto_texto": None, "id": f"T26-9{k:05d}", "descripcion": "Consignación en sucursal",
                          "intento": "cuarentena", "caso": None, "rechazo": None})
    cab = BANCOS["BANCO_TRES"]["encabezado"]
    orden = [1, 0, 2, 3, 4, 5, 6]
    escribir("BANCO_TRES_FICTICIO_20261202_02.csv", "BANCO_TRES", cambiadas,
             encabezado=[cab[j] for j in orden], orden=orden)

    # Cartera
    (EJEMPLO / "cartera").mkdir(parents=True, exist_ok=True)
    with (EJEMPLO / "cartera" / "cartera_abierta.csv").open("w", encoding="utf-8-sig", newline="") as fh:
        w = csv.writer(fh, delimiter=";", lineterminator="\r\n")
        w.writerow(["factura", "cliente", "nit_ficticio", "fecha_emision", "fecha_vencimiento", "saldo", "origen"])
        for f in facturas:
            w.writerow([f["factura"], f["cliente"], f["nit"], f["emision"].strftime("%d/%m/%Y"),
                        f["vence"].strftime("%d/%m/%Y"), f["saldo"], "FICTICIO"])

    # ---------- verdad de referencia (escenario limpio) ----------
    aceptados = [m for nombre in sorted(archivos) for m in archivos[nombre] if m["rechazo"] is None]
    pagado: dict[str, int] = {}
    pagado_usd: dict[str, int] = {}
    for m in aceptados:
        ref = re.sub(r"\s", "", m["ref_texto"]).upper()
        m["ref"] = ref
        m["trm"] = trm_de(m["fecha"], trm) if m["moneda"] == "USD" else None
        m["cop"] = a_cop(m["monto"], m["moneda"], m["trm"])
        if ref in por_factura and not m.get("es_duplicado"):
            pagado[ref] = pagado.get(ref, 0) + m["cop"]
            if m["moneda"] == "USD":
                pagado_usd[ref] = pagado_usd.get(ref, 0) + m["cop"]

    def estado_factura(ref: str) -> str:
        dif = pagado[ref] - por_factura[ref]["saldo"]
        tol = tol_cop + pagado_usd.get(ref, 0) * tol_pct / 100
        if abs(dif) <= tol:
            return "EXACTA"
        return "PARCIAL" if dif < 0 else "SOBREPAGO"

    salida = []
    for m in aceptados:
        ref = m["ref"]
        if m.get("es_duplicado"):
            estado = "DUPLICADO"
        elif ref not in por_factura:
            estado = "SIN_REFERENCIA"
        else:
            estado = estado_factura(ref)
        con_factura = estado not in ("DUPLICADO", "SIN_REFERENCIA")
        fac = por_factura.get(ref)
        salida.append({
            "banco": m["banco"], "archivo": m["archivo"], "linea": str(m["linea"]),
            "fecha": m["fecha"].strftime("%d/%m/%Y"), "id_transaccion": m["id"], "referencia": ref,
            "descripcion": m["descripcion"], "cliente": fac["cliente"] if con_factura else "",
            "moneda": m["moneda"], "monto_original": canon(m["monto"]),
            "trm": m["trm"].replace(".", ",") if m["trm"] else "",
            "trm_origen": "API" if m["trm"] else "",
            "monto_cop": str(m["cop"]),
            "saldo_factura": str(fac["saldo"]) if con_factura else "",
            "pagado_factura": str(pagado[ref]) if con_factura else "",
            "diferencia": str(pagado[ref] - fac["saldo"]) if con_factura else "",
            "estado": estado,
        })
    ESPERADO.mkdir(exist_ok=True)
    columnas = list(salida[0].keys())
    with (ESPERADO / "conciliacion_esperada.csv").open("w", encoding="utf-8-sig", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=columnas, delimiter=";", lineterminator="\r\n")
        w.writeheader()
        w.writerows(salida)

    rechazados = [m for nombre in sorted(archivos) for m in archivos[nombre] if m["rechazo"]]
    cuenta = lambda e: sum(1 for s in salida if s["estado"] == e)
    resumen = {
        "escenario": "limpio",
        "archivos_en_entrada": len(list(entrada.glob("*.csv"))),
        "archivos_leidos": len(archivos),
        "archivos_repetidos": 1,
        "archivos_cuarentena": 2,
        "filas_leidas": len(aceptados) + len(rechazados),
        "filas_aceptadas": len(aceptados),
        "filas_rechazadas": len(rechazados),
        "exactas": cuenta("EXACTA"), "parciales": cuenta("PARCIAL"), "sobrepagos": cuenta("SOBREPAGO"),
        "sin_referencia": cuenta("SIN_REFERENCIA"), "duplicados": cuenta("DUPLICADO"),
        "rechazos_por_motivo": {k: sum(1 for m in rechazados if m["rechazo"] == k)
                                for k in sorted({m["rechazo"] for m in rechazados})},
        "facturas": 400, "facturas_sin_pago": cortes["sin_pago"],
    }
    (ESPERADO / "resumen_esperado.json").write_text(json.dumps(resumen, indent=2, ensure_ascii=False) + "\n",
                                                    encoding="utf-8", newline="\r\n")  # mismo byte en Windows y Linux

    # ---------- catálogo de casos ----------
    def primero(caso):
        return next(m for nombre in sorted(archivos) for m in archivos[nombre] if m["caso"] == caso)

    casos = []

    def caso(n, tipo, nombre, desc, archivo, id_, escenario, esperado):
        casos.append({"n": n, "tipo": tipo, "caso": nombre, "descripcion": desc, "archivo": archivo,
                      "id_transaccion": id_, "escenario": escenario, "resultado_esperado": esperado})

    d = primero("movimiento_duplicado")
    caso(1, "falla", "movimiento_duplicado", "El banco manda dos veces el mismo movimiento (mismo id).",
         d["archivo"], d["id"], "limpio", "estado:DUPLICADO")
    d = primero("monto_punto_miles")
    caso(2, "falla", "monto_punto_miles", "Banco Dos usa punto decimal, pero esta fila trae punto de miles.",
         d["archivo"], d["id"], "limpio", "estado:EXACTA")
    d = primero("fecha_31_02")
    caso(3, "falla", "fecha_31_02", "Fecha 31/02/2026, que no existe.", d["archivo"], d["id"], "limpio",
         "rechazo:fecha_invalida")
    d = primero("referencia_espacios_minuscula")
    caso(4, "falla", "referencia_espacios_minuscula", "Referencia con espacios o en minúscula.",
         d["archivo"], d["id"], "limpio", "estado:EXACTA")
    d = next(m for m in aceptados if categoria.get(m["ref"]) == "parcial_1")
    caso(5, "falla", "pago_parcial", "Paga menos que el saldo de la factura.", d["archivo"], d["id"], "limpio",
         "estado:PARCIAL")
    d = next(m for m in aceptados if categoria.get(m["ref"]) == "sobrepago")
    caso(6, "falla", "sobrepago", "Paga más que el saldo de la factura.", d["archivo"], d["id"], "limpio",
         "estado:SOBREPAGO")
    d = next(m for m in aceptados if m["moneda"] == "USD" and m["caso"] is None)
    caso(7, "falla", "pago_usd", "Pago en USD: se pasa a pesos con la TRM de su fecha.", d["archivo"], d["id"],
         "limpio", "estado:EXACTA")
    caso(8, "falla", "archivo_vacio", "Extracto de 0 bytes.", "BANCO_DOS_FICTICIO_20261203_02.csv", "", "limpio",
         "cuarentena:archivo_vacio")
    caso(9, "falla", "columnas_cambiadas", "Banco Tres manda IMPORTE antes que FECHA.",
         "BANCO_TRES_FICTICIO_20261202_02.csv", "", "limpio", "cuarentena:encabezados_distintos")
    d = next(m for m in aceptados if m["banco"] == "BANCO_TRES" and "ó" in m["descripcion"])
    caso(10, "falla", "archivo_ansi", "Banco Tres viene en Windows-1252 con tildes: la descripción debe llegar igual.",
         d["archivo"], d["id"], "limpio", "descripcion:" + d["descripcion"])
    caso(11, "falla", "archivo_repetido", "El banco reenvía el extracto del 1-dic (misma huella SHA-256).",
         "BANCO_UNO_FICTICIO_20261201reenvio.csv", "", "limpio", "repetido")
    caso(12, "falla", "archivo_bloqueado", "Otro programa tiene abierto el extracto mientras corre el flujo.",
         "BANCO_DOS_FICTICIO_20261204.csv", "", "fallas", "cuarentena:archivo_bloqueado")
    d = primero("usd_sin_trm")
    caso(13, "falla", "usd_sin_trm", "Pago en USD del 25-nov, fecha que no cubre ningún registro de la TRM: "
         "se rechaza solo esa fila y la corrida sigue.", d["archivo"], d["id"], "limpio", "rechazo:sin_trm")
    d = primero("trm_fin_de_semana")
    caso(14, "control", "trm_fin_de_semana", "Pago en USD del lunes 30-nov: usa la TRM vigente del 28 al 30-nov.",
         d["archivo"], d["id"], "limpio", "trm:" + trm_de(FECHAS[0], trm).replace(".", ","))
    d = next(m for m in aceptados if categoria.get(m["ref"]) == "dos_partes")
    caso(15, "control", "pago_en_dos_partes", "Dos pagos que juntos cubren la factura.", d["archivo"], d["id"],
         "limpio", "estado:EXACTA")
    d = next(m for m in aceptados if m["intento"] == "sin_ref" and m["ref_texto"])
    caso(16, "control", "referencia_inexistente", "La referencia no existe en la cartera.", d["archivo"], d["id"],
         "limpio", "estado:SIN_REFERENCIA")
    with (ESPERADO / "casos.csv").open("w", encoding="utf-8-sig", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(casos[0].keys()), delimiter=";", lineterminator="\r\n")
        w.writeheader()
        w.writerows(casos)

    print(f"Facturas: 400 · movimientos en extractos válidos: {resumen['filas_leidas']} "
          f"· aceptados: {resumen['filas_aceptadas']} · rechazados: {resumen['filas_rechazadas']}")


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--semilla", type=int, default=2026)
    generar(p.parse_args().semilla)


if __name__ == "__main__":
    main()
