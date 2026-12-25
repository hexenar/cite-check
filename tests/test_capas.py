"""Las tres capas, con referencias inventadas ya resueltas."""
import unittest

from tests.comun import Caso, cc, con_pypdf, hacer_pdf

BASE = {"n_frase": 1, "pagina": 1, "frase": "", "citas": "", "heredada": "no", "fiabilidad": "normal"}


def ref(n, titulo="", resumen="", **extra):
    r = {"n": n, "doi": "10.5555/r%d" % n, "titulo_full": titulo, "resumen": resumen, "ruta_pdf": None,
         "texto_libre": "", "texto_pmc": ""}
    r.update(extra)
    return r


def ver(filas):
    return [(f["item"], f["n_ref"], f["resultado"]) for f in filas]


class CapaA(Caso):
    def test_ok_aviso_y_sin_datos(self):
        refs = {1: ref(1, "The AURIGA 1 trial"), 2: ref(2, "Another study"), 3: ref(3)}
        self.assertEqual(ver(cc.capa_a(BASE, "In AURIGA-1 [1,2]", [1, 2], refs)), [("AURIGA-1", "1", "OK")])
        self.assertEqual(ver(cc.capa_a(BASE, "In NORTIA [1,2]", [1, 2], refs)), [("NORTIA", "1;2", "AVISO")])
        self.assertEqual(ver(cc.capa_a(BASE, "In NORTIA [3]", [3], refs)), [("NORTIA", "3", "SIN-DATOS")])


class CapaB(Caso):
    def test_ok_aviso_y_sin_datos(self):
        refs = {1: ref(1, resumen="It occurred in 14.2 percent and 18.9 percent."), 2: ref(2)}
        self.assertEqual(ver(cc.capa_b(BASE, "It was 14.2% [1]", [1], refs)), [("14.2%", "1", "OK")])
        filas = cc.capa_b(BASE, "It was 12.4% [1]", [1], refs)
        self.assertEqual(ver(filas), [("12.4%", "1", "AVISO")])
        self.assertEqual(filas[0]["alternativas"], "14.2; 18.9")
        self.assertEqual(ver(cc.capa_b(BASE, "It was 12.4% [2]", [2], refs)), [("12.4%", "2", "SIN-DATOS")])

    def test_par_mixto(self):
        refs = {1: ref(1, resumen="Events: 14.2% versus 18.9%."), 2: ref(2, resumen="Events fell from 16.3 to 11.0%.")}
        filas = cc.capa_b(BASE, "Rates fell from 18.9% to 11.0% [1,2]", [1, 2], refs)
        self.assertEqual(ver(filas), [("18.9%", "1", "OK"), ("11.0%", "2", "OK"), ("18.9% + 11.0%", "1;2", "AVISO")])
        self.assertEqual(filas[-1]["clase"], "par-mixto")
        self.assertEqual(filas[-1]["alternativas"], "16.3%; 11.0%")

    def test_sin_par_mixto_si_una_ref_las_tiene_todas(self):
        refs = {1: ref(1, resumen="From 18.9% to 11.0%."), 2: ref(2, resumen="It was 11.0%.")}
        filas = cc.capa_b(BASE, "Rates fell from 18.9% to 11.0% [1,2]", [1, 2], refs)
        self.assertNotIn("AVISO", [f["resultado"] for f in filas])


class CapaC(Caso):
    FRASE = "Adherence reached 87.3% with tessaline [1]"

    def con_pmc(self, texto):
        return {1: ref(1, texto_libre="PMC9000001", texto_pmc=texto)}

    def test_ok_con_contexto(self):
        fila, = cc.capa_c(BASE, self.FRASE, [1], self.con_pmc("Adherence was 87.3% at the end."))
        self.assertEqual(fila["resultado"], "OK")
        self.assertEqual(fila["detalle"], "texto de PMC9000001 (ref 1), junto a «adherence»")

    def test_ok_lejos_sin_contexto(self):
        fila, = cc.capa_c(BASE, self.FRASE, [1], self.con_pmc("Adherence. " + "x " * 400 + "Humidity was 87.3%."))
        self.assertEqual(fila["resultado"], "OK-lejos")

    def test_aviso_y_sin_datos(self):
        fila, = cc.capa_c(BASE, self.FRASE, [1], self.con_pmc("Adherence was 78.3% at the end."))
        self.assertEqual((fila["resultado"], fila["alternativas"]), ("AVISO", "78.3"))
        fila, = cc.capa_c(BASE, self.FRASE, [1], {1: ref(1)})
        self.assertEqual((fila["resultado"], fila["detalle"]),
                         ("SIN-DATOS", "ninguna ref del grupo tiene PDF local ni texto libre en PMC"))

    @con_pypdf
    def test_pdf_local_dice_la_pagina(self):
        pdf = hacer_pdf(self.tmp / "a.pdf", [["Title page"], ["Adherence was 87.3% at the end."]])
        fila, = cc.capa_c(BASE, self.FRASE, [1], {1: ref(1, ruta_pdf=pdf)})
        self.assertEqual(fila["detalle"], "pág. 2 del PDF de la ref 1, junto a «adherence»")
        self.assertEqual(len(list((self.cache / "pdf").glob("*.txt"))), 1)

    def test_desmiente_el_aviso_de_la_capa_b(self):
        refs = self.con_pmc("Adherence was 87.3% at the end.")
        refs[1]["resumen"] = "Adherence was high."
        filas = cc.retirar_desmentidos(cc.capa_b(BASE, self.FRASE, [1], refs) + cc.capa_c(BASE, self.FRASE, [1], refs))
        self.assertEqual([f["resultado"] for f in filas], ["OK-por-PDF", "OK"])


if __name__ == "__main__":
    unittest.main()
