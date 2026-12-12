"""Nada personal ni rutas de un perfil de Windows en los archivos del repo.

Las palabras prohibidas propias (nombres, correos) NO se escriben aquí: se pasan en la
variable de entorno LISTA_PROHIBIDA, separadas por «|». Sin la variable, solo corren
los patrones genéricos.
"""
import os
import re
import subprocess
import unittest
import zipfile
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
TEXTO = {".py", ".ps1", ".md", ".txt", ".csv", ".sql", ".ini", ".html", ".yml", ".json", ""}
GENERICOS = [
    r"[A-Za-z]:\\Users\\", r"[A-Za-z]:/Users/", r"G:\\Mi unidad", r"@gmail\.com", r"@hotmail\.", r"@outlook\.com",
    r"(?<![\w.,])3\d{2}[ -]?\d{3}[ -]?\d{4}(?![\w.,])",  # celular colombiano
]


def versionados() -> list[Path]:
    try:
        salida = subprocess.run(["git", "ls-files"], cwd=RAIZ, capture_output=True, text=True, check=True).stdout
        lista = [RAIZ / l for l in salida.splitlines() if l]
    except (OSError, subprocess.CalledProcessError):
        lista = [p for p in RAIZ.rglob("*") if p.is_file() and ".git" not in p.parts]
    return [p for p in lista if p.exists()]


def archivos() -> list[Path]:
    return [p for p in versionados() if p.suffix.lower() in TEXTO and p.name != "test_privacidad.py"]


class TestPrivacidad(unittest.TestCase):
    def leer(self, p: Path) -> str:
        datos = p.read_bytes()
        try:
            return datos.decode("utf-8-sig")
        except UnicodeDecodeError:
            return datos.decode("cp1252")

    def test_patrones_genericos(self):
        for p in archivos():
            texto = self.leer(p)
            for patron in GENERICOS:
                with self.subTest(archivo=p.name, patron=patron):
                    self.assertIsNone(re.search(patron, texto))

    def test_lista_prohibida(self):
        lista = [x.strip() for x in os.environ.get("LISTA_PROHIBIDA", "").split("|") if x.strip()]
        if not lista:
            self.skipTest("LISTA_PROHIBIDA no está definida")
        for p in archivos():
            texto = self.leer(p).lower()
            for palabra in lista:
                with self.subTest(archivo=p.name):
                    self.assertNotIn(palabra.lower(), texto)

    def test_metadatos_de_los_excel(self):
        """Excel guarda solo el nombre de la cuenta de Office y la carpeta: herramientas/limpiar_xlsx.ps1 los quita."""
        lista = [x.strip().lower() for x in os.environ.get("LISTA_PROHIBIDA", "").split("|") if x.strip()]
        for p in [x for x in versionados() if x.suffix.lower() == ".xlsx"]:
            with zipfile.ZipFile(p) as z:
                xml = "".join(z.read(n).decode("utf-8", "replace") for n in z.namelist()
                              if n.endswith((".xml", ".rels")))
            with self.subTest(archivo=p.name):
                self.assertNotIn("absPath", xml)
                for etiqueta in ("dc:creator", "cp:lastModifiedBy"):
                    m = re.search(f"<{etiqueta}>([^<]*)</{etiqueta}>", xml)
                    self.assertIn(m.group(1) if m else "", ("", "pad-conciliacion-recaudos"))
                for patron in GENERICOS:
                    self.assertIsNone(re.search(patron, xml))
                for palabra in lista:
                    self.assertNotIn(palabra, xml.lower())


if __name__ == "__main__":
    unittest.main()
