"""Índice, detección del DOI en cada PDF y lectura de una entrada en PDF."""
import unicodedata
import unittest

from tests.comun import Caso, cc, con_pypdf, hacer_pdf, registro, sembrar


@con_pypdf
class Indice(Caso):
    def setUp(self):
        super().setUp()
        self.carpeta = self.tmp / "pdfs"
        self.carpeta.mkdir()

    def pdf(self, nombre, *args, **kw):
        return hacer_pdf(self.carpeta / nombre, *args, **kw)

    def mapa(self, indice=None):
        m = self.callado(cc.mapa_de_pdfs, str(self.carpeta), indice and str(indice))
        return {d: (p.name, origen) for d, (p, origen) in m.items()}

    def test_csv_con_archivo_o_file(self):
        self.pdf("a.pdf", [["x"]])
        for columna in ("archivo", "file", "Archivo"):
            indice = self.escribir("i.csv", "doi,%s\nhttps://doi.org/10.5555/ABC.1,a.pdf\n10.5555/no,falta.pdf\n" % columna)
            self.assertEqual(self.mapa(indice), {"10.5555/abc.1": ("a.pdf", "indice")})
            self.assertIn("1 filas sin archivo", self.err)

    def test_nombres_con_acento_en_las_dos_formas(self):
        self.pdf(unicodedata.normalize("NFD", "corazón.pdf"), [["x"]])
        indice = self.escribir("i.csv", "doi,archivo\n10.5555/abc.1,%s\n" % unicodedata.normalize("NFC", "corazón.pdf"))
        self.assertEqual(list(self.mapa(indice)), ["10.5555/abc.1"])

    def test_indice_ilegible_o_sin_columnas(self):
        with self.assertRaises(cc.ErrorDeUso):
            self.mapa(self.tmp / "no-existe.csv")
        with self.assertRaises(cc.ErrorDeUso):
            self.mapa(self.escribir("i.csv", "titulo,archivo\nx,a.pdf\n"))

    def test_indice_sin_carpeta_solo_avisa(self):
        self.assertEqual(self.callado(cc.mapa_de_pdfs, None, "i.csv"), {})
        self.assertIn("--pdfs", self.err)

    def test_detecta_en_la_primera_pagina(self):
        self.pdf("a.pdf", [["A title", "https://doi.org/10.5555/abc.1"], ["10.5555/otro"]])
        self.pdf("b.pdf", [["No identifier here"]])
        self.assertEqual(self.mapa(), {"10.5555/abc.1": ("a.pdf", "detectado")})
        self.assertIn("DOI detectado en 1 de 2 PDF", self.err)

    def test_dos_pdf_con_el_mismo_doi(self):
        self.pdf("b.pdf", [["doi 10.5555/abc.1"]])
        self.pdf("a.pdf", [["doi 10.5555/abc.1"]])
        self.assertEqual(self.mapa(), {"10.5555/abc.1": ("a.pdf", "detectado")})
        self.assertIn("dos PDF con el DOI 10.5555/abc.1: uso «a.pdf» y dejo fuera «b.pdf»", self.err)

    def test_pdf_roto_no_detiene_a_los_demas(self):
        (self.carpeta / "a.pdf").write_bytes(b"esto no es un PDF")
        self.pdf("b.pdf", [["doi 10.5555/abc.1"]])
        self.assertEqual(list(self.mapa()), ["10.5555/abc.1"])


@con_pypdf
class DoiPropio(Caso):
    PRIMERA = ["Comment on 10.5555/ajeno", "This article: 10.5555/propio"]

    def doi(self, *args, **kw):
        return cc.doi_propio_de(hacer_pdf(self.tmp / "x.pdf", *args, **kw))

    def test_sin_mas_senal_el_primero_impreso(self):
        self.assertEqual(self.doi([self.PRIMERA]), "10.5555/ajeno")

    def test_prefiere_el_que_confirman_los_metadatos(self):
        self.assertEqual(self.doi([self.PRIMERA], info={"Subject": "J Invent Trials, doi:10.5555/propio"}),
                         "10.5555/propio")

    def test_prefiere_el_enlazado_en_tres_paginas(self):
        paginas = [self.PRIMERA, ["two"], ["three"]]
        enlaces = {p: [("https://doi.org/10.5555/propio", 40, 20)] for p in (1, 2, 3)}
        self.assertEqual(self.doi(paginas, enlaces), "10.5555/propio")
        del enlaces[3]
        self.assertEqual(self.doi(paginas, enlaces), "10.5555/ajeno")

    def test_metadatos_aunque_la_pagina_no_lo_imprima(self):
        self.assertEqual(self.doi([["A title"]], info={"doi": "10.5555/propio"}), "10.5555/propio")

    def test_palabra_pegada_al_doi(self):
        self.assertEqual(self.doi([["10.5555/propioreceived"]], info={"doi": "10.5555/propio"}), "10.5555/propio")

    def test_direccion_con_numero_interno(self):
        self.assertEqual(self.doi([["https://example.org/doi/10.1093/revista/abc123/7654321"]]),
                         "10.1093/revista/abc123")


@con_pypdf
class EntradaPdf(Caso):
    def articulo(self, encabezado="References", cifrado=None):
        pie = "Journal of Invented Trials 10.5555/propio"
        paginas = [["Zorvelin was given in AURIGA-1 [1].", "Brimotase was given in NORTIA [2].", pie],
                   ["Admissions fell in VELMAR [1].", pie],
                   [encabezado, "1. Quillfeather A. The AURIGA-1 trial. 2019. [CrossRef]",
                    "2. Thistlewood C. The NORTIA study. 2020. [CrossRef]", pie]]
        enlaces = {p: [("https://doi.org/10.5555/propio", 40, 20)] for p in (1, 2, 3)}
        enlaces[3] += [("https://doi.org/10.5555/b", 300, 700), ("https://doi.org/10.5555/a", 300, 720)]
        ruta = hacer_pdf(self.tmp / "articulo.pdf", paginas, enlaces)
        if cifrado:
            import pypdf
            w = pypdf.PdfWriter(clone_from=str(ruta))
            w.encrypt(cifrado, algorithm="RC4-128")
            with open(str(ruta), "wb") as f:
                w.write(f)
        return ruta

    def test_quita_el_pie_repetido_y_da_la_pagina(self):
        texto, bloques = cc.leer_entrada(self.articulo())
        self.assertNotIn("10.5555/propio", texto)
        self.assertEqual(cc.pagina_de(bloques, texto.index("VELMAR")), 2)

    def test_enlaces_en_orden_de_lectura_sin_el_propio(self):
        self.assertEqual(cc.enlaces_pdf(self.articulo(), 3),
                         (["10.5555/a", "10.5555/b"], [], "10.5555/propio", ["10.5555/a", "10.5555/b"]))

    def test_de_punta_a_punta(self):
        sembrar(self.cache, {"crossref": {
            "10.5555/a": registro("10.5555/a", "The AURIGA-1 trial"),
            "10.5555/b": registro("10.5555/b", "The NORTIA study", "Thistlewood", 2020)}})
        codigo, _, err = self.correr("cotejar", self.articulo(), "--sin-red", "--salida", self.tmp / "s")
        self.assertEqual(codigo, 1, err)
        reporte = next((self.tmp / "s").glob("*.md")).read_text(encoding="utf-8")
        self.assertIn("**pág. 2 · capa A · `VELMAR`**", reporte)
        self.assertNotIn("línea", reporte)

    def test_cifrado_sale_con_2(self):
        codigo, _, err = self.correr("refs", self.articulo(cifrado="secreto"), "--sin-red", "--salida", self.tmp / "s")
        self.assertEqual(codigo, 2)
        self.assertIn("no es legible", err)


if __name__ == "__main__":
    unittest.main()
