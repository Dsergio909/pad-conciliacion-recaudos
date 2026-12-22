"""verificar.py aprueba una corrida correcta y DETECTA las diferencias sembradas (no aprueba todo)."""
import contextlib
import csv
import importlib.util
import io
import re
import shutil
import sys
import tempfile
import types
import unittest
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from unittest import mock

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
import verificar as v  # noqa: E402

ID = "00000000-0000-0000-0000-000000000001"
CARTERA = RAIZ / "datos" / "ejemplo" / "cartera" / "cartera_abierta.csv"


def escribir(ruta: Path, columnas: list[str], filas: list[dict]) -> None:
    ruta.parent.mkdir(parents=True, exist_ok=True)
    with ruta.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=columnas, delimiter=";", lineterminator="\r\n")
        w.writeheader()
        w.writerows(filas)


ORIGEN = {"limpio": "API", "repetido": "", "fallas": v.TRM_CACHE}


def corrida_perfecta(tmp: Path, cfg: dict, escenario: str, id_corrida: str = ID) -> dict:
    """Escribe en tmp lo que debería dejar el flujo en ese escenario. Devuelve la fila de la bitácora."""
    res, previo = v.esperado_escenario(escenario, cfg)
    fecha = cfg["fecha_corte"]
    base = previo or res  # en «repetido» las salidas siguen siendo las de la corrida anterior
    escribir(tmp / "salida" / f"conciliacion_{fecha}.csv", v.COLUMNAS_SALIDA, base.conciliacion)
    escribir(tmp / "salida" / f"rechazos_{fecha}.csv", v.COLUMNAS_RECHAZOS, base.rechazos)
    escribir(tmp / "salida" / f"cuarentena_{fecha}.csv", ["archivo", "motivo"],  # nombres con el ' de §5
             [dict(c, archivo=v.neutralizar_formula(c["archivo"])) for c in res.cuarentena])
    if escenario == "limpio":
        # Las 4 columnas que escribe Conciliar.txt; la fecha y el valor van como los manda la API.
        escribir(tmp / "salida" / f"cuadre_trm_{fecha}.csv", ["vigenciadesde", "valor_api", "valor_cache", "diferencia"],
                 [{"vigenciadesde": "2026-12-01T00:00:00.000", "valor_api": "3495.77", "valor_cache": "3495.77",
                   "diferencia": "0"}])
    # trabajo\ queda como la escribe el flujo: texto partido por «;», sin comillas. Se reescribe en cada corrida.
    (tmp / "trabajo").mkdir(parents=True, exist_ok=True)
    movs = [[m["seq"], m["banco"], m["archivo"], m["linea"], "", "", m["id_transaccion"], m["referencia"], m["moneda"],
             m["monto_texto"], m["monto_texto"], m["descripcion"]] for m in res.movimientos]
    rech = [[r[c] for c in v.COLUMNAS_RECHAZOS] for r in res.rechazos]
    for nombre, encabezado, filas in (("movimientos.csv", "seq;banco;archivo;linea;fecha;fecha_texto;id_transaccion;"
                                       "referencia;moneda;monto;monto_texto;descripcion", movs),
                                      ("rechazos.csv", ";".join(v.COLUMNAS_RECHAZOS), rech)):
        texto = "\r\n".join([encabezado] + [";".join(map(str, f)) for f in filas]) + "\r\n"
        (tmp / "trabajo" / nombre).write_bytes(b"\xef\xbb\xbf" + texto.encode("utf-8"))
    shutil.copyfile(CARTERA, tmp / "trabajo" / "cartera_abierta.csv")
    (tmp / "cuarentena").mkdir(parents=True, exist_ok=True)
    for c in res.cuarentena:
        if c["motivo"] != "archivo_bloqueado":
            (tmp / "cuarentena" / c["archivo"]).write_bytes(b"")
    fila = {k: "" for k in v.COLUMNAS_BITACORA}
    fila.update({k: str(val) for k, val in res.conteos().items()})
    fila.update({"id_corrida": id_corrida, "trm_origen": ORIGEN[escenario], "estado": "OK_CON_AVISOS"})
    filas = [fila]
    if previo:
        anterior = {k: "" for k in v.COLUMNAS_BITACORA}
        anterior.update({k: str(val) for k, val in previo.conteos().items()})
        anterior.update({"id_corrida": "corrida-anterior", "trm_origen": "API", "estado": "OK_CON_AVISOS"})
        filas = [anterior, fila]
    escribir(tmp / "control" / "bitacora.csv", v.COLUMNAS_BITACORA, filas)
    return fila


class TestVerificador(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.cfg = v.leer_config(RAIZ / "config.ejemplo.txt")
        self.cfg["raiz_demo"] = str(self.tmp)
        self.res, _ = v.esperado_escenario("limpio", self.cfg)
        self.bitacora = corrida_perfecta(self.tmp, self.cfg, "limpio")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def verificar(self):
        return v.verificar_corrida("limpio", ID, self.cfg, revisar_excel=False)[0]

    def test_corrida_correcta_da_cero(self):
        self.assertEqual(self.verificar(), [])

    def test_detecta_un_monto_cambiado(self):
        filas = [dict(r) for r in self.res.conciliacion]
        filas[100]["monto_cop"] = str(int(filas[100]["monto_cop"]) + 1)
        escribir(self.tmp / "salida" / f"conciliacion_{self.cfg['fecha_corte']}.csv", v.COLUMNAS_SALIDA, filas)
        difs = self.verificar()
        self.assertEqual(len(difs), 1)
        self.assertIn("monto_cop", difs[0])

    def test_detecta_un_estado_cambiado_y_una_fila_que_falta(self):
        filas = [dict(r) for r in self.res.conciliacion]
        filas[5]["estado"] = "EXACTA" if filas[5]["estado"] != "EXACTA" else "PARCIAL"
        del filas[200]
        escribir(self.tmp / "salida" / f"conciliacion_{self.cfg['fecha_corte']}.csv", v.COLUMNAS_SALIDA, filas)
        difs = self.verificar()
        self.assertEqual(len(difs), 2)

    def test_detecta_estado_ok_cuando_habia_avisos(self):
        # limpio tiene cuarentena y un rechazo sin_trm: la corrida no puede quedar «OK» a secas.
        escribir(self.tmp / "control" / "bitacora.csv", v.COLUMNAS_BITACORA, [dict(self.bitacora, estado="OK")])
        difs = self.verificar()
        self.assertEqual(len(difs), 1)
        self.assertIn("OK_CON_AVISOS", difs[0])

    def test_un_rechazo_sin_trm_basta_para_el_aviso(self):
        solo = v.Resultado(rechazos=[r for r in self.res.rechazos if r["motivo"] == "sin_trm"])
        self.assertEqual(len(solo.rechazos), 1)
        self.assertTrue(v.hay_avisos(solo, "API"))
        self.assertFalse(v.hay_avisos(v.Resultado(), "API"))

    def test_detecta_filas_duplicadas_en_la_salida(self):
        filas = self.res.conciliacion + self.res.conciliacion[:3]
        escribir(self.tmp / "salida" / f"conciliacion_{self.cfg['fecha_corte']}.csv", v.COLUMNAS_SALIDA, filas)
        self.assertTrue(any("repetidas" in d for d in self.verificar()))

    def test_detecta_bitacora_que_no_cuadra(self):
        fila = dict(self.bitacora, exactas=str(int(self.bitacora["exactas"]) + 1))
        escribir(self.tmp / "control" / "bitacora.csv", v.COLUMNAS_BITACORA, [fila])
        difs = self.verificar()
        self.assertEqual(len(difs), 1)
        self.assertIn("exactas", difs[0])

    def test_control_de_filas_cuadra_en_una_corrida_correcta(self):
        difs, linea = v.controlar_corrida(self.cfg, ID)
        self.assertEqual(difs, [])
        self.assertEqual(linea, "CONTROL DE FILAS: 512 aceptadas, 512 conciliadas, 512 en el CSV de salida, "
                                "comparadas una por una -> OK")

    def test_control_de_filas_atrapa_las_que_el_sql_no_leyo(self):
        # Lo que dejaba una comilla al comienzo de una descripción: 512 aceptadas y solo 99 conciliadas.
        filas = self.res.conciliacion[:99]
        c = lambda e: str(sum(1 for r in filas if r["estado"] == e))
        fila = dict(self.bitacora, exactas=c("EXACTA"), parciales=c("PARCIAL"), sobrepagos=c("SOBREPAGO"),
                    sin_referencia=c("SIN_REFERENCIA"), duplicados=c("DUPLICADO"))
        escribir(self.tmp / "control" / "bitacora.csv", v.COLUMNAS_BITACORA, [fila])
        escribir(self.tmp / "salida" / f"conciliacion_{self.cfg['fecha_corte']}.csv", v.COLUMNAS_SALIDA, filas)
        difs, linea = v.controlar_corrida(self.cfg)  # sin id: la última de la bitácora
        self.assertEqual(difs[:2], ["control de filas: 512 aceptadas y 99 conciliadas",
                                    "control de filas: 512 aceptadas y 99 en el CSV de salida"])
        self.assertEqual(len(difs), 3)
        self.assertIn("aceptadas que no están en el CSV de salida: 413 (", difs[2])
        self.assertTrue(linea.endswith("NO CUADRA"))

    def test_control_de_filas_atrapa_un_csv_incompleto(self):
        escribir(self.tmp / "salida" / f"conciliacion_{self.cfg['fecha_corte']}.csv", v.COLUMNAS_SALIDA,
                 self.res.conciliacion[:-1])
        ultima = self.res.conciliacion[-1]
        self.assertEqual(v.controlar_corrida(self.cfg)[0],
                         ["control de filas: 512 aceptadas y 511 en el CSV de salida",
                          "control de filas: aceptadas que no están en el CSV de salida: 1 "
                          f"({ultima['archivo']} línea {ultima['linea']})"])

    def test_control_de_filas_atrapa_una_perdida_y_otra_repetida(self):
        # Siguen siendo 512: contando no se ve. Por la clave (archivo y línea) sí.
        filas = self.res.conciliacion
        escribir(self.tmp / "salida" / f"conciliacion_{self.cfg['fecha_corte']}.csv", v.COLUMNAS_SALIDA,
                 filas[:-1] + [filas[0]])
        difs, linea = v.controlar_corrida(self.cfg)
        donde = lambda r: f"{r['archivo']} línea {r['linea']}"
        self.assertEqual(difs, [f"control de filas: repetidas en el CSV de salida: 1 ({donde(filas[0])})",
                                "control de filas: aceptadas que no están en el CSV de salida: 1 "
                                f"({donde(filas[-1])})"])
        self.assertTrue(linea.startswith("CONTROL DE FILAS: 512 aceptadas, 512 conciliadas, 512 en el CSV"))
        self.assertTrue(linea.endswith("NO CUADRA"))

    def test_control_de_filas_atrapa_una_que_no_se_acepto(self):
        filas = [dict(r) for r in self.res.conciliacion]
        filas[5]["linea"] = "9999"
        escribir(self.tmp / "salida" / f"conciliacion_{self.cfg['fecha_corte']}.csv", v.COLUMNAS_SALIDA, filas)
        difs = v.controlar_corrida(self.cfg)[0]
        self.assertEqual(len(difs), 2)
        self.assertIn("línea 9999", difs[1])

    def test_control_de_filas_no_dice_ok_si_no_puede_comparar(self):
        (self.tmp / "trabajo" / "movimientos.csv").unlink()
        difs, linea = v.controlar_corrida(self.cfg)
        self.assertEqual(difs, ["control de filas: falta trabajo\\movimientos.csv, no se puede comparar una por una"])
        self.assertTrue(linea.endswith("sin comparar una por una -> NO CUADRA"))

    def test_control_de_filas_de_una_corrida_anterior_solo_cuenta(self):
        # trabajo\ ya es de la corrida siguiente (en «repetido», vacía): no se puede usar para la anterior.
        corrida_perfecta(self.tmp, self.cfg, "repetido")
        self.assertEqual(v.controlar_corrida(self.cfg, "corrida-anterior"),
                         ([], "CONTROL DE FILAS: 512 aceptadas, 512 conciliadas, 512 en el CSV de salida, "
                              "sin comparar una por una -> OK"))

    def test_control_de_filas_sin_filas_nuevas_no_mira_el_csv_anterior(self):
        corrida_perfecta(self.tmp, self.cfg, "repetido")
        self.assertEqual(v.controlar_corrida(self.cfg, ID),
                         ([], "CONTROL DE FILAS: 0 aceptadas, 0 conciliadas -> OK"))
        self.assertTrue(v.controlar_corrida(self.cfg, "no-existe")[0])

    def con_cliente(self, *nombres):
        """Cambia el cliente de las líneas 153, 154… en la copia de la cartera que leyó el SQL."""
        ruta = self.tmp / "trabajo" / "cartera_abierta.csv"
        filas = CARTERA.read_text(encoding="utf-8-sig").split("\n")
        for i, nombre in enumerate(nombres, start=152):
            campos = filas[i].split(";")
            filas[i] = ";".join([campos[0], nombre] + campos[2:])
        ruta.write_text("\n".join(filas), encoding="utf-8-sig", newline="")

    def test_cartera_limpia_no_tiene_comillas_sueltas(self):
        self.assertEqual(v.lineas_con_comilla_suelta(CARTERA), [])
        self.assertEqual(v.controlar_corrida(self.cfg)[0], [])

    def test_cartera_con_comilla_suelta_falla_aunque_las_filas_cuadren(self):
        # El caso silencioso: el SQL pierde facturas, pero salen las 512 filas.
        self.con_cliente('"Tornillería sin cerrar (ficticia)', "Ferretería (ficticia)", 'Tubos 2" y codos (ficticia)')
        difs, linea = v.controlar_corrida(self.cfg)
        self.assertEqual(difs, [f"CARTERA: cartera\\cartera_abierta.csv, línea {n}: {v.AVISO_COMILLA}" for n in (153, 155)])
        self.assertTrue(linea.endswith("comparadas una por una -> FALLA: revisa la cartera"))

    def test_cartera_con_punto_y_coma_entre_comillas_pasa(self):
        self.con_cliente('"Uno; Dos (ficticia)"')
        self.assertEqual(v.controlar_corrida(self.cfg)[0], [])

    def test_cartera_con_comillas_dobles_escapadas_pasa(self):
        self.con_cliente('"Ferretería ""La Uno"" (ficticia)"', '"Tubos 2"" y codos (ficticia)"')
        self.assertEqual(v.controlar_corrida(self.cfg)[0], [])

    def test_control_filas_muestra_el_aviso_de_la_cartera_y_sale_con_1(self):
        self.con_cliente('Tubos 2" y codos (ficticia)')
        config = self.tmp / "config.txt"
        config.write_text((RAIZ / "config.ejemplo.txt").read_text(encoding="utf-8").replace("{REPO}\\demo", str(self.tmp)),
                          encoding="utf-8")
        salida = io.StringIO()
        with contextlib.redirect_stdout(salida):
            self.assertEqual(v.main(["--config", str(config), "--control-filas"]), 1)
        self.assertIn(f"línea 153: {v.AVISO_COMILLA}", salida.getvalue())

    def test_lanzar_usa_el_mismo_aviso(self):
        self.assertIn(f"'{v.AVISO_COMILLA}'", (RAIZ / "lanzar.ps1").read_text(encoding="utf-8-sig"))

    def test_detecta_dos_filas_de_la_misma_corrida(self):
        escribir(self.tmp / "control" / "bitacora.csv", v.COLUMNAS_BITACORA, [self.bitacora, self.bitacora])
        self.assertTrue(any("se esperaba 1 fila" in d for d in self.verificar()))

    def test_detecta_cuadre_de_trm_distinto_de_cero(self):
        escribir(self.tmp / "salida" / f"cuadre_trm_{self.cfg['fecha_corte']}.csv",
                 ["vigenciadesde", "valor_api", "valor_cache", "diferencia"],
                 [{"vigenciadesde": "2026-12-01T00:00:00.000", "valor_api": "3495.77", "valor_cache": "3495.70",
                   "diferencia": "distinto"}])
        self.assertTrue(any("cuadre TRM" in d for d in self.verificar()))

    def test_excel_compara_numeros_aunque_cambie_el_formato(self):
        self.assertTrue(v.iguales("1234,00", "1234", flexible=True))
        self.assertTrue(v.iguales("3498,46", "3498.46", flexible=True))
        self.assertFalse(v.iguales("3498,46", "3498.47", flexible=True))
        self.assertFalse(v.iguales("1234,00", "1234", flexible=False))


    def test_limpio_exige_trm_de_la_api(self):
        escribir(self.tmp / "control" / "bitacora.csv", v.COLUMNAS_BITACORA,
                 [dict(self.bitacora, trm_origen="INVENTADO")])
        self.assertTrue(any("trm_origen" in d for d in self.verificar()))

    def test_detecta_archivo_que_no_llego_a_la_carpeta_cuarentena(self):
        nombre = self.res.cuarentena[0]["archivo"]
        (self.tmp / "cuarentena" / nombre).unlink()
        self.assertEqual(self.verificar(), [f"cuarentena: {nombre} no está en la carpeta cuarentena"])

    def test_detecta_un_rechazo_cambiado(self):
        filas = [dict(r) for r in self.res.rechazos]
        filas[0]["motivo"] = "monto_cero" if filas[0]["motivo"] != "monto_cero" else "fecha_invalida"
        escribir(self.tmp / "salida" / f"rechazos_{self.cfg['fecha_corte']}.csv", v.COLUMNAS_RECHAZOS, filas)
        difs = self.verificar()
        self.assertEqual(len(difs), 1)
        self.assertIn("motivo", difs[0])

    def test_detecta_el_rechazo_sin_trm_que_falta(self):
        # Si el flujo no anexa lo que devuelve sql/sin_trm.sql, falta ese rechazo y la bitácora no cuadra.
        filas = [r for r in self.res.rechazos if r["motivo"] != "sin_trm"]
        self.assertEqual(len(filas), len(self.res.rechazos) - 1)
        escribir(self.tmp / "salida" / f"rechazos_{self.cfg['fecha_corte']}.csv", v.COLUMNAS_RECHAZOS, filas)
        difs = self.verificar()
        self.assertEqual(len(difs), 1)
        self.assertIn("rechazos: falta la fila ('BANCO_DOS_FICTICIO_20261130.csv'", difs[0])

    def test_detecta_cuarentena_sin_encabezado(self):
        ruta = self.tmp / "salida" / f"cuarentena_{self.cfg['fecha_corte']}.csv"
        ruta.write_text("".join(f"{c['archivo']};{c['motivo']}\r\n" for c in self.res.cuarentena), encoding="utf-8")
        self.assertTrue(any("cuarentena: columnas distintas" in d for d in self.verificar()))

    def test_excel_hoja_detalle(self):
        fecha = self.cfg["fecha_corte"]
        (self.tmp / "salida" / f"conciliacion_{fecha}.xlsx").write_bytes(b"")
        # Excel devuelve números sin el formato del CSV («1234» en vez de «1234,00»): debe aprobar.
        detalle = [{k: (val[:-3] if k == "monto_original" and val.endswith(",00") else val) for k, val in r.items()}
                   for r in self.res.conciliacion]
        original = v.leer_xlsx
        try:
            v.leer_xlsx = lambda ruta, destino: {"Detalle": detalle}
            self.assertEqual(self.verificar_excel(), [])
            malo = [dict(r) for r in detalle]
            malo[3]["estado"] = "SOBREPAGO" if malo[3]["estado"] != "SOBREPAGO" else "PARCIAL"
            v.leer_xlsx = lambda ruta, destino: {"Detalle": malo}
            self.assertEqual(len(self.verificar_excel()), 1)
            v.leer_xlsx = lambda ruta, destino: {"Resumen": []}
            self.assertEqual(self.verificar_excel(), ["excel: no tiene la hoja Detalle"])
        finally:
            v.leer_xlsx = original

    def verificar_excel(self):
        return v.verificar_corrida("limpio", ID, self.cfg, revisar_excel=True)[0]


class TestFormulas(unittest.TestCase):
    """docs/reglas.md §5: el CSV debe traer el ' adelante; en el Excel ese ' es prefijo y no sale en el valor."""

    def test_csv_sin_apostrofo_es_diferencia_y_en_excel_no(self):
        cfg = v.leer_config(RAIZ / "config.ejemplo.txt")
        conc, _ = v.esperado_bordes(cfg)
        sin = [{k: (x[1:] if k in ("id_transaccion", "descripcion") and x.startswith("'") else x)
                for k, x in r.items()} for r in conc]
        difs = v.comparar_filas(conc, sin, v.COLUMNAS_SALIDA, etiqueta="csv")
        self.assertEqual(len(difs), 7, difs)  # 6 descripciones y 1 id de los casos borde
        self.assertTrue(all("esperado «'" in d for d in difs))
        self.assertEqual(v.comparar_filas(conc, sin, v.COLUMNAS_SALIDA, etiqueta="excel", flexible=True), [])


class TestNombresDeArchivoComoFormula(unittest.TestCase):
    """docs/reglas.md §5: un extracto llamado «=SUMA(1).csv» va a cuarentena (banco_desconocido); su nombre sale
    con ' en salida\\cuarentena_<fecha>.csv y en la columna error de la bitácora, y no en la carpeta cuarentena\\."""
    NOMBRE = "=SUMA(1).csv"

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.cfg = v.leer_config(RAIZ / "config.ejemplo.txt")
        self.cfg["raiz_demo"] = str(self.tmp)
        res, previo = v.esperado_escenario("limpio", self.cfg)
        res.cuarentena.insert(0, {"archivo": self.NOMBRE, "motivo": "banco_desconocido"})
        self.parche = mock.patch.object(v, "esperado_escenario", return_value=(res, previo))
        self.parche.start()
        self.res = res
        self.bitacora = corrida_perfecta(self.tmp, self.cfg, "limpio")
        self.ruta_cuar = self.tmp / "salida" / f"cuarentena_{self.cfg['fecha_corte']}.csv"

    def tearDown(self):
        self.parche.stop()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def verificar(self):
        return v.verificar_corrida("limpio", ID, self.cfg, revisar_excel=False)[0]

    def test_con_apostrofo_en_el_csv_y_el_archivo_igual_en_la_carpeta(self):
        self.assertEqual(v.leer_csv(self.ruta_cuar)[0]["archivo"], "'" + self.NOMBRE)
        self.assertTrue((self.tmp / "cuarentena" / self.NOMBRE).exists())
        escribir(self.tmp / "control" / "bitacora.csv", v.COLUMNAS_BITACORA,
                 [dict(self.bitacora, error=f"'{self.NOMBRE}: banco_desconocido.")])
        self.assertEqual(self.verificar(), [])

    def test_nombre_sin_apostrofo_en_la_cuarentena_es_diferencia(self):
        escribir(self.ruta_cuar, ["archivo", "motivo"], self.res.cuarentena)  # como lo escribía el flujo antes
        difs = self.verificar()
        self.assertEqual(len(difs), 2, difs)  # sobra la fila sin ' y falta la que lo trae
        self.assertTrue(all("cuarentena" in d and self.NOMBRE in d for d in difs))

    def test_error_de_la_bitacora_sin_apostrofo_es_diferencia(self):
        escribir(self.tmp / "control" / "bitacora.csv", v.COLUMNAS_BITACORA,
                 [dict(self.bitacora, error=f"{self.NOMBRE}: banco_desconocido.")])
        difs = self.verificar()
        self.assertEqual(len(difs), 1, difs)
        self.assertIn("columna error", difs[0])


PLANTILLA = RAIZ / "plantillas" / "plantilla_conciliacion.xlsx"
_M = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
_R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"


def _columna(ref: str) -> int:
    n = 0
    for ch in re.match(r"[A-Z]+", ref).group(0):
        n = n * 26 + ord(ch) - 64
    return n - 1


def _openpyxl_minimo() -> types.ModuleType:
    """Hace lo poco que leer_xlsx le pide a openpyxl, leyendo el XML real del .xlsx con la biblioteca estándar.

    Como openpyxl, devuelve una tupla por cada <row> del archivo, con None en las celdas sin valor: una fila
    que solo tiene formato sale como (None, None, ...). Sirve para probar la rama de openpyxl en un PC sin él.
    """
    def load_workbook(ruta, data_only=True, read_only=True):
        with zipfile.ZipFile(ruta) as z:
            nombres = set(z.namelist())
            compartidos = []
            if "xl/sharedStrings.xml" in nombres:
                compartidos = ["".join(t.text or "" for t in si.iter(_M + "t"))
                               for si in ET.fromstring(z.read("xl/sharedStrings.xml")).findall(_M + "si")]
            rels = {r.get("Id"): r.get("Target") for r in ET.fromstring(z.read("xl/_rels/workbook.xml.rels"))}
            hojas = []
            for s in ET.fromstring(z.read("xl/workbook.xml")).find(_M + "sheets"):
                destino = rels[s.get(_R + "id")].lstrip("/")
                hoja = ET.fromstring(z.read(destino if destino.startswith("xl/") else "xl/" + destino))
                ancho = _columna(hoja.find(_M + "dimension").get("ref").split(":")[-1]) + 1
                filas = []
                for row in hoja.find(_M + "sheetData").findall(_M + "row"):
                    valores = [None] * ancho
                    for c in row.findall(_M + "c"):
                        val = c.find(_M + "v")
                        if c.get("t") == "inlineStr":
                            valores[_columna(c.get("r"))] = "".join(t.text or "" for t in c.iter(_M + "t"))
                        elif val is not None:
                            valores[_columna(c.get("r"))] = (compartidos[int(val.text)] if c.get("t") == "s"
                                                             else val.text)
                    filas.append(tuple(valores))
                hojas.append(types.SimpleNamespace(
                    title=s.get("name"), iter_rows=lambda values_only=True, f=filas: iter(f)))
        return types.SimpleNamespace(worksheets=hojas)

    modulo = types.ModuleType("openpyxl")
    modulo.load_workbook = load_workbook
    return modulo


class TestLeerXlsx(unittest.TestCase):
    """leer_xlsx con openpyxl: las filas vacías con formato de la plantilla no son filas de datos."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_la_plantilla_trae_filas_vacias_con_formato(self):
        # Lo que justifica la prueba de abajo: openpyxl ve 1000 filas en Detalle y Rechazos, 999 sin valores.
        libro = _openpyxl_minimo().load_workbook(PLANTILLA)
        filas = {h.title: list(h.iter_rows(values_only=True)) for h in libro.worksheets}
        for hoja, ancho in (("Detalle", 17), ("Rechazos", 8)):
            self.assertEqual(len(filas[hoja]), 1000)
            self.assertEqual(sum(1 for f in filas[hoja] if all(x is None for x in f)), 999)
            self.assertEqual(len(filas[hoja][0]), ancho)

    def test_rama_openpyxl_salta_las_filas_vacias(self):
        with mock.patch.dict(sys.modules, {"openpyxl": _openpyxl_minimo()}):
            hojas = v.leer_xlsx(PLANTILLA, self.tmp / "no_se_usa")
        self.assertEqual(hojas["Detalle"], [])   # antes: 999 filas con todas las columnas vacías
        self.assertEqual(hojas["Rechazos"], [])

    def test_rama_openpyxl_con_datos_y_filas_vacias_compara_bien(self):
        esperadas = [{"archivo": "BANCO_UNO_FICTICIO_X.csv", "motivo": "archivo_vacio"},
                     {"archivo": "BANCO_DOS_FICTICIO_X.csv", "motivo": "encabezados_distintos"}]
        filas = [("archivo", "motivo")] + [tuple(r.values()) for r in esperadas] + [(None, None)] * 5
        hoja = types.SimpleNamespace(title="Cuarentena", iter_rows=lambda values_only=True: iter(filas))
        falso = types.ModuleType("openpyxl")
        falso.load_workbook = lambda *a, **k: types.SimpleNamespace(worksheets=[hoja])
        with mock.patch.dict(sys.modules, {"openpyxl": falso}):
            leidas = v.leer_xlsx(Path("x.xlsx"), self.tmp / "no_se_usa")["Cuarentena"]
        # antes: «sobra la fila ('', '')» y «hay filas repetidas»
        self.assertEqual(v.comparar_filas(esperadas, leidas, ["archivo", "motivo"], llave=("archivo",)), [])

    @unittest.skipUnless(importlib.util.find_spec("openpyxl"), "openpyxl no está instalado: la rama real de "
                         "openpyxl se prueba arriba con un lector mínimo del mismo XML")
    def test_openpyxl_real_salta_las_filas_vacias(self):
        hojas = v.leer_xlsx(PLANTILLA, self.tmp / "no_se_usa")
        self.assertEqual(hojas["Detalle"], [])
        self.assertEqual(hojas["Rechazos"], [])


class TestVerificadorOtrosEscenarios(unittest.TestCase):
    """repetido y fallas: el verificador aprueba la corrida correcta y no aprueba cualquier cosa."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.cfg = v.leer_config(RAIZ / "config.ejemplo.txt")
        self.cfg["raiz_demo"] = str(self.tmp)
        self.fecha = self.cfg["fecha_corte"]

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def verificar(self, escenario, revisar_excel=False):
        return v.verificar_corrida(escenario, ID, self.cfg, revisar_excel=revisar_excel)[0]

    def test_corridas_correctas_dan_cero(self):
        for escenario in ("repetido", "fallas"):
            with self.subTest(escenario=escenario):
                shutil.rmtree(self.tmp, ignore_errors=True)
                corrida_perfecta(self.tmp, self.cfg, escenario)
                self.assertEqual(self.verificar(escenario), [])

    def test_fallas_exige_la_trm_de_cache(self):
        fila = corrida_perfecta(self.tmp, self.cfg, "fallas")
        escribir(self.tmp / "control" / "bitacora.csv", v.COLUMNAS_BITACORA, [dict(fila, trm_origen="API")])
        self.assertTrue(any("trm_origen" in d for d in self.verificar("fallas")))

    def test_repetido_detecta_rechazos_reescritos_y_cuarentena_doble(self):
        corrida_perfecta(self.tmp, self.cfg, "repetido")
        res, _ = v.esperado_escenario("repetido", self.cfg)
        escribir(self.tmp / "salida" / f"rechazos_{self.fecha}.csv", v.COLUMNAS_RECHAZOS, [])
        escribir(self.tmp / "salida" / f"cuarentena_{self.fecha}.csv", ["archivo", "motivo"],
                 res.cuarentena + res.cuarentena)
        difs = self.verificar("repetido")
        self.assertTrue(any(d.startswith("rechazos: falta la fila") for d in difs))
        self.assertTrue(any(d.startswith("cuarentena: hay filas repetidas") for d in difs))


if __name__ == "__main__":
    unittest.main()
