"""El oráculo (que LEE los archivos) da lo mismo que la verdad del generador (que sabe con qué intención los escribió)."""
import json
import sys
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
import verificar as v  # noqa: E402


class TestOraculo(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cfg = v.leer_config(RAIZ / "config.ejemplo.txt")
        cls.limpio, _ = v.esperado_escenario("limpio", cls.cfg)

    def test_limpio_igual_a_la_verdad_del_generador(self):
        esperada = v.leer_csv(RAIZ / "esperado" / "conciliacion_esperada.csv")
        difs = v.comparar_filas(esperada, self.limpio.conciliacion, v.COLUMNAS_SALIDA, etiqueta="oráculo")
        self.assertEqual(difs, [])
        self.assertEqual(len(esperada), len(self.limpio.conciliacion))

    def test_conteos_del_limpio(self):
        resumen = json.loads((RAIZ / "esperado" / "resumen_esperado.json").read_text(encoding="utf-8"))
        conteos = self.limpio.conteos()
        for k, val in conteos.items():
            self.assertEqual(val, resumen[k], k)
        motivos = {}
        for r in self.limpio.rechazos:
            motivos[r["motivo"]] = motivos.get(r["motivo"], 0) + 1
        self.assertEqual(motivos, resumen["rechazos_por_motivo"])
        self.assertEqual(conteos["filas_leidas"], conteos["filas_aceptadas"] + conteos["filas_rechazadas"])

    def test_repetido_no_procesa_nada_nuevo(self):
        segundo, previo = v.esperado_escenario("repetido", self.cfg)
        c = segundo.conteos()
        self.assertEqual(c["archivos_leidos"], 0)
        self.assertEqual(c["filas_aceptadas"], 0)
        self.assertEqual(c["archivos_repetidos"], len(previo.procesados) + len(previo.repetidos))
        self.assertEqual(c["archivos_cuarentena"], len(previo.cuarentena))

    def test_fallas_usa_cache_y_manda_el_bloqueado_a_cuarentena(self):
        res, _ = v.esperado_escenario("fallas", self.cfg)
        self.assertIn({"archivo": "BANCO_DOS_FICTICIO_20261204.csv", "motivo": "archivo_bloqueado"}, res.cuarentena)
        usd = [r for r in res.conciliacion if r["moneda"] == "USD"]
        self.assertTrue(usd)
        self.assertTrue(all(r["trm_origen"] == v.TRM_CACHE for r in usd))
        self.assertTrue(all(r["trm_origen"] == "" for r in res.conciliacion if r["moneda"] == "COP"))

    def test_trm_de_fin_de_semana_por_vigencia(self):
        trm = v.leer_trm(RAIZ / "datos" / "trm_cache.csv")
        import datetime as dt
        lunes = v.trm_vigente(dt.date(2026, 11, 30), trm)
        self.assertEqual(lunes["desde"], dt.date(2026, 11, 28))  # el registro del sábado cubre hasta el lunes

    def test_normalizacion_de_montos(self):
        self.assertEqual(v.normalizar_monto("BANCO_UNO", "1.234.567,8"), "1234567,80")
        self.assertEqual(v.normalizar_monto("BANCO_DOS", "1234567.89"), "1234567,89")
        self.assertEqual(v.normalizar_monto("BANCO_DOS", "7.316.000"), "7316000,00")
        self.assertEqual(v.normalizar_monto("BANCO_TRES", "1500"), "1500,00")
        self.assertIsNone(v.normalizar_monto("BANCO_UNO", "-150.000,00"))
        self.assertIsNone(v.normalizar_monto("BANCO_TRES", "1.2O0,00"))
        self.assertIsNone(v.normalizar_monto("BANCO_UNO", ""))

    def test_motivos_documentados_en_reglas(self):
        reglas = (RAIZ / "docs" / "reglas.md").read_text(encoding="utf-8")
        for motivo in ["fecha_invalida", "monto_invalido", "monto_cero", "moneda_invalida", "referencia_invalida",
                       "fila_mal_formada", "archivo_vacio", "encabezados_distintos", "archivo_bloqueado",
                       "banco_desconocido", "codificacion_invalida", "sin_trm"]:
            self.assertIn(f"`{motivo}`", reglas)
        for estado in ["EXACTA", "PARCIAL", "SOBREPAGO", "SIN_REFERENCIA", "DUPLICADO"]:
            self.assertIn(f"`{estado}`", reglas)


if __name__ == "__main__":
    unittest.main()
