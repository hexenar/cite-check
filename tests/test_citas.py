"""Estilos de cita, frases y ventana."""
import unittest

from tests.comun import Caso, cc


def refs_de(frase, estilo, n_max=60, sin_ecuaciones=False):
    return [g for g, _ in cc.grupos_de(frase, estilo, n_max, sin_ecuaciones)]


class Grupos(Caso):
    def test_corchete_y_parentesis_con_rangos(self):
        self.assertEqual(refs_de("Seen before [1,3-5].", "corchete"), [[1, 3, 4, 5]])
        self.assertEqual(refs_de("Seen before (2–4) and (7, 9).", "paren"), [[2, 3, 4], [7, 9]])

    def test_espacios_dentro_del_delimitador(self):
        self.assertEqual(refs_de("Seen ( 22 ) and ( 56 , 57 ).", "paren"), [[22], [56, 57]])
        self.assertEqual(refs_de("Seen [ 29].", "corchete"), [[29]])

    def test_superindice(self):
        self.assertEqual(refs_de("Seen before.12,13 Then 14.2% of patients", "super"), [[12, 13]])

    def test_fuera_de_rango_no_es_cita(self):
        self.assertEqual(refs_de("In (2019) and (75) we saw [0].", "paren"), [])
        self.assertEqual(refs_de("Interval (9-3).", "paren"), [])

    def test_numeros_de_ecuacion(self):
        cuerpo = "Seen ( 22 ). Also ( 23 ). As in (3)."
        self.assertTrue(cc.cita_con_espacios(cuerpo, 60))
        self.assertEqual(refs_de("As in (3).", "paren", sin_ecuaciones=True), [])
        self.assertEqual(refs_de("As in ( 3 ).", "paren", sin_ecuaciones=True), [[3]])
        self.assertFalse(cc.cita_con_espacios("Seen (22). Also (23).", 60))

    def test_detectar_estilo(self):
        self.assertEqual(cc.detectar_estilo("One [1]. Two [2]. Three (3).", 5)[0], "corchete")
        self.assertEqual(cc.detectar_estilo("One (1). Two (2). Three [3].", 5)[0], "paren")


class Frases(Caso):
    def test_no_corta_en_abreviaturas_ni_decimales(self):
        frases = [f for f, _ in cc.partir_frases("As Ash et al. Showed, HR 0.75 vs. Placebo. Next one [1].")]
        self.assertEqual(frases, ["As Ash et al. Showed, HR 0.75 vs. Placebo.", "Next one [1]."])

    def test_ventana_hereda_la_cita_siguiente(self):
        frases = cc.partir_frases("First claim. Second claim. Third claim [4]. Last claim.")
        self.assertEqual(cc.asignar_citas(frases, "corchete", 9, 0),
                         [([], False), ([], False), ([4], False), ([], False)])
        self.assertEqual(cc.asignar_citas(frases, "corchete", 9, 1),
                         [([], False), ([4], True), ([4], False), ([], False)])
        self.assertEqual(cc.asignar_citas(frases, "corchete", 9, 2)[0], ([4], True))


if __name__ == "__main__":
    unittest.main()
