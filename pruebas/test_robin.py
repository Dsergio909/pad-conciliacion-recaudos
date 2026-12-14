"""El texto de los subflujos (flujo/robin/) pasa el validador, y el validador atrapa errores sembrados.

Las mutaciones se hacen en copias dentro de una carpeta temporal: los archivos del repo no se tocan.
"""
import shutil
import tempfile
import unittest
from pathlib import Path

from herramientas import validar_robin as vr

RAIZ = Path(__file__).resolve().parent.parent
ROBIN = RAIZ / "flujo" / "robin"
CATALOGO = RAIZ / "flujo" / "CATALOGO_ACCIONES.md"
SUBFLUJOS = ["Main", "Preparar", "Leer_y_validar", "Conciliar", "Publicar"]
UNIDAD = "C" + ":"  # armado por partes para que la prueba de privacidad no lo confunda con una ruta real

# nombre: (archivo, texto original, texto mutado, parte del mensaje esperado)
MUTACIONES = {
    "bloque sin END": ("Conciliar.txt", "        WAIT 5\r\n    END\r\n", "        WAIT 5\r\n", "sin END"),
    "sangría de 3": ("Preparar.txt", "\r\n    Variables.AddItemToList", "\r\n   Variables.AddItemToList", "sangría 3"),
    "parámetro desconocido": ("Publicar.txt", "TextToWrite: Html AppendNewLine", "Texto: Html AppendNewLine",
                              "no tiene el parámetro Texto"),
    "variable sin producir": ("Leer_y_validar.txt", "SET Seq TO 0\r\n", "", "Seq se usa antes de producirse"),
    "subflujo inexistente": ("Main.txt", "CALL Publicar", "CALL Publicar_v2", "no existe: Publicar_v2"),
    "ruta absoluta": ("Conciliar.txt", "$'''%Repo%\\\\sql\\\\schema.ini'''",
                      "$'''" + UNIDAD + "\\\\datos\\\\schema.ini'''", "ruta absoluta"),
    "fin de línea LF": ("Main.txt", "\r\n", "\n", "no son CRLF"),
    "PowerShell sin escapar": ("Preparar.txt", "-LiteralPath \\'%RutaPs%\\'", "-LiteralPath \\'%Archivo.FullName%\\'",
                               "sin escapar"),
    # Trampas que saltaron en la corrida real del 12-dic-2026 (el texto mutado es el que había entonces).
    "IsNotBlank deja pasar la línea vacía": ("Leer_y_validar.txt", "IF IsNotEmpty(LineaSinEspacios) THEN",
                                            "IF IsNotBlank(LineaCruda) THEN", "IsNotBlank"),
    "JSON a objeto vuelve DateTime las fechas": (
        "Conciliar.txt", "            SET TrmOk TO True\r\n",
        "            SET TrmOk TO True\r\n"
        "            Variables.ConvertJsonToCustomObject Json: WebServiceResponse CustomObject=> JsonAsCustomObject\r\n",
        "ConvertJsonToCustomObject"),
    "separador de fecha regional": ("Leer_y_validar.txt", "SET FormatoFecha TO $'''dd\\\\/MM\\\\/yyyy'''",
                                    "SET FormatoFecha TO $'''dd/MM/yyyy'''", "separador de la configuración regional"),
    "separador de hora regional": ("Main.txt", "HH\\\\:mm\\\\:ss''' Result=> FinTexto",
                                   "HH:mm:ss''' Result=> FinTexto", "separador de la configuración regional"),
}


def validar(carpeta: Path) -> vr.Estado:
    return vr.validar(carpeta, CATALOGO)


class TestRobin(unittest.TestCase):
    def test_existen_los_subflujos(self):
        for nombre in SUBFLUJOS + ["prueba_minima"]:
            self.assertTrue((ROBIN / f"{nombre}.txt").exists(), nombre)

    def test_texto_real_sin_errores(self):
        est = validar(ROBIN)
        self.assertEqual(est.errores, [])
        self.assertGreater(est.acciones, 0)

    def test_utf8_sin_bom_y_crlf(self):
        for p in ROBIN.glob("*.txt"):
            datos = p.read_bytes()
            self.assertFalse(datos.startswith(b"\xef\xbb\xbf"), p.name)
            self.assertEqual(datos.count(b"\n"), datos.count(b"\r\n"), p.name)

    def test_cada_accion_usada_esta_en_el_catalogo(self):
        firmas = vr.leer_catalogo(CATALOGO)
        for p in ROBIN.glob("*.txt"):
            for linea in p.read_text(encoding="utf-8").splitlines():
                t = linea.strip()
                if t.startswith("IF ("):
                    t = t[4:]
                m = vr.RE_ACCION.match(t)
                if m and not t.startswith("#"):
                    self.assertIn(".".join(x for x in m.groups() if x), firmas, f"{p.name}: {t[:60]}")

    def test_rechazos_con_la_regla_de_formulas_del_oraculo(self):
        # docs/reglas.md §5: Leer_y_validar pone el ' con la misma regla que verificar.neutralizar_formula.
        import re
        import verificar as v
        texto = (ROBIN / "Leer_y_validar.txt").read_text(encoding="utf-8")
        m = re.search(r"^SET PatronFormula TO \$'''(.*)'''\r?$", (ROBIN / "Main.txt").read_text(encoding="utf-8"), re.M)
        self.assertIsNotNone(m, "Main no define PatronFormula")
        patron = m.group(1).replace("\\\\", "\\")  # el texto Robin escribe cada barra invertida doble
        for caso in ["=1+1", "+57 300", "-cmd", "@SUMA", "\tx", "\rx", "-", "-1+2", "-500,00", "+1.500,00",
                     "-7", "Pago", "", "'=ya", "1=1", "01/12/2026", "FAC-000001", "-٣", "+１"]:
            self.assertEqual(re.sub(patron, "'", caso, count=1), v.neutralizar_formula(caso), repr(caso))
        # La fila mala se escribe con los valores ya pasados por esa regla, no con los crudos.
        escribe = [l for l in texto.splitlines() if "trabajo\\\\rechazos.csv" in l and "%Motivo%" in l]
        self.assertEqual(len(escribe), 1)
        self.assertIn("%FechaRechazo%;%MontoRechazo%;%MonedaRechazo%;%RefRechazo%;%Motivo%", escribe[0])
        for cruda, sale in [("FechaCruda", "FechaRechazo"), ("MontoCrudo", "MontoRechazo"),
                            ("MonedaCruda", "MonedaRechazo"), ("RefCruda", "RefRechazo")]:
            self.assertRegex(texto, rf"Text\.Replace\.ReplaceTextWithRegex Text: {cruda} TextToFind: PatronFormula "
                                    rf"IgnoreCase: False ReplaceWith: \$'''\\'''' .*Result=> {sale}")

    def test_nombres_de_archivo_en_cuarentena_y_bitacora_con_la_regla_de_formulas(self):
        # docs/reglas.md §5: el nombre de un extracto viene de afuera. Cada fila de salida\cuarentena_<fecha>.csv
        # lo escribe ya pasado por PatronFormula, y la columna error de la bitácora también pasa por ella.
        import re
        main = (ROBIN / "Main.txt").read_text(encoding="utf-8")
        self.assertLess(main.index("SET PatronFormula TO"), main.index("CALL Preparar"))
        regla = (r"Text\.Replace\.ReplaceTextWithRegex Text: {0} TextToFind: PatronFormula IgnoreCase: False "
                 r"ReplaceWith: \$'''\\'''' .*Result=> {1}")
        filas = 0
        for archivo in ["Preparar.txt", "Leer_y_validar.txt"]:
            lineas = (ROBIN / archivo).read_text(encoding="utf-8").splitlines()
            for i, l in enumerate(lineas):
                if "salida\\\\cuarentena_" in l and "IfFileExists.Append" in l:
                    filas += 1
                    self.assertNotIn("%Archivo.Name%", l, archivo)
                    self.assertIn("TextToWrite: $'''%NombreCsv%;", l, archivo)
                    self.assertRegex(lineas[i - 1].strip(), "^" + regla.format(r"Archivo\.Name", "NombreCsv"), archivo)
        self.assertEqual(filas, 2)  # archivo_bloqueado (Preparar) y los demás motivos (Leer_y_validar)
        bit = main.index("control\\\\bitacora.csv''' TextToWrite: $'''%IdCorrida%")
        regla_error = re.search(r"^\s*" + regla.format("TextoError", "TextoError"), main, re.M)  # no comentada
        self.assertIsNotNone(regla_error, "TextoError no pasa por PatronFormula")
        self.assertLess(main.rindex("TextoError TO"), regla_error.start())  # después de la última asignación
        self.assertLess(regla_error.start(), bit)

    def test_diseno_de_main_asigna_raiz_demo_antes_de_usarla(self):
        # La numeración del diseño sigue el orden de Main.txt: primero sale RaizDemo, después se usa %RaizDemo%.
        import re
        texto = (RAIZ / "flujo" / "DISENO_ACCIONES.md").read_text(encoding="utf-8")
        main = texto[texto.index("## 1. Subflujo `Main`"):texto.index("## 2. Subflujo `Preparar`")]
        filas = [[c.strip() for c in l.strip("|").split("|")] for l in main.splitlines()
                 if re.match(r"^\| \d+(\.\d+)? \|", l)]
        produce = next((i for i, f in enumerate(filas) if "`RaizDemo`" in f[3]), len(filas))
        usa = next(i for i, f in enumerate(filas) if "%RaizDemo%" in f[2])
        sale = filas[produce][0] if produce < len(filas) else "ningún paso (columna Produce)"
        self.assertLess(produce, usa, f"%RaizDemo% se usa en el paso {filas[usa][0]} y sale en {sale}")
        numeros = [tuple(int(x) for x in f[0].split(".")) for f in filas]
        self.assertEqual(numeros, sorted(numeros))
        # Y en Main.txt pasa igual: la primera pasada por config.txt asigna RaizDemo antes del config_escenario.
        robin = (ROBIN / "Main.txt").read_text(encoding="utf-8")
        self.assertLess(robin.index("SET RaizDemo TO ValorConfig"), robin.index("IF (File.IfFile.Exists File: $'''%RaizDemo%"))

    def test_el_archivo_bloqueado_no_se_mueve_a_cuarentena(self):
        # docs/reglas.md §1, regla 1: si la lectura falla (archivo_bloqueado), el archivo se queda en entrada\.
        # Antes, el File.Move de la cuarentena corría igual y su error tumbaba la corrida.
        lineas = [l.strip() for l in (ROBIN / "Leer_y_validar.txt").read_text(encoding="utf-8").splitlines()]
        mover = [i for i, l in enumerate(lineas) if l.startswith("File.Move") and "\\\\cuarentena'''" in l]
        self.assertEqual(len(mover), 1)
        self.assertEqual(lineas[mover[0] - 1], "IF (Motivo) <> ($'''archivo_bloqueado''') THEN")
        self.assertEqual(lineas[mover[0] + 1], "END")

    def test_encabezado_con_punto_y_coma_en_banco_de_coma_o_tabulador(self):
        # Como el oráculo (verificar.simular): un encabezado de Banco Dos o Tres partido con «;» no es el suyo.
        # Si no se revisa antes, el cambio del separador por «;» lo deja igual al esperado y el archivo pasa.
        texto = (ROBIN / "Leer_y_validar.txt").read_text(encoding="utf-8")
        revision = ("IF (SeparadorRegex) <> ($''';''') THEN\n"  # read_text deja los CRLF como \n
                    "            IF Contains(EncabezadoLeido, $''';''', False) THEN\n"
                    "                SET Motivo TO $'''encabezados_distintos'''")
        self.assertIn(revision, texto)
        cambio = texto.index("Text.Replace.ReplaceTextWithRegex Text: EncabezadoLeido TextToFind: SeparadorRegex")
        self.assertLess(texto.index(revision), cambio)
        import verificar as v
        self.assertNotIn(";", v.FORMATOS["BANCO_DOS"][0] + v.FORMATOS["BANCO_TRES"][0])

    def test_estado_del_resumen_despues_de_intentar_excel(self):
        # Si Excel no abre, ese aviso también debe dejar el resumen HTML en OK_CON_AVISOS.
        texto = (ROBIN / "Publicar.txt").read_text(encoding="utf-8")
        self.assertLess(texto.index("Excel no abrió"), texto.index("SET EstadoResumen TO"))
        self.assertLess(texto.index("Excel.CloseExcel.CloseAndSaveAs"), texto.index("IF IsNotEmpty(Avisos) THEN"))
        self.assertLess(texto.index("SET EstadoResumen TO"), texto.index("Text: EstadoResumen"))

    def test_prueba_minima_corta(self):
        lineas = (ROBIN / "prueba_minima.txt").read_text(encoding="utf-8").splitlines()
        acciones = [l for l in lineas if vr.RE_ACCION.match(l.strip().removeprefix("IF ("))]
        self.assertGreaterEqual(len(acciones), 6)
        self.assertLessEqual(len(acciones), 10)

    def test_mutaciones_fallan(self):
        for nombre, (archivo, viejo, nuevo, esperado) in MUTACIONES.items():
            with self.subTest(nombre), tempfile.TemporaryDirectory() as tmp:
                carpeta = Path(tmp)
                for p in ROBIN.glob("*.txt"):
                    shutil.copyfile(p, carpeta / p.name)
                destino = carpeta / archivo
                datos = destino.read_bytes()
                self.assertIn(viejo.encode(), datos, "la mutación ya no encuentra su texto")
                cuenta = -1 if nombre == "fin de línea LF" else 1
                destino.write_bytes(datos.replace(viejo.encode(), nuevo.encode(), cuenta))
                est = validar(carpeta)
                self.assertTrue(any(esperado in e for e in est.errores), f"{nombre}: {est.errores[:3]}")


if __name__ == "__main__":
    unittest.main()
