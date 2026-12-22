"""Cada una de las 13 fallas sembradas existe en los datos y el oráculo la resuelve como dice esperado/casos.csv."""
import csv
import hashlib
import re
import sys
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
import verificar as v  # noqa: E402

ENTRADA = RAIZ / "datos" / "ejemplo" / "entrada"


def casos() -> list[dict]:
    with (RAIZ / "esperado" / "casos.csv").open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f, delimiter=";"))


def lineas_con(archivo: str, id_: str) -> list[str]:
    p = ENTRADA / archivo
    texto = p.read_bytes().decode("cp1252" if "TRES" in archivo else "utf-8-sig")
    return [l for l in texto.splitlines() if id_ and id_ in l]


def linea_de(archivo: str, id_: str) -> int:
    """Número de la fila de datos (sin contar el encabezado ni las líneas en blanco) que trae ese id."""
    p = ENTRADA / archivo
    texto = p.read_bytes().decode("cp1252" if "TRES" in archivo else "utf-8-sig")
    datos = [l for l in texto.splitlines() if l.strip()][1:]
    (n,) = [i for i, l in enumerate(datos, start=1) if id_ in l]
    return n


def campos(archivo: str, id_: str) -> list[str]:
    (l,) = lineas_con(archivo, id_)
    return l.split(v.FORMATOS[v.banco_de(archivo)][0])


class TestFallasExisten(unittest.TestCase):
    def setUp(self):
        self.c = {c["caso"]: c for c in casos()}

    def test_son_13_fallas_y_3_controles(self):
        tipos = [c["tipo"] for c in self.c.values()]
        self.assertEqual(tipos.count("falla"), 13)
        self.assertEqual(tipos.count("control"), 3)

    def test_duplicado_aparece_dos_veces(self):
        c = self.c["movimiento_duplicado"]
        self.assertEqual(len(lineas_con(c["archivo"], c["id_transaccion"])), 2)

    def test_punto_de_miles_en_banco_de_punto_decimal(self):
        c = self.c["monto_punto_miles"]
        self.assertTrue(c["archivo"].startswith("BANCO_DOS_"))
        self.assertRegex(campos(c["archivo"], c["id_transaccion"])[1], r"^\d{1,3}(\.\d{3})+$")

    def test_fecha_31_02(self):
        c = self.c["fecha_31_02"]
        self.assertEqual(campos(c["archivo"], c["id_transaccion"])[0], "31/02/2026")

    def test_referencia_con_espacios_o_minuscula(self):
        c = self.c["referencia_espacios_minuscula"]
        ref = campos(c["archivo"], c["id_transaccion"])[3]
        self.assertNotRegex(ref, r"^FAC-\d{6}$")
        self.assertRegex(re.sub(r"\s", "", ref).upper(), r"^FAC-\d{6}$")

    def test_pago_en_usd(self):
        c = self.c["pago_usd"]
        self.assertEqual(campos(c["archivo"], c["id_transaccion"])[2], "USD")

    def test_archivo_vacio(self):
        self.assertEqual((ENTRADA / self.c["archivo_vacio"]["archivo"]).stat().st_size, 0)

    def test_columnas_cambiadas(self):
        p = ENTRADA / self.c["columnas_cambiadas"]["archivo"]
        cab = p.read_bytes().decode("cp1252").splitlines()[0].split("\t")
        self.assertNotEqual(cab, v.FORMATOS["BANCO_TRES"][2])
        self.assertEqual(sorted(cab), sorted(v.FORMATOS["BANCO_TRES"][2]))

    def test_archivo_ansi_con_tildes(self):
        p = ENTRADA / self.c["archivo_ansi"]["archivo"]
        datos = p.read_bytes()
        with self.assertRaises(UnicodeDecodeError):
            datos.decode("utf-8")
        self.assertIn("ó", datos.decode("cp1252"))

    def test_archivo_repetido_misma_huella(self):
        rep = ENTRADA / self.c["archivo_repetido"]["archivo"]
        orig = ENTRADA / "BANCO_UNO_FICTICIO_20261201.csv"
        self.assertEqual(hashlib.sha256(rep.read_bytes()).digest(), hashlib.sha256(orig.read_bytes()).digest())

    def test_archivo_bloqueado_existe(self):
        self.assertTrue((ENTRADA / self.c["archivo_bloqueado"]["archivo"]).exists())

    def test_pago_en_usd_sin_trm_vigente(self):
        c = self.c["usd_sin_trm"]
        fila, motivo = v.validar_fila("BANCO_DOS", campos(c["archivo"], c["id_transaccion"]))
        self.assertIsNone(motivo)  # la fila es válida: solo le falta la TRM
        self.assertEqual(fila["moneda"], "USD")
        self.assertIsNone(v.trm_vigente(fila["fecha"], v.leer_trm(RAIZ / "datos" / "trm_cache.csv")))


class TestFallasCaenDondeDebe(unittest.TestCase):
    """El oráculo resuelve cada caso como dice esperado/casos.csv."""

    @classmethod
    def setUpClass(cls):
        cfg = v.leer_config(RAIZ / "config.ejemplo.txt")
        cls.res = {e: v.esperado_escenario(e, cfg)[0] for e in ("limpio", "fallas")}

    def test_cada_caso(self):
        for c in casos():
            with self.subTest(caso=c["caso"]):
                res = self.res[c["escenario"]]
                tipo, _, valor = c["resultado_esperado"].partition(":")
                fila = next((r for r in res.conciliacion if r["archivo"] == c["archivo"]
                             and r["id_transaccion"] == c["id_transaccion"] and r["estado"] != "DUPLICADO"), None)
                if c["caso"] == "movimiento_duplicado":
                    dups = [r for r in res.conciliacion if r["id_transaccion"] == c["id_transaccion"]]
                    self.assertEqual([r["estado"] for r in dups][1:], ["DUPLICADO"])
                elif tipo == "estado":
                    self.assertEqual(fila["estado"], valor)
                elif tipo == "rechazo":
                    linea = str(linea_de(c["archivo"], c["id_transaccion"]))
                    rech = [r for r in res.rechazos if r["archivo"] == c["archivo"] and r["linea"] == linea]
                    self.assertEqual([r["motivo"] for r in rech], [valor])
                    self.assertIsNone(fila)  # rechazada: no aparece en la conciliación
                elif tipo == "cuarentena":
                    self.assertIn({"archivo": c["archivo"], "motivo": valor}, res.cuarentena)
                elif tipo == "repetido":
                    self.assertIn(c["archivo"], res.repetidos)
                elif tipo == "descripcion":
                    self.assertEqual(fila["descripcion"], valor)
                elif tipo == "trm":
                    self.assertEqual(fila["trm"], valor)
                    self.assertEqual(fila["estado"], "EXACTA")
                else:
                    self.fail(f"tipo desconocido {tipo}")


class TestLimitesConocidos(unittest.TestCase):
    def test_repetir_la_corrida_deja_solo_lo_nuevo(self):
        # README, «Limitaciones conocidas»: el bloqueado de «fallas» entra en la corrida siguiente y, con la misma
        # fecha de corte, esa salida de 29 filas reemplaza la de 483. Tampoco suma lo pagado en la primera.
        cfg = v.leer_config(RAIZ / "config.ejemplo.txt")
        entrada, cartera, trm = v.datos_repo()
        primera = v.esperado_escenario("fallas", cfg)[0]
        segunda = v.simular(entrada, cartera, trm, cfg, {h for h, _ in primera.procesados})
        self.assertEqual((len(primera.conciliacion), len(segunda.conciliacion)), (483, 29))
        self.assertEqual([a for _, a in segunda.procesados], ["BANCO_DOS_FICTICIO_20261204.csv"])
        junto = {(r["archivo"], r["linea"]): r["estado"] for r in v.esperado_escenario("limpio", cfg)[0].conciliacion}
        cambian = {(junto[(r["archivo"], r["linea"])], r["estado"]) for r in segunda.conciliacion} - {(e, e) for e in junto.values()}
        self.assertEqual(cambian, {("EXACTA", "PARCIAL")})


if __name__ == "__main__":
    unittest.main()
