"""La tabla de textos: las mismas claves y los mismos huecos en cada idioma."""
import re
import string
import unittest

from tests.comun import RAIZ, Caso, cc


def huecos(texto):
    return sorted(campo for _, campo, _, _ in string.Formatter().parse(texto) if campo is not None)


class Tabla(Caso):
    def test_mismas_claves_en_cada_idioma(self):
        es = cc.TEXTOS["es"]
        for idioma, tabla in cc.TEXTOS.items():
            self.assertEqual(set(tabla), set(es), idioma)
            for clave in ("columnas", "valores"):
                self.assertEqual(set(tabla[clave]), set(es[clave]), (idioma, clave))

    def test_mismos_huecos_en_cada_texto(self):
        es = cc.TEXTOS["es"]
        for idioma, tabla in cc.TEXTOS.items():
            for clave, texto in tabla.items():
                if isinstance(texto, str):
                    self.assertEqual(huecos(texto), huecos(es[clave]), (idioma, clave))

    def test_el_codigo_usa_todas_las_claves_y_ninguna_mas(self):
        codigo = (RAIZ / "cite_check.py").read_text(encoding="utf-8").split('IDIOMA = "es"', 1)[1]
        sueltas = set(re.findall(r'"([a-zA-Z_]+)"', codigo))
        pedidas = set(re.findall(r'\b(?:tr|nota)\("([a-zA-Z_]+)"', codigo))
        claves = set(cc.TEXTOS["es"])
        self.assertEqual(pedidas - claves - {"r_capa_"}, set())
        self.assertEqual({c for c in claves - sueltas if not c.startswith("r_capa_")}, set())

    def test_no_hay_dos_valores_con_la_misma_traduccion(self):
        for tabla in cc.TEXTOS.values():
            self.assertEqual(len(set(tabla["valores"].values())), len(tabla["valores"]))
            for columnas in (cc.COLS_REFS, cc.COLS_COTEJO):
                self.assertEqual(len({tabla["columnas"][c] for c in columnas}), len(columnas))

    def test_ayuda_en_cada_idioma(self):
        for idioma, palabra in (("es", "manuscrito"), ("en", "manuscript")):
            for argumentos in (("--lang", idioma, "--help"), ("cotejar", "--lang", idioma, "--help"),
                               ("refs", "--help", "--lang", idioma)):
                codigo, out, _ = self.correr(*argumentos)
                self.assertEqual(codigo, 0)
            self.assertIn(palabra, self.correr("--lang", idioma, "--help")[1])


if __name__ == "__main__":
    unittest.main()
