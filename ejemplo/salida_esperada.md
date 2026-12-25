# Cotejo de citas — ejemplo

**Entrada:** `manuscrito_ejemplo.md`  
**Fecha:** 24-12-2026  
**Referencias detectadas:** 6 · **estilo de cita:** corchete · **frases con cita:** 8

Referencias sin DOI: 0 · sin resumen en PubMed: 0 · con PDF local: 0

Siglas partidas por kerning reunidas (capas A y C): 0

## Retractaciones y correcciones (1)

- Ref 4 — erratum 10.1016/s0140-6736(10)62264-7 (publisher)

> Una corrección no invalida la cita: leerla y ver si cambia lo que se cita. Una retractación (en mayúsculas) sí obliga a revisar la frase.

## Referencia impresa vs Crossref (1)

- Ref 4 (DOI impreso) — volumen: Crossref: 376

> Dato del registro que no aparece en la referencia impresa: error de tecleo, DOI equivocado o un PDF que partió el número. Se cierra abriendo el registro.

> Esto son **avisos, no veredictos**: un AVISO puede ser una cifra que sí está en el texto completo y no en el resumen. Cada uno se cierra leyendo la fuente.

## Conteos por capa

| capa | OK | OK-lejos | AVISO | SIN-DATOS | OK-por-PDF |
|---|---|---|---|---|---|
| A · entidad | 5 | 0 | 2 | 0 | 0 |
| B · cifra vs resumen | 8 | 0 | 2 | 0 | 1 |
| C · cifra vs texto completo | 1 | 0 | 0 | 9 | 0 |

## AVISOS (4)

- **línea 12 · capa A · `SHIFT`** (refs 5) — no está en el título/resumen de las refs 5
  
  > In SHIFT, the heart rate at entry was 70 beats per minute or higher [5].

- **línea 14 · capa B · `12.3%`** (refs 2) — la cifra no está en el resumen de las refs 2; alternativas: 40; 16.3; 21.2; 95; 10.0
  
  > The primary outcome occurred in 12.3% of patients who received dapagliflozin [2].

- **línea 16 · capa B · `21.2% + 19.4%`** (refs 2;3) — cifras repartidas: 21.2% en ref 2, 19.4% en ref 3; ninguna ref las tiene todas; alternativas: 19.4%; 24.7%
  
  > Inhibition of SGLT2 lowered the rate of the primary outcome from 21.2% to 19.4% [2,3].

- **línea 18 · capa A · `RALES`** (refs 5) — no está en el título/resumen de las refs 5
  
  > In RALES, spironolactone lowered the risk of death by 30% [5].

## Capa C · OK-lejos (0): la cifra está en el texto completo, pero lejos del contexto

Ninguno.

---

# Citation check — example

**Input:** `manuscrito_ejemplo.md`  
**Date:** 2026-12-24  
**References found:** 6 · **citation style:** bracket · **sentences with a citation:** 8

References without a DOI: 0 · without a PubMed abstract: 0 · with a local PDF: 0

Acronyms split by kerning and rejoined (layers A and C): 0

## Retractions and corrections (1)

- Ref 4 — erratum 10.1016/s0140-6736(10)62264-7 (publisher)

> A correction does not invalidate the citation: read it and see whether it changes what is cited. A retraction (in capitals) does call for a review of the sentence.

## Printed reference vs Crossref (1)

- Ref 4 (DOI printed) — volume: Crossref: 376

> Data in the record that does not appear in the printed reference: a typo, a wrong DOI, or a PDF that split the number. Close it by opening the record.

> These are **warnings, not verdicts**: a WARNING can be a figure that is in the full text but not in the abstract. Close each one by reading the source.

## Counts by layer

| layer | OK | OK-FAR | WARNING | NO-DATA | OK-BY-PDF |
|---|---|---|---|---|---|
| A · entity | 5 | 0 | 2 | 0 | 0 |
| B · figure vs abstract | 8 | 0 | 2 | 0 | 1 |
| C · figure vs full text | 1 | 0 | 0 | 9 | 0 |

## WARNINGS (4)

- **line 12 · layer A · `SHIFT`** (refs 5) — not in the title/abstract of refs 5
  
  > In SHIFT, the heart rate at entry was 70 beats per minute or higher [5].

- **line 14 · layer B · `12.3%`** (refs 2) — the figure is not in the abstract of refs 2; alternatives: 40; 16.3; 21.2; 95; 10.0
  
  > The primary outcome occurred in 12.3% of patients who received dapagliflozin [2].

- **line 16 · layer B · `21.2% + 19.4%`** (refs 2;3) — figures split across refs: 21.2% in ref 2, 19.4% in ref 3; no single ref has them all; alternatives: 19.4%; 24.7%
  
  > Inhibition of SGLT2 lowered the rate of the primary outcome from 21.2% to 19.4% [2,3].

- **line 18 · layer A · `RALES`** (refs 5) — not in the title/abstract of refs 5
  
  > In RALES, spironolactone lowered the risk of death by 30% [5].

## Layer C · OK-FAR (0): the figure is in the full text, but far from the context

None.
