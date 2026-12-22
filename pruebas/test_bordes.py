"""Casos borde que los datos de ejemplo no tocan: límites de la tolerancia, duplicados entre archivos y
bancos, ids vacíos, montos ambiguos, codificación y TRM que falta. Los mismos casos borde corren por el SQL
en herramientas/probar_sql.ps1 (verificar.py --bordes)."""
import datetime as dt
import re
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
import verificar as v  # noqa: E402


class TestBordes(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cfg = v.leer_config(RAIZ / "config.ejemplo.txt")
        conc, cls.sin_trm = v.esperado_bordes(cls.cfg)
        cls.filas = {(r["archivo"], r["linea"]): r for r in conc}

    def estado(self, archivo, linea):
        return self.filas[(archivo, str(linea))]["estado"]

    def test_tolerancia_en_pesos_justo_en_el_limite(self):
        self.assertEqual(self.estado("BANCO_UNO_BORDE_A.csv", 1), "EXACTA")     # diferencia = tolerancia
        self.assertEqual(self.estado("BANCO_UNO_BORDE_A.csv", 2), "PARCIAL")    # un peso de menos
        self.assertEqual(self.estado("BANCO_UNO_BORDE_A.csv", 3), "SOBREPAGO")  # un peso de más

    def test_tolerancia_en_dolares_justo_en_el_limite(self):
        self.assertEqual(self.estado("BANCO_DOS_BORDE_A.csv", 4), "EXACTA")
        self.assertEqual(self.estado("BANCO_DOS_BORDE_A.csv", 5), "PARCIAL")

    def test_duplicado_por_banco_e_id_aunque_llegue_en_otro_archivo(self):
        self.assertEqual(self.estado("BANCO_UNO_BORDE_A.csv", 6), "EXACTA")
        self.assertEqual(self.estado("BANCO_UNO_BORDE_B.csv", 7), "DUPLICADO")
        self.assertEqual(self.estado("BANCO_DOS_BORDE_A.csv", 8), "EXACTA")  # mismo id, otro banco

    def test_id_vacio_nunca_es_duplicado(self):
        self.assertEqual(self.estado("BANCO_TRES_BORDE_A.csv", 9), "EXACTA")
        self.assertEqual(self.estado("BANCO_TRES_BORDE_A.csv", 10), "EXACTA")

    def test_moneda_se_normaliza(self):
        fila, motivo = v.validar_fila("BANCO_UNO", ["01/12/2026", "100,00", " usd ", "FAC-000001", "X", "d"])
        self.assertIsNone(motivo)
        self.assertEqual(fila["moneda"], "USD")

    def test_banco_uno_no_adivina_un_punto_que_no_es_de_miles(self):
        for malo in ["1500.50", "1.5", "1.50,00", "12.34.5,00"]:
            self.assertIsNone(v.normalizar_monto("BANCO_UNO", malo), malo)
        self.assertEqual(v.normalizar_monto("BANCO_UNO", "1.500.000,00"), "1500000,00")
        self.assertEqual(v.normalizar_monto("BANCO_UNO", "1500,5"), "1500,50")

    def test_usd_sin_trm_vigente_no_inventa_tasa(self):
        _, cartera, trm = v.datos_repo()
        mov = {"seq": 1, "banco": "BANCO_UNO", "archivo": "x.csv", "linea": 1, "fecha": dt.date(2026, 12, 7),
               "id_transaccion": "X-1", "referencia": "FAC-000001", "moneda": "USD", "monto_texto": "1000,00",
               "descripcion": ""}
        with self.assertRaisesRegex(ValueError, "sin TRM vigente"):
            v.conciliar([mov], cartera, trm, self.cfg, "API")

    def test_usd_sin_trm_rechaza_solo_esa_fila(self):
        self.assertNotIn(("BANCO_DOS_BORDE_A.csv", "11"), self.filas)
        self.assertEqual(self.sin_trm, [{"banco": "BANCO_DOS", "archivo": "BANCO_DOS_BORDE_A.csv", "linea": "11",
                                         "fecha": "25/11/2026", "monto": "100,00", "moneda": "USD",
                                         "referencia": "FAC-900010", "motivo": "sin_trm"}])
        self.assertEqual(len(self.filas), 11)  # las otras 11 filas de los casos borde siguen conciliadas

    def test_el_pago_sin_trm_no_suma_ni_vuelve_duplicado_al_mismo_id(self):
        fila = self.filas[("BANCO_DOS_BORDE_B.csv", "12")]
        self.assertEqual(fila["estado"], "EXACTA")          # no DUPLICADO: la fila sin_trm no cuenta
        self.assertEqual(fila["pagado_factura"], "1000000")  # los 100 USD rechazados no suman

    def test_textos_que_parecen_formula_salen_con_apostrofo(self):
        # docs/reglas.md §5. Los mismos casos pasan por sql/conciliar.sql en herramientas/probar_sql.ps1.
        ver = lambda a, n: (self.filas[(a, str(n))]["id_transaccion"], self.filas[(a, str(n))]["descripcion"])
        self.assertEqual(ver("BANCO_UNO_BORDE_A.csv", 1), ("B-1", "'=1+1 Caso borde (ficticio)"))
        self.assertEqual(ver("BANCO_UNO_BORDE_A.csv", 2), ("-2", "-500,00"))  # números con signo: no se tocan
        self.assertEqual(ver("BANCO_UNO_BORDE_A.csv", 3), ("'=B-3", "'@SUMA(A1) Caso borde (ficticio)"))
        self.assertEqual(ver("BANCO_DOS_BORDE_A.csv", 4), ("B-4", "'+57 Caso borde (ficticio)"))
        self.assertEqual(ver("BANCO_DOS_BORDE_A.csv", 5), ("B-5", "'-Caso borde (ficticio)"))
        self.assertEqual(ver("BANCO_UNO_BORDE_A.csv", 6), ("B-6", "Caso borde (ficticio)"))
        # Dígitos que no son 0-9 (arábigo y de ancho completo): no son un número con signo.
        self.assertEqual(ver("BANCO_DOS_BORDE_A.csv", 8), ("B-6", "'-٣"))
        self.assertEqual(ver("BANCO_TRES_BORDE_A.csv", 9), ("", "'+１"))
        # Las comillas quedan tal cual: son parte del texto.
        self.assertEqual(ver("BANCO_UNO_BORDE_B.csv", 7), ("B-6", '"Comilla sin cerrar (ficticio)'))
        self.assertEqual(ver("BANCO_TRES_BORDE_A.csv", 10), ("", '"Entre comillas (ficticio)"'))
        self.assertEqual(ver("BANCO_DOS_BORDE_B.csv", 12), ("B-11", 'Tubo de 2" (ficticio)'))

    def test_regla_de_formulas(self):
        casos = {"=1+1": "'=1+1", "+57 300": "'+57 300", "-cmd": "'-cmd", "@SUMA": "'@SUMA", "\tx": "'\tx",
                 "\rx": "'\rx", "-": "'-", "-1+2": "'-1+2", "-500,00": "-500,00", "+1.500,00": "+1.500,00",
                 "-7": "-7", "Pago": "Pago", "": "", "'=ya": "'=ya", "1=1": "1=1",
                 "-٣": "'-٣", "+１": "'+１", "-1٣": "'-1٣"}
        for texto, esperado in casos.items():
            self.assertEqual(v.neutralizar_formula(texto), esperado, repr(texto))


class TestArchivosBorde(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        _, self.cartera, self.trm = v.datos_repo()
        self.cfg = v.leer_config(RAIZ / "config.ejemplo.txt")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def simular(self):
        return v.simular(self.tmp, self.cartera, self.trm, self.cfg, set())

    def test_dos_extractos_vacios_iguales_el_segundo_es_repetido(self):
        (self.tmp / "BANCO_DOS_FICTICIO_A.csv").write_bytes(b"")
        (self.tmp / "BANCO_DOS_FICTICIO_B.csv").write_bytes(b"")
        res = self.simular()
        self.assertEqual(res.cuarentena, [{"archivo": "BANCO_DOS_FICTICIO_A.csv", "motivo": "archivo_vacio"}])
        self.assertEqual(res.repetidos, ["BANCO_DOS_FICTICIO_B.csv"])

    def test_banco_tres_guardado_en_utf8_va_a_cuarentena(self):
        cab = "\t".join(v.FORMATOS["BANCO_TRES"][2])
        fila = "01-12-2026\t1000,00\tCOP\tFAC-000001\tT-1\tConsignación año\tFICTICIO"
        (self.tmp / "BANCO_TRES_FICTICIO_X.csv").write_bytes(f"{cab}\r\n{fila}\r\n".encode("utf-8"))
        (self.tmp / "BANCO_TRES_FICTICIO_Y.csv").write_bytes(f"{cab}\r\n{fila.replace('T-1', 'T-2')}\r\n"
                                                             .encode("cp1252"))
        res = self.simular()
        self.assertEqual(res.cuarentena, [{"archivo": "BANCO_TRES_FICTICIO_X.csv", "motivo": "codificacion_invalida"}])
        self.assertEqual(res.movimientos[0]["descripcion"], "Consignación año")

    def test_encabezado_con_espacios_al_final_se_acepta_como_en_el_flujo(self):
        # Leer_y_validar hace Trim del encabezado antes de compararlo: el oráculo sigue la misma regla.
        cab = ";".join(v.FORMATOS["BANCO_UNO"][2])
        fila = "01/12/2026;150.000,00;COP;;U-1;Pago;FICTICIO"
        (self.tmp / "BANCO_UNO_FICTICIO_X.csv").write_bytes(f"{cab}  \r\n{fila}\r\n".encode("utf-8"))
        res = self.simular()
        self.assertEqual(res.cuarentena, [])
        self.assertEqual(len(res.conciliacion), 1)

    def test_encabezado_con_punto_y_coma_en_banco_dos_va_a_cuarentena(self):
        # Un CSV de Banco Dos guardado de nuevo en Excel en español sale con «;»: no es su formato.
        cab = ";".join(v.FORMATOS["BANCO_DOS"][2])
        fila = "2026-12-01;150000.00;COP;;D-1;Pago;FICTICIO"
        (self.tmp / "BANCO_DOS_FICTICIO_X.csv").write_bytes(f"{cab}\r\n{fila}\r\n".encode("utf-8"))
        res = self.simular()
        self.assertEqual(res.cuarentena, [{"archivo": "BANCO_DOS_FICTICIO_X.csv", "motivo": "encabezados_distintos"}])

    def test_un_pago_en_usd_sin_trm_no_tumba_la_corrida(self):
        cab = ";".join(v.FORMATOS["BANCO_UNO"][2])
        filas = ["07/12/2026;1.000,00;USD;FAC-000001;U-1;Pago;FICTICIO",   # 7-dic: fuera del caché
                 "01/12/2026;150.000,00;COP;;U-2;Pago;FICTICIO"]
        (self.tmp / "BANCO_UNO_FICTICIO_X.csv").write_bytes(("\r\n".join([cab] + filas) + "\r\n").encode("utf-8"))
        res = self.simular()  # antes: ValueError y la corrida entera quedaba FALLO
        self.assertEqual([(r["linea"], r["motivo"]) for r in res.rechazos], [("1", "sin_trm")])
        self.assertEqual([(r["linea"], r["estado"]) for r in res.conciliacion], [("2", "SIN_REFERENCIA")])
        c = res.conteos()
        self.assertEqual((c["filas_leidas"], c["filas_aceptadas"], c["filas_rechazadas"]), (2, 1, 1))
        self.assertEqual(len(res.movimientos), 2)  # trabajo\movimientos.csv lleva las dos: el SQL decide

    def test_en_la_corrida_el_pago_sin_trm_no_vuelve_duplicado_al_mismo_id(self):
        # Lo mismo que el caso borde B-11, pero pasando por simular (lo que usa verificar_corrida).
        cab = ";".join(v.FORMATOS["BANCO_UNO"][2])
        filas = ["07/12/2026;1.000,00;USD;FAC-000001;U-1;Pago;FICTICIO",   # sin TRM: se rechaza
                 "01/12/2026;150.000,00;COP;;U-1;Pago;FICTICIO"]           # mismo id en pesos
        (self.tmp / "BANCO_UNO_FICTICIO_X.csv").write_bytes(("\r\n".join([cab] + filas) + "\r\n").encode("utf-8"))
        res = self.simular()
        self.assertEqual([(r["linea"], r["motivo"]) for r in res.rechazos], [("1", "sin_trm")])
        self.assertEqual([(r["linea"], r["estado"]) for r in res.conciliacion], [("2", "SIN_REFERENCIA")])

    def test_una_comilla_sin_cerrar_no_se_traga_las_filas_de_abajo(self):
        # El flujo parte cada fila por el separador. Antes, el oráculo leía la comilla como en un CSV de Excel y
        # juntaba todo lo que seguía en un solo campo; el SQL hacía lo mismo (99 de 512 filas en la muestra).
        cab = ";".join(v.FORMATOS["BANCO_UNO"][2])
        filas = [f'01/12/2026;150.000,00;COP;;U-{n};{"" if n != 2 else chr(34)}Pago {n};FICTICIO' for n in range(1, 6)]
        (self.tmp / "BANCO_UNO_FICTICIO_X.csv").write_bytes(("\r\n".join([cab] + filas) + "\r\n").encode("utf-8"))
        res = self.simular()
        self.assertEqual((res.filas_leidas, len(res.conciliacion), res.rechazos), (5, 5, []))
        self.assertEqual(res.conciliacion[1]["descripcion"], '"Pago 2')

    def test_los_archivos_para_el_sql_llevan_la_comilla_tal_cual(self):
        # Leer_y_validar escribe movimientos.csv con «Write text to file»: sin comillas alrededor ni dobladas.
        v.escribir_intermedios(self.tmp / "trabajo", self.cfg, bordes=True)
        lineas = (self.tmp / "trabajo" / "movimientos.csv").read_text(encoding="utf-8-sig").splitlines()
        self.assertEqual(len(lineas), 13)  # encabezado y 12 movimientos
        self.assertTrue(lineas[7].endswith(';"Comilla sin cerrar (ficticio)'), lineas[7])

    def test_schema_ini_no_trata_la_comilla_como_delimitador(self):
        # El SQL solo corre en Windows (herramientas/probar_sql.ps1); esto vigila el schema.ini en cualquier parte.
        secciones = dict(re.findall(r"\[([^\]]+)\]([^\[]*)", (RAIZ / "sql" / "schema.ini").read_text(encoding="ascii")))
        self.assertEqual(set(secciones), {"movimientos.csv", "trm.csv", "cartera_abierta.csv"})
        for tabla in ("movimientos.csv", "trm.csv"):  # los escribe el flujo, sin comillas
            self.assertIn("TextDelimiter=none", secciones[tabla].split(), tabla)
        # La cartera viene de afuera: un CSV normal, donde "Uno; Dos" entre comillas es un solo campo.
        self.assertNotIn("TextDelimiter", secciones["cartera_abierta.csv"])

    def test_nombre_de_archivo_que_parece_formula_llega_a_la_cuarentena(self):
        # Get files in folder (*.csv) lo lista y Leer_y_validar lo manda a cuarentena con su nombre: por eso el
        # nombre lleva el ' de docs/reglas.md §5 al escribir salida\cuarentena_<fecha>.csv (verificar_corrida).
        for nombre in ["=SUMA(1).csv", "+57.csv", "-x.csv", "@cmd.csv"]:  # contenido distinto: si no, son repetidos
            (self.tmp / nombre).write_bytes(f"x;y\r\n{nombre};2\r\n".encode())
        res = self.simular()
        self.assertEqual(sorted((c["archivo"], c["motivo"]) for c in res.cuarentena),
                         [("+57.csv", "banco_desconocido"), ("-x.csv", "banco_desconocido"),
                          ("=SUMA(1).csv", "banco_desconocido"), ("@cmd.csv", "banco_desconocido")])
        self.assertTrue(all(v.neutralizar_formula(c["archivo"]) == "'" + c["archivo"] for c in res.cuarentena))

    def test_extracto_con_textos_que_parecen_formula(self):
        # docs/reglas.md §5: lo que sale tal como vino lleva ' adelante; un monto negativo es un número y no.
        cab = ";".join(v.FORMATOS["BANCO_UNO"][2])
        filas = ["01/12/2026;150.000,00;COP;;=B-1;=HIPERVINCULO(\"x\");FICTICIO",  # buena: id y descripción
                 "=HOY();150.000,00;COP;;U-2;Pago;FICTICIO",                       # fecha_invalida
                 "01/12/2026;-500,00;COP;;U-3;Pago;FICTICIO",                      # monto_invalido, número
                 "01/12/2026;+1+1;COP;;U-4;Pago;FICTICIO",                         # monto_invalido, fórmula
                 "01/12/2026;150.000,00;@USD;;U-5;Pago;FICTICIO",                  # moneda_invalida
                 "01/12/2026;150.000,00;COP;-FAC 1;U-6;Pago;FICTICIO"]             # referencia_invalida
        (self.tmp / "BANCO_UNO_FICTICIO_X.csv").write_bytes(("\r\n".join([cab] + filas) + "\r\n").encode("utf-8"))
        res = self.simular()
        self.assertEqual([(r["id_transaccion"], r["descripcion"]) for r in res.conciliacion],
                         [("'=B-1", "'=HIPERVINCULO(\"x\")")])
        self.assertEqual(res.movimientos[0]["id_transaccion"], "=B-1")  # movimientos.csv: el texto original
        self.assertEqual([(r["motivo"], r["fecha"], r["monto"], r["moneda"], r["referencia"]) for r in res.rechazos], [
            ("fecha_invalida", "'=HOY()", "150.000,00", "COP", ""),
            ("monto_invalido", "01/12/2026", "-500,00", "COP", ""),
            ("monto_invalido", "01/12/2026", "'+1+1", "COP", ""),
            ("moneda_invalida", "01/12/2026", "150.000,00", "'@USD", ""),
            ("referencia_invalida", "01/12/2026", "150.000,00", "COP", "'-FAC 1")])


if __name__ == "__main__":
    unittest.main()
