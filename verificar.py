"""Oráculo: recalcula la conciliación por su cuenta y la compara con lo que dejó el flujo.

No usa SQL ni nada del flujo: lee los mismos extractos, la cartera y el caché de la
TRM, aplica las reglas de docs/reglas.md en Python y compara cifra por cifra.

Usos:
  py -3.12 verificar.py --escenario limpio --id-corrida <GUID>
        Compara demo\\salida (CSV y Excel), demo\\control\\bitacora.csv y la cuarentena
        contra lo que debía salir. Escribe resultados/verificacion_<fecha>_<escenario>.md.
  py -3.12 verificar.py --intermedios <carpeta>
        Escribe movimientos.csv, trm.csv y cartera_abierta.csv como los deja el flujo,
        para probar sql/conciliar.sql fuera de PAD (herramientas/probar_sql.ps1).
  py -3.12 verificar.py --comparar-conciliacion <archivo.csv>
        Compara un CSV de conciliación contra el oráculo (escenario limpio).
  py -3.12 verificar.py --comparar-sin-trm <archivo.csv>
        Compara la salida de sql/sin_trm.sql contra los rechazos «sin_trm» del oráculo.
  py -3.12 verificar.py --control-filas [--id-corrida <GUID>]
        Revisa que las filas aceptadas sean las mismas que quedaron en el CSV de salida, una por una (archivo
        y línea), y que cuadren con lo conciliado en la bitácora. También falla si la cartera tiene una comilla
        suelta, y dice en qué línea. No mira si el estado de cada pago está bien.
        No usa el oráculo, así que sirve con cualquier extracto. Sin --id-corrida mira la última corrida.
  Con --bordes, las dos comparaciones usan los casos borde en vez de los datos de ejemplo.

Solo biblioteca estándar. Python 3.12.
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import hashlib
import io
import json
import math
import re
import shutil
import subprocess
import sys
import tempfile
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

RAIZ = Path(__file__).resolve().parent

FORMATOS = {
    # banco: (separador, codificación, encabezado esperado, formato de fecha)
    "BANCO_UNO": (";", "utf-8-sig",
                  ["fecha", "valor", "moneda", "referencia", "id_transaccion", "descripcion", "origen"], "%d/%m/%Y"),
    "BANCO_DOS": (",", "utf-8-sig",
                  ["Fecha Movimiento", "Monto", "Divisa", "Ref Pago", "Numero Operacion", "Concepto", "origen"],
                  "%Y-%m-%d"),
    "BANCO_TRES": ("\t", "cp1252",
                   ["FECHA", "IMPORTE", "MON", "REFERENCIA", "COMPROBANTE", "DETALLE", "origen"], "%d-%m-%Y"),
}
PATRON_FECHA = {"BANCO_UNO": r"^\d{2}/\d{2}/\d{4}$", "BANCO_DOS": r"^\d{4}-\d{2}-\d{2}$",
                "BANCO_TRES": r"^\d{2}-\d{2}-\d{4}$"}
COLUMNAS_SALIDA = ["banco", "archivo", "linea", "fecha", "id_transaccion", "referencia", "descripcion", "cliente",
                   "moneda", "monto_original", "trm", "trm_origen", "monto_cop", "saldo_factura", "pagado_factura",
                   "diferencia", "estado"]
COLUMNAS_RECHAZOS = ["banco", "archivo", "linea", "fecha", "monto", "moneda", "referencia", "motivo"]
COLUMNAS_BITACORA = ["id_corrida", "inicio", "fin", "duracion_s", "archivos_leidos", "archivos_repetidos",
                     "archivos_cuarentena", "filas_leidas", "filas_aceptadas", "filas_rechazadas", "exactas",
                     "parciales", "sobrepagos", "sin_referencia", "duplicados", "trm_origen", "estado", "error",
                     "build_pad"]
TRM_CACHE = "TRM de caché"


# ---------------------------------------------------------------- configuración

def leer_config(ruta: Path, extra: Path | None = None) -> dict[str, str]:
    """clave=valor; gana la PRIMERA aparición (el flujo lee primero el archivo del escenario)."""
    texto = ""
    if extra and extra.exists():
        texto += extra.read_text(encoding="utf-8-sig") + "\n"
    texto += ruta.read_text(encoding="utf-8-sig")
    cfg: dict[str, str] = {}
    for linea in texto.splitlines():
        if linea.strip() and not linea.lstrip().startswith("#") and "=" in linea:
            k, v = linea.split("=", 1)
            cfg.setdefault(k.strip(), v.strip())
    repo = str(RAIZ)
    return {k: v.replace("{REPO}", repo) for k, v in cfg.items()}


def config_por_defecto() -> Path:
    propio = RAIZ / "config.txt"
    return propio if propio.exists() else RAIZ / "config.ejemplo.txt"


# ---------------------------------------------------------------- lectura

def leer_trm(ruta: Path) -> list[dict]:
    """Registros del caché tal como los transforma el flujo (dd/mm/aaaa y coma decimal)."""
    filas = []
    with ruta.open(encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f, delimiter=";"):
            filas.append({
                "desde": dt.date.fromisoformat(r["vigenciadesde"][:10]),
                "hasta": dt.date.fromisoformat(r["vigenciahasta"][:10]),
                "valor": float(r["valor"]), "valor_texto": r["valor"].replace(".", ","),
            })
    return filas


def leer_cartera(ruta: Path) -> dict[str, dict]:
    with ruta.open(encoding="utf-8-sig", newline="") as f:
        return {r["factura"]: {"cliente": r["cliente"], "saldo": int(r["saldo"])}
                for r in csv.DictReader(f, delimiter=";")}


def huella(ruta: Path) -> str:
    return hashlib.sha256(ruta.read_bytes()).hexdigest().upper()


def es_utf8_con_tildes(datos: bytes) -> bool:
    """True si el archivo trae BOM de UTF-8 o caracteres no ASCII que son UTF-8 válido."""
    if datos.startswith(b"\xef\xbb\xbf"):
        return True
    if datos.isascii():
        return False
    try:
        datos.decode("utf-8")
    except UnicodeDecodeError:
        return False
    return True


def neutralizar_formula(texto: str) -> str:
    """docs/reglas.md §5: un texto del extracto que empieza por = + - @, tabulador o retorno lleva un ' adelante.

    Así Excel no lo toma como fórmula al abrir el CSV o el Excel. Un número con signo («-500,00») no se toca.
    Es la misma regla que aplican sql/conciliar.sql y Leer_y_validar (flujo/robin). Los dígitos son solo 0-9:
    \\d aceptaría también otros dígitos Unicode («-٣», «+１»), y el SQL ([0-9]) no los acepta.
    """
    if texto and texto[0] in "=+-@\t\r" and not re.fullmatch(r"[+-][0-9][0-9.,]*", texto):
        return "'" + texto
    return texto


def banco_de(nombre: str) -> str | None:
    for b in FORMATOS:
        if nombre.upper().startswith(b + "_"):
            return b
    return None


def normalizar_monto(banco: str, texto: str) -> str | None:
    """Devuelve el monto canónico «entero,dd» o None si no es un número positivo válido."""
    t = texto.strip()
    if banco == "BANCO_UNO":
        # Punto de miles solo en grupos de 3 («1.500.000,00»). «1500.50» o «1.50,00» no se adivinan: se rechazan.
        if "." in t and not re.fullmatch(r"\d{1,3}(\.\d{3})+(,\d{1,2})?", t):
            return None
        t = t.replace(".", "")
    elif banco == "BANCO_DOS":
        if re.fullmatch(r"\d{1,3}(\.\d{3})+", t):  # punto de miles en un banco de punto decimal
            t = t.replace(".", "")
        else:
            t = t.replace(".", ",")
    m = re.fullmatch(r"(\d+)(?:,(\d{1,2}))?", t)
    if not m:
        return None
    entero = str(int(m.group(1)))
    dec = (m.group(2) or "").ljust(2, "0")
    return f"{entero},{dec}"


def validar_fila(banco: str, campos: list[str]) -> tuple[dict | None, str | None]:
    fecha_t, monto_t, moneda_t, ref_t, id_t, desc_t = campos[:6]
    fmt = FORMATOS[banco][3]
    try:
        if not re.fullmatch(PATRON_FECHA[banco], fecha_t.strip()):
            raise ValueError
        fecha = dt.datetime.strptime(fecha_t.strip(), fmt).date()
    except ValueError:
        return None, "fecha_invalida"
    monto = normalizar_monto(banco, monto_t)
    if monto is None:
        return None, "monto_invalido"
    if not re.search(r"[1-9]", monto):
        return None, "monto_cero"
    moneda = moneda_t.strip().upper()
    if moneda not in ("COP", "USD"):
        return None, "moneda_invalida"
    ref = re.sub(r"\s", "", ref_t).upper()
    if ref and not re.fullmatch(r"FAC-\d{6}", ref):
        return None, "referencia_invalida"
    return {"fecha": fecha, "monto_texto": monto, "moneda": moneda, "referencia": ref,
            "id_transaccion": id_t.strip(), "descripcion": desc_t.strip()}, None


# ---------------------------------------------------------------- simulación

@dataclass
class Resultado:
    conciliacion: list[dict] = field(default_factory=list)
    rechazos: list[dict] = field(default_factory=list)
    cuarentena: list[dict] = field(default_factory=list)
    repetidos: list[str] = field(default_factory=list)
    procesados: list[tuple[str, str]] = field(default_factory=list)  # (huella, archivo)
    movimientos: list[dict] = field(default_factory=list)
    filas_leidas: int = 0

    def conteos(self) -> dict[str, int]:
        c = lambda e: sum(1 for r in self.conciliacion if r["estado"] == e)
        return {
            "archivos_leidos": len(self.procesados), "archivos_repetidos": len(self.repetidos),
            "archivos_cuarentena": len(self.cuarentena), "filas_leidas": self.filas_leidas,
            "filas_aceptadas": len(self.conciliacion), "filas_rechazadas": len(self.rechazos),
            "exactas": c("EXACTA"), "parciales": c("PARCIAL"), "sobrepagos": c("SOBREPAGO"),
            "sin_referencia": c("SIN_REFERENCIA"), "duplicados": c("DUPLICADO"),
        }


def simular(entrada: Path, cartera: dict, trm: list[dict], cfg: dict, previos: set[str],
            bloqueados: set[str] = frozenset(), trm_origen: str = "API") -> Resultado:
    res = Resultado()
    vistos = set(previos)
    seq = 0
    for ruta in sorted(entrada.glob("*.csv"), key=lambda p: p.name):
        nombre = ruta.name
        if nombre in bloqueados:
            res.cuarentena.append({"archivo": nombre, "motivo": "archivo_bloqueado"})
            continue
        h = huella(ruta)
        if h in vistos:
            res.repetidos.append(nombre)
            continue
        vistos.add(h)  # reglas §1: la huella cuenta desde que se calcula, aunque el archivo termine en cuarentena
        banco = banco_de(nombre)
        if banco is None:
            res.cuarentena.append({"archivo": nombre, "motivo": "banco_desconocido"})
            continue
        sep, enc, cab, _ = FORMATOS[banco]
        try:
            texto = ruta.read_bytes().decode(enc)
        except UnicodeDecodeError:
            res.cuarentena.append({"archivo": nombre, "motivo": "codificacion_invalida"})
            continue
        if enc == "cp1252" and es_utf8_con_tildes(ruta.read_bytes()):
            # Windows-1252 «lee» casi cualquier byte: un archivo guardado en UTF-8 pasaría con «Ã³» en vez de «ó».
            res.cuarentena.append({"archivo": nombre, "motivo": "codificacion_invalida"})
            continue
        lineas = [l for l in texto.splitlines() if l.strip()]
        if len(lineas) < 2:
            res.cuarentena.append({"archivo": nombre, "motivo": "archivo_vacio"})
            continue
        if lineas[0].strip().split(sep) != cab:  # Leer_y_validar hace Trim del encabezado antes de compararlo
            res.cuarentena.append({"archivo": nombre, "motivo": "encabezados_distintos"})
            continue
        res.procesados.append((h, nombre))
        # QUOTE_NONE: el flujo parte cada fila por el separador y nada más. Una comilla es un carácter cualquiera.
        for n, campos in enumerate(csv.reader(io.StringIO("\n".join(lineas[1:])), delimiter=sep,
                                              quoting=csv.QUOTE_NONE), start=1):
            res.filas_leidas += 1
            if len(campos) != len(cab):
                res.rechazos.append({"banco": banco, "archivo": nombre, "linea": str(n), "fecha": "", "monto": "",
                                     "moneda": "", "referencia": "", "motivo": "fila_mal_formada"})
                continue
            fila, motivo = validar_fila(banco, campos)
            if motivo:  # los valores tal como venían, con el ' de §5 si empiezan como una fórmula
                res.rechazos.append({"banco": banco, "archivo": nombre, "linea": str(n),
                                     "fecha": neutralizar_formula(campos[0]),
                                     "monto": neutralizar_formula(campos[1]),
                                     "moneda": neutralizar_formula(campos[2]),
                                     "referencia": neutralizar_formula(campos[3]), "motivo": motivo})
                continue
            seq += 1
            fila.update({"seq": seq, "banco": banco, "archivo": nombre, "linea": n})
            res.movimientos.append(fila)
    # movimientos guarda TODAS las filas aceptadas por Leer_y_validar (es trabajo\movimientos.csv, el insumo
    # del SQL); las que no tienen TRM vigente se rechazan en Conciliar y no entran a la conciliación.
    validos, sin_trm = separar_sin_trm(res.movimientos, trm)
    res.rechazos += sin_trm
    res.conciliacion = conciliar(validos, cartera, trm, cfg, trm_origen)
    return res


def trm_vigente(fecha: dt.date, trm: list[dict]) -> dict | None:
    for r in trm:
        if r["desde"] <= fecha <= r["hasta"]:
            return r
    return None


def separar_sin_trm(movs: list[dict], trm: list[dict]) -> tuple[list[dict], list[dict]]:
    """Aparta los pagos en USD cuya fecha no cubre ningún registro de la TRM (docs/reglas.md §3).

    Se rechaza solo esa fila, con el motivo «sin_trm», y la corrida sigue. La fila rechazada no cuenta
    para nada más: ni suma a su factura ni hace DUPLICADO a otra con el mismo id. Como ya pasó la
    validación del §2, va a los rechazos con sus valores normalizados (lo mismo que devuelve sql/sin_trm.sql).
    """
    validos, rechazos = [], []
    for m in sorted(movs, key=lambda x: x["seq"]):
        if m["moneda"] == "USD" and trm_vigente(m["fecha"], trm) is None:
            rechazos.append({"banco": m["banco"], "archivo": m["archivo"], "linea": str(m["linea"]),
                             "fecha": m["fecha"].strftime("%d/%m/%Y"), "monto": m["monto_texto"],
                             "moneda": m["moneda"], "referencia": m["referencia"], "motivo": "sin_trm"})
        else:
            validos.append(m)
    return validos, rechazos


def conciliar(movs: list[dict], cartera: dict, trm: list[dict], cfg: dict, trm_origen: str) -> list[dict]:
    tol_cop = float(cfg["tolerancia_cop"])
    tol_pct = float(cfg["tolerancia_usd_pct"])
    vistos: set[tuple[str, str]] = set()
    pagado: dict[str, int] = {}
    pagado_usd: dict[str, int] = {}
    for m in sorted(movs, key=lambda x: x["seq"]):
        # Un id vacío no se compara con nada: en Jet SQL NULL = NULL es falso (docs/reglas.md §3).
        clave = (m["banco"], m["id_transaccion"])
        m["duplicado"] = bool(m["id_transaccion"]) and clave in vistos
        if m["id_transaccion"]:
            vistos.add(clave)
        t = trm_vigente(m["fecha"], trm) if m["moneda"] == "USD" else None
        if m["moneda"] == "USD" and t is None:
            # Nunca se inventa una tasa: esas filas se apartan antes con separar_sin_trm.
            raise ValueError(f"sin TRM vigente para el pago en USD del {m['fecha']:%d/%m/%Y} "
                             f"({m['archivo']}, línea {m['linea']}): pásalo antes por separar_sin_trm")
        m["trm"] = t
        tasa = t["valor"] if t else 1.0
        m["cop"] = math.floor(float(m["monto_texto"].replace(",", ".")) * tasa + 0.5)
        if not m["duplicado"] and m["referencia"] in cartera:
            pagado[m["referencia"]] = pagado.get(m["referencia"], 0) + m["cop"]
            if m["moneda"] == "USD":
                pagado_usd[m["referencia"]] = pagado_usd.get(m["referencia"], 0) + m["cop"]
    salida = []
    for m in sorted(movs, key=lambda x: x["seq"]):
        ref = m["referencia"]
        if m["duplicado"]:
            estado = "DUPLICADO"
        elif ref not in cartera:
            estado = "SIN_REFERENCIA"
        else:
            dif = pagado[ref] - cartera[ref]["saldo"]
            if abs(dif) <= tol_cop + pagado_usd.get(ref, 0) * tol_pct / 100:
                estado = "EXACTA"
            else:
                estado = "PARCIAL" if dif < 0 else "SOBREPAGO"
        con = estado not in ("DUPLICADO", "SIN_REFERENCIA")
        salida.append({
            "banco": m["banco"], "archivo": m["archivo"], "linea": str(m["linea"]),
            "fecha": m["fecha"].strftime("%d/%m/%Y"), "id_transaccion": neutralizar_formula(m["id_transaccion"]),
            "referencia": ref, "descripcion": neutralizar_formula(m["descripcion"]),
            "cliente": cartera[ref]["cliente"] if con else "",
            "moneda": m["moneda"], "monto_original": m["monto_texto"],
            "trm": m["trm"]["valor_texto"] if m["trm"] else "",
            "trm_origen": trm_origen if m["trm"] else "",
            "monto_cop": str(m["cop"]),
            "saldo_factura": str(cartera[ref]["saldo"]) if con else "",
            "pagado_factura": str(pagado[ref]) if con else "",
            "diferencia": str(pagado[ref] - cartera[ref]["saldo"]) if con else "",
            "estado": estado,
        })
    return salida


# ---------------------------------------------------------------- escenarios

def datos_repo() -> tuple[Path, dict, list[dict]]:
    ej = RAIZ / "datos" / "ejemplo"
    return ej / "entrada", leer_cartera(ej / "cartera" / "cartera_abierta.csv"), leer_trm(RAIZ / "datos" / "trm_cache.csv")


def esperado_escenario(escenario: str, cfg: dict, trm_origen: str = "API") -> tuple[Resultado, Resultado | None]:
    """Devuelve (resultado de la corrida del escenario, resultado previo si lo hay)."""
    entrada, cartera, trm = datos_repo()
    if escenario == "limpio":
        return simular(entrada, cartera, trm, cfg, set(), trm_origen=trm_origen), None
    if escenario == "repetido":
        previo = simular(entrada, cartera, trm, cfg, set(), trm_origen=trm_origen)
        segundo = simular(entrada, cartera, trm, cfg, {h for h, _ in previo.procesados}, trm_origen=trm_origen)
        return segundo, previo
    if escenario == "fallas":
        return simular(entrada, cartera, trm, cfg, set(), bloqueados={"BANCO_DOS_FICTICIO_20261204.csv"},
                       trm_origen=TRM_CACHE), None
    raise ValueError(escenario)


# ---------------------------------------------------------------- comparación

def leer_csv(ruta: Path, sep: str = ";") -> list[dict]:
    with ruta.open(encoding="utf-8-sig", newline="") as f:
        return [{k: (v or "") for k, v in r.items()} for r in csv.DictReader(f, delimiter=sep)]


def _numero(s: str) -> float | None:
    s = s.strip()
    if re.fullmatch(r"-?\d+(,\d+)?", s):
        return float(s.replace(",", "."))
    if re.fullmatch(r"-?\d+(\.\d+)?", s):
        return float(s)
    return None


def iguales(a: str, b: str, flexible: bool) -> bool:
    a, b = str(a).strip(), str(b).strip()
    if a == b:
        return True
    if flexible:  # Excel puede guardar «1234,00» como el número 1234: se comparan como números.
        if a.startswith("'") and a[1:] == b:  # en Excel el ' de docs/reglas.md §5 es prefijo, no parte del valor
            return True
        na, nb = _numero(a), _numero(b)
        return na is not None and nb is not None and abs(na - nb) < 1e-9
    return False


def comparar_filas(esperadas: list[dict], reales: list[dict], columnas: list[str], llave=("archivo", "linea"),
                   etiqueta: str = "", flexible: bool = False) -> list[str]:
    difs: list[str] = []
    if reales and list(reales[0].keys()) != columnas:
        difs.append(f"{etiqueta}: columnas distintas: {list(reales[0].keys())}")
        return difs
    e = {tuple(r[k] for k in llave): r for r in esperadas}
    r_ = {tuple(r.get(k, "") for k in llave): r for r in reales}
    for k in sorted(set(e) - set(r_)):
        difs.append(f"{etiqueta}: falta la fila {k}")
    for k in sorted(set(r_) - set(e)):
        difs.append(f"{etiqueta}: sobra la fila {k}")
    for k in sorted(set(e) & set(r_)):
        for c in columnas:
            if not iguales(e[k][c], r_[k].get(c, ""), flexible):
                difs.append(f"{etiqueta}: {k} columna {c}: esperado «{e[k][c]}», salió «{r_[k].get(c, '')}»")
    if len(reales) != len(r_):
        difs.append(f"{etiqueta}: hay filas repetidas ({len(reales)} filas, {len(r_)} distintas)")
    return difs


def leer_xlsx(ruta: Path, destino: Path) -> dict[str, list[dict]]:
    """Lee las hojas del Excel. openpyxl si está; si no, Excel por COM invisible.

    Las filas totalmente vacías no cuentan: la plantilla da formato a Detalle!A2:Q1000 y Rechazos!A2:H1000,
    y openpyxl devuelve esas filas con formato y sin valores (herramientas/leer_xlsx.ps1 ya las salta).
    """
    try:
        import openpyxl  # type: ignore
    except ImportError:
        openpyxl = None
    hojas: dict[str, list[dict]] = {}
    if openpyxl:
        wb = openpyxl.load_workbook(ruta, data_only=True, read_only=True)
        for ws in wb.worksheets:
            filas = [["" if v is None else str(v) for v in fila] for fila in ws.iter_rows(values_only=True)]
            filas = [f for f in filas if any(f)]
            if filas:
                hojas[ws.title] = [dict(zip(filas[0], f)) for f in filas[1:]]
        return hojas
    destino.mkdir(parents=True, exist_ok=True)
    subprocess.run(["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
                    str(RAIZ / "herramientas" / "leer_xlsx.ps1"), "-Archivo", str(ruta), "-Destino", str(destino)],
                   check=True, capture_output=True)
    for csv_hoja in destino.glob("*.csv"):
        hojas[csv_hoja.stem] = leer_csv(csv_hoja)
    return hojas


def hay_avisos(res: Resultado, trm_origen: str) -> bool:
    """docs/reglas.md §4: cuarentena, repetidos, TRM de caché o filas sin_trm dejan la corrida OK_CON_AVISOS."""
    return bool(res.cuarentena or res.repetidos or trm_origen == TRM_CACHE
                or any(r["motivo"] == "sin_trm" for r in res.rechazos))


def verificar_corrida(escenario: str, id_corrida: str, cfg: dict,
                      revisar_excel: bool = True) -> tuple[list[str], dict]:
    raiz = Path(cfg["raiz_demo"])
    fecha = cfg["fecha_corte"]
    salida = raiz / "salida"
    difs: list[str] = []

    bit = [r for r in leer_csv(raiz / "control" / "bitacora.csv") if r["id_corrida"] == id_corrida] \
        if (raiz / "control" / "bitacora.csv").exists() else []
    if len(bit) != 1:
        difs.append(f"bitácora: se esperaba 1 fila con id {id_corrida} y hay {len(bit)}")
        return difs, {}
    fila_bit = bit[0]
    origen = fila_bit.get("trm_origen", "")
    # limpio: la API tiene que haber respondido (si no, el cuadre de la TRM no se comprueba).
    # repetido: no se concilia nada, así que no hay origen. fallas: la API no existe a propósito.
    origen_esperado = {"limpio": "API", "repetido": "", "fallas": TRM_CACHE}[escenario]
    if origen != origen_esperado:
        difs.append(f"bitácora: trm_origen debía ser «{origen_esperado}» y es «{origen}»")
    esperado, previo = esperado_escenario(escenario, cfg)

    conteos = esperado.conteos()
    for k, v in conteos.items():
        if str(v) != fila_bit.get(k, ""):
            difs.append(f"bitácora: {k} esperado {v}, salió «{fila_bit.get(k, '')}»")
    if fila_bit.get("estado") == "FALLO":
        difs.append(f"bitácora: estado FALLO ({fila_bit.get('error', '')})")
    elif hay_avisos(esperado, origen_esperado) and fila_bit.get("estado") != "OK_CON_AVISOS":
        difs.append(f"bitácora: estado debía ser «OK_CON_AVISOS» y es «{fila_bit.get('estado', '')}»")
    error_bit = fila_bit.get("error", "")
    if neutralizar_formula(error_bit) != error_bit:  # docs/reglas.md §5: empieza con el nombre de un archivo
        difs.append(f"bitácora: la columna error empieza como una fórmula y le falta el ' («{error_bit}»)")

    # En «repetido» no hay movimientos nuevos: la conciliación debe seguir siendo la de la corrida anterior.
    filas_conc = (previo.conciliacion if previo else esperado.conciliacion)
    ruta_csv = salida / f"conciliacion_{fecha}.csv"
    if ruta_csv.exists():
        difs += comparar_filas(filas_conc, leer_csv(ruta_csv), COLUMNAS_SALIDA, etiqueta="csv")
    else:
        difs.append(f"falta {ruta_csv.name}")

    rech = previo.rechazos if previo else esperado.rechazos
    ruta_rech = salida / f"rechazos_{fecha}.csv"
    if ruta_rech.exists():
        difs += comparar_filas(rech, leer_csv(ruta_rech), COLUMNAS_RECHAZOS, etiqueta="rechazos")
    elif rech:
        difs.append(f"falta {ruta_rech.name}")

    ruta_cuar = salida / f"cuarentena_{fecha}.csv"
    if esperado.cuarentena:
        if ruta_cuar.exists():
            # En el CSV el nombre lleva el ' de docs/reglas.md §5; en la carpeta cuarentena\ el archivo sigue igual.
            cuar_csv = [{"archivo": neutralizar_formula(c["archivo"]), "motivo": c["motivo"]}
                        for c in esperado.cuarentena]
            difs += comparar_filas(cuar_csv, leer_csv(ruta_cuar), ["archivo", "motivo"],
                                   llave=("archivo",), etiqueta="cuarentena")
        else:
            difs.append(f"falta {ruta_cuar.name}")
    for c in esperado.cuarentena:
        if c["motivo"] != "archivo_bloqueado" and not (raiz / "cuarentena" / c["archivo"]).exists():
            difs.append(f"cuarentena: {c['archivo']} no está en la carpeta cuarentena")

    ruta_trm = salida / f"cuadre_trm_{fecha}.csv"
    if origen_esperado == "API":
        if ruta_trm.exists():
            for r in leer_csv(ruta_trm):
                if r.get("diferencia", "") not in ("0", "0,0", "0,00"):
                    difs.append(f"cuadre TRM: {r}")
        else:
            difs.append(f"falta {ruta_trm.name}")

    ruta_xlsx = salida / f"conciliacion_{fecha}.xlsx"
    if not revisar_excel:
        pass
    elif ruta_xlsx.exists():
        with tempfile.TemporaryDirectory(prefix="xlsx_leido_") as tmp:  # carpeta nueva: nada de una corrida anterior
            hojas = leer_xlsx(ruta_xlsx, Path(tmp))
        if "Detalle" in hojas:
            difs += comparar_filas(filas_conc, hojas["Detalle"], COLUMNAS_SALIDA, etiqueta="excel", flexible=True)
        else:
            difs.append("excel: no tiene la hoja Detalle")
    else:
        difs.append(f"falta {ruta_xlsx.name}")
    return difs, conteos


# lanzar.ps1 usa la misma frase antes de abrir el flujo (pruebas/test_verificador.py revisa que sea igual).
AVISO_COMILLA = ('tiene una comilla suelta (un número impar de comillas). Quítala, o deja el nombre entre comillas y con la '
                 'de adentro doble: "Tubos 2"" y codos". Después vuelve a correr.')


def lineas_con_comilla_suelta(ruta: Path) -> list[int]:
    """Líneas de la cartera (el encabezado es la 1) con un número impar de comillas.

    La cartera se lee como un CSV normal: una comilla sin pareja puede tragarse las facturas de abajo sin dar
    error, y ahí salen todas las filas aceptadas. Un nombre con «;» entre comillas o con "" adentro da par.
    Un par mal puesto (Ferretería "La Uno") no se ve aquí: con ese salen menos filas y lo ve el control de filas.
    """
    with ruta.open(encoding="utf-8-sig", errors="replace") as f:
        return [n for n, renglon in enumerate(f, start=1) if renglon.count('"') % 2]


ESTADOS_BITACORA = ["exactas", "parciales", "sobrepagos", "sin_referencia", "duplicados"]


def claves_aceptadas(trabajo: Path) -> list[tuple[str, str]] | None:
    """(archivo, línea) de cada fila que aceptó la última corrida, según la carpeta trabajo\\.

    Son las de movimientos.csv menos las que Conciliar rechazó por no tener TRM (sin_trm en rechazos.csv).
    Cada renglón se parte por «;» y nada más, como lo escribe el flujo: una comilla no cambia nada.
    """
    def renglones(nombre: str) -> list[list[str]]:
        ruta = trabajo / nombre
        texto = ruta.read_text(encoding="utf-8-sig") if ruta.exists() else ""
        return [r.split(";") for r in texto.split("\n")[1:] if r.strip()]
    if not (trabajo / "movimientos.csv").exists():
        return None
    sin_trm = {(r[1], r[2]) for r in renglones("rechazos.csv") if r[-1].strip() == "sin_trm"}
    return [(r[2], r[3]) for r in renglones("movimientos.csv") if (r[2], r[3]) not in sin_trm]


def control_de_filas(fila_bit: dict, filas_csv: list[dict] | None,
                     claves: list[tuple[str, str]] | None = None) -> tuple[list[str], str]:
    """Filas aceptadas = filas conciliadas. Devuelve (diferencias, línea para mostrar).

    No usa el oráculo ni los datos de ejemplo: solo lo que dejó la corrida. Atrapa el caso en que el SQL
    lee menos filas de las que Leer_y_validar escribió (le pasó con una comilla en una descripción).
    claves son las de claves_aceptadas(): con ellas se compara fila por fila, y así se ve también una fila
    que se pierde mientras otra sale dos veces. Sin ellas solo se cuenta y se buscan filas repetidas.
    Con 0 aceptadas el flujo no concilia y el CSV que haya es de una corrida anterior: no se mira.
    """
    aceptadas = int(fila_bit.get("filas_aceptadas") or 0)
    conciliadas = sum(int(fila_bit.get(c) or 0) for c in ESTADOS_BITACORA)
    difs = []
    if conciliadas != aceptadas:
        difs.append(f"control de filas: {aceptadas} aceptadas y {conciliadas} conciliadas")
    linea = f"CONTROL DE FILAS: {aceptadas} aceptadas, {conciliadas} conciliadas"
    if aceptadas:
        en_csv = len(filas_csv or [])
        if en_csv != aceptadas:
            difs.append(f"control de filas: {aceptadas} aceptadas y {en_csv} en el CSV de salida")
        linea += f", {en_csv} en el CSV de salida"
        salieron = Counter((r.get("archivo", ""), r.get("linea", "")) for r in filas_csv or [])
        grupos = [("repetidas en el CSV de salida", [k for k, n in salieron.items() if n > 1])]
        if claves is not None:
            grupos += [("aceptadas que no están en el CSV de salida", sorted(set(claves) - set(salieron))),
                       ("en el CSV de salida sin haber sido aceptadas", sorted(set(salieron) - set(claves)))]
            linea += ", comparadas una por una"
        else:
            linea += ", sin comparar una por una"
        for que, cuales in grupos:
            if cuales:
                muestra = ", ".join(f"{a} línea {n}" for a, n in cuales[:3]) + (", …" if len(cuales) > 3 else "")
                difs.append(f"control de filas: {que}: {len(cuales)} ({muestra})")
    return difs, f"{linea} -> {'OK' if not difs else 'NO CUADRA'}"


def controlar_corrida(cfg: dict, id_corrida: str | None = None) -> tuple[list[str], str]:
    """El control de filas sobre lo que hay en raiz_demo: la corrida pedida o la última de la bitácora."""
    raiz = Path(cfg["raiz_demo"])
    ruta_bit = raiz / "control" / "bitacora.csv"
    todas = leer_csv(ruta_bit) if ruta_bit.exists() else []
    filas = [r for r in todas if id_corrida is None or r["id_corrida"] == id_corrida]
    if not filas:
        texto = "control de filas: no hay esa corrida en la bitácora"
        return [texto], texto
    ruta_csv = raiz / "salida" / f"conciliacion_{cfg['fecha_corte']}.csv"
    # trabajo\ guarda solo la última corrida: si se pide una anterior, no hay con qué comparar fila por fila.
    ultima = filas[-1] is todas[-1]
    claves = claves_aceptadas(raiz / "trabajo") if ultima else None
    difs, linea = control_de_filas(filas[-1], leer_csv(ruta_csv) if ruta_csv.exists() else None, claves)
    if ultima and claves is None and int(filas[-1].get("filas_aceptadas") or 0):
        difs.append("control de filas: falta trabajo\\movimientos.csv, no se puede comparar una por una")
        linea = linea.replace("-> OK", "-> NO CUADRA")
    if ultima and int(filas[-1].get("filas_aceptadas") or 0):
        # Se mira la copia que leyó el SQL (trabajo), pero el archivo que hay que corregir es el de la carpeta cartera.
        copia = raiz / "trabajo" / "cartera_abierta.csv"
        if copia.exists():
            avisos = [f"CARTERA: cartera\\cartera_abierta.csv, línea {n}: {AVISO_COMILLA}"
                      for n in lineas_con_comilla_suelta(copia)]
        else:
            avisos = ["CARTERA: falta trabajo\\cartera_abierta.csv, no se puede revisar si tiene comillas sueltas"]
        if avisos:
            difs = avisos + difs
            linea = linea.replace("-> OK", "-> FALLA: revisa la cartera")
    return difs, linea


def escribir_informe(escenario: str, id_corrida: str, difs: list[str], conteos: dict, fecha: str,
                     control: str = "") -> Path:
    out = RAIZ / "resultados" / f"verificacion_{fecha}_{escenario}.md"
    out.parent.mkdir(exist_ok=True)
    lineas = [f"# Verificación del escenario «{escenario}»", "",
              f"- Corrida: `{id_corrida}`",
              f"- Verificado: {dt.datetime.now().astimezone().isoformat(timespec='seconds')}",
              f"- Diferencias: **{len(difs)}**"] + ([f"- {control}"] if control else [])
    lineas += ["", "## Conteos esperados", ""]
    lineas += [f"- {k}: {v}" for k, v in conteos.items()]
    lineas += ["", "## Diferencias", ""] + ([f"- {d}" for d in difs[:500]] or ["Ninguna."])
    out.write_text("\n".join(lineas) + "\n", encoding="utf-8")
    return out


# ---------------------------------------------------------------- intermedios para el SQL

CARTERA_BORDES = {  # facturas inventadas solo para los casos borde (saldo 1.000.000 salvo las de USD)
    f"FAC-9000{i:02d}": {"cliente": f"Cliente borde {i} (ficticio)", "saldo": 1_000_000} for i in range(1, 11)}


def casos_borde(cfg: dict) -> tuple[list[dict], dict]:
    """Movimientos que tocan los límites que los datos de ejemplo no tocan.

    Tolerancia exacta y un peso por fuera (COP y USD), el mismo id en otro archivo del mismo banco
    (DUPLICADO) y en otro banco (no es duplicado), dos ids vacíos (nunca DUPLICADO) y un pago en USD
    sin TRM vigente (se rechaza solo esa fila): el mismo id llega después en pesos y NO es DUPLICADO,
    y el pago rechazado no suma a su factura. Algunas descripciones e ids empiezan como una fórmula.
    """
    _, _, trm = datos_repo()
    tol_cop = int(float(cfg["tolerancia_cop"]))
    cartera = {k: dict(v) for k, v in CARTERA_BORDES.items()}
    fecha = dt.date(2026, 12, 1)
    tasa = trm_vigente(fecha, trm)["valor"]
    cop_usd = math.floor(100 * tasa + 0.5)  # 100,00 USD en pesos
    tol_usd = tol_cop + cop_usd * float(cfg["tolerancia_usd_pct"]) / 100
    cartera["FAC-900004"]["saldo"] = cop_usd + math.floor(tol_usd)       # justo dentro: EXACTA
    cartera["FAC-900005"]["saldo"] = cop_usd + math.floor(tol_usd) + 1   # un peso por fuera: PARCIAL
    filas = [  # (banco, archivo, id, referencia, moneda, monto)
        ("BANCO_UNO", "BANCO_UNO_BORDE_A.csv", "B-1", "FAC-900001", "COP", f"{1_000_000 - tol_cop},00"),
        ("BANCO_UNO", "BANCO_UNO_BORDE_A.csv", "-2", "FAC-900002", "COP", f"{1_000_000 - tol_cop - 1},00"),
        ("BANCO_UNO", "BANCO_UNO_BORDE_A.csv", "=B-3", "FAC-900003", "COP", f"{1_000_000 + tol_cop + 1},00"),
        ("BANCO_DOS", "BANCO_DOS_BORDE_A.csv", "B-4", "FAC-900004", "USD", "100,00"),
        ("BANCO_DOS", "BANCO_DOS_BORDE_A.csv", "B-5", "FAC-900005", "USD", "100,00"),
        ("BANCO_UNO", "BANCO_UNO_BORDE_A.csv", "B-6", "FAC-900006", "COP", "1000000,00"),
        ("BANCO_UNO", "BANCO_UNO_BORDE_B.csv", "B-6", "FAC-900006", "COP", "1000000,00"),  # otro día: DUPLICADO
        ("BANCO_DOS", "BANCO_DOS_BORDE_A.csv", "B-6", "FAC-900007", "COP", "1000000,00"),  # otro banco: no lo es
        ("BANCO_TRES", "BANCO_TRES_BORDE_A.csv", "", "FAC-900008", "COP", "1000000,00"),
        ("BANCO_TRES", "BANCO_TRES_BORDE_A.csv", "", "FAC-900009", "COP", "1000000,00"),
        ("BANCO_DOS", "BANCO_DOS_BORDE_A.csv", "B-11", "FAC-900010", "USD", "100,00"),  # 25-nov: sin TRM
        ("BANCO_DOS", "BANCO_DOS_BORDE_B.csv", "B-11", "FAC-900010", "COP", "1000000,00"),  # no es DUPLICADO
    ]
    sin_trm = dt.date(2026, 11, 25)  # antes del primer registro del caché (26-nov)
    # Textos que parecen una fórmula (docs/reglas.md §5): salen con ' adelante, salvo el número con signo.
    # Los ids «-2» (número: no se toca) y «=B-3» (sí) de arriba prueban lo mismo en id_transaccion.
    # «-٣» y «+１» llevan dígitos que no son 0-9: no son un número con signo y también salen con '.
    # 7, 10 y 12 llevan comillas: una sin cerrar al comienzo hacía que el SQL se tragara las filas de abajo.
    descripciones = {1: "=1+1 Caso borde (ficticio)", 2: "-500,00", 3: "@SUMA(A1) Caso borde (ficticio)",
                     4: "+57 Caso borde (ficticio)", 5: "-Caso borde (ficticio)", 8: "-٣", 9: "+１",
                     7: '"Comilla sin cerrar (ficticio)', 10: '"Entre comillas (ficticio)"',
                     12: 'Tubo de 2" (ficticio)'}
    movs = [{"seq": n, "banco": b, "archivo": a, "linea": n,
             "fecha": sin_trm if (i, mon) == ("B-11", "USD") else fecha, "id_transaccion": i,
             "referencia": r, "moneda": mon, "monto_texto": monto,
             "descripcion": descripciones.get(n, "Caso borde (ficticio)")}
            for n, (b, a, i, r, mon, monto) in enumerate(filas, start=1)]
    return movs, cartera


def escribir_intermedios(destino: Path, cfg: dict, bordes: bool = False) -> None:
    entrada, cartera, trm = datos_repo()
    if bordes:
        movimientos, cartera = casos_borde(cfg)
    else:
        movimientos = simular(entrada, cartera, trm, cfg, set()).movimientos
    destino.mkdir(parents=True, exist_ok=True)
    with (destino / "movimientos.csv").open("w", encoding="utf-8-sig", newline="") as f:
        # Sin comillas alrededor de nada, como lo escribe Leer_y_validar con «Write text to file».
        w = csv.writer(f, delimiter=";", lineterminator="\r\n", quoting=csv.QUOTE_NONE, quotechar=None)
        w.writerow(["seq", "banco", "archivo", "linea", "fecha", "fecha_texto", "id_transaccion", "referencia",
                    "moneda", "monto", "monto_texto", "descripcion"])
        for m in movimientos:
            f_ = m["fecha"].strftime("%d/%m/%Y")
            w.writerow([m["seq"], m["banco"], m["archivo"], m["linea"], f_, f_, m["id_transaccion"],
                        m["referencia"], m["moneda"], m["monto_texto"], m["monto_texto"], m["descripcion"]])
    with (destino / "trm.csv").open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f, delimiter=";", lineterminator="\r\n")
        w.writerow(["desde", "hasta", "valor", "valor_texto", "origen"])
        for r in trm:
            w.writerow([r["desde"].strftime("%d/%m/%Y"), r["hasta"].strftime("%d/%m/%Y"), r["valor_texto"],
                        r["valor_texto"], "API"])
    if bordes:
        with (destino / "cartera_abierta.csv").open("w", encoding="utf-8-sig", newline="") as f:
            w = csv.writer(f, delimiter=";", lineterminator="\r\n")
            w.writerow(["factura", "cliente", "nit_ficticio", "fecha_emision", "fecha_vencimiento", "saldo", "origen"])
            for fac, c in cartera.items():
                w.writerow([fac, c["cliente"], "NIT-FICT-9999", "01/11/2026", "01/12/2026", c["saldo"], "FICTICIO"])
    else:
        shutil.copyfile(RAIZ / "datos" / "ejemplo" / "cartera" / "cartera_abierta.csv",
                        destino / "cartera_abierta.csv")
    shutil.copyfile(RAIZ / "sql" / "schema.ini", destino / "schema.ini")


def esperado_bordes(cfg: dict) -> tuple[list[dict], list[dict]]:
    """(conciliación, rechazos sin_trm) de los casos borde."""
    movs, cartera = casos_borde(cfg)
    _, _, trm = datos_repo()
    validos, sin_trm = separar_sin_trm(movs, trm)
    return conciliar(validos, cartera, trm, cfg, "API"), sin_trm


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Oráculo de la conciliación de recaudos (datos ficticios).")
    p.add_argument("--config", type=Path, default=None)
    p.add_argument("--escenario", choices=["limpio", "repetido", "fallas"])
    p.add_argument("--id-corrida")
    p.add_argument("--intermedios", type=Path)
    p.add_argument("--comparar-conciliacion", type=Path)
    p.add_argument("--comparar-sin-trm", type=Path,
                   help="compara la salida de sql/sin_trm.sql contra los rechazos sin_trm del oráculo")
    p.add_argument("--control-filas", action="store_true",
                   help="filas aceptadas = filas del CSV de salida, una por una, en la última corrida (o en la de --id-corrida)")
    p.add_argument("--bordes", action="store_true",
                   help="con --intermedios o --comparar-*: los casos borde en vez de los datos de ejemplo")
    a = p.parse_args(argv)
    ruta_cfg = a.config or config_por_defecto()
    cfg = leer_config(ruta_cfg)
    if a.intermedios:
        escribir_intermedios(a.intermedios, cfg, bordes=a.bordes)
        print(f"Intermedios escritos en {a.intermedios}")
        return 0
    if a.comparar_conciliacion or a.comparar_sin_trm:
        if a.bordes:
            conc, sin_trm = esperado_bordes(cfg)
        else:
            limpio = esperado_escenario("limpio", cfg)[0]
            conc, sin_trm = limpio.conciliacion, [r for r in limpio.rechazos if r["motivo"] == "sin_trm"]
        if a.comparar_conciliacion:
            esperadas, ruta, columnas, que = conc, a.comparar_conciliacion, COLUMNAS_SALIDA, "SQL"
        else:
            esperadas, ruta, columnas, que = sin_trm, a.comparar_sin_trm, COLUMNAS_RECHAZOS, "SIN_TRM"
        difs = comparar_filas(esperadas, leer_csv(ruta), columnas, etiqueta=que.lower())
        for d in difs[:50]:
            print(d)
        print(f"COMPARACION {que} contra oráculo: {len(esperadas)} filas esperadas, "
              f"{len(difs)} diferencias")
        return 0 if not difs else 1
    raiz = Path(cfg["raiz_demo"])
    if a.control_filas:
        difs, linea = controlar_corrida(cfg, a.id_corrida)
        for d in difs[:30]:
            print(d)
        print(linea)
        return 0 if not difs else 1
    if not (a.escenario and a.id_corrida):
        p.error("falta --escenario y --id-corrida (o --intermedios / --comparar-conciliacion / --control-filas)")
    cfg = leer_config(ruta_cfg, raiz / "control" / "config_escenario.txt")
    difs, conteos = verificar_corrida(a.escenario, a.id_corrida, cfg)
    difs_control, control = controlar_corrida(cfg, a.id_corrida)
    difs = difs_control + difs
    informe = escribir_informe(a.escenario, a.id_corrida, difs, conteos, cfg["fecha_corte"], control)
    for d in difs[:30]:
        print(d)
    print(control)
    print(f"VERIFICACION {a.escenario}: {len(difs)} diferencias · informe {informe.relative_to(RAIZ)}")
    return 0 if not difs else 1


if __name__ == "__main__":
    sys.exit(main())
