"""Segunda opinión con la IA local (Ollama) sobre el repo, un ángulo a la vez.

Uso:  py -3.12 revision/revisar_ia_local.py [--modelo qwen38-64k:latest] [--angulo 1..5]

- Solo biblioteca estándar. Habla con Ollama en http://localhost:11434.
- Antes de empezar comprueba con `ollama ps` y `nvidia-smi` que la GPU esté libre; si no, sale sin hacer nada.
- Escribe revision/ia_local/<angulo>.md (esa carpeta va en .gitignore). Lo que diga otra IA es una
  segunda opinión: cada hallazgo se comprueba contra los datos antes de aceptarlo.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
SALIDA = REPO / "revision" / "ia_local"
URL = "http://localhost:11434/api/generate"
VRAM_LIBRE_MIN_MB = 12000   # lo que necesita un modelo de ~8B con 64k de contexto, con margen
MAX_CARACTERES = 120_000     # tope por pedido para no pasar el contexto del modelo

FORMATO = (
    "Responde SOLO con hallazgos, en español, uno por bloque, con este formato exacto:\n"
    "### <archivo>:<línea>\n- Qué pasa: <una o dos frases>\n- Cómo comprobarlo: <un paso concreto>\n\n"
    "Si no encuentras nada, responde exactamente: SIN HALLAZGOS. No inventes líneas ni archivos."
)

ANGULOS = {
    "1_logica": ("Errores de lógica y casos borde de la conciliación: tolerancias, TRM de fin de semana "
                 "(vigenciadesde <= fecha <= vigenciahasta), duplicados, redondeo a peso, pagos en varias partes.",
                 ["docs/reglas.md", "sql/conciliar.sql", "sql/sin_trm.sql", "sql/schema.ini", "verificar.py",
                  "flujo/DISENO_ACCIONES.md", "flujo/robin/*.txt"]),
    "2_privacidad": ("Seguridad y privacidad: rutas del perfil de Windows, cuentas, correos, teléfonos, claves, "
                     "datos personales o de empresas reales.",
                     ["README.md", "*.ps1", "herramientas/*.ps1", "*.py", "datos/*.py", "config.ejemplo.txt",
                      "config.fallas.txt", "flujo/robin/*.txt", "flujo/DISENO_ACCIONES.md", "docs/*.md"]),
    "3_cifras": ("Cifras del README contra los archivos de resultados: cada número del README debe salir de "
                 "resultados/ o de datos/trm_cache.csv. Señala cualquier cifra sin fuente o distinta.",
                 ["README.md", "resultados/*", "esperado/resumen_esperado.json", "datos/trm_cache.csv"]),
    "4_redaccion": ("Redacción del README: frases que suenan a IA, guiones largos, adjetivos vacíos "
                    "(potente, robusto, sin fisuras), emojis, promesas que el repo no cumple.",
                    ["README.md"]),
    "5_reproducir": ("¿Se reproduce desde cero? Pasos que faltan o están mal para instalar, pegar los subflujos, "
                     "configurar config.txt y correr lanzar.ps1 en otro PC.",
                     ["README.md", "flujo/DISENO_ACCIONES.md", "flujo/robin/*.txt", "lanzar.ps1",
                      "herramientas/preparar_demo.ps1", "config.ejemplo.txt"]),
}


def gpu_libre() -> tuple[bool, str]:
    """La GPU se usa para otras cosas: solo se sigue si Ollama no tiene modelos cargados y sobra VRAM."""
    try:
        ps = subprocess.run(["ollama", "ps"], capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired) as e:
        return False, f"no se pudo correr `ollama ps` ({e})"
    lineas = [l for l in ps.stdout.splitlines() if l.strip()]
    if ps.returncode != 0:
        return False, "`ollama ps` falló: ¿está corriendo Ollama?"
    if len(lineas) > 1:
        return False, "Ollama ya tiene un modelo cargado:\n" + "\n".join(lineas[1:])
    try:
        smi = subprocess.run(["nvidia-smi", "--query-gpu=memory.free,utilization.gpu",
                              "--format=csv,noheader,nounits"], capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired) as e:
        return False, f"no se pudo correr `nvidia-smi` ({e})"
    try:
        libre, uso = (int(x.strip()) for x in smi.stdout.splitlines()[0].split(","))
    except (ValueError, IndexError):
        return False, f"no se entendió la salida de nvidia-smi: {smi.stdout!r}"
    if libre < VRAM_LIBRE_MIN_MB or uso > 10:
        return False, f"la GPU está ocupada: {libre} MB libres, {uso} % de uso"
    return True, f"GPU libre: {libre} MB, {uso} % de uso"


def juntar(patrones: list[str]) -> str:
    partes = []
    for patron in patrones:
        for ruta in sorted(REPO.glob(patron)):
            if not ruta.is_file() or "ia_local" in ruta.parts:
                continue
            try:
                texto = ruta.read_text(encoding="utf-8-sig")
            except UnicodeDecodeError:
                continue
            numerado = "\n".join(f"{i:4d}| {l}" for i, l in enumerate(texto.splitlines(), 1))
            partes.append(f"===== {ruta.relative_to(REPO).as_posix()} =====\n{numerado}")
    todo = "\n\n".join(partes)
    if len(todo) > MAX_CARACTERES:
        todo = todo[:MAX_CARACTERES] + "\n[... recortado por tamaño ...]"
    return todo


def preguntar(modelo: str, prompt: str) -> str:
    cuerpo = json.dumps({"model": modelo, "prompt": prompt, "stream": False,
                         "options": {"temperature": 0.1, "num_ctx": 65536}}).encode("utf-8")
    req = urllib.request.Request(URL, data=cuerpo, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=1800) as r:
        return json.loads(r.read().decode("utf-8"))["response"]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--modelo", default="qwen38-64k:latest")
    ap.add_argument("--angulo", choices=sorted(ANGULOS), help="solo un ángulo (por defecto, los 5 en orden)")
    a = ap.parse_args()

    ok, detalle = gpu_libre()
    if not ok:
        print(f"REVISION IA LOCAL: no se corre: {detalle}. Libera la GPU y vuelve a intentar.")
        return 2
    print(f"REVISION IA LOCAL: {detalle}. Modelo {a.modelo}.")
    SALIDA.mkdir(parents=True, exist_ok=True)
    fallidos: list[str] = []
    for nombre in ([a.angulo] if a.angulo else sorted(ANGULOS)):
        tema, patrones = ANGULOS[nombre]
        prompt = (f"Revisa este repositorio (datos FICTICIOS) desde UN solo ángulo: {tema}\n\n{FORMATO}\n\n"
                  f"Archivos (cada línea lleva su número):\n\n{juntar(patrones)}")
        print(f"  ángulo {nombre}...", flush=True)
        try:
            respuesta = preguntar(a.modelo, prompt).strip()
            if not respuesta:   # respuesta vacía: se reintenta una vez
                print(f"  ángulo {nombre}: respuesta vacía, reintento...", flush=True)
                respuesta = preguntar(a.modelo, prompt).strip()
        except (urllib.error.URLError, TimeoutError, KeyError) as e:
            print(f"REVISION IA LOCAL: falló el ángulo {nombre}: {e}")
            return 1
        if not respuesta:
            respuesta = "ERROR: el modelo no respondió"
            fallidos.append(nombre)
        (SALIDA / f"{nombre}.md").write_text(
            f"# Ángulo {nombre} · modelo {a.modelo}\n\nSegunda opinión de la IA local: comprobar cada hallazgo.\n\n"
            f"{respuesta}\n", encoding="utf-8")
    if fallidos:
        print(f"REVISION IA LOCAL: ángulos fallidos (el modelo no respondió): {', '.join(fallidos)} · "
              f"{SALIDA.relative_to(REPO).as_posix()}/")
        return 1
    print(f"REVISION IA LOCAL: lista · {SALIDA.relative_to(REPO).as_posix()}/")
    return 0


if __name__ == "__main__":
    sys.exit(main())
