"""Qué se manda a la red y cómo se guarda. Las respuestas se inventan aquí; nada sale."""
import io
import json
import os
import unittest
import urllib.error
from unittest import mock

import tests
from tests.comun import Caso, cc

JATS = """<?xml version="1.0"?><pmc-articleset><article><front><abstract><p>Short abstract.</p></abstract></front>
<body><p>Adherence reached 87.3%.</p></body><back><ref-list><ref>Vol 999</ref></ref-list></back></article></pmc-articleset>"""
PUBMED = ("<ArticleTitle>The <i>AURIGA-1</i> trial</ArticleTitle><AbstractText Label=\"RESULTS\">It was 14.2%."
          "</AbstractText>")

IDS = ('<PubmedData><ArticleIdList><ArticleId IdType="pubmed">90000001</ArticleId>%s</ArticleIdList><ReferenceList>'
       '<Reference><ArticleIdList><ArticleId IdType="pubmed">7</ArticleId><ArticleId IdType="pmc">%s</ArticleId>'
       '</ArticleIdList></Reference></ReferenceList></PubmedData>')


class ConRespuestas(Caso):
    def red(self, *respuestas):
        """Red cuyo `urlopen` devuelve las respuestas en orden; anota cada petición en `self.pedidos`."""
        self.pedidos, cola = [], list(respuestas)

        def urlopen(req, timeout=None):
            self.pedidos.append(req)
            r = cola.pop(0)
            if isinstance(r, Exception):
                raise r
            return io.BytesIO((r if isinstance(r, str) else json.dumps(r)).encode("utf-8"))
        for objetivo, nuevo in (("urllib.request.urlopen", urlopen), ("time.sleep", lambda s: None)):
            parche = mock.patch(objetivo, nuevo)
            parche.start()
            self.addCleanup(parche.stop)
        return cc.Red(False)

    def urls(self):
        return [p.full_url for p in self.pedidos]


class Candado(Caso):
    def test_una_llamada_accidental_no_pasa_en_silencio(self):
        with self.assertRaises(tests.RedProhibida):
            cc.Red(False).crossref("10.5555/abc")


class Identificacion(ConRespuestas):
    def test_sin_correo_por_defecto(self):
        red = self.red({"message": {"DOI": "10.5555/a"}}, {"esearchresult": {"idlist": ["9"]}}, PUBMED)
        red.crossref("10.5555/a")
        red.pubmed("10.5555/a")
        for p in self.pedidos:
            self.assertEqual(p.get_header("User-agent"),
                             "cite-check/%s (+https://github.com/hexenar/cite-check)" % cc.VERSION)
            self.assertNotIn("mailto", p.get_header("User-agent"))
        for url in self.urls()[1:]:
            self.assertIn("tool=cite-check", url)
            self.assertNotIn("email", url)

    def test_correo_solo_si_se_configura(self):
        os.environ["CITECHECK_CORREO"] = "yo@example.org"
        red = self.red({"esearchresult": {"idlist": []}})
        red.pubmed("10.5555/a")
        self.assertTrue(self.pedidos[0].get_header("User-agent").endswith("; mailto:yo@example.org)"))
        self.assertIn("&tool=cite-check&email=yo%40example.org", self.urls()[0])


class Cache(ConRespuestas):
    def test_la_segunda_vez_no_pregunta(self):
        red = self.red({"message": {"DOI": "10.5555/a(1)"}})
        self.assertEqual(red.crossref("10.5555/a(1)"), {"DOI": "10.5555/a(1)"})
        self.assertEqual(cc.Red(True).crossref("10.5555/a(1)"), {"DOI": "10.5555/a(1)"})
        self.assertTrue((self.cache / "crossref" / "10.5555_a_1_.json").is_file())
        self.assertEqual(len(self.pedidos), 1)

    def test_404_se_recuerda_y_un_fallo_no(self):
        no_existe = urllib.error.HTTPError("u", 404, "no", {}, None)
        red = self.red(no_existe, OSError(), OSError(), OSError())
        self.assertEqual(red.crossref("10.5555/no"), "404")
        self.assertEqual(cc.Red(True).crossref("10.5555/no"), "404")
        self.assertIsNone(self.callado(red.crossref, "10.5555/caido"))
        self.assertIn("red sin respuesta (OSError)", self.err)
        self.assertFalse((self.cache / "crossref" / "10.5555_caido.json").exists())

    def test_se_lee_la_variable_en_cada_corrida(self):
        os.environ["CITECHECK_CACHE"] = str(self.tmp / "otro")
        self.assertEqual(cc.carpeta_cache(), self.tmp / "otro")
        del os.environ["CITECHECK_CACHE"]
        self.assertTrue(str(cc.carpeta_cache()).endswith(os.path.join(".cache", "cite-check")))

    def test_sin_red_no_pregunta(self):
        red = cc.Red(True)
        self.assertEqual((red.crossref("10.5555/a"), red.crossref_bibliografico("x"), red.crossref_correcciones("x"),
                          red.pubmed("10.5555/a"), red.texto_libre_pmc("10.5555/a")), (None, None, [], ("", ""), ("", "")))
        self.assertEqual(red.llamadas, 0)


class Lectores(ConRespuestas):
    def test_resumen_de_pubmed(self):
        red = self.red({"esearchresult": {"idlist": ["90000001"]}}, PUBMED)
        self.assertEqual(red.pubmed("10.5555/a"), ("90000001", "The AURIGA-1 trial RESULTS: It was 14.2%."))

    def test_un_fallo_de_pubmed_no_se_guarda_como_sin_resumen(self):
        caido = [OSError(), OSError(), OSError()]
        red = self.red(*(caido + [{"esearchresult": {"idlist": ["90000001"]}}] + caido
                         + [{"esearchresult": {"idlist": ["90000001"]}}, PUBMED]))
        self.assertEqual(self.callado(red.pubmed, "10.5555/a"), ("", ""))               # falla la búsqueda
        self.assertEqual(self.callado(red.pubmed, "10.5555/a"), ("90000001", ""))       # falla el resumen
        self.assertIn("14.2%", red.pubmed("10.5555/a")[1])

    def test_entidades_de_html_en_el_resumen(self):
        red = self.red("<AbstractText>It was 14.2&#x2009;% (P&lt;0.05).</AbstractText>")
        texto = red.pubmed("10.5555/a", "90000001")[1]
        self.assertTrue(cc.buscar_cifra(cc.normalizar_texto(texto), "14.2", "porcentaje", "%"), texto)

    def test_pmid_dado_se_salta_la_busqueda(self):
        red = self.red(PUBMED)
        self.assertEqual(red.pubmed("10.5555/a", "90000001")[0], "90000001")
        self.assertIn("efetch", self.urls()[0])

    def test_texto_de_pmc_sin_bibliografia(self):
        red = self.red({"records": [{"pmcid": "PMC9000001"}]}, JATS)
        pmcid, texto = red.texto_libre_pmc("10.5555/a")
        self.assertEqual((pmcid, texto), ("PMC9000001", "Short abstract. Adherence reached 87.3%."))
        self.assertNotIn("999", texto)
        for url in self.urls():
            self.assertIn("tool=cite-check", url)
        self.assertEqual(cc.Red(True).texto_libre_pmc("10.5555/a"), (pmcid, texto))

    def test_el_pmcid_sale_de_pubmed_sin_convertidor(self):
        red = self.red(PUBMED + IDS % ('<ArticleId IdType="pmc">PMC9000001</ArticleId>', "PMC7"), JATS)
        red.pubmed("10.5555/a", "90000001")
        self.assertEqual(red.texto_libre_pmc("10.5555/a", "90000001")[0], "PMC9000001")
        self.assertEqual(len(self.pedidos), 2)
        self.assertNotIn("idconv", " ".join(self.urls()))

    def test_sin_pmcid_propio_no_toma_el_de_la_bibliografia(self):
        red = self.red(PUBMED + IDS % ("", "PMC7"))
        red.pubmed("", "90000001")
        self.assertEqual(red.texto_libre_pmc("", "90000001"), ("", ""))
        self.assertEqual(len(self.pedidos), 1)

    def test_el_convertidor_queda_para_lo_que_pubmed_no_resuelve(self):
        self.assertIsNone(cc.pmcid_de_pubmed(IDS % ("", "PMC7"), "123"))     # la lista es de otro artículo
        limite = urllib.error.HTTPError("u", 429, "no", {}, None)
        red = self.red({"esearchresult": {"idlist": []}}, limite, limite, {"records": [{"pmcid": "PMC9000001"}]}, JATS)
        red.pubmed("10.5555/a")
        self.assertEqual(red.texto_libre_pmc("10.5555/a")[0], "PMC9000001")  # dos 429 y a la tercera responde

    def test_un_cache_de_la_version_anterior_sigue_sirviendo(self):
        red = self.red({"records": [{"pmcid": "PMC9000001"}]}, JATS)
        red._guardar("pubmed", "10.5555_a", {"pmid": "90000001", "texto": "x"})
        self.assertEqual(red.texto_libre_pmc("10.5555/a")[0], "PMC9000001")

    def test_pmc_que_solo_da_el_resumen_no_cuenta(self):
        red = self.red({"records": [{"pmcid": "PMC9000001"}]}, JATS.replace("body>", "nota>"))
        self.assertEqual(red.texto_libre_pmc("10.5555/a"), ("", ""))

    def test_busqueda_bibliografica(self):
        red = self.red({"message": {"items": [{"DOI": "10.5555/a"}]}}, {"message": {"items": []}})
        self.assertEqual(red.crossref_bibliografico("Quillfeather A. 2019"), {"DOI": "10.5555/a"})
        self.assertIsNone(red.crossref_bibliografico("Otra"))
        self.assertIsNone(cc.Red(True).crossref_bibliografico("Otra"))


if __name__ == "__main__":
    unittest.main()
