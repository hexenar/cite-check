"""Ayudas comunes: carpeta y entorno aislados, caché sembrado y PDF mínimos."""
import contextlib
import hashlib
import io
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

RAIZ = Path(__file__).resolve().parents[1]
DATOS = Path(__file__).resolve().parent / "datos"
sys.path.insert(0, str(RAIZ))

import cite_check as cc  # noqa: E402

try:
    import pypdf  # noqa: F401
    HAY_PYPDF = True
except ImportError:
    HAY_PYPDF = False
con_pypdf = unittest.skipUnless(HAY_PYPDF, "necesita pypdf")


class Caso(unittest.TestCase):
    """Cada prueba corre con su propio caché y sin las variables CITECHECK_* de quien la lanza."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="cite-check-"))
        self.addCleanup(shutil.rmtree, str(self.tmp), True)
        self.cache = self.tmp / "cache"
        entorno = {k: v for k, v in os.environ.items() if not k.startswith("CITECHECK_")}
        entorno["CITECHECK_CACHE"] = str(self.cache)
        parche = mock.patch.dict(os.environ, entorno, clear=True)
        parche.start()
        self.addCleanup(parche.stop)
        cc.IDIOMA = "es"
        self.addCleanup(setattr, cc, "IDIOMA", "es")

    def correr(self, *argv):
        """(código, stdout, stderr) de `main` en este mismo proceso."""
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                codigo = cc.main([str(a) for a in argv])
            except SystemExit as e:
                codigo = e.code
        return codigo, out.getvalue(), err.getvalue()

    def callado(self, funcion, *args, **kwargs):
        """Llama a la función sin ensuciar la salida; deja lo que escribió en `self.err`."""
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            r = funcion(*args, **kwargs)
        self.err = err.getvalue()
        return r

    def escribir(self, nombre, texto):
        p = self.tmp / nombre
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(texto, encoding="utf-8")
        return p


def sembrar(cache, respuestas):
    """Escribe respuestas inventadas en el caché, con las subcarpetas y formatos documentados."""
    def poner(sub, nombre, contenido):
        d = Path(cache) / sub
        d.mkdir(parents=True, exist_ok=True)
        (d / nombre).write_text(contenido, encoding="utf-8")

    def seguro(doi):
        return "".join(c if c.isascii() and (c.isalnum() or c in "._-") else "_" for c in doi)

    def huella(texto):
        return hashlib.md5(texto.encode("utf-8")).hexdigest()
    for doi, msg in respuestas.get("crossref", {}).items():
        poner("crossref", seguro(doi) + ".json", json.dumps(msg))
    for cita, item in respuestas.get("crossref_bib", {}).items():
        poner("crossref_bib", huella(cita) + ".json", json.dumps(item))
    for titulo, items in respuestas.get("crossref_err", {}).items():
        poner("crossref_err", huella("err|" + titulo) + ".json", json.dumps(items))
    for doi, r in respuestas.get("pubmed", {}).items():
        poner("pubmed", seguro(doi) + ".json", json.dumps(r))
    for doi, (pmcid, texto) in respuestas.get("pmc", {}).items():
        poner("pmc", seguro(doi) + ".txt", pmcid + "\n" + texto)


def registro(doi, titulo, familia="Quillfeather", anio=2019, **extra):
    """Registro de Crossref inventado, con lo mínimo que lee el programa."""
    msg = {"DOI": doi, "type": "journal-article", "title": [titulo],
           "author": [{"family": familia, "given": "A"}],
           "issued": {"date-parts": [[anio]]}, "container-title": ["Journal of Invented Trials"]}
    msg.update(extra)
    return msg


def hacer_pdf(ruta, paginas, enlaces=None, info=None):
    """PDF mínimo escrito a mano. `paginas` = [[línea, …], …]; `enlaces` = {página: [(uri, x, y), …]}."""
    enlaces, objetos = enlaces or {}, []

    def nuevo(cuerpo):
        objetos.append(cuerpo if isinstance(cuerpo, bytes) else cuerpo.encode("cp1252"))
        return len(objetos)

    def cadena(s):
        return "(%s)" % s.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    catalogo, arbol = nuevo(""), nuevo("")
    fuente = nuevo("<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>")
    hijos = []
    for i, lineas in enumerate(paginas):
        flujo = ("BT /F1 10 Tf 12 TL 40 780 Td " + " ".join(cadena(l) + " Tj T*" for l in lineas)
                 + " ET").encode("cp1252")
        contenido = nuevo(b"<< /Length %d >>\nstream\n" % len(flujo) + flujo + b"\nendstream")
        anotaciones = [nuevo("<< /Type /Annot /Subtype /Link /Rect [%d %d %d %d] /A << /S /URI /URI %s >> >>"
                             % (x, y, x + 50, y + 10, cadena(uri))) for uri, x, y in enlaces.get(i + 1, [])]
        hijos.append(nuevo("<< /Type /Page /Parent %d 0 R /MediaBox [0 0 600 800] /Contents %d 0 R "
                           "/Resources << /Font << /F1 %d 0 R >> >> /Annots [%s] >>"
                           % (arbol, contenido, fuente, " ".join("%d 0 R" % a for a in anotaciones))))
    objetos[catalogo - 1] = b"<< /Type /Catalog /Pages %d 0 R >>" % arbol
    objetos[arbol - 1] = ("<< /Type /Pages /Count %d /Kids [%s] >>"
                          % (len(hijos), " ".join("%d 0 R" % h for h in hijos))).encode()
    datos = nuevo("<< %s >>" % " ".join("/%s %s" % (k, cadena(v)) for k, v in (info or {}).items()))
    salida, posiciones = b"%PDF-1.4\n", []
    for n, cuerpo in enumerate(objetos, 1):
        posiciones.append(len(salida))
        salida += b"%d 0 obj\n" % n + cuerpo + b"\nendobj\n"
    inicio = len(salida)
    salida += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objetos) + 1)
    salida += b"".join(b"%010d 00000 n \n" % p for p in posiciones)
    salida += (b"trailer\n<< /Size %d /Root %d 0 R /Info %d 0 R >>\nstartxref\n%d\n%%%%EOF\n"
               % (len(objetos) + 1, catalogo, datos, inicio))
    Path(ruta).write_bytes(salida)
    return Path(ruta)
