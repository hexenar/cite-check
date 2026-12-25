English: [README.en.md](README.en.md)

# cite-check

¿La referencia dice lo que afirma la frase?

Lee un manuscrito o artículo biomédico con citas numeradas y avisa dónde la referencia citada no parece decir lo que afirma la frase. Da avisos, no veredictos: tú cierras cada uno leyendo la fuente.

## Novedades

**v1.0.1 (25-dic-2026)**

- El texto libre de PMC ya no se pierde por el error 429. El identificador de PMC se toma de la respuesta de PubMed, que ya se descargaba; el convertidor de PMC, que rechaza parte de las consultas, queda solo para lo que PubMed no resuelve.
- Una consulta menos por referencia en la primera corrida. El caché de la v1.0.0 sigue sirviendo.

**v1.0.0 (24-dic-2026)**

- Primera versión pública.

## 1. Qué contesta y qué no

**Contesta:**

- ¿El ensayo que nombra la frase aparece en la referencia citada?
- ¿Las cifras de la frase están en el resumen o en el texto completo de esa referencia?
- ¿Alguna referencia tiene una retractación o una corrección?
- ¿La referencia impresa coincide con su registro en Crossref (autor, año, volumen, página)?

**No contesta:**

- Si la frase es correcta. Un `OK` dice que la cifra está en la fuente, no que signifique lo mismo.
- Si la cita es la mejor para esa frase.
- Si el estudio es bueno.

Solo lee tu archivo. Nunca lo modifica.

## 2. Instalación

Necesitas Python 3.9 o posterior. La única librería es `pypdf`, y solo hace falta para leer PDF.

```bash
git clone https://github.com/hexenar/cite-check
cd cite-check
python3 -m pip install pypdf
python3 -m unittest          # comprobación: todas las pruebas en verde, sin red
```

## 3. Uso en tres comandos

La carpeta `ejemplo/` trae un manuscrito corto con errores puestos a propósito (`manuscrito_ejemplo.md`), lo que debe salir (`salida_esperada.md`) y un índice de PDF (`indice.csv`).

```bash
# 1. La tabla de referencias: DOI, PMID, retractaciones y diferencias con Crossref
python3 cite_check.py refs ejemplo/manuscrito_ejemplo.md --salida salidas

# 2. El cotejo completo, frase por frase
python3 cite_check.py cotejar ejemplo/manuscrito_ejemplo.md --salida salidas

# 3. Lo mismo, con los PDF que ya tienes
python3 cite_check.py cotejar ejemplo/manuscrito_ejemplo.md --pdfs pdfs --indice ejemplo/indice.csv --salida salidas
```

El tercer comando necesita una carpeta `pdfs/`. Baja el artículo de acceso abierto cuyo DOI está en `ejemplo/indice.csv` y guárdalo ahí con el nombre que dice la columna `archivo`.

La entrada puede ser `.md` o `.pdf`. Las referencias van numeradas («1. Autor…») debajo de un encabezado «References» o «Referencias».

La primera corrida consulta la red y tarda unos 12 segundos por referencia: el ejemplo (6 referencias), cerca de un minuto; un artículo con 53, unos 11 minutos. Las siguientes usan el caché.

Cada corrida escribe en la carpeta de salida:

| Archivo | Qué es |
|---|---|
| `REFS_<id>_<fecha>.csv` | Una fila por referencia. |
| `COTEJO_CITAS_<id>_<fecha>.csv` | Una fila por cada dato revisado. |
| `COTEJO_CITAS_<id>_<fecha>.md` | El resumen para leer. Empieza por aquí. |

Con `--lang en`, los mensajes, las columnas y los resultados salen en inglés, y el prefijo es `CITE_CHECK_`.

### Opciones

| Opción | En inglés | Para qué |
|---|---|---|
| `--salida` | `--out` | Carpeta de salida. Por defecto, la actual. |
| `--id` | | Nombre corto para los archivos. |
| `--pdfs` | | Carpeta con los PDF de las referencias (no mira subcarpetas). |
| `--indice` | `--index` | CSV con las columnas `doi` y `archivo`. |
| `--sin-red` | `--offline` | Usa solo lo que ya está en el caché. |
| `--capas` | `--layers` | Capas a correr. Por defecto, `A,B,C`. |
| `--estilo` | `--style` | `auto`, `paren` (1), `corchete` [1] o `super` (experimental). |
| `--ventana` | `--window` | Cuántas frases sin cita, como máximo, heredan la cita de la siguiente. Por defecto, 0. |
| `--ignorar` | `--ignore` | Acrónimos exactos que no se revisan, separados por comas. |
| `--ignorar-archivo` | `--ignore-file` | Lista de acrónimos genéricos de tu especialidad. Se puede repetir. |
| `--unidades-archivo` | `--units-file` | Unidades que faltan, una por línea. Se puede repetir. |
| `--solo-avisos` | `--only-warnings` | Escribe en el CSV solo los avisos. |
| `--max-refs-por-frase` | `--max-refs-per-sentence` | Los grupos con más referencias no se revisan. Por defecto, 6. |

`listas/cardiologia-lipidos.txt` es una lista lista para usar con `--ignorar-archivo`. Sin ella, siglas como LDL-C cuentan como si fueran un ensayo.

| Variable de entorno | Para qué |
|---|---|
| `CITECHECK_PDFS` | Como `--pdfs`. |
| `CITECHECK_INDICE` | Como `--indice`. |
| `CITECHECK_CACHE` | Carpeta del caché. Por defecto, `~/.cache/cite-check`. |
| `CITECHECK_CORREO` | Correo de contacto para Crossref y NCBI. Por defecto, ninguno. |

## 4. Las tres capas

| Capa | Qué busca | Dónde |
|---|---|---|
| **A · entidad** | El acrónimo del ensayo o su número NCT | Título en Crossref y resumen en PubMed |
| **B · cifras** | Porcentajes, `n =`, cifras con unidad, multiplicadores (3-fold) y razones (HR, OR, RR) | Resumen en PubMed |
| **C · cifras** | Las mismas cifras | Texto completo: tu PDF o, si no lo tienes, el texto libre de PMC |

La capa B también avisa de un **par mixto**: la frase junta dos cifras, cada una está en una referencia distinta y ninguna referencia tiene las dos.

Si no das carpeta de PDF y ninguna referencia tiene texto libre en PMC, la capa C se salta y el reporte lo dice.

## 5. Cómo leer los resultados

| Resultado | Qué significa |
|---|---|
| `OK` | El dato está en la fuente. |
| `OK-lejos` | La cifra está en el texto completo, pero lejos de las palabras de la frase. Míralo. |
| `OK-por-PDF` | No está en el resumen, pero sí en el texto completo. |
| `AVISO` | No está donde se buscó. Hay que leer la fuente. |
| `SIN-DATOS` | No hubo contra qué comparar. No es un «bien». |

En el CSV, `pagina` es la página si la entrada es un PDF, y el número de línea si es un `.md`. `heredada = sí` marca una frase que tomó la cita de una frase siguiente (`--ventana`).

| Código de salida | Qué significa |
|---|---|
| 0 | Sin avisos |
| 1 | Hay avisos, o una referencia retractada |
| 2 | Error: no se pudo leer algo |

## 6. Cómo cerrar un aviso

1. Abre la fuente. No cierres un aviso de memoria.
2. Busca el dato. La columna `alternativas` trae las cifras parecidas que sí están.
3. Decide cuál es el caso:
   - **La cifra está en el texto, no en el resumen.** Falsa alarma. Con el PDF en `--pdfs` suele salir como `OK-por-PDF`.
   - **La cita está corrida.** El dato es de otra referencia de la lista. Corrige el número de la cita.
   - **La cifra está mal copiada.** Corrígela contra la fuente.
   - **Par mixto.** Separa la frase, o cita cada cifra con su referencia.
   - **El acrónimo no está en el título ni en el resumen.** Pasa con ensayos antiguos. Si la cita es correcta, pon la sigla en `--ignorar`.
4. Anota qué viste y en qué página.

Una **corrección** no invalida la cita: léela y mira si cambia lo que citas. Una **retractación** sí obliga a revisar la frase.

## 7. Cómo resuelve el DOI

Para cada referencia, en este orden:

1. El DOI **impreso** en la referencia. Si el PDF lo partió con espacios o lo cortó, se completa solo con un enlace del propio PDF.
2. El **enlace** del PDF en esa referencia (por ejemplo, el de «[CrossRef]»).
3. **Crossref**, con el texto de la referencia. Solo se acepta si coinciden el apellido del primer autor y el año.

La columna `doi_origen` dice de dónde salió cada uno. Revisa a mano los `crossref-titulo`.

Para unir cada PDF de tu carpeta con su referencia:

- **Con índice:** manda el CSV `doi,archivo`.
- **Sin índice:** el DOI se busca en la primera página y en los metadatos de cada PDF. La columna `pdf_origen` dice `detectado`. Puede fallar, y tarda unas décimas de segundo por PDF en cada corrida: para una carpeta grande conviene el índice.

## 8. Límites conocidos

- Analiza manuscritos escritos en **inglés**.
- Solo citas numeradas. No lee citas de autor y año.
- El estilo `super` (superíndices) es experimental: confunde números pegados con citas.
- No lee `.docx`. Pásalo antes a `.md` o a PDF.
- No revisa valores de p, los límites de un intervalo ni números escritos con letra. El 95% de «95% CI» sí cuenta como cifra y puede dar un aviso falso.
- De «130/80 mmHg» solo revisa el 80.
- Un PDF escaneado, sin texto, da avisos falsos en la capa C.
- Las retractaciones y correcciones son las que Crossref conoce.
- El caché no caduca. Para volver a preguntar por retractaciones, borra las carpetas `crossref` y `crossref_err` del caché.

## 9. Privacidad

- **A Crossref viajan** el DOI de cada referencia, el título del artículo citado para buscar correcciones y, si una referencia no trae un DOI válido, su texto impreso (hasta 400 caracteres).
- **A NCBI (PubMed y PMC) viajan** el DOI, el PMID o el PMCID.
- **El cuerpo del manuscrito no sale de tu computadora.** Tampoco tus PDF.
- **Cuidado con lo que va después de la lista en un PDF.** La última referencia termina en un renglón en blanco o en un encabezado. Si el PDF no los conserva, lo que sigue (tablas, pies de figura) se lee como parte de ella y, si esa referencia no trae DOI, un trozo puede ir en los 400 caracteres. Para evitarlo, quítalo antes o usa `--sin-red`.
- El programa se identifica con su nombre y versión. Tu correo solo viaja si pones `CITECHECK_CORREO`.
- El caché guarda en tu computadora resúmenes y texto de los artículos citados. No lo publiques: ese texto es de sus editoriales.
- El reporte lleva el nombre de tu archivo, nunca su ruta. Sí lleva frases de tu manuscrito.

## 10. Licencia

MIT, ver [LICENSE](LICENSE).

Las retractaciones y correcciones, la comparación con Crossref y la lectura del texto libre de PMC adaptan ideas y código de [Science-Skill](https://github.com/OIerYangJZ/Science-Skill) (`cite-verify`, MIT, Copyright (c) 2026 OIerYangJZ). Su aviso está en [LICENSE-TERCEROS](LICENSE-TERCEROS).
