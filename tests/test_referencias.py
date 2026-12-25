"""Corte de la sección de referencias y resolución del DOI."""
import unittest

from tests.comun import Caso, cc, registro, sembrar

LISTA = "1. Quillfeather A. One. 2019.\n2. Marrowdale B. Two. 2020.\n"


class Encabezado(Caso):
    def test_formas_aceptadas_en_los_dos_idiomas(self):
        plantillas = ("{}", "{}:", "5. {}", "# {}", "## {}", "###### {}", "**{}**", "**{}:**", "**{}**:",
                      "## **{}**", "## 5. {}", "## {} ##", "  {}  ")
        for palabra in ("References", "REFERENCES", "Referencias"):
            for plantilla in plantillas:
                encabezado = plantilla.format(palabra)
                cuerpo, refs, _ = cc.cortar_referencias("Body text [1].\n\n%s\n\n%s" % (encabezado, LISTA))
                self.assertEqual(cuerpo.strip(), "Body text [1].", encabezado)
                self.assertEqual(sorted(cc.entradas_referencias(refs)[0]), [1, 2], encabezado)

    def test_formas_rechazadas(self):
        for linea in ("####### References", "References to earlier work were sparse.", "#References",
                      "See the References", "## Reference values"):
            cuerpo, refs, _ = cc.cortar_referencias("Body.\n\n%s\n\nMore body.\n" % linea)
            self.assertEqual(refs, "", linea)

    def test_manda_el_ultimo_encabezado(self):
        texto = "## References\n\nA section about references.\n\n**References**\n\n" + LISTA
        cuerpo, refs, off = cc.cortar_referencias(texto)
        self.assertIn("A section about references.", cuerpo)
        self.assertEqual(len(cc.entradas_referencias(refs)[0]), 2)
        self.assertEqual(texto[off:], refs)

    def test_sin_encabezado_basta_una_lista_de_diez(self):
        lista = "".join("%d. Author%d A. Title. 2019.\n" % (i, i) for i in range(1, 11))
        self.assertEqual(len(cc.entradas_referencias(cc.cortar_referencias("Body.\n" + lista)[1])[0]), 10)
        self.assertEqual(cc.cortar_referencias("Body.\n" + LISTA)[1], "")


class Numeracion(Caso):
    def test_solo_corta_con_numeros_consecutivos(self):
        entradas, _ = cc.entradas_referencias("1. Ash A. Title. Vol\n12. 2019.\n2. Birch B. Other-\nwise. 2020.\n")
        self.assertEqual(sorted(entradas), [1, 2])
        self.assertIn("12. 2019.", entradas[1])
        self.assertIn("Otherwise", entradas[2])


    def test_la_ultima_no_se_traga_lo_que_sigue(self):
        for cola in ("\n\nFigure 1. Unpublished result.\n", "\n## Figure legends\n\nUnpublished result.\n",
                     "\n \nUnpublished result.\n"):
            entradas, _ = cc.entradas_referencias("1. Ash A. One. 2019.\n2. Birch B. Two. 2020;3:1-9." + cola)
            self.assertEqual(entradas[2], "Birch B. Two. 2020;3:1-9.", cola)

    def test_la_ultima_con_renglones_en_blanco_por_dentro(self):
        entradas, _ = cc.entradas_referencias("1. Ash A. One. 2019.\n2. Birch B. A long\n\ntitle. 2020.\n")
        self.assertEqual(entradas[2], "Birch B. A long title. 2020.")


class ResolverDoi(Caso):
    def resolver(self, texto, respuestas=None, **kw):
        sembrar(self.cache, respuestas or {})
        return self.callado(cc.resolver_referencias, {1: texto}, cc.Red(True), {}, **kw)[1]

    def test_impreso(self):
        r = self.resolver("Quillfeather A. Title. 2019. doi: 10.5555/abc.1.",
                          {"crossref": {"10.5555/abc.1": registro("10.5555/abc.1", "Title")}})
        self.assertEqual((r["doi"], r["doi_origen"], r["resuelve"]), ("10.5555/abc.1", "impreso", "sí"))

    def test_partido_por_kerning_solo_si_el_pdf_lo_enlaza(self):
        texto = "Quillfeather A. Title. 2019. doi: 10. 5555/abc.1"
        r = self.resolver(texto, doi_todos=["10.5555/abc.1"])
        self.assertEqual((r["doi"], r["doi_origen"]), ("10.5555/abc.1", "impreso-espacios"))
        r = self.resolver(texto, doi_todos=["10.5555/otro"])
        self.assertEqual((r["doi"], r["doi_origen"]), ("", "sin-doi"))

    def test_truncado_con_un_solo_enlace_posible(self):
        r = self.resolver("Quillfeather A. Title. 2019. doi: 10.5555/ab", doi_todos=["10.5555/abc.1", "10.5555/x"])
        self.assertEqual((r["doi"], r["doi_origen"]), ("10.5555/abc.1", "prefijo-enlace"))

    def test_truncado_desempata_por_autor_y_tolera_un_anio(self):
        respuestas = {"crossref": {"10.5555/ab.1": registro("10.5555/ab.1", "One", "Marrowdale", 2019),
                                   "10.5555/ab.2": registro("10.5555/ab.2", "Two", "Quillfeather", 2020)}}
        enlaces = ["10.5555/ab.1", "10.5555/ab.2"]
        r = self.resolver("Quillfeather A. Two. 2019. doi: 10.5555/ab", respuestas, doi_todos=enlaces)
        self.assertEqual((r["doi"], r["doi_origen"]), ("10.5555/ab.2", "prefijo-enlace"))
        r = self.resolver("Quillfeather A. Two. 2018. doi: 10.5555/ab", respuestas, doi_todos=enlaces)
        self.assertEqual((r["doi"], r["doi_origen"]), ("10.5555/ab", "impreso"))

    def test_busqueda_bibliografica_exige_autor_y_anio_exacto(self):
        for texto, encontrado in (("Quillfeather A. Title. 2019.", True), ("Quillfeather A. Title. 2020.", False),
                                  ("Marrowdale B. Title. 2019.", False)):
            r = self.resolver(texto, {"crossref_bib": {texto: registro("10.5555/abc.1", "Title")}})
            self.assertEqual(r["doi_origen"], "crossref-titulo" if encontrado else "sin-doi", texto)

    def test_registro_de_la_revista_no_cuenta_como_resuelto(self):
        texto = "Quillfeather A. Title. 2019. doi: 10.5555/rev"
        revista = {"DOI": "10.5555/rev", "type": "journal", "title": ["Journal of Invented Trials"]}
        r = self.resolver(texto, {"crossref": {"10.5555/rev": revista}})
        self.assertEqual(r["resuelve"], "no")
        r = self.resolver(texto, {"crossref_bib": {texto: registro("10.5555/rev.77", "Title")}})
        self.assertEqual((r["doi"], r["doi_origen"], r["resuelve"]), ("10.5555/rev.77", "crossref-titulo", "sí"))

    def test_sin_red_y_sin_cache(self):
        r = self.resolver("Quillfeather A. Title. 2019. doi: 10.5555/abc.1")
        self.assertEqual((r["resuelve"], r["tiene_resumen"]), ("sin-red", "no"))

    def test_marcadores_y_enlace_del_pdf(self):
        r = self.resolver("Quillfeather A. Title. 2019. [CrossRef] [PubMed]",
                          doi_enlace={1: ["10.5555/abc.1", "10.5555/abc.2"]}, pmid_enlace={1: "90000001"})
        self.assertEqual((r["doi"], r["doi_origen"], r["pmid_origen"]), ("10.5555/abc.1", "enlace-pdf", "enlace-pdf"))
        self.assertEqual(r["doi_secundarios"], "10.5555/abc.2")
        self.assertNotIn("CrossRef", r["texto_ref"])


class AlinearEnlaces(Caso):
    def test_por_marcadores(self):
        dois, pmids, avisos = cc.alinear_enlaces(
            {1: "A [CrossRef] [PubMed]", 2: "B", 3: "C [CrossRef] [CrossRef]"}, ["d1", "d2", "d3"], ["11"])
        self.assertEqual((dois, pmids, avisos), ({1: ["d1"], 3: ["d2", "d3"]}, {1: "11"}, []))

    def test_sin_marcadores_solo_si_las_cuentas_cuadran(self):
        self.assertEqual(cc.alinear_enlaces({1: "A", 2: "B"}, ["d1", "d2"], [])[0], {1: ["d1"], 2: ["d2"]})
        dois, _, avisos = cc.alinear_enlaces({1: "A", 2: "B"}, ["d1"], [])
        self.assertEqual((dois, len(avisos)), ({}, 1))


if __name__ == "__main__":
    unittest.main()
