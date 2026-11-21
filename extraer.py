"""Extrae el texto de un documento, un párrafo por línea, con o sin notas al pie.

Formatos:
Funciona en Linux y en Windows. pandoc viene incluido (paquete pypandoc_binary). El OCR usa tesseract
si está instalado (más rápido: varias páginas a la vez); si no, el OCR que trae PyMuPDF con el español
incluido en tessdata/ (no hay que instalar nada). LibreOffice solo hace falta para .doc/.rtf.

- .docx .odt .epub .html .md ... -> pandoc (las notas al pie vienen marcadas: se sacan o se leen
  después del párrafo donde aparecen).
- .doc .rtf .wpd ...             -> LibreOffice lo pasa a .docx y sigue como arriba.
- .pdf                           -> PyMuPDF. Las notas se detectan por tamaño de letra y posición
  (bloques de letra más chica al pie de la página). También saca encabezados y números de página.
  Si el PDF está escaneado (páginas sin texto), esas páginas se pasan por OCR (tesseract), que
  devuelve la página con capa de texto, y después se procesa igual que cualquier PDF.
- .jpg .png .tif ...             -> OCR con tesseract, mismo camino que un PDF escaneado.
- .txt                           -> se lee directo.
"""

import hashlib
import os
import re
import shutil
import subprocess
import sys
import tempfile
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

PANDOC = {".docx": "docx", ".odt": "odt", ".epub": "epub", ".html": "html", ".htm": "html",
          ".md": "markdown", ".markdown": "markdown", ".fb2": "fb2", ".rst": "rst", ".org": "org"}
LIBREOFFICE = {".doc", ".rtf", ".wpd", ".wps", ".pages", ".sxw", ".abw", ".docm", ".dotx", ".ott"}
TEXTO = {".txt", ".text"}
IMAGENES = {".jpg", ".jpeg", ".png", ".tif", ".tiff", ".bmp", ".webp", ".gif", ".pnm"}
FORMATOS = sorted(set(PANDOC) | LIBREOFFICE | TEXTO | IMAGENES | {".pdf"})
IDIOMA_OCR = "spa"
EN_WINDOWS = os.name == "nt"
if EN_WINDOWS:
    CACHE = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "texto-a-audio"
else:
    CACHE = Path.home() / ".cache" / "texto-a-audio"
CACHE_OCR = CACHE / "ocr"
if EN_WINDOWS:
    FALTA_OCR = ("Para leer PDFs escaneados o imágenes hace falta instalar Tesseract OCR:\n"
                 "https://github.com/UB-Mannheim/tesseract/wiki\n"
                 "En el instalador, en «Additional language data», marcar «Spanish».")
else:
    FALTA_OCR = ("Para leer PDFs escaneados o imágenes hace falta instalar:\n"
                 "  sudo apt install tesseract-ocr tesseract-ocr-spa")


def ejecutar(args: list, **kw) -> subprocess.CompletedProcess:
    """subprocess.run sin abrir ventanas negras de consola en Windows."""
    if EN_WINDOWS:
        kw.setdefault("creationflags", subprocess.CREATE_NO_WINDOW)
    return subprocess.run([str(a) for a in args], capture_output=True, **kw)


def _buscar_programa(nombre: str, rutas_windows: list[str]) -> str | None:
    encontrado = shutil.which(nombre)
    if encontrado or not EN_WINDOWS:
        return encontrado
    for base in (os.environ.get("ProgramFiles", r"C:\Program Files"),
                 os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"),
                 os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs")):
        for relativa in rutas_windows:
            candidato = Path(base) / relativa
            if candidato.exists():
                return str(candidato)
    return None


def _pandoc_bin() -> str:
    """El pandoc del paquete pypandoc_binary (va adentro del .exe); si no, el del sistema."""
    try:
        import pypandoc
        return pypandoc.get_pandoc_path()
    except (ImportError, OSError):
        encontrado = _buscar_programa("pandoc", [r"Pandoc\pandoc.exe"])
        if not encontrado:
            raise RuntimeError("Falta pandoc: pip install pypandoc_binary")
        return encontrado

# Sin notas: se borran.
FILTRO_SIN_NOTAS = "function Note(el) return {} end\n"
# Con notas: cada nota se lee justo después del párrafo que la llama, precedida de «Nota:».
FILTRO_CON_NOTAS = """
-- primer párrafo de la nota, aunque esté dentro de una cita o un bloque
local function primer_parrafo(bloques)
  local b = bloques[1]
  if not b then return nil end
  if b.t == "Para" or b.t == "Plain" then return b end
  if b.t == "BlockQuote" or b.t == "Div" then return primer_parrafo(b.content) end
  return nil
end

local function mover_notas(bloque)
  local notas = {}
  bloque = pandoc.walk_block(bloque, {Note = function(n)
    table.insert(notas, n.content)
    return {}
  end})
  if #notas == 0 then return nil end
  local res = {bloque}
  for _, contenido in ipairs(notas) do
    local primero = primer_parrafo(contenido)
    if primero then
      table.insert(primero.content, 1, pandoc.Space())
      table.insert(primero.content, 1, pandoc.Str("Nota:"))
    end
    for _, b in ipairs(contenido) do table.insert(res, b) end
  end
  return res
end
return {{Para = mover_notas, Plain = mover_notas, Header = mover_notas}}
"""


def extraer_varios(rutas: list[Path], leer_notas: bool = False, avisar=print) -> list[str]:
    """Varios archivos (por ejemplo páginas fotografiadas) uno detrás del otro, en el orden dado."""
    lineas = []
    for i, ruta in enumerate(rutas, 1):
        if len(rutas) > 1:
            avisar(f"Leyendo {i} de {len(rutas)}: {ruta.name}…")
        lineas += extraer_lineas(ruta, leer_notas, avisar)
    return lineas


def extraer_lineas(ruta: Path, leer_notas: bool = False, avisar=print) -> list[str]:
    """avisar(texto): para mostrar en qué anda (el OCR puede tardar minutos)."""
    ext = ruta.suffix.lower()
    if ext == ".pdf":
        parrafos = _pdf(ruta, leer_notas, avisar)
    elif ext in IMAGENES:
        parrafos = _imagen(ruta, leer_notas, avisar)
    elif ext in PANDOC:
        parrafos = _pandoc(ruta, PANDOC[ext], leer_notas)
    elif ext in LIBREOFFICE:
        parrafos = _libreoffice(ruta, leer_notas)
    else:
        parrafos = _txt(ruta)
    lineas = []
    for p in parrafos:
        p = re.sub(r"[.·_…]{4,}", " ", p)          # puntos guía de los índices
        p = re.sub(r"\s+", " ", p).strip()
        if p and p != "[]" and re.search(r"\w", p):   # "[]" = imagen; sin letras = adorno
            lineas.append(p)
    return lineas


# ---------------------------------------------------------------- pandoc / LibreOffice

def _pandoc(ruta: Path, formato: str, leer_notas: bool) -> list[str]:
    with tempfile.NamedTemporaryFile("w", suffix=".lua", delete=False) as f:
        f.write(FILTRO_CON_NOTAS if leer_notas else FILTRO_SIN_NOTAS)
        filtro = f.name
    try:
        r = ejecutar(
            [_pandoc_bin(), "-f", formato, ruta, f"--lua-filter={filtro}", "-t", "plain", "--wrap=none"],
            text=True, encoding="utf-8", errors="replace",
        )
    finally:
        Path(filtro).unlink(missing_ok=True)
    if r.returncode != 0:
        raise RuntimeError(r.stderr.strip() or "pandoc no pudo leer el archivo")
    return r.stdout.splitlines()


def _libreoffice(ruta: Path, leer_notas: bool) -> list[str]:
    soffice = _buscar_programa("soffice", [r"LibreOffice\program\soffice.exe"])
    if not soffice:
        raise RuntimeError(f"Para leer archivos {ruta.suffix} hace falta instalar LibreOffice "
                           "(https://es.libreoffice.org), o guardar el documento como .docx.")
    with tempfile.TemporaryDirectory() as tmp:
        # perfil propio: si LibreOffice está abierto, la conversión no choca con él
        perfil = (Path(tmp) / "perfil").as_uri()
        ejecutar([soffice, f"-env:UserInstallation={perfil}", "--headless",
                  "--convert-to", "docx", "--outdir", tmp, ruta], timeout=300)
        docx = Path(tmp) / f"{ruta.stem}.docx"
        if not docx.exists():
            raise RuntimeError("LibreOffice no pudo convertir el archivo.")
        return _pandoc(docx, "docx", leer_notas)


# ---------------------------------------------------------------- txt

def _txt(ruta: Path) -> list[str]:
    datos = ruta.read_bytes()
    for codif in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            texto = datos.decode(codif)
            break
        except UnicodeDecodeError:
            continue
    return _parrafos_de_texto(texto)


def _parrafos_de_texto(texto: str) -> list[str]:
    texto = texto.replace("\r\n", "\n")
    if re.search(r"\n\s*\n", texto):
        # párrafos separados por línea en blanco (las líneas de adentro pueden estar cortadas)
        return [_unir_renglones(b.splitlines()) for b in re.split(r"\n\s*\n", texto)]
    return texto.splitlines()


def _unir_renglones(renglones: list[str]) -> str:
    """Une renglones de un mismo párrafo, rearmando palabras cortadas con guion."""
    texto = ""
    for r in renglones:
        r = r.strip()
        if not r:
            continue
        if texto.endswith(("-", "\xad")) and len(texto) > 1 and texto[-2].isalpha():
            texto = texto[:-1] + r
        else:
            texto = f"{texto} {r}" if texto else r
    return re.sub(r"\xad\s*", "", texto)   # guion blando: «organiza­ ción» -> «organización»


# ---------------------------------------------------------------- OCR

def _tesseract() -> str | None:
    """El tesseract del sistema, si está y tiene español."""
    t = _buscar_programa("tesseract", [r"Tesseract-OCR\tesseract.exe"])
    if not t:
        return None
    r = ejecutar([t, "--list-langs"], text=True)
    return t if IDIOMA_OCR in (r.stdout + r.stderr).split() else None


def _tessdata_incluido() -> str | None:
    """Carpeta tessdata/ con spa.traineddata: junto al programa, o adentro del .exe."""
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent)) / "tessdata"
    return str(base) if (base / f"{IDIOMA_OCR}.traineddata").exists() else None


def _ocr_a_pdf(tesseract: str, imagen: Path, base_salida: Path) -> Path:
    """Imagen -> PDF de una página con capa de texto (lo mismo que hace ocrmypdf por dentro)."""
    env = dict(os.environ, OMP_THREAD_LIMIT="1")    # un núcleo por página: se procesan varias a la vez
    r = ejecutar([tesseract, imagen, base_salida, "-l", IDIOMA_OCR, "pdf"], env=env,
                 text=True, encoding="utf-8", errors="replace")
    salida = base_salida.with_suffix(".pdf")
    if not salida.exists():
        raise RuntimeError("No se pudo reconocer el texto.\n\n" + r.stderr.strip()[-800:])
    return salida


def _ocr_mupdf(pix, tessdata: str) -> bytes:
    """Lo mismo con el OCR que trae PyMuPDF (no admite varios hilos: va de a una página)."""
    import pymupdf
    if pix.alpha:
        pix = pymupdf.Pixmap(pix, 0)
    if pix.colorspace and pix.colorspace.n not in (1, 3):
        pix = pymupdf.Pixmap(pymupdf.csRGB, pix)
    return pix.pdfocr_tobytes(compress=True, language=IDIOMA_OCR, tessdata=tessdata)


def _hash_archivo(ruta: Path) -> str:
    h = hashlib.sha1()
    with ruta.open("rb") as f:
        for bloque in iter(lambda: f.read(1 << 20), b""):
            h.update(bloque)
    return h.hexdigest()


def _pdf_con_ocr(ruta: Path, avisar) -> Path:
    """Copia del PDF (o de la imagen) con capa de texto en las páginas que no la tienen.
    Queda guardada: la segunda vez es instantáneo."""
    import pymupdf

    CACHE_OCR.mkdir(parents=True, exist_ok=True)
    salida = CACHE_OCR / f"{_hash_archivo(ruta)}.pdf"
    if salida.exists():
        return salida
    tesseract = _tesseract()
    tessdata = _tessdata_incluido()
    if not tesseract and not tessdata:
        raise RuntimeError(FALTA_OCR)
    es_imagen = ruta.suffix.lower() in IMAGENES
    doc = pymupdf.open(ruta)
    if es_imagen:
        doc = pymupdf.open("pdf", doc.convert_to_pdf())
    a_reconocer = [i for i, p in enumerate(doc)
                   if es_imagen or len(p.get_text("text", flags=pymupdf.TEXTFLAGS_TEXT).strip()) < 30]

    def imagen_de(i):
        if es_imagen:
            return pymupdf.Pixmap(str(ruta))
        pix = doc[i].get_pixmap(dpi=300)
        pix.set_dpi(300, 300)         # así la página reconocida queda del mismo tamaño
        return pix

    def avance(hechas):
        avisar(f"Reconociendo texto (OCR) de {ruta.name}: página {hechas} de {len(a_reconocer)}…")

    with tempfile.TemporaryDirectory() as tmp:
        resultado = {}                # página -> PDF reconocido (ruta o bytes)
        if tesseract:
            imagenes = {}
            for i in a_reconocer:
                if es_imagen:
                    imagenes[i] = ruta
                else:
                    imagenes[i] = Path(tmp) / f"p{i}.png"
                    imagen_de(i).save(imagenes[i])

            def reconocer(i):
                return i, _ocr_a_pdf(tesseract, imagenes[i], Path(tmp) / f"ocr{i}")

            with ThreadPoolExecutor(max_workers=os.cpu_count() or 2) as pool:
                for i, pdf in pool.map(reconocer, a_reconocer):
                    resultado[i] = pymupdf.open(pdf)
                    avance(len(resultado))
        else:
            for i in a_reconocer:
                resultado[i] = pymupdf.open("pdf", _ocr_mupdf(imagen_de(i), tessdata))
                avance(len(resultado))

        nuevo = pymupdf.open()
        for i in range(len(doc)):
            if i in resultado:
                nuevo.insert_pdf(resultado[i])
            else:
                nuevo.insert_pdf(doc, from_page=i, to_page=i)
        tmp_salida = Path(tmp) / "final.pdf"
        nuevo.save(tmp_salida)
        nuevo.close()
        for d in resultado.values():   # en Windows un archivo abierto no deja borrar la carpeta temporal
            d.close()
        shutil.move(str(tmp_salida), salida)
    return salida


def _imagen(ruta: Path, leer_notas: bool, avisar) -> list[str]:
    return _pdf(_pdf_con_ocr(ruta, avisar), leer_notas, avisar)


# ---------------------------------------------------------------- PDF

FIN_DE_ORACION = (".", "!", "?", "…", ":", "»", "”", '"', ")")


def _pdf(ruta: Path, leer_notas: bool, avisar=print) -> list[str]:
    import pymupdf

    doc = pymupdf.open(ruta)
    # Escaneado: si más de un 20 % de las páginas no tiene texto, se pasa por OCR
    # (solo las páginas sin texto; las que ya tienen quedan como están).
    sin_texto = sum(len(p.get_text("text", flags=pymupdf.TEXTFLAGS_TEXT).strip()) < 30 for p in doc)
    if sin_texto > 0.2 * len(doc):
        avisar(f"PDF escaneado: hay que reconocer el texto de {sin_texto} páginas (OCR)…")
        doc = pymupdf.open(_pdf_con_ocr(ruta, avisar))
    paginas = []                 # [(alto, [bloque, ...])]
    tamanios = Counter()
    for pag in doc:
        bloques = []
        # TEXTFLAGS_TEXT: solo texto, sin imágenes (con imágenes tarda 50 veces más en libros escaneados)
        for b in pag.get_text("dict", sort=True, flags=pymupdf.TEXTFLAGS_TEXT)["blocks"]:
            lineas = [l["spans"] for l in b.get("lines", [])]
            if not lineas:
                continue
            for spans in lineas:
                for s in spans:
                    tamanios[round(s["size"], 1)] += len(s["text"].strip())
            bloques.append({"y0": b["bbox"][1], "y1": b["bbox"][3], "lineas": lineas})
        paginas.append((pag.rect.height, bloques))

    if sum(tamanios.values()) == 0:
        return []   # página en blanco (o sin texto ni con OCR): no corta la lectura de los demás archivos
    cuerpo = tamanios.most_common(1)[0][0]       # tamaño de letra del texto principal

    def es_llamada(s):
        t = s["text"].strip()
        return bool(t) and re.fullmatch(r"[\d*†‡]+", t) and (s["flags"] & 1 or s["size"] < cuerpo * 0.8)

    def texto_bloque(b):
        renglones = ["".join(s["text"] for s in spans if not es_llamada(s)) for spans in b["lineas"]]
        return _unir_renglones(renglones)

    def tamanio_bloque(b):
        c = Counter()
        for spans in b["lineas"]:
            for s in spans:
                c[round(s["size"], 1)] += len(s["text"].strip())
        return c.most_common(1)[0][0] if c else cuerpo

    # Encabezados y pies de página: bloques cortos en los márgenes que se repiten (sin contar números)
    def clave(t):
        return re.sub(r"[\d\W]+", " ", t).strip().lower()

    en_margen = Counter()
    for alto, bloques in paginas:
        for b in bloques:
            b["texto"] = texto_bloque(b)
            b["margen"] = (b["y1"] < alto * 0.08 or b["y0"] > alto * 0.92) and len(b["texto"]) < 100
            if b["margen"]:
                en_margen[clave(b["texto"])] += 1

    parrafos, notas_pendientes = [], []
    for alto, bloques in paginas:
        bloques = [b for b in bloques
                   if not (b["margen"] and (clave(b["texto"]) == "" or en_margen[clave(b["texto"])] >= 3))]
        # Notas: de abajo hacia arriba, los bloques de letra más chica en la mitad inferior,
        # siempre que arriba haya texto normal.
        n_notas = 0
        for b in reversed(bloques):
            if tamanio_bloque(b) < cuerpo * 0.92 and b["y0"] > alto * 0.4:
                n_notas += 1
            else:
                break
        if n_notas == len(bloques):
            n_notas = 0
        cuerpo_pag = bloques[:len(bloques) - n_notas]
        notas_pag = bloques[len(bloques) - n_notas:]

        for b in cuerpo_pag:
            t = _sacar_llamadas_pegadas(b["texto"])
            if not t:
                continue
            anterior = parrafos[-1] if parrafos else ""
            if anterior and not anterior.endswith(FIN_DE_ORACION) and t[0].islower():
                parrafos[-1] = _unir_renglones([anterior, t])   # el párrafo sigue (otra página/bloque)
            else:
                parrafos.extend(notas_pendientes)   # las notas van después del párrafo que las llamó
                notas_pendientes = []
                parrafos.append(t)
        if leer_notas:
            for b in notas_pag:
                t = re.sub(r"^\d{1,3}[.)]?\s*", "", b["texto"]).strip()
                if re.search(r"\w", t):
                    notas_pendientes.append(f"Nota: {t}")
    parrafos.extend(notas_pendientes)
    return parrafos


def _sacar_llamadas_pegadas(t: str) -> str:
    """Números de nota pegados a la palabra o puntuación: «sensación».25 Las…» -> «sensación». Las…»."""
    return re.sub(r"([^\W\d_][.,;:!?»”\"’)]{0,3})\d{1,3}(?=[\s.,;:]|$)", r"\1", t)
