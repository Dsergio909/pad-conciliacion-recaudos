"""Revisa, sin Power Automate, el texto de los subflujos en flujo/robin/ antes de pegarlo en PAD.

Qué revisa en cada .txt:
  - UTF-8 sin BOM y finales de línea CRLF.
  - Bloques balanceados: IF/ELSE IF/ELSE, LOOP, BLOCK y ON ERROR / ON BLOCK ERROR, cada uno con su END.
  - Sangría de 4 espacios por nivel. Las secciones ON ERROR y ON BLOCK ERROR van en la columna 0 con su
    contenido a 4 espacios, porque así las copia PAD (ver la sonda en flujo/CATALOGO_ACCIONES.md).
  - Cada acción existe en flujo/CATALOGO_ACCIONES.md, con parámetros y salidas conocidos, los obligatorios
    presentes y los valores de lista bien escritos.
  - Toda variable usada fue producida antes (SET, salida de una acción, LOOP, ERROR =>), siguiendo el orden
    de las llamadas desde Main. En PAD las variables de un subflujo se ven en todos los demás.
  - Los subflujos llamados con CALL existen.
  - Textos: cada barra invertida va escapada y los % de las expresiones cierran.
  - Sin rutas absolutas ni datos personales.
  - Lo que entra a un script de PowerShell viene de una variable …Ps (con la comilla simple duplicada).
  - Trampas de la configuración regional y de PAD que ya saltaron en una corrida real (12-dic-2026):
      * IsBlank / IsNotBlank no se usan: la línea vacía del final de cada extracto pasó el filtro.
      * Variables.ConvertJsonToCustomObject no se usa: vuelve DateTime las fechas ISO del JSON y, al usarlas como
        texto, PAD las escribe con la configuración regional («26/11/2026 12:00:00 a. m.»).
      * El CustomFormat de una conversión de fecha es un texto fijo (o una variable con SET de textos fijos) y
        escribe «\\/» y «\\:»: sin la barra, .NET pone el separador de fecha u hora de la configuración regional.

No sabe si PAD acepta el texto: eso solo se sabe pegándolo (flujo/GUIA_PEGAR.md). Solo usa la biblioteca estándar.

Uso: py -3.12 herramientas/validar_robin.py [carpeta] [--catalogo ruta]
Última línea: VALIDAR_ROBIN: <n> archivos, <n> acciones, <n> errores. Código de salida 0 si no hay errores.
"""
from __future__ import annotations

import argparse
import os
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
FUNCIONES = {"StartsWith", "NotStartsWith", "EndsWith", "NotEndsWith", "Contains", "NotContains", "IsEmpty",
             "IsNotEmpty", "IsBlank", "IsNotBlank", "Count", "ContainsKey", "Blank"}
PALABRAS = {"True", "False", "AND", "OR", "NOT", "XOR", "MOD", "IN"}
PRIVADO = [
    (r"[A-Za-z]:\\\\", "ruta absoluta con letra de unidad"),
    (r"[A-Za-z]:\\(?!\\)", "ruta absoluta con letra de unidad"),
    (r"(?i)\\\\?Users\\\\?", "carpeta de un perfil de Windows"),
    (r"(?i)mi unidad", "carpeta de Google Drive"),
    (r"(?i)@(gmail|hotmail|outlook|yahoo)\.", "correo personal"),
    (r"(?<![\w.,])3\d{2}[ -]?\d{3}[ -]?\d{4}(?![\w.,])", "número de celular"),
]
PROHIBIDAS = {
    "Variables.ConvertJsonToCustomObject": "vuelve DateTime las fechas ISO del JSON y PAD las pasa a texto con la "
                                           "configuración regional (corrida del 12-dic-2026); saca los campos del "
                                           "texto con Parse text (regex)",
}
CONVERSIONES_FECHA = {"Text.ConvertTextToDateTime.ToDateTimeCustomFormat", "Text.ConvertDateTimeToText.FromCustomDateTime"}
RE_ACCION = re.compile(r"^([A-Z][A-Za-z]*)\.([A-Za-z]+)(?:\.([A-Za-z0-9]+))?(?=\s|$)")
RE_ARG = re.compile(r"(?:(?<=\s)|^)([A-Za-z_]\w*)(:|=>)\s")


# ------------------------------------------------------------------ catálogo

@dataclass
class Firma:
    nombre: str
    entradas: dict[str, bool] = field(default_factory=dict)          # nombre -> obligatorio
    listas: dict[str, tuple[str, set[str] | None]] = field(default_factory=dict)  # nombre -> (prefijo, valores)
    salidas: set[str] = field(default_factory=set)


def leer_catalogo(ruta: Path) -> dict[str, Firma]:
    """Filas de la tabla de acciones: | `Módulo.Acción.Variante` | entradas | salidas | usada en | fuente | estado |"""
    firmas: dict[str, Firma] = {}
    for linea in ruta.read_text(encoding="utf-8").splitlines():
        m = re.match(r"^\|\s*`([A-Z]\w*\.\w+(?:\.\w+)?)`\s*\|(.*)$", linea)
        if not m:
            continue
        celdas = [c.strip() for c in m.group(2).split("|")]
        f = Firma(m.group(1))
        if celdas[0] not in ("(ninguna)", ""):
            for item in partir(celdas[0]):
                mi = re.match(r"^(\[)?(\w+)\]?(?:\s*\((\w+\.\w+)\.([^)]*)\))?$", item.strip())
                if not mi:
                    raise ValueError(f"catálogo: no entiendo «{item}» en {f.nombre}")
                f.entradas[mi.group(2)] = mi.group(1) is None
                if mi.group(3):
                    valores = mi.group(4)
                    f.listas[mi.group(2)] = (mi.group(3), None if "…" in valores else set(valores.split("/")))
        if len(celdas) > 1 and celdas[1] not in ("(ninguna)", ""):
            for item in partir(celdas[1]):
                f.salidas.add(item.split("=>")[0].strip())
        firmas[f.nombre] = f
    return firmas


def partir(texto: str) -> list[str]:
    """Separa por comas que no estén dentro de paréntesis."""
    partes, nivel, actual = [], 0, ""
    for c in texto:
        if c == "(":
            nivel += 1
        elif c == ")":
            nivel -= 1
        if c == "," and nivel == 0:
            partes.append(actual)
            actual = ""
        else:
            actual += c
    if actual.strip():
        partes.append(actual)
    return [p.strip() for p in partes]


# ------------------------------------------------------------------ léxico

def quitar_cadenas(texto: str) -> tuple[str, list[tuple[str, str]], list[str]]:
    """Devuelve el texto con cada cadena cambiada por «S», la lista de cadenas (tipo, contenido) y errores."""
    salida, cadenas, errores = [], [], []
    i = 0
    while i < len(texto):
        if texto.startswith("$'''", i) or texto.startswith("'''", i):
            ini = i + (4 if texto[i] == "$" else 3)
            j, cont = ini, []
            while j < len(texto) and not texto.startswith("'''", j):
                if texto[j] == "\\" and j + 1 < len(texto):
                    cont.append(texto[j:j + 2])
                    j += 2
                    continue
                cont.append(texto[j])
                j += 1
            if j >= len(texto):
                errores.append("texto sin cerrar (falta ''')")
                return "".join(salida), cadenas, errores
            cadenas.append(("$" if texto[i] == "$" else "", "".join(cont)))
            salida.append(" S ")
            i = j + 3
            continue
        if texto[i] == "'" or texto.startswith("$'", i):
            ini = i + (2 if texto[i] == "$" else 1)
            j = ini
            while j < len(texto) and texto[j] != "'":
                j += 2 if texto[j] == "\\" else 1
            if j >= len(texto):
                errores.append("texto sin cerrar (falta ')")
                return "".join(salida), cadenas, errores
            cadenas.append(("$" if texto[i] == "$" else "", texto[ini:j]))
            salida.append(" S ")
            i = j + 1
            continue
        if texto.startswith("``", i):
            salida.append(" S ")
            i += 2
            continue
        salida.append(texto[i])
        i += 1
    return "".join(salida), cadenas, errores


def revisar_cadena(tipo: str, contenido: str) -> tuple[list[str], list[str]]:
    """Errores de escape y expresiones %…% de una cadena interpolada."""
    errores, expresiones = [], []
    for m in re.finditer(r"\\(.)?", contenido):
        if m.group(1) not in ("\\", "'", '"'):
            errores.append(f"barra invertida sin escapar en «{contenido[:40]}»: se escribe \\\\")
    if tipo == "$":
        sin_dobles = contenido.replace("%%", "")
        partes = sin_dobles.split("%")
        if len(partes) % 2 == 0:
            errores.append(f"un % sin cerrar en «{contenido[:40]}» (un % literal se escribe %%)")
        else:
            expresiones = [p for k, p in enumerate(partes) if k % 2 == 1]
    return errores, expresiones


def identificadores(expr: str, modulos: set[str]) -> list[str]:
    """Variables que usa una expresión (sin propiedades, funciones, palabras clave ni valores de lista)."""
    plano, _, _ = quitar_cadenas(expr)
    usados = []
    for m in re.finditer(r"(?<![\w.])([A-Za-z_]\w*)((?:\.\w+)*)(\s*\()?", plano):
        nombre, cola, llamada = m.group(1), m.group(2), m.group(3)
        if nombre in PALABRAS or nombre == "S" or llamada and nombre in FUNCIONES:
            continue
        if nombre in modulos and cola.count(".") >= 2:
            continue  # valor de lista: Módulo.Lista.Valor
        usados.append(nombre)
    return usados


# ------------------------------------------------------------------ revisión

@dataclass
class Estado:
    firmas: dict[str, Firma]
    modulos: set[str]
    subflujos: set[str]
    definidas: set[str] = field(default_factory=set)
    literales: dict[str, list[str]] = field(default_factory=dict)  # variable -> textos fijos que le pone un SET
    errores: list[str] = field(default_factory=list)
    acciones: int = 0
    revisados: set[str] = field(default_factory=set)


def revisar_bytes(ruta: Path, est: Estado) -> list[str] | None:
    datos = ruta.read_bytes()
    nombre = ruta.name
    if datos.startswith(b"\xef\xbb\xbf"):
        est.errores.append(f"{nombre}: empieza con BOM; debe ser UTF-8 sin BOM")
    try:
        texto = datos.decode("utf-8-sig")
    except UnicodeDecodeError:
        est.errores.append(f"{nombre}: no es UTF-8")
        return None
    sueltos = len(re.findall(r"(?<!\r)\n", texto)) + len(re.findall(r"\r(?!\n)", texto))
    if sueltos:
        est.errores.append(f"{nombre}: {sueltos} fin(es) de línea que no son CRLF")
    if not texto.endswith("\r\n"):
        est.errores.append(f"{nombre}: la última línea no termina en CRLF")
    for patron, que in PRIVADO:
        for m in re.finditer(patron, texto):
            linea = texto[:m.start()].count("\n") + 1
            est.errores.append(f"{nombre}:{linea}: {que} («{m.group(0)}»)")
    for palabra in [x.strip() for x in os.environ.get("LISTA_PROHIBIDA", "").split("|") if x.strip()]:
        if palabra.lower() in texto.lower():
            est.errores.append(f"{nombre}: contiene una palabra de LISTA_PROHIBIDA")
    return texto.replace("\r\n", "\n").split("\n")[:-1] if texto.endswith("\r\n") else texto.replace("\r\n", "\n").split("\n")


def texto_fijo(valor: str) -> str | None:
    """El texto real de un valor que es solo un $'''…''' sin expresiones (las \\\\ ya convertidas en \\)."""
    m = re.fullmatch(r"\$'''(.*)'''", valor.strip(), re.S)
    if not m or "%" in m.group(1).replace("%%", ""):
        return None
    return re.sub(r"\\(.)", r"\1", m.group(1)).replace("%%", "%")


def separadores_regionales(formato: str) -> list[str]:
    """«/» y «:» de un formato de fecha .NET que no van escapados con \\ ni entre comillas."""
    malos, i, comilla = [], 0, None
    while i < len(formato):
        c = formato[i]
        if comilla:
            comilla = None if c == comilla else comilla
        elif c == "\\":
            i += 1
        elif c in "'\"":
            comilla = c
        elif c in "/:":
            malos.append(c)
        i += 1
    return malos


def revisar_formato_fecha(valor: str, donde: str, est: Estado) -> None:
    fijo = texto_fijo(valor)
    if fijo is not None:
        formatos = [fijo]
    elif re.fullmatch(r"[A-Za-z_]\w*", valor.strip()) and est.literales.get(valor.strip()):
        formatos = est.literales[valor.strip()]
    else:
        est.errores.append(f"{donde}: el CustomFormat debe ser un texto fijo o una variable con SET de textos fijos "
                           f"(es «{valor[:40]}»)")
        return
    for f in formatos:
        if separadores_regionales(f):
            est.errores.append(f"{donde}: el formato de fecha «{f}» usa «/» o «:» sin escapar: .NET pone el separador "
                               "de la configuración regional; se escribe \\\\/ y \\\\:")


def usar(expr: str, donde: str, est: Estado) -> None:
    plano, cadenas, errs = quitar_cadenas(expr)
    for e in errs:
        est.errores.append(f"{donde}: {e}")
    if re.search(r"\bIs(Not)?Blank\s*\(", plano):
        est.errores.append(f"{donde}: no se usa IsBlank ni IsNotBlank (en la corrida del 12-dic-2026 la línea vacía "
                           "del final pasó el filtro): Trim text y después IsEmpty / IsNotEmpty")
    nombres = identificadores(plano, est.modulos)
    for tipo, contenido in cadenas:
        errs, expresiones = revisar_cadena(tipo, contenido)
        est.errores += [f"{donde}: {e}" for e in errs]
        for x in expresiones:
            nombres += identificadores(x, est.modulos)
    for n in nombres:
        if n not in est.definidas:
            est.errores.append(f"{donde}: la variable {n} se usa antes de producirse")


def revisar_accion(texto: str, donde: str, est: Estado) -> None:
    m = RE_ACCION.match(texto)
    nombre = ".".join(x for x in m.groups() if x)
    est.acciones += 1
    firma = est.firmas.get(nombre)
    if not firma:
        est.errores.append(f"{donde}: la acción {nombre} no está en el catálogo")
        return
    if nombre in PROHIBIDAS:
        est.errores.append(f"{donde}: no se usa {nombre}: {PROHIBIDAS[nombre]}")
    resto = texto[m.end():]
    plano, _, errs = quitar_cadenas(resto)
    if errs:
        est.errores += [f"{donde}: {e}" for e in errs]
        return
    # Posiciones de «Nombre:» y «Nombre=>» fuera de cadenas y corchetes.
    marcas, nivel = [], 0
    mascara = list(resto)
    j = 0
    texto_sin, _, _ = quitar_cadenas(resto)  # solo para validar; se recorre resto con un lector propio
    i = 0
    en_cadena = None
    while i < len(resto):
        if en_cadena is None:
            if resto.startswith("$'''", i) or resto.startswith("'''", i):
                en_cadena = "'''"
                i += 4 if resto[i] == "$" else 3
                continue
            if resto[i] == "'" or resto.startswith("$'", i):
                en_cadena = "'"
                i += 2 if resto[i] == "$" else 1
                continue
            if resto[i] in "[(":
                nivel += 1
            elif resto[i] in "])":
                nivel -= 1
            elif nivel == 0:
                mm = RE_ARG.match(resto, i) if (i == 0 or resto[i - 1] == " ") else None
                if mm:
                    marcas.append((mm.start(), mm.end(), mm.group(1), mm.group(2)))
                    i = mm.end()
                    continue
            i += 1
        else:
            if resto[i] == "\\":
                i += 2
                continue
            if resto.startswith(en_cadena, i):
                i += len(en_cadena)
                en_cadena = None
                continue
            i += 1
    vistos = set()
    for k, (ini, fin, param, tipo) in enumerate(marcas):
        valor = resto[fin:marcas[k + 1][0] if k + 1 < len(marcas) else len(resto)].strip()
        if tipo == ":":
            if param not in firma.entradas:
                est.errores.append(f"{donde}: {nombre} no tiene el parámetro {param}")
                continue
            if param in vistos:
                est.errores.append(f"{donde}: {param} repetido")
            vistos.add(param)
            if param in firma.listas:
                prefijo, valores = firma.listas[param]
                ml = re.fullmatch(r"(\w+\.\w+)\.(\w+)", valor)
                if not ml or ml.group(1) != prefijo or (valores is not None and ml.group(2) not in valores):
                    est.errores.append(f"{donde}: {param} debe ser {prefijo}.<valor> con un valor del catálogo y es «{valor}»")
                continue
            if not valor:
                est.errores.append(f"{donde}: {param} sin valor (vacío se escribe ``)")
            if nombre in CONVERSIONES_FECHA and param == "CustomFormat":
                revisar_formato_fecha(valor, donde, est)
            if nombre.startswith("Scripting.RunPowershellScript") and param == "Script":
                # Lo que entra al código de PowerShell debe venir ya escapado (comilla simple duplicada) en una
                # variable terminada en «Ps»; si no, un nombre de archivo con ' rompe el script o lo cambia.
                for expr in re.findall(r"(?<!%)%([^%]+)%(?!%)", valor):
                    if not re.fullmatch(r"\w+Ps", expr.strip()):
                        est.errores.append(f"{donde}: el script de PowerShell interpola %{expr}% sin escapar "
                                           "(pásala antes por una variable …Ps con ' duplicada)")
            usar(valor, donde, est)
        else:
            if param not in firma.salidas:
                est.errores.append(f"{donde}: {nombre} no tiene la salida {param}")
            if not re.fullmatch(r"[A-Za-z_]\w*", valor):
                est.errores.append(f"{donde}: la salida {param} debe ir a una variable y va a «{valor}»")
            else:
                est.definidas.add(valor)
    for param, obligatorio in firma.entradas.items():
        if obligatorio and param not in vistos:
            est.errores.append(f"{donde}: falta el parámetro obligatorio {param} de {nombre}")


def revisar_condicion(cond: str, donde: str, est: Estado) -> None:
    m = re.fullmatch(r"\((.*)\)", cond.strip())
    if m and RE_ACCION.match(m.group(1)):
        revisar_accion(m.group(1), donde, est)
    else:
        usar(cond, donde, est)


def revisar_archivo(ruta: Path, est: Estado) -> None:
    if ruta.name in est.revisados:
        return
    est.revisados.add(ruta.name)
    lineas = revisar_bytes(ruta, est)
    if lineas is None:
        return
    pila: list[str] = []          # «IF», «LOOP», «BLOCK», «ONERR»
    seccion_error = False         # dentro de ON ERROR / ON BLOCK ERROR
    anterior = ""                 # tipo de la línea anterior con contenido
    for n, linea in enumerate(lineas, start=1):
        donde = f"{ruta.name}:{n}"
        if not linea.strip():
            if not (seccion_error and anterior == "onerr"):
                est.errores.append(f"{donde}: línea vacía fuera de un ON ERROR")
            continue
        if "\t" in linea[:len(linea) - len(linea.lstrip())]:
            est.errores.append(f"{donde}: sangría con tabulador")
        sangria = len(linea) - len(linea.lstrip(" "))
        t = linea.strip()
        nivel = sum(1 for x in pila if x != "ONERR")
        # ---- secciones de error: columna 0, contenido a 4
        if re.fullmatch(r"ON (BLOCK )?ERROR( REPEAT \d+ TIMES WAIT \d+.*)?", t):
            if anterior not in ("accion", "block"):
                est.errores.append(f"{donde}: {t} debe ir justo después de una acción o de BLOCK")
            if t.startswith("ON BLOCK") != (anterior == "block"):
                est.errores.append(f"{donde}: ON BLOCK ERROR va tras BLOCK y ON ERROR tras una acción")
            if sangria != 0:
                est.errores.append(f"{donde}: {t} va en la columna 0 (así lo copia PAD)")
            pila.append("ONERR")
            seccion_error = True
            anterior = "onerr"
            continue
        if seccion_error:
            if t == "END":
                if sangria != 0:
                    est.errores.append(f"{donde}: el END de un ON ERROR va en la columna 0")
                pila.pop()
                seccion_error = False
                anterior = "fin_onerr"
                continue
            if sangria != 4:
                est.errores.append(f"{donde}: dentro de ON ERROR la sangría es de 4 espacios")
            if not re.match(r"^(SET |NEXT ACTION$|THROW ERROR$|GOTO |CALL |REPEAT ACTION$)", t):
                est.errores.append(f"{donde}: dentro de ON ERROR solo va SET, CALL, GOTO o NEXT ACTION")
            procesar_simple(t, donde, est, ruta)
            anterior = "dentro"
            continue
        # ---- cierres y ramas
        if t == "END":
            if not pila:
                est.errores.append(f"{donde}: END sin bloque abierto")
                continue
            pila.pop()
            esperado = sum(1 for x in pila if x != "ONERR")
            if sangria != 4 * esperado:
                est.errores.append(f"{donde}: sangría {sangria}, se esperaban {4 * esperado}")
            anterior = "end"
            continue
        if t == "ELSE" or t.startswith("ELSE IF "):
            if not pila or pila[-1] != "IF":
                est.errores.append(f"{donde}: {t.split()[0]} sin IF abierto")
            elif sangria != 4 * (nivel - 1):
                est.errores.append(f"{donde}: sangría {sangria}, se esperaban {4 * (nivel - 1)}")
            if t.startswith("ELSE IF "):
                mi = re.fullmatch(r"ELSE IF (.+) THEN", t)
                if not mi:
                    est.errores.append(f"{donde}: ELSE IF sin THEN")
                else:
                    revisar_condicion(mi.group(1), donde, est)
            anterior = "rama"
            continue
        if sangria != 4 * nivel:
            est.errores.append(f"{donde}: sangría {sangria}, se esperaban {4 * nivel}")
        if sangria % 4:
            est.errores.append(f"{donde}: la sangría no es múltiplo de 4")
        # ---- aperturas
        if t.startswith("IF "):
            mi = re.fullmatch(r"IF (.+) THEN", t)
            if not mi:
                est.errores.append(f"{donde}: IF sin THEN")
            else:
                revisar_condicion(mi.group(1), donde, est)
            pila.append("IF")
            anterior = "if"
            continue
        if t.startswith("LOOP "):
            if m := re.fullmatch(r"LOOP FOREACH (\w+) IN (.+)", t):
                usar(m.group(2), donde, est)
                est.definidas.add(m.group(1))
            elif m := re.fullmatch(r"LOOP (\w+) FROM (.+) TO (.+) STEP (.+)", t):
                for x in m.group(2, 3, 4):
                    usar(x, donde, est)
                est.definidas.add(m.group(1))
            elif m := re.fullmatch(r"LOOP WHILE (.+)", t):
                usar(m.group(1), donde, est)
            else:
                est.errores.append(f"{donde}: LOOP que no reconozco")
            pila.append("LOOP")
            anterior = "loop"
            continue
        if t.startswith("BLOCK"):
            if not re.fullmatch(r"BLOCK( \w+)?", t):
                est.errores.append(f"{donde}: BLOCK con un nombre que no es un identificador")
            pila.append("BLOCK")
            anterior = "block"
            continue
        if t in ("NEXT LOOP", "EXIT LOOP"):
            if "LOOP" not in pila:
                est.errores.append(f"{donde}: {t} fuera de un LOOP")
            anterior = "simple"
            continue
        procesar_simple(t, donde, est, ruta)
        anterior = "accion" if RE_ACCION.match(t) else "simple"
    if pila:
        est.errores.append(f"{ruta.name}: quedan {len(pila)} bloque(s) sin END ({', '.join(pila)})")


def procesar_simple(t: str, donde: str, est: Estado, ruta: Path) -> None:
    if t.startswith("#"):
        if t.startswith("#/") or not t.startswith("# "):
            est.errores.append(f"{donde}: un comentario de una línea empieza con «# »")
        return
    if m := re.fullmatch(r"SET (\w+) TO (.+)", t):
        usar(m.group(2), donde, est)
        est.definidas.add(m.group(1))
        fijo = texto_fijo(m.group(2))
        if fijo is not None:
            est.literales.setdefault(m.group(1), []).append(fijo)
        return
    if m := re.fullmatch(r"CALL (\w+)", t):
        if m.group(1) not in est.subflujos:
            est.errores.append(f"{donde}: CALL a un subflujo que no existe: {m.group(1)}")
        else:
            otro = ruta.parent / f"{m.group(1)}.txt"
            if otro.exists():
                revisar_archivo(otro, est)
        return
    if m := re.fullmatch(r"ERROR => (\w+)(?: Reset: (True|False))?", t):
        est.definidas.add(m.group(1))
        return
    if re.fullmatch(r"WAIT \d+", t) or t in ("NEXT ACTION", "THROW ERROR", "REPEAT ACTION"):
        return
    if m := re.fullmatch(r"EXIT(?: Code: (\d+))?(?: ErrorMessage: (.+))?", t):
        if m.group(2):
            usar(m.group(2), donde, est)
        return
    if RE_ACCION.match(t):
        revisar_accion(t, donde, est)
        return
    est.errores.append(f"{donde}: no reconozco la instrucción «{t[:50]}»")


def validar(carpeta: Path, catalogo: Path) -> Estado:
    firmas = leer_catalogo(catalogo)
    modulos = {f.split(".")[0] for f in firmas}
    archivos = sorted(carpeta.glob("*.txt"))
    subflujos = {p.stem for p in archivos if p.stem not in ("Main", "prueba_minima")}
    for p in archivos:  # subflujos que una prueba pide crear vacíos
        for m in re.finditer(r"Requiere el subflujo vacío (\w+)", p.read_text(encoding="utf-8", errors="replace")):
            subflujos.add(m.group(1))
    est = Estado(firmas, modulos, subflujos)
    principal = carpeta / "Main.txt"
    if principal.exists():
        revisar_archivo(principal, est)
    for p in archivos:
        if p.name not in est.revisados:
            if p.stem != "prueba_minima":
                est.errores.append(f"{p.name}: ningún CALL desde Main llega a este subflujo")
            # Cada archivo suelto empieza sin variables: es un flujo aparte.
            suelto = Estado(firmas, modulos, subflujos)
            revisar_archivo(p, suelto)
            est.errores += suelto.errores
            est.acciones += suelto.acciones
            est.revisados.add(p.name)
    est.archivos = len(archivos)
    return est


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("carpeta", nargs="?", default=str(RAIZ / "flujo" / "robin"))
    ap.add_argument("--catalogo", default=str(RAIZ / "flujo" / "CATALOGO_ACCIONES.md"))
    a = ap.parse_args()
    est = validar(Path(a.carpeta), Path(a.catalogo))
    for e in est.errores:
        print(e)
    print(f"VALIDAR_ROBIN: {est.archivos} archivos, {est.acciones} acciones, {len(est.errores)} errores")
    return 1 if est.errores else 0


if __name__ == "__main__":
    sys.exit(main())
