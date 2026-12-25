"""Retractaciones y correcciones, y referencia impresa contra Crossref."""
import unittest

from tests.comun import Caso, cc, registro, sembrar

TITULO = "Zorvelin in invented disease: a randomised trial"


class Actualizaciones(Caso):
    def de(self, msg, sueltas=()):
        sembrar(self.cache, {"crossref_err": {TITULO: list(sueltas)}})
        return cc.actualizaciones_de(msg, cc.Red(True))

    def test_campo_updated_by_sin_repetir(self):
        aviso = {"DOI": "10.5555/a.ret", "type": "Retraction", "source": "publisher"}
        self.assertEqual(self.de(registro("10.5555/a", TITULO, **{"updated-by": [aviso, aviso]})),
                         [("retraction", "10.5555/a.ret", "publisher")])

    def test_titulo_marcado_como_retractado(self):
        self.assertEqual(self.de(registro("10.5555/a", "RETRACTED: Short title")), [("retraction", "", "título")])

    def test_avisos_sueltos_por_titulo(self):
        sueltas = [{"DOI": "10.5555/fe", "title": ["Correction to: " + TITULO]},
                   {"DOI": "10.5555/ret", "title": ["Retraction note: " + TITULO]},
                   {"DOI": "10.5555/a", "title": ["Erratum: " + TITULO]},
                   {"DOI": "10.5555/x", "title": ["Correction to: Systematic review of zorvelin in invented disease"]},
                   {"DOI": "10.5555/y", "title": [TITULO]}]
        self.assertEqual(self.de(registro("10.5555/a", TITULO), sueltas),
                         [("correction", "10.5555/fe", "búsqueda-título"),
                          ("retraction", "10.5555/ret", "búsqueda-título")])


class Metadatos(Caso):
    IMPRESA = "Quillfeather A, Marrowdale B. Zorvelin. J Invent Trials. 2019;12:101-110."

    def de(self, impresa=None, **cambios):
        datos = dict(volume="12", page="101-110")
        datos.update(cambios)
        return [(g, c) for g, c, _ in cc.comparar_metadatos(registro("10.5555/a", TITULO, **datos),
                                                            impresa or self.IMPRESA)]

    def test_todo_cuadra(self):
        self.assertEqual(self.de(), [])

    def test_volumen_y_pagina(self):
        self.assertEqual(self.de(volume="21"), [("AVISO", "volumen")])
        self.assertEqual(self.de(page="201-210"), [("AVISO", "primera_pagina")])
        self.assertEqual(self.de(page="", **{"article-number": "e77"}), [("AVISO", "primera_pagina")])

    def test_numero_partido_por_el_pdf(self):
        self.assertEqual(self.de("Quillfeather A. Zorvelin. 2019;1 2:1 01-110."), [])

    def test_anio_vecino_es_leve(self):
        self.assertEqual(self.de(issued={"date-parts": [[2020]]}), [("leve", "año")])
        self.assertEqual(self.de(issued={"date-parts": [[2015]]}), [("AVISO", "año")])

    def test_autor(self):
        self.assertEqual(self.de(author=[{"family": "Ormsby"}]), [("AVISO", "primer_autor")])
        self.assertEqual(self.de(author=[{"family": "Ormsby"}, {"family": "Marrowdale"}]), [])
        self.assertEqual(self.de(author=[{"name": "AURIGA Investigators"}]), [("leve", "primer_autor")])
        self.assertEqual(self.de("Løvgård K. Zorvelin. 2019;12:101.", author=[{"family": "Lovgard"}]), [])


if __name__ == "__main__":
    unittest.main()
