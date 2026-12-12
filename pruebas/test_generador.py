"""El generador es determinista y lo que está en el repo es lo que genera la semilla 2026."""
import hashlib
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent


def huellas(carpeta: Path) -> dict[str, str]:
    return {p.relative_to(carpeta).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(carpeta.rglob("*")) if p.is_file()}


class TestGenerador(unittest.TestCase):
    def test_semilla_2026_reproduce_lo_versionado(self):
        with tempfile.TemporaryDirectory() as tmp:
            copia = Path(tmp) / "repo"
            (copia / "datos").mkdir(parents=True)
            shutil.copy(RAIZ / "datos" / "generar.py", copia / "datos")
            shutil.copy(RAIZ / "datos" / "trm_cache.csv", copia / "datos")
            shutil.copy(RAIZ / "config.ejemplo.txt", copia)
            subprocess.run([sys.executable, str(copia / "datos" / "generar.py"), "--semilla", "2026"],
                           check=True, capture_output=True)
            self.assertEqual(huellas(copia / "datos" / "ejemplo"), huellas(RAIZ / "datos" / "ejemplo"))
            self.assertEqual(huellas(copia / "esperado"), huellas(RAIZ / "esperado"))

    def test_todo_marcado_ficticio(self):
        entrada = RAIZ / "datos" / "ejemplo" / "entrada"
        for p in entrada.glob("*.csv"):
            self.assertIn("FICTICIO", p.name)
            if p.stat().st_size:
                texto = p.read_bytes().decode("cp1252" if "TRES" in p.name else "utf-8-sig")
                filas = [l for l in texto.splitlines()[1:] if l.strip()]
                self.assertTrue(all(l.endswith("FICTICIO") for l in filas), p.name)
        cartera = (RAIZ / "datos" / "ejemplo" / "cartera" / "cartera_abierta.csv").read_text(encoding="utf-8-sig")
        filas = cartera.splitlines()[1:]
        self.assertEqual(len(filas), 400)
        self.assertTrue(all(l.endswith(";FICTICIO") and "(ficticia)" in l for l in filas))

    def test_fechas_fijas_de_la_semana_del_caso(self):
        esperada = (RAIZ / "esperado" / "conciliacion_esperada.csv").read_text(encoding="utf-8-sig")
        fechas = {l.split(";")[3] for l in esperada.splitlines()[1:]}
        self.assertEqual(fechas, {"30/11/2026", "01/12/2026", "02/12/2026", "03/12/2026", "04/12/2026"})


if __name__ == "__main__":
    unittest.main()
