"""Audio a texto (desgrabar): pasa una grabación (entrevista, clase, mensaje de voz…) a texto.

Usa Whisper (faster-whisper) en la propia computadora: no necesita internet salvo la primera vez,
para bajar el modelo de reconocimiento, que queda guardado. Lee MP3, M4A, OGG/OPUS (audios de
WhatsApp), WAV, FLAC, WMA, AAC y también el sonido de videos (MP4, MKV, WEBM…), sin programas externos.

El texto sale en párrafos: se empieza uno nuevo cuando la persona hace una pausa larga o cuando
el párrafo ya es largo y termina una oración.
"""

import os
from dataclasses import dataclass
from pathlib import Path

FORMATOS_AUDIO = (".mp3", ".m4a", ".ogg", ".opus", ".oga", ".wav", ".flac", ".wma", ".aac", ".amr",
                  ".mp4", ".mkv", ".webm", ".mov", ".avi", ".3gp")

# Calidad → modelo de Whisper. Más grande = menos errores, pero más lento y más pesado de bajar.
CALIDADES = {
    "Rápida": "base",          # ~145 MB
    "Buena": "small",          # ~480 MB
    "Muy buena (lenta)": "medium",   # ~1,5 GB
}
TAMANIO = {"base": "145 MB", "small": "480 MB", "medium": "1,5 GB"}
IDIOMAS = {
    "Español": "es",
    "Inglés": "en",
    "Portugués": "pt",
    "Detectar solo": None,
}
PAUSA_PARRAFO = 2.0      # segundos de silencio que cortan el párrafo
LARGO_PARRAFO = 700      # caracteres: pasado esto, el párrafo se corta en el próximo fin de oración


@dataclass
class Trozo:
    inicio: float        # segundos
    fin: float
    texto: str


def modelo_bajado(nombre: str) -> bool:
    """¿Ya está el modelo en la computadora? (para avisar que la primera vez hay que bajarlo)."""
    try:
        from faster_whisper.utils import download_model
        download_model(nombre, local_files_only=True)
        return True
    except Exception:
        return False


def cargar_modelo(nombre: str):
    from faster_whisper import WhisperModel  # se importa recién acá: tarda y pesa
    return WhisperModel(nombre, device="cpu", compute_type="int8", cpu_threads=os.cpu_count() or 4)


def desgrabar(modelo, ruta: Path, idioma: str | None, avisar, cancelado):
    """Devuelve la lista de Trozo. avisar(segundos_hechos, segundos_totales, trozo) a medida que avanza.
    Si se cancela, devuelve lo desgrabado hasta ese momento."""
    segmentos, info = modelo.transcribe(
        str(ruta), language=idioma, beam_size=5,
        vad_filter=True,                         # saltea los silencios: más rápido y sin frases inventadas
        vad_parameters={"min_silence_duration_ms": 700},
        condition_on_previous_text=False,        # evita que repita una frase en bucle
        word_timestamps=True)                    # tiempos justos: sin esto las pausas quedan tapadas
    total = info.duration or 0
    trozos = []
    for s in segmentos:
        texto = s.text.strip()
        if texto:
            t = Trozo(s.start, s.end, texto)
            trozos.append(t)
            avisar(s.end, total, t)
        if cancelado.is_set():
            break
    return trozos


def en_parrafos(trozos: list[Trozo]) -> list[Trozo]:
    """Junta los trozos en párrafos: corta en las pausas largas, o en un fin de oración si ya es largo."""
    parrafos: list[Trozo] = []
    for t in trozos:
        if parrafos:
            p = parrafos[-1]
            pausa = t.inicio - p.fin
            fin_oracion = p.texto.endswith((".", "?", "!", "…"))
            if pausa < PAUSA_PARRAFO and not (len(p.texto) > LARGO_PARRAFO and fin_oracion):
                p.texto = f"{p.texto} {t.texto}"
                p.fin = t.fin
                continue
        parrafos.append(Trozo(t.inicio, t.fin, t.texto))
    return parrafos


def hora(segundos: float) -> str:
    s = int(segundos)
    return f"{s // 3600}:{s // 60 % 60:02d}:{s % 60:02d}" if s >= 3600 else f"{s // 60:02d}:{s % 60:02d}"


def como_texto(parrafos: list[Trozo], con_tiempos: bool) -> str:
    return "\n\n".join(f"[{hora(p.inicio)}] {p.texto}" if con_tiempos else p.texto for p in parrafos)


def guardar(texto: str, salida: Path):
    """Guarda en .txt, o en .docx / .odt (con pandoc, que ya viene con el programa)."""
    tmp = salida.with_name(salida.name + ".part")
    if salida.suffix.lower() in (".docx", ".odt"):
        import html

        import pypandoc
        cuerpo = "".join(f"<p>{html.escape(p)}</p>" for p in texto.split("\n\n"))
        pypandoc.convert_text(cuerpo, salida.suffix[1:], format="html", outputfile=str(tmp))
    else:
        tmp.write_text(texto + "\n", encoding="utf-8")
    tmp.replace(salida)
