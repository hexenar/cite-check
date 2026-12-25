"""Candado de publicación: nada privado en lo que se va a subir."""
import subprocess
import unittest

from tests.comun import RAIZ

# Partidas para que este archivo no dispare su propio candado.
PROHIBIDAS = ["/Us" + "ers/", "CIR" + "CEVS", "CAS" + "CADE", "BIBLIOTECA-" + "EVIDENCIA", "Larr" + "onde",
              "Sab" + "ouret"]


def archivos():
    """Los que git subiría: seguidos o nuevos, sin los ignorados."""
    r = subprocess.run(["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"], cwd=str(RAIZ),
                       stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    if r.returncode:                               # copia sin historial, p. ej. el zip de GitHub
        return [p for p in RAIZ.rglob("*") if p.is_file() and "__pycache__" not in p.parts]
    nombres = {n for n in r.stdout.decode("utf-8").split("\0") if n}
    return [RAIZ / n for n in sorted(nombres) if (RAIZ / n).is_file()]


class Candado(unittest.TestCase):
    def test_sin_rastros_privados(self):
        revisados = archivos()
        self.assertIn(RAIZ / "cite_check.py", revisados)
        for p in revisados:
            contenido = str(p.relative_to(RAIZ)) + "\n" + p.read_bytes().decode("utf-8", errors="ignore")
            for palabra in PROHIBIDAS:
                self.assertNotIn(palabra, contenido, "%s lleva «%s»" % (p.name, palabra))


if __name__ == "__main__":
    unittest.main()
