"""El script de la segunda opinión (revision/revisar_ia_local.py) le pasa a la IA local archivos que existen.

Solo se carga el módulo para leer sus patrones: no llama a Ollama ni a la red.
"""
import importlib.util
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent


def cargar():
    spec = importlib.util.spec_from_file_location("revisar_ia_local", RAIZ / "revision" / "revisar_ia_local.py")
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


class TestRevision(unittest.TestCase):
    def test_cada_patron_encuentra_archivos(self):
        for angulo, (_, patrones) in cargar().ANGULOS.items():
            for patron in patrones:
                with self.subTest(angulo=angulo, patron=patron):
                    self.assertTrue(list(RAIZ.glob(patron)), f"{patron} no encuentra ningún archivo")

    def test_lee_los_subflujos_y_las_dos_consultas(self):
        patrones = {p for _, ps in cargar().ANGULOS.values() for p in ps}
        self.assertIn("flujo/robin/*.txt", patrones)
        self.assertIn("sql/sin_trm.sql", patrones)


if __name__ == "__main__":
    unittest.main()
