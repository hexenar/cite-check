# Ejemplo · Example

`manuscrito_ejemplo.md` tiene ocho frases sobre insuficiencia cardiaca y seis referencias reales. Lleva errores puestos a propósito: no se cita ni se usa como información clínica.

`manuscrito_ejemplo.md` has eight sentences on heart failure and six real references. It carries deliberate errors: do not cite it or use it as clinical information.

```bash
python3 cite_check.py cotejar ejemplo/manuscrito_ejemplo.md --salida salidas            # español
python3 cite_check.py check ejemplo/manuscrito_ejemplo.md --out salidas --lang en        # English
```

## Respuestas · Answers

| Frase · Sentence | Qué debe salir · Expected | Por qué · Why |
|---|---|---|
| PARADIGM-HF, 21.8% · 26.5% | OK | Las dos cifras están en el resumen de la ref 1 · Both figures are in the abstract of ref 1 |
| DAPA-HF, HR 0.74 | OK | Está en el resumen de la ref 2 · It is in the abstract of ref 2 |
| SHIFT, 22.9 months, HR 0.82 | OK | Está en el resumen de la ref 4 · It is in the abstract of ref 4 |
| SHIFT [5] | **AVISO · WARNING** (A) | Error sembrado: SHIFT es la ref 4 · Planted error: SHIFT is ref 4 |
| Dapagliflozin, 12.3% | **AVISO · WARNING** (B) | Error sembrado: el resumen dice 16.3% · Planted error: the abstract says 16.3% |
| SGLT2, 21.2% → 19.4% | **AVISO · WARNING** (B, par mixto · mixed pair) | Error sembrado: 21.2% es el placebo de la ref 2 y 19.4% el tratamiento de la ref 3 · Planted error: 21.2% is the placebo arm of ref 2 and 19.4% the treatment arm of ref 3 |
| RALES, 30% | **AVISO · WARNING** (A) | Falsa alarma: la cita es correcta, pero ni el título ni el resumen escriben «RALES» · False alarm: the citation is right, but neither title nor abstract spells "RALES" |
| 68.6% [6] | OK-por-PDF · OK-BY-PDF | No está en el resumen; sí en el texto libre de PMC · Not in the abstract; it is in the free PMC text |

En las referencias · In the references:

- **Ref 4, volumen · volume:** error sembrado, imprime 367 y es 376 · planted error, it prints 367 and it is 376.
- **Ref 4, corrección · correction:** *The Lancet* publicó un erratum real; una corrección no invalida la cita · *The Lancet* published a real erratum; a correction does not invalidate the citation.

## Probar con un PDF · Trying it with a PDF

La ref 6 es de acceso abierto (CC BY-NC 4.0). Bájala de https://pmc.ncbi.nlm.nih.gov/articles/PMC7540043/, guárdala como `pdfs/groenewegen-2020.pdf` y corre · Ref 6 is open access (CC BY-NC 4.0). Download it from the link above, save it as `pdfs/groenewegen-2020.pdf` and run:

```bash
python3 cite_check.py cotejar ejemplo/manuscrito_ejemplo.md --pdfs pdfs --indice ejemplo/indice.csv --salida salidas
```

Las cifras se tomaron de los resúmenes de PubMed y del texto de PMC el 24-dic-2026 · Figures were taken from the PubMed abstracts and the PMC text on 24 Dec 2026.
