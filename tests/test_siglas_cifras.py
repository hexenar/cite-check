"""Qué acrónimos y qué cifras se extraen de una frase."""
import unittest

from tests.comun import RAIZ, Caso, cc

LISTA = RAIZ / "listas" / "cardiologia-lipidos.txt"


class Siglas(Caso):
    def test_ensayos_y_registros(self):
        self.assertEqual(cc.entidades("In AURIGA-1 (NCT01234567) and NORTIA"), ["NCT01234567", "AURIGA-1", "NORTIA"])

    def test_genericas_fuera(self):
        self.assertEqual(cc.entidades("The RCT (95% CI) led the FDA and WHO to act on CKD, DNA and MRI"), [])

    def test_minuscula_entre_parentesis(self):
        self.assertEqual(cc.entidades("Results of Lp(a)HORIZON and OCEAN(a)"), ["HORIZON", "OCEAN", "Lp(a)HORIZON"])

    def test_ignorar_es_exacto(self):
        self.assertEqual(cc.entidades("AURIGA-1 and NORTIA", cc.ajustes_de("nortia")), ["AURIGA-1"])
        self.assertEqual(cc.entidades("NORTIA-2", cc.ajustes_de("NORTIA")), ["NORTIA-2"])

    def test_lista_cubre_sufijos_y_pares(self):
        frase = "LDL-C, PCSK9 and HEFH in the SCORE2 model"
        self.assertEqual(cc.entidades(frase), ["LDL-C", "PCSK9", "HEFH", "SCORE2"])
        self.assertEqual(cc.entidades(frase, cc.ajustes_de("", [LISTA])), [])
        self.assertEqual(cc.entidades("LDL ABCDE", cc.ajustes_de("", [LISTA])), ["ABCDE"])

    def test_varias_listas_con_comentarios_y_guiones(self):
        una = self.escribir("una.txt", "# comentario\n\nnortia   # en minúsculas\n")
        otra = self.escribir("otra.txt", "TESS-ERA\n")
        ajustes = cc.ajustes_de("", [una, otra])
        self.assertEqual(cc.entidades("NORTIA, TESS-ERA and VELMAR", ajustes), ["VELMAR"])

    def test_la_lista_incluida_no_repite_las_genericas_del_codigo(self):
        siglas = cc.leer_lista(LISTA)
        self.assertEqual(len(siglas), len(set(siglas)))
        self.assertFalse(set(siglas) & cc.EXCLUSION)


class Kerning(Caso):
    def test_une_solo_si_la_sigla_existe_entera(self):
        vocab = cc.vocabulario_siglas("NORTIA was cited.", {1: {"titulo_full": "The Auriga trial", "resumen": ""}})
        self.assertEqual(cc.unir_siglas_partidas("In NOR TIA and AUR IGA", vocab),
                         ("In NORTIA and AURIGA", [("NOR TIA", "NORTIA"), ("AUR IGA", "AURIGA")]))
        self.assertEqual(cc.unir_siglas_partidas("In VEL MAR", vocab), ("In VEL MAR", []))

    def test_no_toca_rachas_largas(self):
        frase = "A B C D E F G"
        self.assertEqual(cc.unir_siglas_partidas(frase, {"ABCDEFG"}), (frase, []))


class Cifras(Caso):
    def clases(self, frase, **kw):
        return [(v, c, m) for _, v, c, m in cc.cifras(frase, **kw)]

    def test_por_clase(self):
        self.assertEqual(self.clases("14.2% of n = 2,410, HR 0.75, 3-fold, 70 mg/dL"), [
            ("14.2", "porcentaje", "%"), ("2410", "n", "n ="), ("70", "unidad", "mg/dL"),
            ("3", "multiplicador", "×"), ("0.75", "razon", "HR")])

    def test_anios_y_citas_no_son_cifras(self):
        self.assertEqual(self.clases("Since 2019 (n = 2020) as shown [12] and (14)"), [])

    def test_cada_unidad_nueva(self):
        for frase, valor, unidad in (
                ("pressure of 140 mm Hg", "140", "mmHg"), ("pressure of 140 mmHg", "140", "mmHg"),
                ("clearance of 60 ml per minute", "60", "mL/min"), ("hemoglobin of 13.5 g/dL", "13.5", "g/dL"),
                ("index of 30 kg/m2", "30", "kg/m²"), ("index of 30 kg/m²", "30", "kg/m²"),
                ("rate of 45 mL/min/1.73 m2", "45", "mL/min/1.73 m²")):
            self.assertEqual(self.clases(frase), [(valor, "unidad", unidad)], frase)

    def test_unidades_que_se_contienen(self):
        self.assertEqual(self.clases("70 mg/dL and 13 g/dL"), [("70", "unidad", "mg/dL"), ("13", "unidad", "g/dL")])
        self.assertEqual(self.clases("5 mm and 5 mmol/L"), [("5", "unidad", "mm"), ("5", "unidad", "mmol/L")])

    def test_unidades_de_archivo(self):
        lista = self.escribir("unidades.txt", "# extra\nµg/L\nIU/mL\n")
        unidades = cc.ajustes_de("", (), [lista]).unidades
        self.assertEqual(self.clases("12 IU/mL and 8 μg/L"), [])
        self.assertEqual(self.clases("12 IU/mL and 8 μg/L", unidades=unidades),
                         [("12", "unidad", "IU/mL"), ("8", "unidad", "μg/L")])


class BuscarCifra(Caso):
    def hay(self, texto, valor, clase, marca):
        return bool(cc.buscar_cifra(cc.normalizar_texto(texto), valor, clase, marca))

    def test_por_clase(self):
        self.assertTrue(self.hay("It was 14.2 percent", "14.2", "porcentaje", "%"))
        self.assertFalse(self.hay("It was 114.2%", "14.2", "porcentaje", "%"))
        self.assertTrue(self.hay("hazard ratio, 0.75", "0.75", "razon", "HR"))
        self.assertFalse(self.hay("a value of 0.75", "0.75", "razon", "HR"))
        self.assertTrue(self.hay("from 70 to 100 mg per deciliter", "70", "unidad", "mg/dL"))

    def test_cada_unidad_nueva_en_la_fuente(self):
        for texto, valor, unidad in (
                ("140 mm Hg", "140", "mmHg"), ("60 ml per minute", "60", "mL/min"),
                ("13.5 g per deciliter", "13.5", "g/dL"), ("30 kg/m(2)", "30", "kg/m²"),
                ("45 ml per minute per 1.73 m2", "45", "mL/min/1.73 m²")):
            self.assertTrue(self.hay(texto, valor, "unidad", unidad), texto)

    def test_gramos_no_se_confunden_con_miligramos(self):
        self.assertFalse(self.hay("13 mg/dL", "13", "unidad", "g/dL"))
        for texto, valor, marca in (("5 mg/L", "5", "g/L"), ("5 μg/L", "5", "g/L"), ("5 mmol/L", "5", "mm"),
                                    ("90 mmHg", "90", "mm"), ("30 kg/m2", "30", "kg")):
            self.assertFalse(self.hay(texto, valor, "unidad", marca), (texto, marca))
        for texto, valor, marca in (("5 g/L", "5", "g/L"), ("5 to 8 g per L; 5 g/L", "5", "g/L"), ("3 mm", "3", "mm"),
                                    ("82 kg", "82", "kg"), ("5 or more years", "5", "years")):
            self.assertTrue(self.hay(texto, valor, "unidad", marca), (texto, marca))
        self.assertTrue(self.hay("12 to 13 g/dL", "12", "unidad", "g/dL"))

    def test_alternativas_comparten_el_signo(self):
        self.assertEqual(cc.cifras_del_texto("rose from 12.5 to 18.4% later", "porcentaje", "%"), ["12.5", "18.4"])


if __name__ == "__main__":
    unittest.main()
