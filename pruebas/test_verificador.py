"""verificar.py aprueba una corrida correcta y DETECTA las diferencias sembradas (no aprueba todo)."""
import csv
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
import verificar as v  # noqa: E402

ID = "00000000-0000-0000-0000-000000000001"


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
    escribir(tmp / "salida" / f"cuarentena_{fecha}.csv", ["archivo", "motivo"], res.cuarentena)
    if escenario == "limpio":
        escribir(tmp / "salida" / f"cuadre_trm_{fecha}.csv", ["desde", "hasta", "valor_api", "valor_cache",
                                                             "diferencia"],
                 [{"desde": "01/12/2026", "hasta": "01/12/2026", "valor_api": "3495,77", "valor_cache": "3495,77",
                   "diferencia": "0"}])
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

    def test_detecta_dos_filas_de_la_misma_corrida(self):
        escribir(self.tmp / "control" / "bitacora.csv", v.COLUMNAS_BITACORA, [self.bitacora, self.bitacora])
        self.assertTrue(any("se esperaba 1 fila" in d for d in self.verificar()))

    def test_detecta_cuadre_de_trm_distinto_de_cero(self):
        escribir(self.tmp / "salida" / f"cuadre_trm_{self.cfg['fecha_corte']}.csv",
                 ["desde", "hasta", "valor_api", "valor_cache", "diferencia"],
                 [{"desde": "01/12/2026", "hasta": "01/12/2026", "valor_api": "3495,77", "valor_cache": "3495,70",
                   "diferencia": "0,07"}])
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
