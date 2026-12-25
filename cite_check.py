#!/usr/bin/env python3
"""
cite_check.py — ¿la referencia dice lo que afirma la frase?

Lee un manuscrito o artículo biomédico en inglés con citas numeradas (.md o .pdf) y avisa
dónde la referencia citada no parece decir lo que afirma la frase. Trabaja por AVISOS, nunca
por veredicto: cada aviso se cierra leyendo la fuente. Solo lee; no modifica la entrada.

Modos:
  refs      parte la sección de referencias, saca el DOI de cada una (impreso → enlace del PDF
            → Crossref por datos bibliográficos), consulta Crossref y PubMed, y localiza el PDF
            si se le dio una carpeta. Escribe REFS_<id>_<AAAAMMDD>.csv.
  cotejar   además empareja cada frase del cuerpo con sus citas y corre tres capas:
              A · entidad   acrónimo de ensayo o registro de la frase contra el título de
                            Crossref y el resumen de PubMed de las referencias.
              B · cifras    porcentajes, n =, cifras con unidad, multiplicadores y razones
                            contra el resumen de PubMed.
              C · cifras    las mismas cifras contra el texto completo: PDF local o PMC.
            Escribe además COTEJO_CITAS_<id>_<AAAAMMDD>.csv y su resumen .md.

Resultados: OK, OK-lejos, OK-por-PDF, AVISO, SIN-DATOS. «OK-por-PDF» es un aviso de la capa B
que la capa C desmintió con el texto completo.

Código de salida: 0 = sin avisos · 1 = hay avisos o una retractación · 2 = error.

Solo escribe en la carpeta de salida y en el caché.
"""
import argparse, csv, hashlib, html, json, logging, os, re, sys, time, traceback, unicodedata
import urllib.request, urllib.error, urllib.parse
from bisect import bisect_right
from collections import Counter, namedtuple
from datetime import date
from pathlib import Path

VERSION = "1.0.1"
URL_PROYECTO = "https://github.com/hexenar/cite-check"

DOI_RE = re.compile(r"10\.\d{4,9}/[^\s\"'<>\]\[]+")
# El kerning de algunos PDF mete espacios dentro del DOI impreso («doi: 10. 5555/BOREAL.2019»).
# Solo se acepta lo que capture este regex si, ya sin espacios, coincide con un enlace doi.org del
# propio PDF (ver `resolver_referencias`): la confirmación es del documento, no una conjetura.
DOI_RE_ESPACIOS = re.compile(r"10\.\s*\d{4,9}\s*/\s*[^\s\"'<>\]\[]+")
UNIDADES = ["mL/min/1.73 m²", "mL/min", "mg/dL", "g/dL", "mmol/L", "nmol/L", "mg/L", "g/L", "kg/m²",
            "mmHg", "d⁻¹", "years", "months", "days", "mm", "kg"]

# Acrónimos genéricos de cualquier texto biomédico: no identifican un ensayo. Los de cada
# especialidad van en `listas/` y se cargan con --ignorar-archivo.
EXCLUSION = set("""CKD ESRD ADA WHO FDA EMA NICE USA US UK EU RCT CI HR OR RR SD IQR BMI DNA RNA MRNA
SIRNA CT MRI PET ECG CRP HIV MR GRADE DOI PMID NCT AND OR NOT THE FOR WITH TABLE FIGURE SUPPLEMENTARY
ROMAN""".split())
EXCLUSION |= {"I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X", "XI", "XII"}

# Palabras funcionales: no sirven como ancla de contexto en la capa C.
FUNCIONALES = set("""about after among because before between during further however patients study studies
trial trials these those their there which while with without within should would could remain remains
treatment therapy results findings guideline guidelines recommendation recommendations compared versus
adults aged years""".split())

ABREVIATURAS = ["et al.", "Fig.", "Figs.", "vs.", "e.g.", "i.e.", "Dr.", "No.", "Eq.", "Ref.", "approx."]

# Nombres y valores canónicos: el código usa siempre estos y se traducen solo al escribir.
COLS_REFS = ("n", "doi", "doi_origen", "resuelve", "primer_autor", "anio", "revista", "titulo",
             "pmid", "pmid_origen", "tiene_resumen", "pdf_local", "texto_libre", "actualizaciones",
             "metadatos", "texto_ref", "pdf_origen")
COLS_COTEJO = ("n_frase", "pagina", "frase", "citas", "heredada", "fiabilidad", "capa", "item",
               "clase", "n_ref", "doi", "resultado", "detalle", "alternativas")
COLS_CON_VALOR = {"doi_origen", "resuelve", "pmid_origen", "tiene_resumen", "pdf_origen",
                  "heredada", "fiabilidad", "capa", "clase", "resultado"}
VALORES = ("OK", "OK-lejos", "OK-por-PDF", "AVISO", "SIN-DATOS", "sí", "no", "sin-red", "baja", "normal",
           "impreso", "impreso-espacios", "prefijo-enlace", "enlace-pdf", "crossref-titulo", "sin-doi",
           "esearch", "indice", "detectado", "grupo", "entidad", "porcentaje", "n", "unidad",
           "multiplicador", "razon", "par-mixto", "corchete", "paren", "super",
           "primer_autor", "año", "volumen", "primera_pagina", "título", "búsqueda-título")


# ---------- textos ----------
TEXTOS = {
    "es": {
        "columnas": {c: c for c in COLS_REFS + COLS_COTEJO},
        "valores": {v: v for v in VALORES},
        "prefijo_cotejo": "COTEJO_CITAS",
        "formato_fecha": "%d-%m-%Y",
        # errores (código 2)
        "no_existe": "no existe la entrada: {ruta}",
        "falta_pypdf": "falta pypdf: python3 -m pip install pypdf",
        "entrada_ilegible": "la entrada no es legible (PDF cifrado o corrupto): {error}",
        "sin_refs": "no detecto la sección de referencias ni entradas «n. Autor…» en la entrada.\n"
                    "       Revisa el archivo a mano: el script no inventa otra heurística.",
        "sin_carpeta": "no existe la carpeta de PDF: {ruta}",
        "archivo_ilegible": "no pude leer {ruta}: {error}",
        "indice_columnas": "el índice {ruta} necesita las columnas doi y archivo",
        "capas_invalidas": "capas no válidas: {valor} (usa A, B, C separadas por comas)",
        # notas de la corrida
        "enlaces_ilegibles": "No pude leer las anotaciones del PDF: {error}",
        "enlaces_doi": "los enlaces DOI del PDF no cuadran con los marcadores: {enlaces} enlaces, "
                       "{marcadores} marcadores [CrossRef], {entradas} entradas; el DOI se resuelve por Crossref.",
        "enlaces_pmid": "los enlaces PubMed del PDF no cuadran con los marcadores: {enlaces} enlaces, "
                        "{marcadores} marcadores [PubMed]; el PMID se busca con esearch.",
        "red_muda": "   red sin respuesta ({error}): {url}",
        "pdf_ilegible": "   PDF local no legible ({error}): {nombre}",
        "indice_sin_pdfs": "Nota: hay un índice pero ninguna carpeta de PDF (--pdfs); el índice no se usa.",
        "indice_leido": "Índice: {dois} DOI con PDF en la carpeta · {faltan} filas sin archivo en la carpeta",
        "detectando": "Sin índice: busco el DOI en la primera página de {n} PDF…",
        "detectados": "DOI detectado en {dois} de {n} PDF",
        "doi_repetido": "AVISO: dos PDF con el DOI {doi}: uso «{queda}» y dejo fuera «{fuera}»",
        "refs_detectadas": "Referencias detectadas: {n}",
        "enlaces_pdf": "Enlaces del PDF desde la pág. {pagina}: {dois} DOI · {pmids} PubMed (DOI propio "
                       "descartado: {propio}) → {con_doi} refs con DOI de enlace, {con_pmid} con PMID de enlace",
        "ninguno_doi": "ninguno",
        "aviso": "AVISO: {texto}",
        "cita_con_espacios": "El documento cita con espacios dentro del paréntesis: «(1)»–«(9)» pegados se "
                             "descartan como números de ecuación.",
        "estilo_detectado": "Estilo detectado: {estilo} ({conteo})",
        "siglas_reunidas": "Siglas partidas por kerning reunidas: {n} ({distintas} distintas)",
        "capa_c_omitida": "Capa C omitida: no se dio carpeta de PDF (--pdfs) y ninguna referencia tiene "
                          "texto libre en PMC.",
        # detalle de cada fila
        "a_ok": "aparece en el título/resumen de la ref {n}",
        "a_aviso": "no está en el título/resumen de las refs {refs}",
        "a_sin_datos": "ninguna ref del grupo tiene título ni resumen",
        "b_ok": "la cifra está en el resumen de la ref {n}",
        "b_aviso": "la cifra no está en el resumen de las refs {refs}",
        "b_sin_datos": "ninguna ref del grupo tiene resumen en PubMed",
        "par_en_una": "{item} en ref {refs}",
        "par_en_varias": "{item} en refs {refs}",
        "par_mixto": "cifras repartidas: {partes}; ninguna ref las tiene todas",
        "b_desmentida": "{detalle}; la capa C sí la encuentra en el texto completo (PDF local o PMC), con contexto",
        "c_en_pdf": "pág. {pagina} del PDF de la ref {n}",
        "c_en_pmc": "texto de {pmcid} (ref {n})",
        "c_ok": "{donde}, junto a «{palabra}»",
        "c_lejos": "está en {donde} pero sin contexto de la frase cerca",
        "c_aviso": "la cifra no aparece en el texto completo ({fuentes}) de las refs {refs}",
        "c_sin_datos": "ninguna ref del grupo tiene PDF local ni texto libre en PMC",
        "grupo_item": "grupo de citas",
        "grupo_amplio": "grupo demasiado amplio ({n} referencias, tope {tope})",
        # referencia impresa contra Crossref
        "leve": "(leve) ",
        "autor_colectivo": "autor colectivo de un lado; Crossref abre con {autor}",
        "autor_ausente": "ningún autor del registro al inicio; Crossref abre con {autor}",
        "anio_distinto": "impreso {impreso} · Crossref {registro}",
        "anio_cerca": " (±1: suele ser en línea vs fascículo)",
        "dato_crossref": "Crossref: {valor}",
        # reporte .md
        "r_titulo": "# Cotejo de citas — {id}",
        "r_entrada": "**Entrada:** `{entrada}`  \n**Fecha:** {fecha}  ",
        "r_cabecera": "**Referencias detectadas:** {n_refs} · **estilo de cita:** {estilo}{nota} · "
                      "**frases con cita:** {frases}",
        "r_fiabilidad_baja": " (fiabilidad baja)",
        "r_faltantes": "Referencias sin DOI: {sin_doi} · sin resumen en PubMed: {sin_resumen} · "
                       "con PDF local: {con_pdf}",
        "r_siglas": "Siglas partidas por kerning reunidas (capas A y C): {n}{lista}",
        "r_alineacion": "> **Aviso de alineación:** {texto}",
        "r_secundarios": "> Ref {n} — DOI secundarios enlazados en la entrada: {dois}",
        "r_actualizaciones": "## Retractaciones y correcciones ({n})",
        "r_sin_actualizaciones": "Ninguna en las {n} referencias con registro en Crossref.",
        "r_actualizacion": "- Ref {n} — {texto}",
        "r_nota_actualizaciones": "> Una corrección no invalida la cita: leerla y ver si cambia lo que se "
                                  "cita. Una retractación (en mayúsculas) sí obliga a revisar la frase.",
        "r_metadatos": "## Referencia impresa vs Crossref ({n})",
        "r_sin_metadatos": "Sin diferencias en las {n} referencias con registro en Crossref.",
        "r_metadato": "- Ref {n} (DOI {origen}) — {texto}",
        "r_nota_metadatos": "> Dato del registro que no aparece en la referencia impresa: error de tecleo, "
                            "DOI equivocado o un PDF que partió el número. Se cierra abriendo el registro.",
        "r_no_veredictos": "> Esto son **avisos, no veredictos**: un AVISO puede ser una cifra que sí está "
                           "en el texto completo y no en el resumen. Cada uno se cierra leyendo la fuente.",
        "r_conteos": "## Conteos por capa",
        "r_capa": "capa",
        "r_capa_A": "A · entidad",
        "r_capa_B": "B · cifra vs resumen",
        "r_capa_C": "C · cifra vs texto completo",
        "r_capa_grupo": "grupo descartado",
        "r_avisos": "## AVISOS ({n})",
        "r_ninguno": "Ninguno.",
        "r_pagina": "pág.",
        "r_linea": "línea",
        "r_aviso": "- **{lugar} {pagina} · capa {capa} · `{item}`** (refs {refs}) — {detalle}{alternativas}",
        "r_alternativas": "; alternativas: {lista}",
        "r_lejos": "## Capa C · OK-lejos ({n}): la cifra está en el texto completo, pero lejos del contexto",
        "r_lejos_fila": "- {lugar} {pagina} · `{item}` (ref {refs}) — {detalle}",
        # resumen en pantalla
        "p_refs": "REFS: {ruta}",
        "p_cotejo": "COTEJO: {csv}\nRESUMEN: {md}",
        "p_capa": "  capa {capa:<6} OK {ok:<4d} OK-lejos {lejos:<4d} AVISO {aviso:<4d} "
                  "SIN-DATOS {sin_datos:<4d} OK-por-PDF {por_pdf:<4d}",
        "p_total": "{filas} filas · {avisos} AVISOS · {frases} frases con cita · {red} llamadas de red · {seg:.1f} s",
        "p_total_refs": "{n} referencias · {ok} DOI resuelven · {sin_doi} sin DOI · {resumen} con resumen · "
                        "{pdf} con PDF local · {red} llamadas de red",
        "p_ref": "  ref {n} — {texto}",
        "p_graves": "RETRACTACIÓN O AVISO GRAVE en refs: {refs}",
        # ayuda
        "h_descripcion": "¿La referencia dice lo que afirma la frase? Lee un manuscrito o artículo con citas\n"
                         "numeradas y avisa dónde la referencia citada no parece decir lo que afirma la frase.\n"
                         "Da avisos, no veredictos: cada uno se cierra leyendo la fuente. Solo lee la entrada.\n\n"
                         "Límite: analiza manuscritos escritos en inglés.\n\n"
                         "Código de salida: 0 = sin avisos · 1 = hay avisos o una retractación · 2 = error.",
        "h_entorno": "Variables de entorno:\n"
                     "  CITECHECK_PDFS     carpeta de PDF, como --pdfs\n"
                     "  CITECHECK_INDICE   índice CSV, como --indice\n"
                     "  CITECHECK_CACHE    carpeta del caché (por defecto, ~/.cache/cite-check)\n"
                     "  CITECHECK_CORREO   correo de contacto para Crossref y NCBI (por defecto, ninguno)",
        "h_refs": "solo la tabla de referencias (REFS_<id>_<fecha>.csv)",
        "h_cotejar": "tabla de referencias y cotejo por capas (CSV y resumen .md)",
        "h_entrada": "archivo .md o .pdf, en inglés y con citas numeradas",
        "h_lang": "idioma de los mensajes, el reporte y las columnas (por defecto, es)",
        "h_salida": "carpeta de salida (por defecto, la actual)",
        "h_id": "identificador para el nombre de los archivos (por defecto, el del archivo)",
        "h_pdfs": "carpeta con los PDF de las referencias, para la capa C",
        "h_indice": "CSV con las columnas doi y archivo; sin él, el DOI se busca en la primera página de cada PDF",
        "h_sin_red": "no consultar la red: solo lo que haya en el caché",
        "h_capas": "capas a correr: A (entidad), B (resumen), C (texto completo); por defecto, A,B,C",
        "h_estilo": "estilo de cita: auto, paren (1), corchete [1] (también bracket) o super; "
                    "«super» es experimental, con fiabilidad baja",
        "h_ventana": "frases sin cita propia que heredan la cita de la siguiente que sí la tiene (por defecto, 0)",
        "h_ignorar": "acrónimos exactos que la capa A no revisa, separados por comas",
        "h_ignorar_archivo": "lista de acrónimos genéricos, uno por línea; también cubre sus variantes con "
                             "sufijo (LDL cubre LDL-C); se puede repetir",
        "h_unidades_archivo": "lista de unidades que se añaden, una por línea; se puede repetir",
        "h_solo_avisos": "escribir en el CSV solo las filas AVISO",
        "h_max_refs": "grupos con más referencias se descartan como SIN-DATOS (por defecto, 6)",
        "m_archivo": "ARCHIVO", "m_carpeta": "CARPETA", "m_lista": "LISTA", "m_numero": "N",
    },
    "en": {
        "columnas": {
            "n": "n", "doi": "doi", "doi_origen": "doi_source", "resuelve": "resolves",
            "primer_autor": "first_author", "anio": "year", "revista": "journal", "titulo": "title",
            "pmid": "pmid", "pmid_origen": "pmid_source", "tiene_resumen": "has_abstract",
            "pdf_local": "local_pdf", "texto_libre": "free_text", "actualizaciones": "updates",
            "metadatos": "metadata", "texto_ref": "ref_text", "pdf_origen": "pdf_source",
            "n_frase": "sentence_no", "pagina": "page", "frase": "sentence", "citas": "citations",
            "heredada": "inherited", "fiabilidad": "reliability", "capa": "layer", "item": "item",
            "clase": "class", "n_ref": "ref_no", "resultado": "result", "detalle": "detail",
            "alternativas": "alternatives",
        },
        "valores": {
            "OK": "OK", "OK-lejos": "OK-FAR", "OK-por-PDF": "OK-BY-PDF", "AVISO": "WARNING",
            "SIN-DATOS": "NO-DATA", "sí": "yes", "no": "no", "sin-red": "offline", "baja": "low",
            "normal": "normal", "impreso": "printed", "impreso-espacios": "printed-spaces",
            "prefijo-enlace": "prefix-link", "enlace-pdf": "pdf-link", "crossref-titulo": "crossref-title",
            "sin-doi": "no-doi", "esearch": "esearch", "indice": "index", "detectado": "detected",
            "grupo": "group", "entidad": "entity", "porcentaje": "percentage", "n": "n", "unidad": "unit",
            "multiplicador": "multiplier", "razon": "ratio", "par-mixto": "mixed-pair",
            "corchete": "bracket", "paren": "paren", "super": "super", "primer_autor": "first_author",
            "año": "year", "volumen": "volume", "primera_pagina": "first_page", "título": "title",
            "búsqueda-título": "title-search",
        },
        "prefijo_cotejo": "CITE_CHECK",
        "formato_fecha": "%Y-%m-%d",
        "no_existe": "input not found: {ruta}",
        "falta_pypdf": "pypdf is missing: python3 -m pip install pypdf",
        "entrada_ilegible": "the input cannot be read (encrypted or corrupt PDF): {error}",
        "sin_refs": "no reference section or \"n. Author…\" entries found in the input.\n"
                    "       Check the file by hand: the script does not guess any further.",
        "sin_carpeta": "PDF folder not found: {ruta}",
        "archivo_ilegible": "could not read {ruta}: {error}",
        "indice_columnas": "the index {ruta} needs the columns doi and file",
        "capas_invalidas": "invalid layers: {valor} (use A, B, C separated by commas)",
        "enlaces_ilegibles": "Could not read the PDF annotations: {error}",
        "enlaces_doi": "the DOI links in the PDF do not match the markers: {enlaces} links, "
                       "{marcadores} [CrossRef] markers, {entradas} entries; the DOI is resolved through Crossref.",
        "enlaces_pmid": "the PubMed links in the PDF do not match the markers: {enlaces} links, "
                        "{marcadores} [PubMed] markers; the PMID is looked up with esearch.",
        "red_muda": "   no answer from the network ({error}): {url}",
        "pdf_ilegible": "   local PDF not readable ({error}): {nombre}",
        "indice_sin_pdfs": "Note: there is an index but no PDF folder (--pdfs); the index is not used.",
        "indice_leido": "Index: {dois} DOIs with a PDF in the folder · {faltan} rows without a file in the folder",
        "detectando": "No index: looking for the DOI on the first page of {n} PDFs…",
        "detectados": "DOI detected in {dois} of {n} PDFs",
        "doi_repetido": "WARNING: two PDFs with the DOI {doi}: using \"{queda}\" and leaving out \"{fuera}\"",
        "refs_detectadas": "References found: {n}",
        "enlaces_pdf": "PDF links from p. {pagina} on: {dois} DOI · {pmids} PubMed (own DOI discarded: "
                       "{propio}) → {con_doi} refs with a DOI from a link, {con_pmid} with a PMID from a link",
        "ninguno_doi": "none",
        "aviso": "WARNING: {texto}",
        "cita_con_espacios": "The document cites with spaces inside the parentheses: \"(1)\"–\"(9)\" without "
                             "spaces are discarded as equation numbers.",
        "estilo_detectado": "Citation style detected: {estilo} ({conteo})",
        "siglas_reunidas": "Acronyms split by kerning and rejoined: {n} ({distintas} distinct)",
        "capa_c_omitida": "Layer C skipped: no PDF folder was given (--pdfs) and no reference has free "
                          "text in PMC.",
        "a_ok": "appears in the title/abstract of ref {n}",
        "a_aviso": "not in the title/abstract of refs {refs}",
        "a_sin_datos": "no ref in the group has a title or an abstract",
        "b_ok": "the figure is in the abstract of ref {n}",
        "b_aviso": "the figure is not in the abstract of refs {refs}",
        "b_sin_datos": "no ref in the group has an abstract in PubMed",
        "par_en_una": "{item} in ref {refs}",
        "par_en_varias": "{item} in refs {refs}",
        "par_mixto": "figures split across refs: {partes}; no single ref has them all",
        "b_desmentida": "{detalle}; layer C does find it in the full text (local PDF or PMC), in context",
        "c_en_pdf": "p. {pagina} of the PDF of ref {n}",
        "c_en_pmc": "text of {pmcid} (ref {n})",
        "c_ok": "{donde}, next to \"{palabra}\"",
        "c_lejos": "found in {donde}, but with no context from the sentence nearby",
        "c_aviso": "the figure does not appear in the full text ({fuentes}) of refs {refs}",
        "c_sin_datos": "no ref in the group has a local PDF or free text in PMC",
        "grupo_item": "citation group",
        "grupo_amplio": "group too large ({n} references, limit {tope})",
        "leve": "(minor) ",
        "autor_colectivo": "group author on one side; Crossref starts with {autor}",
        "autor_ausente": "no author from the record at the start; Crossref starts with {autor}",
        "anio_distinto": "printed {impreso} · Crossref {registro}",
        "anio_cerca": " (±1: usually online vs issue date)",
        "dato_crossref": "Crossref: {valor}",
        "r_titulo": "# Citation check — {id}",
        "r_entrada": "**Input:** `{entrada}`  \n**Date:** {fecha}  ",
        "r_cabecera": "**References found:** {n_refs} · **citation style:** {estilo}{nota} · "
                      "**sentences with a citation:** {frases}",
        "r_fiabilidad_baja": " (low reliability)",
        "r_faltantes": "References without a DOI: {sin_doi} · without a PubMed abstract: {sin_resumen} · "
                       "with a local PDF: {con_pdf}",
        "r_siglas": "Acronyms split by kerning and rejoined (layers A and C): {n}{lista}",
        "r_alineacion": "> **Alignment warning:** {texto}",
        "r_secundarios": "> Ref {n} — secondary DOIs linked in the entry: {dois}",
        "r_actualizaciones": "## Retractions and corrections ({n})",
        "r_sin_actualizaciones": "None in the {n} references with a Crossref record.",
        "r_actualizacion": "- Ref {n} — {texto}",
        "r_nota_actualizaciones": "> A correction does not invalidate the citation: read it and see whether it "
                                  "changes what is cited. A retraction (in capitals) does call for a review "
                                  "of the sentence.",
        "r_metadatos": "## Printed reference vs Crossref ({n})",
        "r_sin_metadatos": "No differences in the {n} references with a Crossref record.",
        "r_metadato": "- Ref {n} (DOI {origen}) — {texto}",
        "r_nota_metadatos": "> Data in the record that does not appear in the printed reference: a typo, a "
                            "wrong DOI, or a PDF that split the number. Close it by opening the record.",
        "r_no_veredictos": "> These are **warnings, not verdicts**: a WARNING can be a figure that is in the "
                           "full text but not in the abstract. Close each one by reading the source.",
        "r_conteos": "## Counts by layer",
        "r_capa": "layer",
        "r_capa_A": "A · entity",
        "r_capa_B": "B · figure vs abstract",
        "r_capa_C": "C · figure vs full text",
        "r_capa_grupo": "group discarded",
        "r_avisos": "## WARNINGS ({n})",
        "r_ninguno": "None.",
        "r_pagina": "p.",
        "r_linea": "line",
        "r_aviso": "- **{lugar} {pagina} · layer {capa} · `{item}`** (refs {refs}) — {detalle}{alternativas}",
        "r_alternativas": "; alternatives: {lista}",
        "r_lejos": "## Layer C · OK-FAR ({n}): the figure is in the full text, but far from the context",
        "r_lejos_fila": "- {lugar} {pagina} · `{item}` (ref {refs}) — {detalle}",
        "p_refs": "REFS: {ruta}",
        "p_cotejo": "CHECK: {csv}\nSUMMARY: {md}",
        "p_capa": "  layer {capa:<6} OK {ok:<4d} OK-FAR {lejos:<4d} WARNING {aviso:<4d} "
                  "NO-DATA {sin_datos:<4d} OK-BY-PDF {por_pdf:<4d}",
        "p_total": "{filas} rows · {avisos} WARNINGS · {frases} sentences with a citation · {red} network "
                   "calls · {seg:.1f} s",
        "p_total_refs": "{n} references · {ok} DOIs resolve · {sin_doi} without a DOI · {resumen} with an "
                        "abstract · {pdf} with a local PDF · {red} network calls",
        "p_ref": "  ref {n} — {texto}",
        "p_graves": "RETRACTION OR SERIOUS NOTICE in refs: {refs}",
        "h_descripcion": "Does the reference say what the sentence claims? Reads a manuscript or article with\n"
                         "numbered citations and warns where the cited reference does not seem to say what the\n"
                         "sentence claims. It gives warnings, not verdicts: close each one by reading the\n"
                         "source. It only reads the input.\n\n"
                         "Limit: it analyses manuscripts written in English.\n\n"
                         "Exit code: 0 = no warnings · 1 = warnings or a retraction · 2 = error.",
        "h_entorno": "Environment variables:\n"
                     "  CITECHECK_PDFS     PDF folder, like --pdfs\n"
                     "  CITECHECK_INDICE   CSV index, like --index\n"
                     "  CITECHECK_CACHE    cache folder (default: ~/.cache/cite-check)\n"
                     "  CITECHECK_CORREO   contact e-mail for Crossref and NCBI (default: none)",
        "h_refs": "only the table of references (REFS_<id>_<date>.csv)",
        "h_cotejar": "table of references and check by layers (CSV and .md summary)",
        "h_entrada": ".md or .pdf file, in English and with numbered citations",
        "h_lang": "language of messages, report and columns (default: es)",
        "h_salida": "output folder (default: the current one)",
        "h_id": "identifier for the file names (default: the input's name)",
        "h_pdfs": "folder with the PDFs of the references, for layer C",
        "h_indice": "CSV with the columns doi and file; without it, the DOI is looked for on the first page "
                    "of each PDF",
        "h_sin_red": "do not use the network: only what is in the cache",
        "h_capas": "layers to run: A (entity), B (abstract), C (full text); default: A,B,C",
        "h_estilo": "citation style: auto, paren (1), bracket [1] (also corchete) or super; \"super\" is "
                    "experimental, with low reliability",
        "h_ventana": "sentences without a citation that inherit the one of the next sentence that has it (default: 0)",
        "h_ignorar": "exact acronyms that layer A does not check, separated by commas",
        "h_ignorar_archivo": "list of generic acronyms, one per line; it also covers their variants with a "
                             "suffix (LDL covers LDL-C); can be repeated",
        "h_unidades_archivo": "list of units to add, one per line; can be repeated",
        "h_solo_avisos": "write only the WARNING rows to the CSV",
        "h_max_refs": "groups with more references are discarded as NO-DATA (default: 6)",
        "m_archivo": "FILE", "m_carpeta": "FOLDER", "m_lista": "LIST", "m_numero": "N",
    },
}
IDIOMA = "es"                                      # lo fija `main` con --lang


def tr(clave, **datos):
    return TEXTOS[IDIOMA][clave].format(**datos)


def val(valor):
    """Valor canónico → el que se escribe en el idioma activo."""
    return TEXTOS[IDIOMA]["valores"].get(valor, valor)


class ErrorDeUso(Exception):
    """Error que se le explica al usuario sin traza; sale con código 2."""


def nota(clave, **datos):
    print(tr(clave, **datos), file=sys.stderr)


# ---------- utilidades ----------
def sin_acentos(s):
    s = unicodedata.normalize("NFKD", s or "")
    return "".join(c for c in s if not unicodedata.combining(c))


def norm(s):
    """Minúsculas sin acentos ni marcas, para comparar títulos y resúmenes."""
    s = re.sub(r"<[^>]+>", " ", sin_acentos(s or ""))
    return re.sub(r"[^a-z0-9]+", " ", s.lower()).strip()


def nombre_nfc(s):
    """Nombre de archivo comparable: macOS y un CSV pueden guardar el mismo acento de dos formas."""
    return re.sub(r"\s+", " ", unicodedata.normalize("NFC", s or "")).strip()


def limpiar_doi(d):
    d = (d or "").strip().rstrip(".,;:")
    d = re.sub(r"^(https?://)?(dx\.)?doi\.org/", "", d, flags=re.I)
    d = re.sub(r"(\.pdf|/full|/abstract)$", "", d, flags=re.I)
    while d.endswith(")") and d.count("(") < d.count(")"):
        d = d[:-1]
    return d


def doi_seguro(d):
    return re.sub(r"[^A-Za-z0-9._-]", "_", d or "sin-doi")


def md5(p):
    h = hashlib.md5()
    with open(str(p), "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def recortar(s, n):
    s = re.sub(r"\s+", " ", str(s or "")).strip()
    return s[:n]


def carpeta_cache():
    return Path(os.environ.get("CITECHECK_CACHE") or "~/.cache/cite-check").expanduser()


def importar_pypdf():
    try:
        import pypdf
    except ImportError:
        raise ErrorDeUso(tr("falta_pypdf"))
    # sus avisos sobre PDF mal formados son cientos en una carpeta grande y tapan los de aquí
    logging.getLogger("pypdf").setLevel(logging.ERROR)
    return pypdf


def leer_lista(ruta):
    """Líneas de una lista del usuario, sin vacías ni comentarios «#»."""
    try:
        texto = Path(ruta).expanduser().read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError) as e:
        raise ErrorDeUso(tr("archivo_ilegible", ruta=ruta, error=e.__class__.__name__))
    lineas = (l.split("#", 1)[0].strip() for l in texto.splitlines())
    return [l for l in lineas if l]


# ---------- lectura de la entrada ----------
def _furniture(paginas):
    """Cabeceras y pies repetidos: normalizando los dígitos, la misma línea en ≥3 páginas.

    pypdf intercala el encabezado de cada página en medio del texto, y ese encabezado suele traer
    el DOI del propio artículo: sin quitarlo, las referencias que cruzan un salto de página
    heredarían el DOI del documento en vez del suyo.
    """
    c = Counter()
    for t in paginas:
        ls = [l.strip() for l in t.split("\n") if l.strip()]
        for l in ls[:2] + ls[-2:]:
            c[re.sub(r"\d+", "#", l)] += 1
    return {k for k, v in c.items() if v >= 3 and len(k) < 200}


def leer_entrada(ruta):
    """Devuelve (texto_con_saltos, bloques) donde bloques = [(inicio, numero_de_pagina)].

    En .pdf el número es la página; en .md, el número de línea. El texto conserva los saltos
    de línea (los necesita el parser de referencias) y separa páginas con «\\n\\f».
    """
    p = Path(ruta)
    if not p.is_file():
        raise ErrorDeUso(tr("no_existe", ruta=ruta))
    if p.suffix.lower() == ".pdf":
        pypdf = importar_pypdf()
        try:
            r = pypdf.PdfReader(str(p))
            if r.is_encrypted:
                r.decrypt("")
            paginas = [(pg.extract_text() or "") for pg in r.pages]
        except Exception as e:
            raise ErrorDeUso(tr("entrada_ilegible", error=e.__class__.__name__))
        fur = _furniture(paginas)
        limpias = ["\n".join(l for l in t.split("\n")
                             if re.sub(r"\d+", "#", l.strip()) not in fur) for t in paginas]
        partes, bloques, off = [], [], 0
        for i, t in enumerate(limpias):
            bloques.append((off, i + 1))
            partes.append(t)
            off += len(t) + 2                      # el "\n\f" que las une
        return "\n\f".join(partes), bloques
    texto = p.read_text(encoding="utf-8", errors="ignore")
    bloques, off = [], 0
    for i, l in enumerate(texto.split("\n")):
        bloques.append((off, i + 1))
        off += len(l) + 1
    return texto, bloques


def pagina_de(bloques, offset):
    i = bisect_right([b[0] for b in bloques], offset) - 1
    return bloques[max(0, i)][1]


def aplanar(texto):
    """Une los guiones de corte de línea y convierte los saltos en espacios.

    Devuelve (texto_plano, mapa) donde mapa[i] = offset en el texto original del carácter i,
    para poder seguir diciendo en qué página cae cada frase.
    """
    texto = texto.replace("\f", " ")
    salida, mapa, i, n = [], [], 0, len(texto)
    while i < n:
        c = texto[i]
        if c == "-" and i + 1 < n and texto[i + 1] == "\n":
            j = i + 2
            while j < n and texto[j] in " \t":
                j += 1
            if j < n and texto[j].isalpha() and i > 0 and texto[i - 1].isalpha():
                i = j                              # «recommen-\ndations» → «recommendations»
                continue
        if c in "\n\r\t":
            if salida and salida[-1] != " ":
                salida.append(" ")
                mapa.append(i)
            i += 1
            continue
        salida.append(c)
        mapa.append(i)
        i += 1
    return "".join(salida), mapa


# ---------- sección de referencias ----------
RE_CROSSREF = re.compile(r"\[\s*CrossRef\s*\]", re.I)
RE_PUBMED = re.compile(r"\[\s*PubMed\s*\]", re.I)
RE_MARCADOR = re.compile(r"\[\s*(?:CrossRef|PubMed|Google Scholar)\s*\]", re.I)
RE_URI_DOI = re.compile(r"(?i)(?:dx\.)?doi\.org/(.+)$")
RE_URI_PMID = re.compile(r"(?i)(?:pubmed\.ncbi\.nlm\.nih\.gov|ncbi\.nlm\.nih\.gov/pubmed)/(\d+)")

# Texto plano («References», «5. Referencias:») y Markdown («## References», «**References**»).
RE_ENCABEZADO = re.compile(r"(?im)^[ \t\f]*(?:#{1,6}[ \t]+)?(?:\*\*[ \t]*)?(?:\d{1,2}[.)][ \t]*)?"
                           r"(references|referencias)\b[ \t]*:?[ \t]*(?:\*\*[ \t]*:?[ \t]*)?(?:#+[ \t]*)?$")
RE_MARCA = re.compile(r"(?m)^[ \t\f]*(\d{1,3})\.[ \t]+")


def cortar_referencias(texto):
    """(cuerpo, referencias, offset) usando el ÚLTIMO encabezado «References/Referencias».

    El offset es el del primer carácter de la sección en el texto completo: hace falta para
    saber en qué página empiezan las referencias y desde dónde leer las anotaciones de enlace.
    """
    ms = list(RE_ENCABEZADO.finditer(texto))
    if not ms:
        m = re.search(r"(?im)^[ \t]*references are listed below.*$", texto)
        ms = [m] if m else []
    if ms:
        i = ms[-1].start()
        return texto[:i], texto[ms[-1].end():], ms[-1].end()
    # sin encabezado: última línea «1. Mayúscula» con ≥10 marcas consecutivas detrás
    for m in reversed(list(re.finditer(r"(?m)^[ \t\f]*1\.[ \t]+[A-Z]", texto))):
        cola = texto[m.start():]
        nums = [int(x.group(1)) for x in RE_MARCA.finditer(cola)]
        seguidas, esperado = 0, 1
        for x in nums:
            if x == esperado:
                seguidas, esperado = seguidas + 1, esperado + 1
        if seguidas >= 10:
            return texto[:m.start()], cola, m.start()
    return texto, "", len(texto)


# Fin de la última referencia: un renglón en blanco o un encabezado de Markdown.
RE_FIN_ENTRADA = re.compile(r"\n[ \t]*(?=\n)|\n(?=[ \t]*#{1,6}[ \t])")


def fin_ultima_entrada(refs, ini):
    """Dónde acaba la última referencia: lo que sigue (tablas, pies de figura) no es suyo.

    Importa por privacidad: sin DOI, el texto de la referencia viaja a Crossref. Solo se corta si
    lo anterior ya trae un año, para no partir una referencia con renglones en blanco por dentro.
    """
    for m in RE_FIN_ENTRADA.finditer(refs, ini):
        if re.search(r"\b(?:19|20)\d{2}\b", refs[ini:m.start()]):
            return m.start()
    return len(refs)


def entradas_referencias(refs):
    """({n: texto}, {n: offset}) partiendo por «n. » solo cuando n es consecutivo al anterior.

    El texto conserva los marcadores «[CrossRef]»/«[PubMed]»: se cuentan para alinear los
    enlaces del PDF y se quitan después, antes de cualquier consulta bibliográfica.
    """
    marcas, esperado = [], 1
    for m in RE_MARCA.finditer(refs):
        if int(m.group(1)) == esperado:
            marcas.append((esperado, m.end()))
            esperado += 1
    salida, posiciones = {}, {}
    for k, (n, ini) in enumerate(marcas):
        fin = fin_ultima_entrada(refs, ini) if k + 1 >= len(marcas) else refs.rfind("\n", ini, marcas[k + 1][1])
        crudo = refs[ini:fin if fin > ini else len(refs)]
        salida[n] = re.sub(r"\s+", " ", re.sub(r"(\w)-\n(\w)", r"\1\2", crudo)).strip()
        posiciones[n] = ini
    return salida, posiciones


# ---------- enlaces del PDF ----------
def enlaces_pdf(ruta, pagina_desde):
    """(cola_doi, cola_pmid, doi_propio, todos_doi) leyendo /Annots → /A → /URI en orden de lectura.

    Algunas revistas no imprimen el DOI en la bibliografía: lo cuelgan de la etiqueta «[CrossRef]»,
    y el PMID de «[PubMed]». Ordenando las anotaciones por posición (y descendente, x ascendente)
    las colas salen en el mismo orden que las entradas. El DOI del propio artículo va enlazado en
    el pie de cada página: se descarta por aparecer en ≥3 páginas.

    `todos_doi` es la lista completa de DOI enlazados del documento (sin el propio, sin repetir,
    en orden de lectura): sirve para completar un DOI impreso que el PDF cortó.
    """
    pypdf = importar_pypdf()
    try:
        lector = pypdf.PdfReader(str(ruta))
    except Exception as e:
        nota("enlaces_ilegibles", error=e.__class__.__name__)
        return [], [], "", []
    porpag, paginas_doi = {}, {}
    for i, pg in enumerate(lector.pages):
        try:
            anotaciones = pg.get("/Annots") or []
        except Exception:
            anotaciones = []
        fila = []
        for a in anotaciones:
            try:
                o = a.get_object()
                accion = o.get("/A")
                uri = accion.get_object().get("/URI") if accion else None
                if not uri:
                    continue
                rect = [float(x) for x in o.get("/Rect", [0, 0, 0, 0])]
            except Exception:
                continue
            uri = urllib.parse.unquote(str(uri))
            m = RE_URI_DOI.search(uri)
            if m:
                d = limpiar_doi(m.group(1)).lower()
                if d.startswith("10."):
                    fila.append((-max(rect[1], rect[3]), min(rect[0], rect[2]), "doi", d))
                    paginas_doi.setdefault(d, set()).add(i + 1)
                continue
            m = RE_URI_PMID.search(uri)
            if m:
                fila.append((-max(rect[1], rect[3]), min(rect[0], rect[2]), "pmid", m.group(1)))
        fila.sort()
        porpag[i + 1] = fila
    repetidos = [(len(v), k) for k, v in paginas_doi.items() if len(v) >= 3]
    propio = max(repetidos)[1] if repetidos else ""
    cola_doi, cola_pmid, todos = [], [], []
    for pag in sorted(porpag):
        for _, _, tipo, valor in porpag[pag]:
            if tipo == "doi" and valor != propio and valor not in todos:
                todos.append(valor)
        if pag < pagina_desde:
            continue
        for _, _, tipo, valor in porpag[pag]:
            if tipo == "doi":
                if valor != propio:
                    cola_doi.append(valor)
            else:
                cola_pmid.append(valor)
    return cola_doi, cola_pmid, propio, todos


def completar_por_prefijo(doi, enlaces, red, apellido, anios):
    """(doi_completo, msg_crossref) para un DOI impreso que el PDF cortó a mitad de renglón.

    pypdf corta el DOI en el salto de línea («10.5555/», «10.5555/bor»): la señal de que está
    cortado es que sea prefijo ESTRICTO de algún enlace doi.org del propio documento. Con un
    solo candidato se toma ese; con varios se pide a Crossref el que comparta apellido del primer
    autor y año con la entrada.
    """
    d = limpiar_doi(doi or "").lower()
    if not d:
        return "", None
    cand = [x for x in (enlaces or []) if x.startswith(d) and x != d]
    if not cand:
        return "", None
    if len(cand) == 1:
        return cand[0], None                        # lo confirma el Crossref de siempre
    # El año impreso (fascículo) y el `issued` de Crossref (publicación en línea) difieren en un
    # año con frecuencia. La tolerancia ±1 se aplica SOLO aquí, donde el candidato sale de un
    # enlace doi.org del propio PDF y además debe coincidir el apellido del primer autor; la
    # búsqueda bibliográfica de `resolver_referencias` sigue exigiendo el año exacto.
    vecinos = set()
    for a in anios:
        vecinos.update((a, str(int(a) - 1), str(int(a) + 1)))
    for c in cand:
        m = red.crossref(c)
        if not isinstance(m, dict):
            continue
        familias = [norm(a.get("family", "")) for a in (m.get("author") or [])]
        yr = str((((m.get("issued") or {}).get("date-parts") or [[None]])[0] or [""])[0])
        if apellido and any(apellido in f for f in familias if f) and yr in vecinos:
            return c, m
    return "", None


def alinear_enlaces(entradas, cola_doi, cola_pmid):
    """({n: [doi…]}, {n: pmid}, [avisos]) consumiendo las colas según los marcadores de cada entrada.

    Cada entrada consume tantos DOI como marcadores «[CrossRef]» tenga y tantos PMID como
    «[PubMed]». Sin marcadores, solo se asigna uno por entrada si las cuentas cuadran exactamente;
    si no cuadran no se asigna nada y el DOI queda para Crossref bibliográfico.
    """
    ns = sorted(entradas)
    cuenta_doi = [len(RE_CROSSREF.findall(entradas[n])) for n in ns]
    cuenta_pm = [len(RE_PUBMED.findall(entradas[n])) for n in ns]
    dois, pmids, avisos = {}, {}, []
    if sum(cuenta_doi) and sum(cuenta_doi) == len(cola_doi):
        i = 0
        for x, k in zip(ns, cuenta_doi):
            if k:
                dois[x] = cola_doi[i:i + k]
            i += k
    elif not sum(cuenta_doi) and len(cola_doi) == len(ns):
        for x, d in zip(ns, cola_doi):
            dois[x] = [d]
    elif cola_doi:
        avisos.append(tr("enlaces_doi", enlaces=len(cola_doi), marcadores=sum(cuenta_doi), entradas=len(ns)))
    if sum(cuenta_pm) and sum(cuenta_pm) == len(cola_pmid):
        i = 0
        for x, k in zip(ns, cuenta_pm):
            if k:
                pmids[x] = cola_pmid[i]
            i += k
    elif not sum(cuenta_pm) and len(cola_pmid) == len(ns):
        for x, v in zip(ns, cola_pmid):
            pmids[x] = v
    elif cola_pmid:
        avisos.append(tr("enlaces_pmid", enlaces=len(cola_pmid), marcadores=sum(cuenta_pm)))
    return dois, pmids, avisos


# ---------- red con caché ----------
def correo_contacto():
    return (os.environ.get("CITECHECK_CORREO") or "").strip()


def agente():
    correo = correo_contacto()
    return "cite-check/%s (+%s%s)" % (VERSION, URL_PROYECTO, "; mailto:" + correo if correo else "")


def pmcid_de_pubmed(xml, pmid):
    """PMCID del propio artículo según el XML de PubMed; "" si no tiene; None si no se puede saber.

    Solo cuenta la primera lista de identificadores, y solo si es la de este PMID: la bibliografía del
    artículo lleva las suyas, con el PMCID de otros."""
    m = re.search(r"<ArticleIdList>(.*?)</ArticleIdList>", xml, re.S)
    ids = dict(re.findall(r'<ArticleId IdType="(\w+)">([^<]*)</ArticleId>', m.group(1))) if m else {}
    return ids.get("pmc", "").strip() if ids.get("pubmed", "").strip() == pmid else None


def identificacion_ncbi():
    """NCBI pide que cada herramienta se nombre en la URL; el correo, solo si el usuario lo dio."""
    correo = correo_contacto()
    return "&tool=cite-check" + ("&email=" + urllib.parse.quote(correo) if correo else "")


def clave_pubmed(doi, pmid):
    return doi_seguro(doi) if doi else ("pmid_" + (pmid or "sin"))


class Red(object):
    def __init__(self, sin_red):
        self.sin_red = sin_red
        self.llamadas = 0
        self.ultimo_pubmed = 0.0

    def _cache(self, sub, clave):
        d = carpeta_cache() / sub
        d.mkdir(parents=True, exist_ok=True)
        return d / (clave + ".json")

    def _leer(self, sub, clave):
        f = self._cache(sub, clave)
        if f.is_file():
            try:
                return json.loads(f.read_text(encoding="utf-8"))
            except Exception:
                return None
        return None

    def _guardar(self, sub, clave, dato):
        try:
            self._cache(sub, clave).write_text(json.dumps(dato, ensure_ascii=False), encoding="utf-8")
        except Exception:
            pass

    def _bajar(self, url, texto=False, intentos=3, espera=20):
        req = urllib.request.Request(url, headers={"User-Agent": agente()})
        err = "error"
        for intento in range(intentos):
            try:
                self.llamadas += 1
                with urllib.request.urlopen(req, timeout=espera) as r:
                    crudo = r.read().decode("utf-8", errors="ignore")
                return crudo if texto else json.loads(crudo)
            except urllib.error.HTTPError as e:
                if e.code == 404:
                    return "404"
                err = "HTTP %s" % e.code
                time.sleep(2 * (intento + 1))
            except Exception as e:
                err = e.__class__.__name__
                time.sleep(2 * (intento + 1))
        nota("red_muda", error=err, url=url[:90])
        return None

    def crossref(self, doi):
        """message de Crossref para un DOI. '404' si no existe; None si no se pudo saber."""
        clave = doi_seguro(doi)
        c = self._leer("crossref", clave)
        if c is not None:
            return c
        if self.sin_red:
            return None
        d = self._bajar("https://api.crossref.org/works/" + urllib.parse.quote(doi, safe=""))
        if d == "404":
            self._guardar("crossref", clave, "404")
            return "404"
        if isinstance(d, dict) and "message" in d:
            self._guardar("crossref", clave, d["message"])
            return d["message"]
        return None

    def crossref_bibliografico(self, consulta):
        clave = hashlib.md5(consulta.encode("utf-8")).hexdigest()
        c = self._leer("crossref_bib", clave)
        if c is not None:
            return None if c == "vacio" else c
        if self.sin_red:
            return None
        d = self._bajar("https://api.crossref.org/works?rows=1&query.bibliographic="
                        + urllib.parse.quote(consulta))
        if not isinstance(d, dict):
            return None
        items = d.get("message", {}).get("items") or []
        self._guardar("crossref_bib", clave, items[0] if items else "vacio")
        return items[0] if items else None

    def crossref_correcciones(self, titulo):
        """Avisos de corrección publicados como registro aparte, buscados por título («Erratum:
        <título>», «Correction to: <título>»…). Adaptado de Science-Skill (ver LICENSE-TERCEROS)."""
        clave = hashlib.md5(("err|" + titulo).encode("utf-8")).hexdigest()
        c = self._leer("crossref_err", clave)
        if c is not None:
            return [] if c == "vacio" else c
        if self.sin_red:
            return []
        d = self._bajar("https://api.crossref.org/works?rows=5&select=DOI,title,type&query.bibliographic="
                        + urllib.parse.quote("Erratum " + titulo[:300]))
        if not isinstance(d, dict):
            return []
        items = d.get("message", {}).get("items") or []
        self._guardar("crossref_err", clave, items or "vacio")
        return items

    def texto_libre_pmc(self, doi, pmid=""):
        """Texto completo de acceso abierto en PMC (resumen, cuerpo y tablas; sin la bibliografía,
        que mete años y páginas ajenos): PMCID → JATS con efetch. Devuelve (pmcid, texto) o ("", "").
        El PMCID sale de lo que `pubmed()` ya guardó; el convertidor de PMC queda para lo que PubMed no
        resuelve, porque responde 429 a cerca de un tercio de las consultas aunque vayan espaciadas.
        El lector de JATS está adaptado de Science-Skill (ver LICENSE-TERCEROS)."""
        clave = doi_seguro(doi or ("pmid-" + pmid))
        d = carpeta_cache() / "pmc"
        d.mkdir(parents=True, exist_ok=True)
        f = d / (clave + ".txt")
        if f.is_file():
            pmcid, _, texto = f.read_text(encoding="utf-8", errors="ignore").partition("\n")
            return (pmcid, texto) if pmcid else ("", "")
        if self.sin_red:
            return "", ""
        pmcid = (self._leer("pubmed", clave_pubmed(doi, pmid)) or {}).get("pmcid")
        if pmcid is None:
            self._pausa_pubmed()
            j = self._bajar("https://pmc.ncbi.nlm.nih.gov/tools/idconv/api/v1/articles/?format=json&ids="
                            + urllib.parse.quote(doi or pmid, safe="") + identificacion_ncbi(), espera=15)
            if not isinstance(j, dict):
                return "", ""                   # sin respuesta: no se guarda, se reintenta otro día
            recs = j.get("records") or []
            pmcid = (recs[0].get("pmcid") or "") if recs else ""
        texto, completo = "", True
        if pmcid:
            self._pausa_pubmed()
            xml = self._bajar("https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi?db=pmc&id="
                              + pmcid.replace("PMC", "") + identificacion_ncbi(),
                              texto=True, intentos=2, espera=20)
            if not isinstance(xml, str) or xml == "404" or not xml.lstrip().startswith("<"):
                completo = False
            else:
                import xml.etree.ElementTree as ET
                try:
                    raiz = ET.fromstring(xml)
                    partes = []
                    for ruta in (".//front//abstract", ".//body", ".//floats-group"):
                        for el in raiz.findall(ruta):
                            partes.append(" ".join(x.strip() for x in el.itertext() if x.strip()))
                    texto = re.sub(r"\s+", " ", " ".join(partes)).strip()
                    # la editorial que no permite el XML deja solo el resumen: no cuenta como texto
                    if not raiz.findall(".//body"):
                        texto = ""
                except ET.ParseError:
                    texto = ""
        if completo:
            try:
                f.write_text((pmcid if texto else "") + "\n" + texto, encoding="utf-8")
            except Exception:
                pass
        return (pmcid, texto) if texto else ("", "")

    def _pausa_pubmed(self):
        espera = 0.34 - (time.time() - self.ultimo_pubmed)
        if espera > 0:
            time.sleep(espera)
        self.ultimo_pubmed = time.time()

    def pubmed(self, doi, pmid_dado=""):
        """(pmid, texto) con título + AbstractText etiquetados. ('','') si no hay.

        Con `pmid_dado` (el del enlace [PubMed] del PDF) se salta `esearch` y se va directo a
        `efetch`: una llamada menos y sin el riesgo de que el DOI no esté indizado.
        """
        clave = clave_pubmed(doi, pmid_dado)
        c = self._leer("pubmed", clave)
        if c is not None:
            return c.get("pmid", ""), c.get("texto", "")
        if self.sin_red:
            return "", ""
        pmid, completo = pmid_dado, True
        if not pmid:
            self._pausa_pubmed()
            j = self._bajar("https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esearch.fcgi?db=pubmed&term="
                            + urllib.parse.quote(doi) + "%5Bdoi%5D&retmode=json" + identificacion_ncbi())
            if isinstance(j, dict):
                lista = j.get("esearchresult", {}).get("idlist") or []
                pmid = lista[0] if lista else ""
            else:
                completo = False
        texto, pmcid = "", None
        if pmid:
            self._pausa_pubmed()
            x = self._bajar("https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi?db=pubmed&id="
                            + pmid + "&retmode=xml" + identificacion_ncbi(), texto=True)
            if isinstance(x, str) and x != "404":
                pmcid = pmcid_de_pubmed(x, pmid)
                partes = [re.sub(r"<[^>]+>", " ", t) for t in
                          re.findall(r"<ArticleTitle[^>]*>(.*?)</ArticleTitle>", x, re.S)]
                for m in re.finditer(r"<AbstractText([^>]*)>(.*?)</AbstractText>", x, re.S):
                    et = re.search(r'Label="([^"]*)"', m.group(1))
                    partes.append(((et.group(1) + ": ") if et else "") + re.sub(r"<[^>]+>", " ", m.group(2)))
                # PubMed manda «12.3&#x2009;%»: sin traducirlo, la cifra no se reconoce
                texto = re.sub(r"\s+", " ", html.unescape(" ".join(partes))).strip()
            else:
                completo = False
        if completo:                               # un fallo de red no es «sin resumen»: se reintenta
            dato = {"pmid": pmid, "texto": texto}
            if pmcid is not None:
                dato["pmcid"] = pmcid
            self._guardar("pubmed", clave, dato)
        return pmid, texto


def texto_pdf_local(ruta):
    """Texto completo del PDF con «\\f» entre páginas, cacheado por md5."""
    d = carpeta_cache() / "pdf"
    d.mkdir(parents=True, exist_ok=True)
    f = d / (md5(ruta) + ".txt")
    if f.is_file():
        return f.read_text(encoding="utf-8", errors="ignore")
    pypdf = importar_pypdf()
    try:
        r = pypdf.PdfReader(str(ruta))
        if r.is_encrypted:
            try:
                r.decrypt("")
            except Exception:
                return ""
        t = "\f".join((pg.extract_text() or "") for pg in r.pages)
    except Exception as e:
        nota("pdf_ilegible", error=e.__class__.__name__, nombre=ruta.name)
        t = ""
    try:
        f.write_text(t, encoding="utf-8")
    except Exception:
        pass
    return t


# ---------- carpeta de PDF ----------
def doi_propio_de(ruta):
    """DOI del propio artículo según su PDF, o "" si no se puede saber.

    La primera página puede llevar también el DOI de una referencia o de un artículo comentado.
    Lo que confirma al propio es que el PDF lo declare en sus metadatos o lo enlace en el pie de
    cada página (≥3). Sin confirmación manda lo que declare el PDF y, si no declara nada, el
    primero impreso.
    """
    pypdf = importar_pypdf()
    try:
        lector = pypdf.PdfReader(str(ruta))
        # Oxford y Karger imprimen la dirección del artículo, que añade su número interno al DOI
        # («…/doi/10.1093/revista/abc123/7654321»)
        impresos = [re.sub(r"^(10\.(?:1093|1159)/.+)/\d{6,}$", r"\1", d)
                    for d in _dois_en(lector.pages[0].extract_text() or "")]
    except Exception:
        return ""
    metadatos = []
    try:
        metadatos += _dois_en(" ".join(str(v) for v in (lector.metadata or {}).values()))
    except Exception:
        pass
    try:
        xmp = lector.trailer["/Root"]["/Metadata"].get_object().get_data()
        metadatos += _dois_en(xmp.decode("utf-8", errors="ignore"))
    except Exception:
        pass                                       # sin XMP: lo normal en muchos PDF

    def confirmado(candidatos):
        # por prefijo: pypdf a veces pega al DOI impreso la palabra siguiente
        return next((c for d in impresos for c in candidatos if d.startswith(c)), "")
    propio = confirmado(metadatos)
    if propio:
        return propio
    try:
        enlazado = enlaces_pdf(ruta, 1)[2]
    except Exception:                              # una página dañada no debe tirar toda la carpeta
        enlazado = ""
    if enlazado and confirmado([enlazado]):
        return enlazado
    return (metadatos + impresos + [enlazado])[0]


def _dois_en(texto):
    return [limpiar_doi(m.group(0)).lower() for m in DOI_RE.finditer(texto)]


def leer_indice(ruta, pdfs):
    """[(doi, Path)] de las filas del CSV cuyo archivo está en la carpeta, y cuántas no están."""
    try:
        with open(str(Path(ruta).expanduser()), encoding="utf-8-sig", newline="") as f:
            lector = csv.DictReader(f)
            columnas = {(c or "").strip().lower(): c for c in (lector.fieldnames or [])}
            filas = list(lector)
    except (OSError, UnicodeDecodeError, csv.Error) as e:
        raise ErrorDeUso(tr("archivo_ilegible", ruta=ruta, error=e.__class__.__name__))
    c_doi, c_archivo = columnas.get("doi"), columnas.get("archivo") or columnas.get("file")
    if not c_doi or not c_archivo:
        raise ErrorDeUso(tr("indice_columnas", ruta=ruta))
    en_disco = {nombre_nfc(p.name): p for p in pdfs}
    pares, faltan = [], 0
    for r in filas:
        d = limpiar_doi(re.sub(r"\s+", "", r[c_doi] or "")).lower()
        p = en_disco.get(nombre_nfc(r[c_archivo]))
        if d and p:
            pares.append((d, p))
        elif d:
            faltan += 1
    return pares, faltan


def mapa_de_pdfs(carpeta, indice):
    """{doi en minúsculas: (Path, "indice" o "detectado")} de los PDF de la carpeta."""
    if not carpeta:
        if indice:
            nota("indice_sin_pdfs")
        return {}
    raiz = Path(carpeta).expanduser()
    if not raiz.is_dir():
        raise ErrorDeUso(tr("sin_carpeta", ruta=carpeta))
    importar_pypdf()                               # mejor saberlo antes de gastar llamadas de red
    pdfs = sorted((p for p in raiz.iterdir() if p.suffix.lower() == ".pdf"
                   and not p.name.startswith(".") and p.is_file()), key=lambda p: nombre_nfc(p.name))
    if indice:
        pares, faltan = leer_indice(indice, pdfs)
        origen = "indice"
    else:
        nota("detectando", n=len(pdfs))
        pares = [(d, p) for d, p in ((doi_propio_de(p), p) for p in pdfs) if d]
        origen = "detectado"
    mapa = {}
    for d, p in pares:
        if d in mapa and mapa[d][0] != p:
            nota("doi_repetido", doi=d, queda=mapa[d][0].name, fuera=p.name)
        mapa.setdefault(d, (p, origen))
    if indice:
        nota("indice_leido", dois=len(mapa), faltan=faltan)
    else:
        nota("detectados", dois=len(pares), n=len(pdfs))
    return mapa


# ---------- referencias: DOI y metadatos ----------
TIPOS_GRAVES = ("retraction", "partial_retraction", "withdrawal", "removal", "expression_of_concern")
RE_NOTA_CORR = re.compile(r"^\s*(erratum|corrigendum|correction|errata|addendum|notice of retraction|"
                          r"retraction(?:\s+note)?)(?:\s+(?:to|for|of))?\s*[:\-–]?\s*(.*)$", re.I)


def actualizaciones_de(msg, red):
    """Retractaciones y correcciones de un registro Crossref: campo `updated-by` (lo llena la
    editorial y Retraction Watch), título que empieza con «RETRACTED» y avisos de corrección
    sueltos buscados por título. Devuelve [(tipo, doi, fuente)] sin repetir. Adaptado de
    Science-Skill (ver LICENSE-TERCEROS)."""
    vistos, out = set(), []

    def poner(tipo, doi, fuente):
        k = (tipo, (doi or "").lower())
        if k not in vistos:
            vistos.add(k)
            out.append((tipo, doi or "", fuente))
    for u in msg.get("updated-by") or []:
        poner((u.get("type") or "").lower() or "update", u.get("DOI", ""), u.get("source", ""))
    titulo = re.sub(r"<[^>]+>", " ", (msg.get("title") or [""])[0] or "").strip()
    if re.match(r"\s*retracted\b", titulo, re.I):
        poner("retraction", "", "título")
    if titulo and len(titulo) > 20:
        from difflib import SequenceMatcher
        propio = limpiar_doi(msg.get("DOI", "")).lower()
        for it in red.crossref_correcciones(titulo):
            t = re.sub(r"<[^>]+>", " ", (it.get("title") or [""])[0] or "").strip()
            m = RE_NOTA_CORR.match(t)
            if not m or limpiar_doi(it.get("DOI", "")).lower() == propio:
                continue
            resto, propio_t = norm(m.group(2)), norm(titulo)
            # mismo arranque: evita «Correction to: Systematic Review for the <título>», que es
            # otro artículo con un título que contiene al citado
            if resto[:30] == propio_t[:30] and SequenceMatcher(None, resto, propio_t).ratio() >= 0.9:
                tipo = "retraction" if "retraction" in m.group(1).lower() else "correction"
                poner(tipo, limpiar_doi(it.get("DOI", "")), "búsqueda-título")
    return out


def comparar_metadatos(msg, t):
    """¿Aparecen en la referencia impresa el primer autor, el año, el volumen y la primera página
    del registro Crossref? Se busca cada dato en el texto, sin desarmar la cita. Los números se
    buscan también en el texto sin espacios, por el kerning de los PDF. Devuelve
    [(gravedad, campo, detalle)]. Adaptado de Science-Skill (ver LICENSE-TERCEROS)."""
    out = []
    plano = re.sub(r"\s+", "", t)

    def esta_num(v):
        pat = r"(?<![0-9A-Za-z])%s(?![0-9])" % re.escape(v)
        return bool(re.search(pat, t, re.I) or re.search(pat, plano, re.I))

    def llano(x):
        # ø, æ, ß, ł… no se descomponen con NFKD: se pasan a mano antes de `norm`
        for a, b in (("ø", "o"), ("Ø", "O"), ("æ", "ae"), ("Æ", "Ae"), ("ß", "ss"), ("ł", "l"),
                     ("Ł", "L"), ("đ", "d"), ("’", "'")):
            x = x.replace(a, b)
        return re.sub(r"[^a-z0-9]", "", norm(re.sub(r"\([^)]*\)", " ", x)))
    autores = msg.get("author") or []
    cabeza = llano(t[:160])
    nombres = [llano(a.get("family") or a.get("name") or "") for a in autores]
    nombres = [x for x in nombres if len(x) >= 3]
    # vale cualquier autor del registro al inicio de la cita: el impreso puede abrir con el grupo
    # colaborador o con su primer firmante, y ambos son correctos
    if nombres and not any(x in cabeza for x in nombres):
        primero = autores[0].get("family") or autores[0].get("name") or ""
        colectivo = re.compile(r"collaborat|group|trialists|investigators|consortium|committee|"
                               r"society|association|task force|writing", re.I)
        # autor colectivo de un lado y firmantes del otro: no es error de la cita
        if colectivo.search(primero) or colectivo.search(t[:120]):
            out.append(("leve", "primer_autor", tr("autor_colectivo", autor=primero)))
        else:
            out.append(("AVISO", "primer_autor", tr("autor_ausente", autor=primero)))
    anios = set()
    for k in ("published-print", "published-online", "issued", "published"):
        dp = ((msg.get(k) or {}).get("date-parts") or [[None]])[0]
        if dp and dp[0]:
            anios.add(int(dp[0]))
    impresos = set(int(x) for x in re.findall(r"(?<!\d)((?:19|20)\d{2})(?!\d)", t))
    if anios and impresos and not (anios & impresos):
        cerca = min(abs(a - b) for a in anios for b in impresos) <= 1
        out.append(("leve" if cerca else "AVISO", "año",
                    tr("anio_distinto", impreso="/".join(map(str, sorted(impresos))),
                       registro="/".join(map(str, sorted(anios)))) + (tr("anio_cerca") if cerca else "")))
    vol = str(msg.get("volume") or "").strip()
    if vol and re.fullmatch(r"[0-9A-Za-z]{1,6}", vol) and not esta_num(vol):
        out.append(("AVISO", "volumen", tr("dato_crossref", valor=vol)))
    pag = str(msg.get("page") or "").strip()
    p1 = re.split(r"[-–]", pag)[0].strip() if pag else ""
    if not p1:
        p1 = str(msg.get("article-number") or "").strip()
    if p1 and re.fullmatch(r"[0-9A-Za-z.]{1,12}", p1) and not esta_num(p1):
        out.append(("AVISO", "primera_pagina", tr("dato_crossref", valor=p1)))
    return out


def resolver_referencias(entradas, red, mapa_pdf, doi_enlace=None, pmid_enlace=None, doi_todos=None):
    """Orden de resolución del DOI: impreso en el texto (completado por prefijo si el PDF lo
    cortó) → enlace del PDF → Crossref bibliográfico."""
    doi_enlace, pmid_enlace = doi_enlace or {}, pmid_enlace or {}
    doi_todos = doi_todos or []
    refs = {}
    for n in sorted(entradas):
        # los marcadores [CrossRef]/[PubMed] ya cumplieron su papel al alinear los enlaces: fuera
        # del texto antes de consultar nada, o ensucian la búsqueda bibliográfica y el texto_ref
        t = re.sub(r"\s{2,}", " ", RE_MARCADOR.sub(" ", entradas[n])).strip()
        fila = {"n": n, "doi": "", "doi_origen": "", "resuelve": "no", "primer_autor": "", "anio": "",
                "revista": "", "titulo": "", "pmid": "", "pmid_origen": "", "tiene_resumen": "no",
                "pdf_local": "", "pdf_origen": "", "ruta_pdf": None, "texto_ref": recortar(t, 200),
                "resumen": "", "titulo_full": "", "doi_secundarios": "", "actualizaciones": "",
                "grave": False, "metadatos": "", "texto_libre": "", "texto_pmc": ""}
        m = DOI_RE.search(t)
        if m:
            fila["doi"], fila["doi_origen"] = limpiar_doi(m.group(0)), "impreso"
        elif DOI_RE_ESPACIOS.search(t) and doi_todos:
            # DOI impreso partido por el kerning: se acepta solo si el propio PDF lo enlaza, con
            # lo que no hace falta ni Crossref ni desempate por año.
            cortado = limpiar_doi(re.sub(r"\s+", "", DOI_RE_ESPACIOS.search(t).group(0)))
            enlazados = dict((x.lower(), x) for x in doi_todos)
            if cortado.lower() in enlazados:
                fila["doi"], fila["doi_origen"] = enlazados[cortado.lower()], "impreso-espacios"
        if not fila["doi"] and doi_enlace.get(n):
            lista = doi_enlace[n]
            fila["doi"], fila["doi_origen"] = lista[0], "enlace-pdf"
            if len(lista) > 1:
                fila["doi_secundarios"] = "; ".join(lista[1:])
        apellido = norm(re.split(r"[,;]", t)[0]).split()
        apellido = apellido[0] if apellido else ""
        anios = set(re.findall(r"\b(?:19|20)\d{2}\b", t))
        msg = None

        def bibliografico():
            """Último recurso: Crossref por datos bibliográficos (apellido + año deben cuadrar)."""
            cand = red.crossref_bibliografico(t[:400])
            if not cand:
                return None
            familias = [norm(a.get("family", "")) for a in (cand.get("author") or [])]
            yr = str((((cand.get("issued") or {}).get("date-parts") or [[None]])[0] or [""])[0])
            if apellido and any(apellido in f for f in familias if f) and yr in anios:
                return cand
            return None

        # el DOI impreso puede venir cortado por el salto de línea del PDF
        if fila["doi"] and fila["doi_origen"] == "impreso" and doi_todos:
            completo, msg_p = completar_por_prefijo(fila["doi"], doi_todos, red, apellido, anios)
            if completo:
                fila["doi"], fila["doi_origen"], msg = completo, "prefijo-enlace", msg_p
        if not fila["doi"]:
            cand = bibliografico()
            if cand:
                fila["doi"], fila["doi_origen"] = limpiar_doi(cand.get("DOI", "")), "crossref-titulo"
                msg = cand
            else:
                fila["doi_origen"] = "sin-doi"
        if fila["doi"] and msg is None:
            msg = red.crossref(fila["doi"])
        if isinstance(msg, dict) and msg.get("type") == "journal":
            # un DOI truncado («10.5555/rev») puede existir en Crossref como registro de la REVISTA:
            # no es el artículo; se trata como inexistente y cae a la búsqueda bibliográfica
            msg = "404"
        if msg == "404" and fila["doi"]:
            cand = bibliografico()
            if cand:
                fila["doi"], fila["doi_origen"] = limpiar_doi(cand.get("DOI", "")), "crossref-titulo"
                msg = cand
        if msg == "404":
            fila["resuelve"] = "no"
            msg = None
        elif msg is None and fila["doi"]:
            fila["resuelve"] = "sin-red" if red.sin_red else "no"
        elif msg:
            fila["resuelve"] = "sí"
            fila["titulo_full"] = re.sub(r"<[^>]+>", " ", (msg.get("title") or [""])[0] or "")
            fila["titulo"] = recortar(fila["titulo_full"], 120)
            fila["revista"] = ((msg.get("short-container-title") or msg.get("container-title") or [""])[0]) or ""
            fila["primer_autor"] = (msg.get("author") or [{}])[0].get("family", "") or \
                                   (msg.get("author") or [{}])[0].get("name", "")
            fp = (msg.get("published-print") or msg.get("published-online") or msg.get("issued") or {})
            dp = (fp.get("date-parts") or [[None]])[0]
            fila["anio"] = str(dp[0]) if dp and dp[0] else ""
            cambios = actualizaciones_de(msg, red)
            fila["grave"] = any(tipo in TIPOS_GRAVES for tipo, _, _ in cambios)
            fila["actualizaciones"] = "; ".join(
                "%s %s (%s)" % (("**" + tipo.upper() + "**") if tipo in TIPOS_GRAVES else tipo, d, val(f))
                for tipo, d, f in cambios)
            fila["metadatos"] = "; ".join("%s%s: %s" % ("" if g == "AVISO" else tr("leve"), val(c), d)
                                          for g, c, d in comparar_metadatos(msg, t))
        pm = pmid_enlace.get(n, "")
        if fila["doi"] or pm:
            fila["pmid"], fila["resumen"] = red.pubmed(fila["doi"], pm)
            fila["pmid_origen"] = ("enlace-pdf" if pm else ("esearch" if fila["pmid"] else ""))
            fila["tiene_resumen"] = "sí" if fila["resumen"] else "no"
            if fila["doi"].lower() in mapa_pdf:
                fila["ruta_pdf"], fila["pdf_origen"] = mapa_pdf[fila["doi"].lower()]
                fila["pdf_local"] = nombre_nfc(fila["ruta_pdf"].name)
            elif fila["resuelve"] == "sí":
                # sin PDF local: texto libre de PMC para la capa C
                fila["texto_libre"], fila["texto_pmc"] = red.texto_libre_pmc(fila["doi"], fila["pmid"])
        refs[n] = fila
        print("  ref %2d  %-34s %-16s %s" % (n, fila["doi"][:34], val(fila["doi_origen"]),
                                             "PDF" if fila["pdf_local"] else ""), file=sys.stderr)
    return refs


# ---------- frases y citas ----------
def partir_frases(texto):
    """[(frase, offset)] protegiendo abreviaturas y decimales."""
    marca = "\x00"
    prot = texto
    for a in ABREVIATURAS:
        prot = prot.replace(a, a.replace(".", marca))
    prot = re.sub(r"(\d)\.(\d)", r"\1" + marca + r"\2", prot)
    cortes = [0] + [m.end() for m in re.finditer(r"(?<=[.!?])\s+(?=[A-Z(\[])", prot)] + [len(prot)]
    salida = []
    for i in range(len(cortes) - 1):
        a, b = cortes[i], cortes[i + 1]
        f = texto[a:b].strip()
        if f:
            salida.append((f, a + (len(texto[a:b]) - len(texto[a:b].lstrip()))))
    return salida


def _expandir(grupo):
    nums = []
    for parte in re.split(r"\s*,\s*", grupo):
        m = re.match(r"^\s*(\d{1,3})\s*[–\-]\s*(\d{1,3})\s*$", parte)
        if m:
            a, b = int(m.group(1)), int(m.group(2))
            if a <= b and b - a < 60:
                nums.extend(range(a, b + 1))
            else:
                return []
        elif re.match(r"^\s*\d{1,3}\s*$", parte):
            nums.append(int(parte))
        else:
            return []
    return nums


def grupos_de(frase, estilo, n_max, sin_ecuaciones=False):
    """[(lista_de_refs, texto_del_grupo)] válidos en la frase.

    Varias editoriales imprimen la cita con espacios dentro del delimitador —«( 22 )»,
    «( 56 , 57 )», «[ 29]»—: la regex los acepta, o el cuerpo se lee casi vacío.
    `sin_ecuaciones` (solo `paren`): en un documento que cita CON espacios, un «(1)»…«(9)»
    pegado no es una cita sino el número de una ecuación, y se descarta.
    """
    if estilo == "super":
        it = re.finditer(r"(?<=[A-Za-z\.,\)])(\d{1,3}(?:[,–\-]\d{1,3})*)(?![\d%])", frase)
    else:
        ab, ce = ("(", ")") if estilo == "paren" else ("[", "]")
        it = re.finditer(re.escape(ab) + r"\s*(\d{1,3}(?:\s*[,–\-]\s*\d{1,3})*)\s*" + re.escape(ce),
                         frase)
    salida = []
    for m in it:
        nums = _expandir(m.group(1))
        if not nums or any(x < 1 or x > n_max for x in nums):
            continue
        if any(re.match(r"^(19|20)\d{2}$", str(x)) for x in nums):
            continue
        if (sin_ecuaciones and estilo == "paren" and len(nums) == 1 and nums[0] <= 9
                and not re.match(r"^\(\s", m.group(0))):
            continue                               # «(3)» pegado en un documento que cita «( 3 )»
        salida.append((sorted(set(nums)), m.group(0)))
    return salida


def cita_con_espacios(cuerpo, n_max):
    """¿El documento cita con espacio tras el «(» («( 22 )»)? ≥50 % de los grupos `paren`.

    Es la señal que distingue una cita de un número de ecuación en los PDF que citan así.
    """
    total = con_espacio = 0
    for f, _ in partir_frases(cuerpo):
        for _, txt in grupos_de(f, "paren", n_max):
            total += 1
            if re.match(r"^\(\s", txt):
                con_espacio += 1
    return total > 0 and con_espacio * 2 >= total


def detectar_estilo(cuerpo, n_max, sin_ecuaciones=False):
    conteo = {}
    for e in ("corchete", "paren"):
        conteo[e] = sum(len(grupos_de(f, e, n_max, sin_ecuaciones)) for f, _ in partir_frases(cuerpo))
    mejor = max(conteo, key=lambda k: conteo[k])
    return (mejor, conteo) if conteo[mejor] else ("corchete", conteo)


def asignar_citas(frases, estilo, n_max, ventana, sin_ecuaciones=False):
    """[(refs, heredada)] por frase: las suyas o, si no cita, las de una de las `ventana` siguientes."""
    propios = [sorted(set(x for g, _ in grupos_de(f, estilo, n_max, sin_ecuaciones) for x in g))
               for f, _ in frases]
    asignado = []
    for i in range(len(frases)):
        if propios[i]:
            asignado.append((propios[i], False))
            continue
        heredado = []
        for j in range(i + 1, min(i + 1 + ventana, len(frases))):
            if propios[j]:
                heredado = propios[j]
                break
        asignado.append((heredado, bool(heredado)))
    return asignado


# ---------- extracción de entidades y cifras ----------
# Lo que el usuario puede ampliar: `ignorar` son acrónimos exactos; `genericas`, los que tampoco
# identifican un ensayo con un sufijo («LDL-C») ni como parte de un par.
Ajustes = namedtuple("Ajustes", "ignorar genericas unidades")
AJUSTES = Ajustes(frozenset(), frozenset(EXCLUSION), tuple(UNIDADES))


def ajustes_de(ignorar="", archivos_ignorar=(), archivos_unidades=()):
    genericas = set(EXCLUSION)
    for ruta in archivos_ignorar or ():
        for sigla in leer_lista(ruta):
            # `entidades` compara sin guiones: «ABC-1» en la lista debe cubrir «ABC-1» en el texto
            genericas.update((sigla.upper(), re.sub(r"[\-–]", "", sigla.upper())))
    unidades = list(UNIDADES)
    for ruta in archivos_unidades or ():
        unidades.extend(leer_lista(ruta))
    return Ajustes(frozenset(x.strip().upper() for x in (ignorar or "").split(",") if x.strip()),
                   frozenset(genericas), tuple(unidades))


def entidades(frase, ajustes=AJUSTES):
    """Acrónimos de ensayo/registro de la frase (sin los genéricos ni los ignorados)."""
    ignorar, genericas = ajustes.ignorar, ajustes.genericas
    vistos, salida = set(), []
    for m in re.finditer(r"\bNCT\d{8}\b", frase):
        if m.group(0) not in vistos:
            vistos.add(m.group(0)); salida.append(m.group(0))
    crudos = []
    for m in re.finditer(r"[A-Z][A-Z0-9()\-–]{2,}", frase):
        t = m.group(0).strip("-–()")
        if len(re.findall(r"[A-Z]", t)) >= 3:
            crudos.append(t)
    # «Lp(a)HORIZON», «OCEAN(a)»: la minúscula entre paréntesis parte el token en dos
    for m in re.finditer(r"\b[A-Za-z]{2,}\([a-z]\)[A-Z][A-Z0-9\-]{2,}\b", frase):
        crudos.append(m.group(0))
    for m in re.finditer(r"\b[A-Z]{3,}\([a-z]\)\b", frase):
        crudos.append(m.group(0))
    pares = []
    for m in re.finditer(r"\b([A-Z]{2,})\s+([A-Z]{2,})\b", frase):
        pares.append(m.group(0))
    for t in crudos:
        base = t.upper().replace("-", "").replace("–", "")
        base = re.sub(r"\([A-Z]\)", "", base)
        # «LDL-C», «non-HDL-C»: el acrónimo genérico con un sufijo sigue siendo genérico
        raiz = re.split(r"[\-–]", t.upper())[0]
        if base in genericas or raiz in genericas or t.upper() in ignorar or base in ignorar:
            continue
        if re.match(r"^(19|20)\d{2}$", t) or t.isdigit():
            continue
        if t not in vistos:
            vistos.add(t); salida.append(t)
    for t in pares:
        if any(w in genericas for w in t.split()) or t.upper() in ignorar:
            continue
        if t not in vistos:
            vistos.add(t); salida.append(t)
    return salida


RE_RACHA_SIGLAS = re.compile(r"\b[A-Z][A-Z0-9]*(?: [A-Z][A-Z0-9]*)+\b")


def vocabulario_siglas(cuerpo, refs):
    """Siglas que el documento o las referencias escriben enteras, en MAYÚSCULAS.

    Es la prueba de que una racha partida («BOR EAL») es de verdad una sigla («BOREAL») y no dos
    palabras. Se toman las refs de TODOS los grupos, no solo las de la frase: si la cita está mal
    mapeada, la sigla se reúne igual y la capa A la sigue marcando como AVISO.
    """
    vocab = set(re.findall(r"\b[A-Z][A-Z0-9]{2,}\b", cuerpo))
    for r in refs.values():
        txt = (r.get("titulo_full") or "") + " " + (r.get("resumen") or "")
        vocab.update(t.upper() for t in re.findall(r"[A-Za-z0-9]{3,}", txt))
    return vocab


def unir_siglas_partidas(frase, vocab):
    """(frase_unida, [(original, unido)]) reuniendo las siglas que el kerning del PDF partió.

    No se exige que los pedazos estén fuera del vocabulario: el propio kerning los mete en el
    cuerpo («BOR», «EAL») y esa condición impediría reunir «BOREAL».
    """
    uniones = []

    def unir(m):
        trozos = m.group(0).split(" ")
        if len(trozos) > 6:
            return m.group(0)                      # demasiado larga: es prosa en mayúsculas
        salida, i = [], 0
        while i < len(trozos):
            for j in range(len(trozos), i + 1, -1):
                junto = "".join(trozos[i:j])
                if len(junto) >= 4 and junto in vocab:
                    salida.append(junto)
                    uniones.append((" ".join(trozos[i:j]), junto))
                    i = j
                    break
            else:
                salida.append(trozos[i])
                i += 1
        return " ".join(salida)

    return RE_RACHA_SIGLAS.sub(unir, frase), uniones


def _valor(cad):
    """Número normalizado: «20,1»→20.1 · «20·1»→20.1 · «170,000»→170000."""
    c = cad.replace("·", ".").replace("\u2009", "").replace(" ", "")
    if re.match(r"^\d{1,3}(,\d{3})+$", c):
        c = c.replace(",", "")
    elif re.match(r"^\d+,\d{1,2}$", c):
        c = c.replace(",", ".")
    c = c.replace(",", "")
    return c if re.match(r"^\d+(\.\d+)?$", c) else ""


_M2 = r"(?:m\s*(?:²|\^?2(?!\d)|\(2\))|square\s+met(?:er|re)s?)"
RE_UNIDADES_PROSA = [
    # (regex, forma canónica). El orden importa: «×10⁹ per liter» antes que «per liter» a secas, y
    # «mL per minute» antes que «mL/min per 1.73 m²».
    (re.compile(r"(?:×|x)\s*10\s*(?:⁹|\(9\)|\^9|9)\s*per\s+liter\b", re.I), "×10⁹/L"),
    (re.compile(r"\b(?:mg|milligrams?)\s+per\s+deciliter\b", re.I), "mg/dL"),
    (re.compile(r"\b(?:mmol|millimoles?)\s+per\s+liter\b", re.I), "mmol/L"),
    (re.compile(r"\bnmol\s+per\s+liter\b", re.I), "nmol/L"),
    (re.compile(r"\bmg\s+per\s+liter\b", re.I), "mg/L"),
    (re.compile(r"(\d)\s*\bper\s?cent\b", re.I), "\\1%"),
    (re.compile(r"\bper\s?cent\b", re.I), "%"),
    (re.compile(r"(?<![A-Za-z])(?:g|grams?)\s+per\s+decilit(?:er|re)\b", re.I), "g/dL"),
    (re.compile(r"(?<![A-Za-z])(?:mm\s*Hg|(?:mm|millimet(?:er|re)s?)\s+of\s+mercury)\b", re.I), "mmHg"),
    (re.compile(r"(?<![A-Za-z])(?:ml|millilit(?:er|re)s?)\s*(?:/|per)\s*min(?:ute)?\b", re.I), "mL/min"),
    (re.compile(r"mL/min\s*(?:/|per)\s*1[.·]73\s*" + _M2, re.I), "mL/min/1.73 m²"),
    (re.compile(r"(?<![A-Za-z])(?:kg|kilograms?)\s*(?:/|per)\s*" + _M2, re.I), "kg/m²"),
]


def normalizar_unidades(t):
    """Unidades escritas en prosa → su forma con símbolo.

    Varias revistas imprimen «less than 70 mg per deciliter» y «20.1 percent» donde la frase que
    las cita escribe «70 mg/dL» y «20.1%»: sin esta traducción la cifra existe en el resumen pero
    la capa B no la encuentra y levanta un aviso falso.
    """
    for rx, canon in RE_UNIDADES_PROSA:
        t = rx.sub(canon, t or "")
    return t


def cifras(frase, unidades=AJUSTES.unidades):
    """[(texto, valor, clase, marcador)] de la frase."""
    frase = normalizar_unidades(frase)
    salida, vistos = [], set()
    ocupado = [(m.start(), m.end()) for m in re.finditer(r"NCT\d{8}", frase)]
    ocupado += [(m.start(), m.end()) for m in
                re.finditer(r"[\[\(]\s*\d{1,3}(?:\s*[,–\-]\s*\d{1,3})*\s*[\]\)]", frase)]

    def libre(a, b):
        return not any(x <= a and b <= y for x, y in ocupado)

    num = r"\d{1,3}(?:[ ,]\d{3})+(?:[.,·]\d+)?|\d+(?:[.,·]\d+)?"
    # la más larga primero: «45 mL/min/1.73 m²» no debe quedarse en «45 mL/min»
    alternativas = "|".join(re.escape(u) for u in sorted(unidades, key=len, reverse=True))
    patrones = [
        ("porcentaje", re.compile(r"(" + num + r")\s*%"), "%"),
        ("n", re.compile(r"\bn\s*=\s*(" + num + r")"), "n ="),
        ("unidad", re.compile(r"(" + num + r")\s*(" + alternativas + r")(?!\w)", re.I), None),
        ("multiplicador", re.compile(r"(" + num + r")\s*(?:×|-fold|\bfold\b)"), "×"),
        ("razon", re.compile(r"\b(HR|OR|RR)\s*(?:of\s*|=\s*)?(" + num + r")"), None),
    ]
    for clase, rx, marca_fija in patrones:
        for m in rx.finditer(frase):
            if not libre(m.start(), m.end()):
                continue
            if clase == "razon":
                crudo, marca = m.group(2), m.group(1)
            else:
                crudo, marca = m.group(1), marca_fija or m.group(2)
            v = _valor(crudo)
            if not v:
                continue
            if re.match(r"^(19|20)\d{2}$", v) and clase in ("n", "unidad"):
                continue
            clave = (clase, v, marca.lower())
            if clave in vistos:
                continue
            vistos.add(clave)
            salida.append((m.group(0).strip(), v, clase, marca))
    return salida


def normalizar_texto(t):
    """Texto comparable: unidades en prosa traducidas, minúsculas, «·»→«.», sin millares ni « %»."""
    t = sin_acentos(normalizar_unidades(t)).lower().replace("·", ".").replace("\u2009", " ")
    t = re.sub(r"(\d),(\d{3})\b", r"\1\2", t)
    t = re.sub(r"(\d),(\d{3})\b", r"\1\2", t)
    t = re.sub(r"(\d),(\d{1,2})(?!\d)", r"\1.\2", t)
    t = re.sub(r"(\d)\s+%", r"\1%", t)
    return t


def patron_unidad(u):
    """Regex de una unidad (minúsculas, sin espacios) que no se confunde con otra que la contiene.

    «g/L» está dentro de «mg/L», «mm» dentro de «mmol/L» y «kg» dentro de «kg/m²»: sin esto, 5 g/L
    se daría por hallado en «5 mg/L».
    """
    antes = r"(?<![a-zμ])" if u.startswith("g/") else ""
    despues = {"mm": r"(?!hg|ol)", "kg": r"(?!/m)"}.get(u, "")
    return antes + re.escape(u) + despues


def buscar_cifra(texto_norm, valor, clase, marca):
    """Posiciones donde la cifra aparece con su marcador. [] si no está."""
    if not texto_norm:
        return []
    pos = []
    for m in re.finditer(r"(?<![\d.])" + re.escape(valor) + r"(?!\d)", texto_norm):
        cola = texto_norm[m.end():m.end() + 30]
        if clase == "porcentaje":
            ok = bool(re.match(r"\s*(%|percent)", cola))
        elif clase == "unidad":
            u = sin_acentos(marca).lower().replace(" ", "")
            ok = bool(re.search(patron_unidad(u), cola.replace(" ", "")[:20]))
        elif clase == "multiplicador":
            ok = bool(re.match(r"\s*(x|×|-?fold)", cola))
        elif clase == "razon":
            cabeza = texto_norm[max(0, m.start() - 30):m.start()]
            ok = bool(re.search(r"\b(hr|or|rr|hazard ratio|odds ratio|risk ratio)\b[^a-z0-9]*$", cabeza))
        else:
            ok = True
        if ok:
            pos.append(m.start())
    return pos


def cifras_del_texto(texto_norm, clase, marca, limite=5, cerca_de=None, ventana=400):
    """Hasta `limite` cifras de la misma clase presentes en el texto (para «alternativas»)."""
    if clase == "porcentaje":
        # «rose from 12.5 to 18.4%»: el primer número también es un porcentaje, comparte el signo
        rx = re.compile(r"(\d+(?:\.\d+)?)\s*(?:%|(?=(?:to|and|[-–])\s*\d+(?:\.\d+)?\s*%))")
    elif clase == "n":
        rx = re.compile(r"\bn\s*=\s*(\d+)")
    elif clase == "unidad":
        rx = re.compile(r"(\d+(?:\.\d+)?)\s*" + patron_unidad(sin_acentos(marca).lower()), re.I)
    elif clase == "multiplicador":
        rx = re.compile(r"(\d+(?:\.\d+)?)\s*(?:x|×|-?fold)")
    else:
        rx = re.compile(r"\b(?:hr|or|rr)\s*(?:of\s*|=\s*)?(\d+(?:\.\d+)?)")
    salida = []
    for m in rx.finditer(texto_norm):
        if cerca_de is not None and not any(abs(m.start() - p) <= ventana for p in cerca_de):
            continue
        v = m.group(1)
        if v not in salida:
            salida.append(v)
        if len(salida) >= limite:
            break
    return salida


# ---------- capas ----------
def _fila(base, capa, item, clase, n_ref, doi, resultado, detalle, alt=""):
    f = dict(base)
    f.update({"capa": capa, "item": item, "clase": clase, "n_ref": n_ref, "doi": doi,
              "resultado": resultado, "detalle": detalle, "alternativas": alt})
    return f


def _coma(nums):
    return ",".join(str(x) for x in nums)


def capa_a(base, frase, grupo, refs, ajustes=AJUSTES):
    filas = []
    for ent in entidades(frase, ajustes):
        clave = re.sub(r"[^a-z0-9]", "", sin_acentos(ent).lower())
        aciertos, con_texto = [], []
        for n in grupo:
            r = refs.get(n) or {}
            base_txt = (r.get("titulo_full") or "") + " " + (r.get("resumen") or "")
            if base_txt.strip():
                con_texto.append(n)
                if clave and clave in re.sub(r"[^a-z0-9]", "", sin_acentos(base_txt).lower()):
                    aciertos.append(n)
        if aciertos:
            for n in aciertos:
                filas.append(_fila(base, "A", ent, "entidad", str(n), refs[n]["doi"], "OK", tr("a_ok", n=n)))
        elif con_texto:
            filas.append(_fila(base, "A", ent, "entidad", ";".join(str(x) for x in grupo),
                               ";".join(refs[x]["doi"] for x in grupo if refs.get(x)), "AVISO",
                               tr("a_aviso", refs=_coma(con_texto))))
        else:
            filas.append(_fila(base, "A", ent, "entidad", ";".join(str(x) for x in grupo), "",
                               "SIN-DATOS", tr("a_sin_datos")))
    return filas


CLASES_PAR = ("porcentaje", "n", "unidad", "razon")


def _con_marca(v, clase, marca):
    if clase == "porcentaje":
        return v + "%"
    if clase == "unidad":
        return v + " " + marca
    if clase == "n":
        return "n = " + v
    return v


def par_mixto(base, grupo, refs, hallazgos):
    """Las cifras de la frase solo cuadran repartidas entre varias referencias.

    Si la frase mezcla el basal de un estudio con el seguimiento de otro, cada cifra sale OK por
    su cuenta y el error de atribución no se ve; solo salta al exigir que UNA sola referencia las
    tenga todas.
    """
    utiles = [h for h in hallazgos if h[2] in CLASES_PAR]
    con_resumen = [x for x in grupo if (refs.get(x) or {}).get("resumen")]
    if len(utiles) < 2 or len(con_resumen) < 2:
        return []
    completas = set(utiles[0][4])
    for h in utiles[1:]:
        completas &= set(h[4])
    if completas:
        return []
    implicadas = sorted(set(x for h in utiles for x in h[4]))
    partes = [tr("par_en_una" if len(h[4]) == 1 else "par_en_varias", item=h[0], refs=_coma(h[4]))
              for h in utiles]
    # la ref que tiene más cifras del par; a igualdad, la que tiene la última (la cifra de
    # llegada: es la referencia sobre la que descansa la afirmación de la frase)
    puntos = {}
    for i, h in enumerate(utiles):
        for x in h[4]:
            puntos[x] = (puntos.get(x, (0, -1))[0] + 1, i)
    mejor = max(implicadas, key=lambda x: puntos[x])
    res = normalizar_texto(refs[mejor].get("resumen") or "")
    alt = []
    for h in utiles:
        # las alternativas útiles son las de la MISMA frase del resumen («de 12.5 a 18.4%»),
        # no todos los porcentajes del abstract: se acotan al entorno de la cifra que sí cuadró
        cerca = [q for hh in utiles if mejor in hh[4]
                 for q in buscar_cifra(res, hh[1], hh[2], hh[3])]
        for v in cifras_del_texto(res, h[2], h[3], limite=6,
                                  cerca_de=cerca or None, ventana=80):
            v = _con_marca(v, h[2], h[3])
            if v not in alt:
                alt.append(v)
    return [_fila(base, "B", " + ".join(h[0] for h in utiles), "par-mixto",
                  ";".join(str(x) for x in implicadas),
                  ";".join(refs[x]["doi"] for x in implicadas if refs.get(x)), "AVISO",
                  tr("par_mixto", partes=", ".join(partes)), "; ".join(alt[:6]))]


def retirar_desmentidos(filas):
    """El AVISO de la capa B se retira si la capa C halló la cifra en el texto completo.

    El resumen de PubMed es un extracto: si el texto completo trae la cifra con su contexto, el
    aviso era ruido del extracto y no un problema de la cita. Manda el texto completo.
    """
    cubiertos = set(f["item"] for f in filas if f["capa"] == "C" and f["resultado"] == "OK")
    for f in filas:
        if f["capa"] == "B" and f["resultado"] == "AVISO" and f["item"] in cubiertos:
            f["resultado"] = "OK-por-PDF"
            f["detalle"] = tr("b_desmentida", detalle=f["detalle"])
    return filas


def capa_b(base, frase, grupo, refs, ajustes=AJUSTES):
    filas, hallazgos = [], []
    for texto, valor, clase, marca in cifras(frase, ajustes.unidades):
        aciertos, con_resumen = [], []
        for n in grupo:
            r = refs.get(n) or {}
            res = normalizar_texto(r.get("resumen") or "")
            if res:
                con_resumen.append(n)
                if buscar_cifra(res, valor, clase, marca):
                    aciertos.append(n)
        if aciertos:
            hallazgos.append((texto, valor, clase, marca, aciertos))
            for n in aciertos:
                filas.append(_fila(base, "B", texto, clase, str(n), refs[n]["doi"], "OK", tr("b_ok", n=n)))
        elif con_resumen:
            alt = []
            for n in con_resumen:
                for v in cifras_del_texto(normalizar_texto(refs[n]["resumen"]), clase, marca):
                    if v not in alt:
                        alt.append(v)
            filas.append(_fila(base, "B", texto, clase, ";".join(str(x) for x in grupo),
                               ";".join(refs[x]["doi"] for x in grupo if refs.get(x)), "AVISO",
                               tr("b_aviso", refs=_coma(con_resumen)), "; ".join(alt[:5])))
        else:
            filas.append(_fila(base, "B", texto, clase, ";".join(str(x) for x in grupo), "",
                               "SIN-DATOS", tr("b_sin_datos")))
    filas.extend(par_mixto(base, grupo, refs, hallazgos))
    return filas


def capa_c(base, frase, grupo, refs, ajustes=AJUSTES):
    filas = []
    contexto = [t for t in re.findall(r"[A-Za-z]{5,}", frase) if t.lower() not in FUNCIONALES]
    contexto += entidades(frase, ajustes)
    ctx = [sin_acentos(t).lower() for t in contexto]
    textos, fuente = {}, {}
    for n in grupo:
        r = refs.get(n) or {}
        if r.get("ruta_pdf"):
            textos[n] = normalizar_texto(texto_pdf_local(r["ruta_pdf"]))
            fuente[n] = "PDF"
        elif r.get("texto_libre"):
            textos[n] = normalizar_texto(r["texto_pmc"])
            fuente[n] = r["texto_libre"]

    def donde(n, p):
        if fuente[n] == "PDF":
            return tr("c_en_pdf", pagina=textos[n][:p].count("\f") + 1, n=n)
        return tr("c_en_pmc", pmcid=fuente[n], n=n)
    for texto, valor, clase, marca in cifras(frase, ajustes.unidades):
        cerca, lejos = [], []
        for n, t in textos.items():
            pos = buscar_cifra(t, valor, clase, marca)
            if not pos:
                continue
            hallado = None
            for p in pos:
                trozo = t[max(0, p - 400):p + 400]
                for tok in ctx:
                    if tok and tok in trozo:
                        hallado = (n, p, tok)
                        break
                if hallado:
                    break
            if hallado:
                cerca.append(hallado)
            else:
                lejos.append((n, pos[0]))
        if cerca:
            for n, p, tok in cerca:
                filas.append(_fila(base, "C", texto, clase, str(n), refs[n]["doi"], "OK",
                                   tr("c_ok", donde=donde(n, p), palabra=tok)))
        elif lejos:
            for n, p in lejos:
                alt = cifras_del_texto(textos[n], clase, marca, cerca_de=[
                    m.start() for tok in ctx[:20] for m in re.finditer(re.escape(tok), textos[n])][:200])
                filas.append(_fila(base, "C", texto, clase, str(n), refs[n]["doi"], "OK-lejos",
                                   tr("c_lejos", donde=donde(n, p)), "; ".join(alt[:5])))
        elif textos:
            alt = []
            for n, t in textos.items():
                puntos = [m.start() for tok in ctx[:20] for m in re.finditer(re.escape(tok), t)][:200]
                for v in cifras_del_texto(t, clase, marca, cerca_de=puntos):
                    if v not in alt:
                        alt.append(v)
            filas.append(_fila(base, "C", texto, clase, ";".join(str(x) for x in sorted(textos)),
                               ";".join(refs[x]["doi"] for x in sorted(textos)), "AVISO",
                               tr("c_aviso", fuentes=", ".join(sorted(set(fuente.values()))),
                                  refs=_coma(sorted(textos))), "; ".join(alt[:5])))
        else:
            filas.append(_fila(base, "C", texto, clase, ";".join(str(x) for x in grupo), "",
                               "SIN-DATOS", tr("c_sin_datos")))
    return filas


# ---------- salida ----------
def escribir_csv(filas, columnas, destino):
    """CSV con los nombres de columna y los valores codificados en el idioma activo."""
    with open(str(destino), "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow([TEXTOS[IDIOMA]["columnas"][c] for c in columnas])
        for fila in filas:
            w.writerow([val(fila.get(c, "")) if c in COLS_CON_VALOR else fila.get(c, "") for c in columnas])


def escribir_resumen(filas, refs, destino, meta):
    conteo = {}
    for fila in filas:
        conteo.setdefault(fila["capa"], Counter())[fila["resultado"]] += 1
    lugar = tr("r_pagina") if Path(meta["entrada"]).suffix.lower() == ".pdf" else tr("r_linea")
    partes = [tr("r_titulo", id=meta["id"]),
              tr("r_entrada", entrada=meta["entrada"], fecha=meta["fecha"]) + "\n"
              + tr("r_cabecera", n_refs=len(refs), estilo=val(meta["estilo"]),
                   nota=tr("r_fiabilidad_baja") if meta["estilo"] == "super" else "",
                   frases=meta["frases_con_cita"]),
              tr("r_faltantes", sin_doi=sum(1 for r in refs.values() if not r["doi"]),
                 sin_resumen=sum(1 for r in refs.values() if not r["resumen"]),
                 con_pdf=sum(1 for r in refs.values() if r["pdf_local"])),
              tr("r_siglas", n=len(meta["uniones"]),
                 lista="".join(" · %s → %s (×%d)" % (o, u, k)
                               for (o, u), k in Counter(meta["uniones"]).most_common()))]
    partes += [tr("r_alineacion", texto=a) for a in meta["avisos_enlace"]]
    partes += [tr("r_secundarios", n=n, dois=refs[n]["doi_secundarios"])
               for n in sorted(refs) if refs[n]["doi_secundarios"]]

    # sin registro no hubo nada que revisar: el «ninguna» dice sobre cuántas referencias se afirma
    con_registro = sum(1 for r in refs.values() if r["resuelve"] == "sí")
    actu = [n for n in sorted(refs) if refs[n]["actualizaciones"]]
    partes.append(tr("r_actualizaciones", n=len(actu)))
    if actu:
        partes.append("\n".join(tr("r_actualizacion", n=n, texto=refs[n]["actualizaciones"]) for n in actu))
    partes.append(tr("r_nota_actualizaciones") if actu else tr("r_sin_actualizaciones", n=con_registro))

    meta_r = [n for n in sorted(refs) if refs[n]["metadatos"]]
    partes.append(tr("r_metadatos", n=len(meta_r)))
    if meta_r:
        partes.append("\n".join(tr("r_metadato", n=n, origen=val(refs[n]["doi_origen"]),
                                   texto=refs[n]["metadatos"]) for n in meta_r))
    partes.append(tr("r_nota_metadatos") if meta_r else tr("r_sin_metadatos", n=con_registro))
    partes.append(tr("r_no_veredictos"))

    resultados = ("OK", "OK-lejos", "AVISO", "SIN-DATOS", "OK-por-PDF")
    tabla = ["| %s | %s |" % (tr("r_capa"), " | ".join(val(x) for x in resultados)), "|---|---|---|---|---|---|"]
    for capa in ("A", "B", "C", "grupo"):
        if capa in conteo:
            tabla.append("| %s | %s |" % (tr("r_capa_" + capa),
                                          " | ".join(str(conteo[capa][x]) for x in resultados)))
    partes += [tr("r_conteos"), "\n".join(tabla)]
    if meta["sin_capa_c"]:
        partes.append("> " + tr("capa_c_omitida"))

    avisos = sorted((x for x in filas if x["resultado"] == "AVISO"),
                    key=lambda x: (x["pagina"], x["n_frase"], x["capa"]))
    partes.append(tr("r_avisos", n=len(avisos)))
    if not avisos:
        partes.append(tr("r_ninguno"))
    for a in avisos:
        alternativas = tr("r_alternativas", lista=a["alternativas"]) if a["alternativas"] else ""
        partes.append(tr("r_aviso", lugar=lugar, pagina=a["pagina"], capa=a["capa"], item=a["item"],
                         refs=a["n_ref"], detalle=a["detalle"], alternativas=alternativas)
                      + "\n  \n  > " + recortar(a["frase"], 200))

    lejos = [x for x in filas if x["resultado"] == "OK-lejos"]
    partes.append(tr("r_lejos", n=len(lejos)))
    partes.append("\n".join(tr("r_lejos_fila", lugar=lugar, pagina=a["pagina"], item=a["item"],
                               refs=a["n_ref"], detalle=a["detalle"]) for a in lejos[:60])
                  or tr("r_ninguno"))
    Path(destino).write_text("\n\n".join(partes) + "\n", encoding="utf-8")


# ---------- orquestación ----------
Corrida = namedtuple("Corrida", "bloques cuerpo refs ident salida hoy red avisos_enlace")


def preparar(args):
    """Común a `refs` y `cotejar`: lee, corta referencias, las resuelve y escribe su tabla."""
    texto, bloques = leer_entrada(args.entrada)
    cuerpo, refs_raw, off_refs = cortar_referencias(texto)
    entradas, _ = entradas_referencias(refs_raw)
    if not entradas:
        raise ErrorDeUso(tr("sin_refs"))
    salida = Path(args.salida) if args.salida else Path.cwd()
    salida.mkdir(parents=True, exist_ok=True)
    ident = args.id or re.sub(r"\s+", "_", Path(args.entrada).stem)[:40]
    mapa_pdf = mapa_de_pdfs(args.pdfs or os.environ.get("CITECHECK_PDFS"),
                            args.indice or os.environ.get("CITECHECK_INDICE"))
    red = Red(args.sin_red)
    nota("refs_detectadas", n=len(entradas))
    doi_enlace, pmid_enlace, avisos, doi_todos = {}, {}, [], []
    if Path(args.entrada).suffix.lower() == ".pdf":
        pag = pagina_de(bloques, off_refs)
        cola_doi, cola_pmid, propio, doi_todos = enlaces_pdf(args.entrada, pag)
        doi_enlace, pmid_enlace, avisos = alinear_enlaces(entradas, cola_doi, cola_pmid)
        nota("enlaces_pdf", pagina=pag, dois=len(cola_doi), pmids=len(cola_pmid),
             propio=propio or tr("ninguno_doi"), con_doi=len(doi_enlace), con_pmid=len(pmid_enlace))
        for a in avisos:
            nota("aviso", texto=a)
    refs = resolver_referencias(entradas, red, mapa_pdf, doi_enlace, pmid_enlace, doi_todos)
    hoy = date.today()
    f_refs = salida / ("REFS_%s_%s.csv" % (ident, hoy.strftime("%Y%m%d")))
    escribir_csv([refs[n] for n in sorted(refs)], COLS_REFS, f_refs)
    print(tr("p_refs", ruta=f_refs))
    return Corrida(bloques, cuerpo, refs, ident, salida, hoy, red, avisos)


def avisar_graves(refs):
    graves = [n for n in sorted(refs) if refs[n]["grave"]]
    if graves:
        print(tr("p_graves", refs=", ".join(map(str, graves))))
    return bool(graves)


def modo_refs(args):
    c = preparar(args)
    filas = [c.refs[n] for n in sorted(c.refs)]
    print(tr("p_total_refs", n=len(filas), ok=sum(1 for r in filas if r["resuelve"] == "sí"),
             sin_doi=sum(1 for r in filas if not r["doi"]), resumen=sum(1 for r in filas if r["resumen"]),
             pdf=sum(1 for r in filas if r["pdf_local"]), red=c.red.llamadas))
    for r in filas:
        if r["actualizaciones"]:
            print(tr("p_ref", n=r["n"], texto=r["actualizaciones"]))
    return 1 if avisar_graves(c.refs) else 0


def modo_cotejar(args):
    t0 = time.time()
    ajustes = ajustes_de(args.ignorar, args.ignorar_archivo, args.unidades_archivo)
    c = preparar(args)
    refs, n_max = c.refs, max(c.refs)
    cuerpo, mapa = aplanar(c.cuerpo)
    vocab = vocabulario_siglas(cuerpo, refs)
    sin_ecuaciones = cita_con_espacios(cuerpo, n_max)
    if sin_ecuaciones:
        nota("cita_con_espacios")
    estilo = "corchete" if args.estilo == "bracket" else args.estilo
    if estilo == "auto":
        estilo, conteo = detectar_estilo(cuerpo, n_max, sin_ecuaciones)
        nota("estilo_detectado", estilo=val(estilo),
             conteo=" · ".join("%s %d" % (val(k), v) for k, v in conteo.items()))
    capas = args.capas
    sin_capa_c = ("C" in capas and not (args.pdfs or os.environ.get("CITECHECK_PDFS"))
                  and not any(r["texto_libre"] for r in refs.values()))
    if sin_capa_c:
        nota("capa_c_omitida")
        capas = [x for x in capas if x != "C"]

    frases = partir_frases(cuerpo)
    filas, con_cita, uniones = [], 0, []
    for i, ((frase, off), (grupo, heredada)) in enumerate(
            zip(frases, asignar_citas(frases, estilo, n_max, args.ventana, sin_ecuaciones))):
        if not grupo:
            continue
        con_cita += 1
        base = {"n_frase": i + 1, "pagina": pagina_de(c.bloques, mapa[off] if off < len(mapa) else 0),
                "frase": recortar(frase, 300), "citas": _coma(grupo), "heredada": "sí" if heredada else "no",
                "fiabilidad": "baja" if estilo == "super" else "normal"}
        if len(grupo) > args.max_refs_por_frase:
            filas.append(_fila(base, "grupo", tr("grupo_item"), "", _coma(grupo), "", "SIN-DATOS",
                               tr("grupo_amplio", n=len(grupo), tope=args.max_refs_por_frase)))
            continue
        # la capa B no lee siglas: se queda con la frase tal como viene del PDF
        frase_ac, u = unir_siglas_partidas(frase, vocab)
        uniones.extend(u)
        de_la_frase = []
        if "A" in capas:
            de_la_frase.extend(capa_a(base, frase_ac, grupo, refs, ajustes))
        if "B" in capas:
            de_la_frase.extend(capa_b(base, frase, grupo, refs, ajustes))
        if "C" in capas:
            de_la_frase.extend(capa_c(base, frase_ac, grupo, refs, ajustes))
        filas.extend(retirar_desmentidos(de_la_frase))
    nota("siglas_reunidas", n=len(uniones), distintas=len(set(uniones)))

    nombre = "%s_%s_%s" % (tr("prefijo_cotejo"), c.ident, c.hoy.strftime("%Y%m%d"))
    f_csv, f_md = c.salida / (nombre + ".csv"), c.salida / (nombre + ".md")
    escribir_csv([x for x in filas if not args.solo_avisos or x["resultado"] == "AVISO"], COLS_COTEJO, f_csv)
    # al reporte va solo el nombre de la entrada: se comparte, y una ruta absoluta delata carpetas
    escribir_resumen(filas, refs, f_md, {
        "id": c.ident, "entrada": Path(args.entrada).name, "fecha": c.hoy.strftime(tr("formato_fecha")),
        "estilo": estilo, "frases_con_cita": con_cita, "avisos_enlace": c.avisos_enlace,
        "uniones": uniones, "sin_capa_c": sin_capa_c})
    print(tr("p_cotejo", csv=f_csv, md=f_md))
    por_capa = {}
    for x in filas:
        por_capa.setdefault(x["capa"], Counter())[x["resultado"]] += 1
    for capa in sorted(por_capa):
        k = por_capa[capa]
        print(tr("p_capa", capa=val(capa), ok=k["OK"], lejos=k["OK-lejos"], aviso=k["AVISO"],
                 sin_datos=k["SIN-DATOS"], por_pdf=k["OK-por-PDF"]))
    avisos = sum(k["AVISO"] for k in por_capa.values())
    print(tr("p_total", filas=len(filas), avisos=avisos, frases=con_cita, red=c.red.llamadas,
             seg=time.time() - t0))
    graves = avisar_graves(refs)
    return 1 if avisos or graves else 0


def lista_de_capas(valor):
    capas = [c.strip().upper() for c in valor.split(",") if c.strip()]
    if not capas or set(capas) - set("ABC"):
        raise argparse.ArgumentTypeError(tr("capas_invalidas", valor=valor))
    return capas


def crear_parser():
    ap = argparse.ArgumentParser(prog="cite_check.py", description=tr("h_descripcion"), epilog=tr("h_entorno"),
                                 formatter_class=argparse.RawDescriptionHelpFormatter, allow_abbrev=False)
    ap.add_argument("--lang", choices=sorted(TEXTOS), default="es", help=tr("h_lang"))
    sub = ap.add_subparsers(dest="modo", required=True, metavar="{refs,cotejar,check}")
    p_refs = sub.add_parser("refs", help=tr("h_refs"), description=tr("h_refs"), allow_abbrev=False)
    p_cot = sub.add_parser("cotejar", aliases=["check"], help=tr("h_cotejar"), description=tr("h_cotejar"),
                           allow_abbrev=False)
    for p, funcion in ((p_refs, modo_refs), (p_cot, modo_cotejar)):
        p.set_defaults(funcion=funcion)
        p.add_argument("entrada", help=tr("h_entrada"))
        # SUPPRESS: sin él, el valor por defecto del subcomando pisaría un --lang puesto antes
        p.add_argument("--lang", choices=sorted(TEXTOS), default=argparse.SUPPRESS, help=tr("h_lang"))
        p.add_argument("--salida", "--out", dest="salida", metavar=tr("m_carpeta"), help=tr("h_salida"))
        p.add_argument("--id", metavar="ID", help=tr("h_id"))
        p.add_argument("--pdfs", metavar=tr("m_carpeta"), help=tr("h_pdfs"))
        p.add_argument("--indice", "--index", dest="indice", metavar="CSV", help=tr("h_indice"))
        p.add_argument("--sin-red", "--offline", dest="sin_red", action="store_true", help=tr("h_sin_red"))
    p = p_cot
    p.add_argument("--capas", "--layers", dest="capas", type=lista_de_capas, default=["A", "B", "C"],
                   metavar=tr("m_lista"), help=tr("h_capas"))
    p.add_argument("--estilo", "--style", dest="estilo", default="auto",
                   choices=["auto", "paren", "corchete", "bracket", "super"], help=tr("h_estilo"))
    p.add_argument("--ventana", "--window", dest="ventana", type=int, default=0, metavar=tr("m_numero"),
                   help=tr("h_ventana"))
    p.add_argument("--ignorar", "--ignore", dest="ignorar", metavar=tr("m_lista"), help=tr("h_ignorar"))
    p.add_argument("--ignorar-archivo", "--ignore-file", dest="ignorar_archivo", action="append",
                   metavar=tr("m_archivo"), help=tr("h_ignorar_archivo"))
    p.add_argument("--unidades-archivo", "--units-file", dest="unidades_archivo", action="append",
                   metavar=tr("m_archivo"), help=tr("h_unidades_archivo"))
    p.add_argument("--solo-avisos", "--only-warnings", dest="solo_avisos", action="store_true",
                   help=tr("h_solo_avisos"))
    p.add_argument("--max-refs-por-frase", "--max-refs-per-sentence", dest="max_refs_por_frase", type=int,
                   default=6, metavar=tr("m_numero"), help=tr("h_max_refs"))
    return ap


def main(argv=None):
    global IDIOMA
    argv = sys.argv[1:] if argv is None else [str(x) for x in argv]
    # el idioma se lee antes que nada: la ayuda y los errores del parser también se traducen
    previo = argparse.ArgumentParser(prog="cite_check.py", add_help=False, allow_abbrev=False)
    previo.add_argument("--lang", choices=sorted(TEXTOS), default="es")
    IDIOMA = previo.parse_known_args(argv)[0].lang
    args = crear_parser().parse_args(argv)
    try:
        return args.funcion(args)
    except (ErrorDeUso, OSError) as e:
        print("ERROR: %s" % e, file=sys.stderr)
    except Exception:
        # sin esto, Python saldría con 1, que aquí significa «hay avisos»
        traceback.print_exc()
    return 2


if __name__ == "__main__":
    sys.exit(main())
