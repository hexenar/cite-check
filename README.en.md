Español: [README.md](README.md)

# cite-check

Does the reference say what the sentence claims?

It reads a biomedical manuscript or article with numbered citations and warns where the cited reference does not seem to say what the sentence claims. It gives warnings, not verdicts: you close each one by reading the source.

## What's new

**v1.0.1 (2026-12-25)**

- PMC free text is no longer lost to error 429. The PMC identifier now comes from the PubMed response, which was already being downloaded; the PMC converter, which rejects some requests, is used only for what PubMed does not resolve.
- One request fewer per reference on the first run. The v1.0.0 cache still works.

**v1.0.0 (2026-12-24)**

- First public version.

## 1. What it answers and what it does not

**It answers:**

- Does the trial named in the sentence appear in the cited reference?
- Are the figures in the sentence in the abstract or the full text of that reference?
- Does any reference have a retraction or a correction?
- Does the printed reference match its Crossref record (author, year, volume, page)?

**It does not answer:**

- Whether the sentence is right. An `OK` says the figure is in the source, not that it means the same thing.
- Whether that citation is the best one for the sentence.
- Whether the study is good.

It only reads your file. It never changes it.

## 2. Installation

You need Python 3.9 or later. The only library is `pypdf`, and it is only needed to read PDFs.

```bash
git clone https://github.com/hexenar/cite-check
cd cite-check
python3 -m pip install pypdf
python3 -m unittest          # check: all tests pass, with no network
```

## 3. Use in three commands

The `ejemplo/` folder has a short manuscript with deliberate errors (`manuscrito_ejemplo.md`), the expected result (`salida_esperada.md`) and a PDF index (`indice.csv`).

```bash
# 1. The table of references: DOI, PMID, retractions and differences with Crossref
python3 cite_check.py refs ejemplo/manuscrito_ejemplo.md --out salidas --lang en

# 2. The full check, sentence by sentence
python3 cite_check.py check ejemplo/manuscrito_ejemplo.md --out salidas --lang en

# 3. The same, with the PDFs you already have
python3 cite_check.py check ejemplo/manuscrito_ejemplo.md --pdfs pdfs --index ejemplo/indice.csv --out salidas --lang en
```

The third command needs a `pdfs/` folder. Download the open-access article whose DOI is in `ejemplo/indice.csv` and save it there with the name given in the `archivo` column.

The input can be `.md` or `.pdf`. References are numbered ("1. Author…") under a "References" or "Referencias" heading.

The first run queries the network and takes about 12 seconds per reference: the example (6 references), about a minute; an article with 53, about 11 minutes. Later runs use the cache.

Each run writes to the output folder:

| File | What it is |
|---|---|
| `REFS_<id>_<date>.csv` | One row per reference. |
| `CITE_CHECK_<id>_<date>.csv` | One row per item checked. |
| `CITE_CHECK_<id>_<date>.md` | The summary to read. Start here. |

The default language is Spanish, with the prefix `COTEJO_CITAS_`. With `--lang en`, messages, columns and results come out in English.

### Options

| Option | In Spanish | What for |
|---|---|---|
| `--out` | `--salida` | Output folder. Default: the current one. |
| `--id` | | Short name for the files. |
| `--pdfs` | | Folder with the PDFs of the references (subfolders are not read). |
| `--index` | `--indice` | CSV with the columns `doi` and `file` (or `archivo`). |
| `--offline` | `--sin-red` | Uses only what is already in the cache. |
| `--layers` | `--capas` | Layers to run. Default: `A,B,C`. |
| `--style` | `--estilo` | `auto`, `paren` (1), `bracket` [1] or `super` (experimental). |
| `--window` | `--ventana` | How many sentences without a citation, at most, inherit the next one. Default: 0. |
| `--ignore` | `--ignorar` | Exact acronyms that are not checked, separated by commas. |
| `--ignore-file` | `--ignorar-archivo` | List of generic acronyms in your field. Can be repeated. |
| `--units-file` | `--unidades-archivo` | Missing units, one per line. Can be repeated. |
| `--only-warnings` | `--solo-avisos` | Writes only the warnings to the CSV. |
| `--max-refs-per-sentence` | `--max-refs-por-frase` | Groups with more references are not checked. Default: 6. |

`listas/cardiologia-lipidos.txt` is a cardiology and lipid list, ready to use with `--ignore-file`. Without it, acronyms such as LDL-C count as if they were a trial.

| Environment variable | What for |
|---|---|
| `CITECHECK_PDFS` | Like `--pdfs`. |
| `CITECHECK_INDICE` | Like `--index`. |
| `CITECHECK_CACHE` | Cache folder. Default: `~/.cache/cite-check`. |
| `CITECHECK_CORREO` | Contact e-mail for Crossref and NCBI. Default: none. |

## 4. The three layers

| Layer | What it looks for | Where |
|---|---|---|
| **A · entity** | The trial acronym or its NCT number | Title in Crossref and abstract in PubMed |
| **B · figures** | Percentages, `n =`, figures with a unit, multipliers (3-fold) and ratios (HR, OR, RR) | Abstract in PubMed |
| **C · figures** | The same figures | Full text: your PDF or, if you do not have it, the free text in PMC |

Layer B also warns about a **mixed pair**: the sentence joins two figures, each one is in a different reference, and no reference has both.

If you give no PDF folder and no reference has free text in PMC, layer C is skipped and the report says so.

## 5. How to read the results

| Result | What it means |
|---|---|
| `OK` | The item is in the source. |
| `OK-FAR` | The figure is in the full text, but far from the words of the sentence. Take a look. |
| `OK-BY-PDF` | Not in the abstract, but it is in the full text. |
| `WARNING` | It is not where it was looked for. Read the source. |
| `NO-DATA` | There was nothing to compare with. It does not mean "fine". |

In the CSV, `page` is the page if the input is a PDF, and the line number if it is a `.md`. `inherited = yes` marks a sentence that took the citation of a later sentence (`--window`).

| Exit code | What it means |
|---|---|
| 0 | No warnings |
| 1 | There are warnings, or a retracted reference |
| 2 | Error: something could not be read |

## 6. How to close a warning

1. Open the source. Do not close a warning from memory.
2. Look for the item. The `alternatives` column lists similar figures that are there.
3. Decide which case it is:
   - **The figure is in the text, not in the abstract.** False alarm. With the PDF in `--pdfs` it usually comes out as `OK-BY-PDF`.
   - **The citation is shifted.** The item belongs to another reference in the list. Correct the citation number.
   - **The figure was copied wrong.** Correct it against the source.
   - **Mixed pair.** Split the sentence, or cite each figure with its own reference.
   - **The acronym is in neither the title nor the abstract.** It happens with older trials. If the citation is right, add the acronym to `--ignore`.
4. Write down what you saw and on which page.

A **correction** does not invalidate the citation: read it and see whether it changes what you cite. A **retraction** does call for a review of the sentence.

## 7. How it resolves the DOI

For each reference, in this order:

1. The DOI **printed** in the reference. If the PDF split it with spaces or cut it short, it is completed only with a link from the PDF itself.
2. The **link** in the PDF for that reference (for example, the one on "[CrossRef]").
3. **Crossref**, with the text of the reference. It is accepted only if the first author's surname and the year match.

The `doi_source` column says where each one came from. Check the `crossref-title` ones by hand.

To match each PDF in your folder with its reference:

- **With an index:** the CSV `doi,file` rules.
- **Without an index:** the DOI is looked for on the first page and in the metadata of each PDF. The `pdf_source` column says `detected`. It can fail, and it takes a few tenths of a second per PDF on every run: for a large folder, an index is better.

## 8. Known limits

- It analyses manuscripts written in **English**.
- Numbered citations only. It does not read author–year citations.
- The `super` style (superscripts) is experimental: it mistakes numbers attached to words for citations.
- It does not read `.docx`. Convert it to `.md` or PDF first.
- It does not check p values, the limits of an interval or numbers written as words. The 95% in "95% CI" does count as a figure and can give a false warning.
- In "130/80 mmHg" it only checks the 80.
- A scanned PDF, with no text, gives false warnings in layer C.
- Retractions and corrections are the ones Crossref knows about.
- The cache does not expire. To ask again about retractions, delete the `crossref` and `crossref_err` folders in the cache.

## 9. Privacy

- **Crossref receives** the DOI of each reference, the title of the cited article to look for corrections and, if a reference has no valid DOI, its printed text (up to 400 characters).
- **NCBI (PubMed and PMC) receives** the DOI, the PMID or the PMCID.
- **The body of the manuscript does not leave your computer.** Neither do your PDFs.
- **Mind what comes after the list in a PDF.** The last reference ends at a blank line or a heading. If the PDF does not keep them, what follows (tables, figure legends) is read as part of it and, if that reference has no DOI, a piece can go in the 400 characters. To avoid it, remove it first or use `--offline`.
- The program identifies itself with its name and version. Your e-mail is sent only if you set `CITECHECK_CORREO`.
- The cache keeps abstracts and text of the cited articles on your computer. Do not publish it: that text belongs to its publishers.
- The report carries the name of your file, never its path. It does carry sentences from your manuscript.

## 10. License

MIT, see [LICENSE](LICENSE).

The retractions and corrections, the comparison with Crossref and the reading of PMC free text adapt ideas and code from [Science-Skill](https://github.com/OIerYangJZ/Science-Skill) (`cite-verify`, MIT, Copyright (c) 2026 OIerYangJZ). Its notice is in [LICENSE-TERCEROS](LICENSE-TERCEROS).
