"""Números, unidades, DOI y texto comparable."""
import unittest

from tests.comun import Caso, cc


class Numeros(Caso):
    def test_valor_normaliza_decimales_y_millares(self):
        for crudo, esperado in (("20,1", "20.1"), ("20·1", "20.1"), ("170,000", "170000"), ("1,234,567", "1234567"),
                                ("170 000", "170000"), ("170\u2009000", "170000"), ("0.75", "0.75"), ("7", "7")):
            self.assertEqual(cc._valor(crudo), esperado, crudo)

    def test_valor_rechaza_lo_que_no_es_numero(self):
        for crudo in ("", "abc", "1.2.3"):
            self.assertEqual(cc._valor(crudo), "", crudo)


class UnidadesEnProsa(Caso):
    def test_formas_en_prosa(self):
        casos = {
            "70 mg per deciliter": "70 mg/dL", "70 milligrams per deciliter": "70 mg/dL",
            "1.8 mmol per liter": "1.8 mmol/L", "75 nmol per liter": "75 nmol/L", "2 mg per liter": "2 mg/L",
            "20.1 percent": "20.1%", "20.1 per cent": "20.1%", "5 x 10(9) per liter": "5 ×10⁹/L",
            "13.5 g per deciliter": "13.5 g/dL", "13.5 grams per decilitre": "13.5 g/dL",
            "140 mm Hg": "140 mmHg", "140 mm of mercury": "140 mmHg", "140 millimeters of mercury": "140 mmHg",
            "60 ml per minute": "60 mL/min", "60 milliliters per minute": "60 mL/min", "60mL/min": "60mL/min",
            "60 ml per minute per 1.73 m2": "60 mL/min/1.73 m²", "60 mL/min/1.73m²": "60 mL/min/1.73 m²",
            "60 mL/min/1.73 m(2)": "60 mL/min/1.73 m²", "60 ml/min per 1.73 square meters": "60 mL/min/1.73 m²",
            "30 kg/m2": "30 kg/m²", "30 kg/m(2)": "30 kg/m²", "30 kg/m 2": "30 kg/m²",
            "30 kg per square meter": "30 kg/m²", "30 kilograms per square metre": "30 kg/m²",
        }
        for crudo, esperado in casos.items():
            self.assertEqual(cc.normalizar_unidades(crudo), esperado, crudo)

    def test_mg_por_decilitro_no_se_lee_como_gramos(self):
        self.assertEqual(cc.normalizar_unidades("70 mg per deciliter"), "70 mg/dL")


class TextoComparable(Caso):
    def test_normalizar_texto(self):
        self.assertEqual(cc.normalizar_texto("Fell to 11·0 % in 12,345 Patients"), "fell to 11.0% in 12345 patients")
        self.assertEqual(cc.normalizar_texto("20,5% élevé"), "20.5% eleve")
        self.assertEqual(cc.normalizar_texto("30 kg/m²"), cc.normalizar_texto("30 kg/m2"))

    def test_aplanar_une_guiones_de_corte_y_conserva_posiciones(self):
        plano, mapa = cc.aplanar("recommen-\ndations of 10-\n20 mg")
        self.assertEqual(plano, "recommendations of 10- 20 mg")
        self.assertEqual(len(plano), len(mapa))
        self.assertEqual("recommen-\ndations of 10-\n20 mg"[mapa[plano.index("of")]:][:2], "of")


class Doi(Caso):
    def test_limpiar_doi(self):
        casos = {
            "https://doi.org/10.5555/abc.1.": "10.5555/abc.1", "http://dx.doi.org/10.5555/abc;": "10.5555/abc",
            "10.5555/abc.pdf": "10.5555/abc", "10.5555/abc/full": "10.5555/abc",
            "10.5555/abc)": "10.5555/abc", "10.5555/s0140(10)61350-5": "10.5555/s0140(10)61350-5",
        }
        for crudo, esperado in casos.items():
            self.assertEqual(cc.limpiar_doi(crudo), esperado, crudo)


if __name__ == "__main__":
    unittest.main()
