"""De punta a punta con el manuscrito inventado de `tests/datos/`."""
import csv
import datetime
import json
import os
import subprocess
import sys
import unittest
from unittest import mock

from tests.comun import DATOS, RAIZ, Caso, cc, hacer_pdf, con_pypdf, sembrar

MANUSCRITO = DATOS / "manuscrito.md"


class FechaFija(datetime.date):
    @classmethod
    def today(cls):
        return cls(2026, 1, 2)


class ConDatos(Caso):
    def setUp(self):
        super().setUp()
        sembrar(self.cache, json.loads((DATOS / "respuestas.json").read_text(encoding="utf-8")))
        self.salida = self.tmp / "salida"
        parche = mock.patch.object(cc, "date", FechaFija)
        parche.start()
        self.addCleanup(parche.stop)

    def cotejar(self, *extra, entrada=MANUSCRITO, modo="cotejar"):
        return self.correr(modo, entrada, "--sin-red", "--salida", self.salida, *extra)

    def filas(self, nombre):
        with open(str(self.salida / nombre), encoding="utf-8", newline="") as f:
            return list(csv.DictReader(f))


class Espanol(ConDatos):
    def test_reporte_esperado(self):
        codigo, _, err = self.cotejar()
        self.assertEqual(codigo, 1, err)
        self.assertEqual((self.salida / "COTEJO_CITAS_manuscrito_20260102.md").read_text(encoding="utf-8"),
                         (DATOS / "esperado_es.md").read_text(encoding="utf-8"))

    def test_cada_error_sembrado_da_su_aviso(self):
        self.cotejar()
        filas = self.filas("COTEJO_CITAS_manuscrito_20260102.csv")
        self.assertEqual(list(filas[0]), list(cc.COLS_COTEJO))
        por_item = {(f["capa"], f["item"], f["citas"]): f["resultado"] for f in filas}
        for clave, resultado in {
                ("A", "AURIGA-1", "1"): "OK", ("B", "14.2%", "1"): "OK", ("B", "HR 0.75", "1"): "OK",
                ("A", "NORTIA", "1"): "AVISO", ("B", "24 months", "1"): "OK", ("B", "12.4%", "1"): "AVISO",
                ("B", "18.9% + 11.0%", "1,2"): "AVISO", ("B", "128 mmHg", "2"): "OK",
                ("B", "87.3%", "4"): "OK-por-PDF", ("C", "87.3%", "4"): "OK", ("C", "30 days", "4"): "AVISO",
                ("A", "VELMAR", "3"): "OK", ("B", "OR 0.62", "5"): "SIN-DATOS"}.items():
            self.assertEqual(por_item.get(clave), resultado, clave)

    def test_tabla_de_referencias(self):
        codigo, out, _ = self.cotejar(modo="refs")
        self.assertEqual(codigo, 1, "la ref 3 está retractada")
        self.assertIn("RETRACTACIÓN O AVISO GRAVE en refs: 3", out)
        filas = self.filas("REFS_manuscrito_20260102.csv")
        self.assertEqual(list(filas[0]), list(cc.COLS_REFS))
        self.assertEqual([f["doi_origen"] for f in filas], ["impreso"] * 4 + ["crossref-titulo"])
        self.assertEqual(filas[2]["actualizaciones"], "**RETRACTION** 10.5555/cc.velmar.ret (retraction-watch)")
        self.assertEqual(filas[3]["metadatos"], "volumen: Crossref: 14")
        self.assertEqual(os.listdir(str(self.salida)), ["REFS_manuscrito_20260102.csv"])


class Ingles(ConDatos):
    def test_reporte_esperado(self):
        for argumentos in (("check", MANUSCRITO, "--lang", "en"), ("--lang", "en", "cotejar", MANUSCRITO)):
            codigo, out, err = self.correr(*argumentos, "--offline", "--out", self.salida)
            self.assertEqual(codigo, 1, err)
            self.assertIn("RETRACTION OR SERIOUS NOTICE in refs: 3", out)
            self.assertEqual((self.salida / "CITE_CHECK_manuscrito_20260102.md").read_text(encoding="utf-8"),
                             (DATOS / "esperado_en.md").read_text(encoding="utf-8"))

    def test_mismas_filas_que_en_espanol(self):
        self.cotejar()
        refs_es = self.filas("REFS_manuscrito_20260102.csv")
        self.cotejar("--lang", "en")
        refs_en = self.filas("REFS_manuscrito_20260102.csv")
        nombres, valores = cc.TEXTOS["en"]["columnas"], cc.TEXTOS["en"]["valores"]
        for es, en, columnas, traducibles in (
                (refs_es, refs_en, cc.COLS_REFS, {"actualizaciones", "metadatos"}),
                (self.filas("COTEJO_CITAS_manuscrito_20260102.csv"), self.filas("CITE_CHECK_manuscrito_20260102.csv"),
                 cc.COLS_COTEJO, {"detalle"})):
            self.assertEqual(list(en[0]), [nombres[c] for c in columnas])
            self.assertEqual(len(es), len(en))
            for a, b in zip(es, en):
                for c in set(columnas) - traducibles:
                    esperado = valores.get(a[c], a[c]) if c in cc.COLS_CON_VALOR else a[c]
                    self.assertEqual(b[nombres[c]], esperado, c)


class Opciones(ConDatos):
    def test_solo_avisos(self):
        self.cotejar("--only-warnings")
        filas = self.filas("COTEJO_CITAS_manuscrito_20260102.csv")
        self.assertEqual({f["resultado"] for f in filas}, {"AVISO"})

    def test_capas(self):
        self.cotejar("--layers", "a")
        self.assertEqual({f["capa"] for f in self.filas("COTEJO_CITAS_manuscrito_20260102.csv")}, {"A"})

    def test_tope_de_referencias_por_frase(self):
        self.cotejar("--max-refs-per-sentence", "1")
        fila, = [f for f in self.filas("COTEJO_CITAS_manuscrito_20260102.csv") if f["capa"] == "grupo"]
        self.assertEqual((fila["citas"], fila["resultado"]), ("1,2", "SIN-DATOS"))

    def test_ignorar_por_lista_y_por_archivo(self):
        lista = self.escribir("lista.txt", "VELMAR\n")
        self.cotejar("--ignore", "nortia", "--ignore-file", lista)
        siglas = {f["item"] for f in self.filas("COTEJO_CITAS_manuscrito_20260102.csv") if f["capa"] == "A"}
        self.assertEqual(siglas, {"AURIGA-1"})

    def test_bracket_es_corchete(self):
        self.cotejar("--style", "bracket")
        uno = self.filas("COTEJO_CITAS_manuscrito_20260102.csv")
        self.cotejar("--estilo", "corchete")
        self.assertEqual(uno, self.filas("COTEJO_CITAS_manuscrito_20260102.csv"))

    def test_capa_c_omitida_sin_pdf_ni_pmc(self):
        for f in (self.cache / "pmc").glob("*"):
            f.unlink()
        _, _, err = self.cotejar()
        self.assertIn("Capa C omitida", err)
        self.assertIn("Capa C omitida", (self.salida / "COTEJO_CITAS_manuscrito_20260102.md").read_text(encoding="utf-8"))
        self.assertNotIn("C", {f["capa"] for f in self.filas("COTEJO_CITAS_manuscrito_20260102.csv")})

    @con_pypdf
    def test_pdf_por_variable_de_entorno(self):
        carpeta = self.tmp / "pdfs"
        carpeta.mkdir()
        hacer_pdf(carpeta / "velmar.pdf", [["doi 10.5555/cc.velmar"]])
        os.environ["CITECHECK_PDFS"] = str(carpeta)
        self.cotejar()
        os.environ["CITECHECK_INDICE"] = str(self.escribir("i.csv", "doi,file\n10.5555/cc.auriga1,velmar.pdf\n"))
        detectado = self.filas("REFS_manuscrito_20260102.csv")
        self.cotejar()
        indice = self.filas("REFS_manuscrito_20260102.csv")
        self.assertEqual([(f["pdf_local"], f["pdf_origen"]) for f in detectado[:3]],
                         [("", ""), ("", ""), ("velmar.pdf", "detectado")])
        self.assertEqual([(f["pdf_local"], f["pdf_origen"]) for f in indice[:3]],
                         [("velmar.pdf", "indice"), ("", ""), ("", "")])


class Codigos(ConDatos):
    LIMPIO = ("In AURIGA-1 the outcome occurred in 14.2% [1].\n\n## References\n\n1. Quillfeather A. Zorvelin in "
              "invented disease: the AURIGA-1 trial. J Invent Trials. 2019;12:101-110. doi: 10.5555/cc.auriga1\n")

    def test_0_sin_avisos(self):
        self.assertEqual(self.cotejar(entrada=self.escribir("limpio.md", self.LIMPIO))[0], 0)

    def test_1_por_retractacion_aunque_no_haya_avisos(self):
        texto = ("Admissions were fewer in VELMAR [1].\n\n## References\n\n1. Fernhollow E. Quorine and admissions in "
                 "the VELMAR study. J Invent Trials. 2018;11:55-63. doi: 10.5555/cc.velmar\n")
        codigo, out, _ = self.cotejar(entrada=self.escribir("retractado.md", texto))
        self.assertEqual(codigo, 1)
        self.assertIn("0 AVISOS", out)

    def test_2_por_cualquier_error(self):
        limpio = self.escribir("limpio.md", self.LIMPIO)
        binario = self.tmp / "binario.txt"
        binario.write_bytes(b"\xff\xfe\x00\x81")
        for caso, argumentos in {
                "sin entrada": (self.tmp / "no-existe.md",), "carpeta como entrada": (self.tmp,),
                "sin referencias": (self.escribir("vacio.md", "Nothing here.\n"),),
                "PDF roto": (self.escribir("roto.pdf", "no es un PDF"),),
                "sin carpeta de PDF": (limpio, "--pdfs", self.tmp / "no-existe"),
                "sin lista": (limpio, "--ignorar-archivo", self.tmp / "no-existe.txt"),
                "lista ilegible": (limpio, "--unidades-archivo", binario),
                "salida imposible": (limpio, "--salida", limpio),
                "capa desconocida": (limpio, "--capas", "Z"), "opción desconocida": (limpio, "--nada"),
                "idioma desconocido": (limpio, "--lang", "xx")}.items():
            for idioma in ((), ("--lang", "en")) if caso != "idioma desconocido" else ((),):
                codigo, out, err = self.correr("cotejar", "--sin-red", *argumentos, *idioma)
                self.assertEqual(codigo, 2, caso)
                self.assertTrue(err.strip(), caso)
                self.assertNotIn("Traceback", err, caso)

    def test_2_sin_pypdf(self):
        carpeta = self.tmp / "pdfs"
        carpeta.mkdir()
        limpio = self.escribir("limpio.md", self.LIMPIO)
        with mock.patch.dict(sys.modules, {"pypdf": None}):
            for argumentos in ((self.escribir("a.pdf", "x"),), (limpio, "--pdfs", carpeta)):
                codigo, _, err = self.correr("cotejar", "--sin-red", *argumentos)
                self.assertEqual(codigo, 2)
                self.assertIn("pip install pypdf", err)
            self.assertEqual(self.cotejar(entrada=limpio)[0], 0, "un .md sin PDF no necesita pypdf")

    def test_2_por_un_fallo_inesperado(self):
        with mock.patch.object(cc, "preparar", side_effect=KeyError("x")):
            codigo, _, err = self.cotejar()
        self.assertEqual(codigo, 2)
        self.assertIn("KeyError", err)

    def test_como_programa(self):
        limpio = self.escribir("limpio.md", self.LIMPIO)
        for argumentos, esperado in (((str(limpio), "--salida", str(self.salida)), 0), ((str(self.tmp / "no.md"),), 2)):
            # se corre a través del paquete `tests` para que el candado de red valga también aquí
            r = subprocess.run([sys.executable, "-B", "-c",
                                "import tests, runpy, sys; sys.argv = sys.argv[1:]; "
                                "runpy.run_path(sys.argv[0], run_name='__main__')",
                                str(RAIZ / "cite_check.py"), "cotejar", "--sin-red", *argumentos],
                               cwd=str(RAIZ), stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            self.assertEqual(r.returncode, esperado, r.stderr.decode("utf-8", "replace"))


class Rastro(ConDatos):
    def test_solo_escribe_en_la_salida_y_en_el_cache(self):
        entrada = self.escribir("trabajo/manuscrito.md", MANUSCRITO.read_text(encoding="utf-8"))
        antes = {p for p in self.tmp.rglob("*") if self.cache not in p.parents}
        huella = entrada.read_bytes()
        self.cotejar(entrada=entrada)
        nuevos = {p for p in self.tmp.rglob("*") if self.cache not in p.parents} - antes
        self.assertEqual({p.parent for p in nuevos - {self.salida}}, {self.salida})
        self.assertEqual(entrada.read_bytes(), huella)

    def test_ningun_archivo_lleva_rutas_absolutas(self):
        for idioma in ("es", "en"):
            self.cotejar("--lang", idioma)
        for p in self.salida.iterdir():
            texto = p.read_text(encoding="utf-8")
            for ruta in (str(self.tmp), str(RAIZ)):
                self.assertNotIn(ruta, texto, p.name)


if __name__ == "__main__":
    unittest.main()
