"""Pruebas automáticas (no necesitan internet). Correr con:  python -m pytest -q tests"""

import json
import sys
from collections import Counter
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

import extraer  # noqa: E402
import texto_a_audio as app  # noqa: E402
from voces import GENERO, NOMBRES, VOCES  # noqa: E402

PRUEBAS = RAIZ / "pruebas"


# ---------------------------------------------------------------- voces

def test_50_voces_mitad_mujeres_mitad_hombres():
    assert len(VOCES) == 50
    assert Counter(GENERO.values()) == {"mujer": 25, "hombre": 25}
    assert len(set(VOCES.values())) == 50          # sin ids repetidos


def test_voces_de_antes_siguen_igual():
    # las etiquetas de la versión anterior se guardaron en la configuración de la gente
    for etiqueta, id_edge in {
        "Valentina — mujer, Uruguay": "es-UY-ValentinaNeural",
        "Mateo — hombre, Uruguay": "es-UY-MateoNeural",
        "Elena — mujer, Argentina": "es-AR-ElenaNeural",
        "Tomás — hombre, Argentina": "es-AR-TomasNeural",
    }.items():
        assert VOCES[etiqueta] == id_edge
    assert next(iter(VOCES)) == app.CONFIG_DEFECTO["voz"] == "Valentina — mujer, Uruguay"


def test_texto_de_prueba_con_cada_nombre():
    for etiqueta in VOCES:
        assert NOMBRES[etiqueta] in app.TEXTO_PRUEBA.format(nombre=NOMBRES[etiqueta])


def test_config_con_voz_que_ya_no_existe(tmp_path, monkeypatch):
    archivo = tmp_path / "config.json"
    archivo.write_text(json.dumps({"voz": "Voz borrada — mujer, Marte", "velocidad": 5}))
    monkeypatch.setattr(app, "ARCHIVO_CONFIG", archivo)
    config = app.cargar_config()
    assert config["voz"] == app.CONFIG_DEFECTO["voz"]
    assert config["velocidad"] == 5


def test_config_rota_no_impide_arrancar(tmp_path, monkeypatch):
    archivo = tmp_path / "config.json"
    archivo.write_text("{esto no es json")
    monkeypatch.setattr(app, "ARCHIVO_CONFIG", archivo)
    assert app.cargar_config() == app.CONFIG_DEFECTO


# ---------------------------------------------------------------- texto

def test_detectar_rango_saltea_indice_y_bibliografia():
    lineas = ["Portada", "Índice", "Introducción 3", "Bibliografía 40",
              "Introducción", "Texto del trabajo.", "Más texto.", "Bibliografía", "Autor, Libro."]
    assert app.detectar_rango(lineas, "Introducción", "Bibliografía, Referencias") == (4, 7)


def test_detectar_rango_sin_marcas_lee_todo():
    lineas = ["uno", "dos", "tres"]
    assert app.detectar_rango(lineas, "", "") == (0, 3)
    assert app.detectar_rango(lineas, "Introducción", "Bibliografía") == (0, 3)


def test_partir_parrafo_no_pierde_texto():
    oracion = "Esta es una oración de prueba bastante larga para llenar el párrafo. "
    parrafo = (oracion * 120).strip()
    trozos = app.partir_parrafo(parrafo)
    assert len(trozos) > 1
    assert all(len(t) <= app.MAX_CARACTERES for t in trozos)
    assert " ".join(trozos).split() == parrafo.split()


def test_partir_parrafo_sin_puntos():
    parrafo = " ".join(["palabra"] * 1500)        # una "oración" de 11.999 caracteres
    trozos = app.partir_parrafo(parrafo)
    assert all(len(t) <= app.MAX_CARACTERES for t in trozos)
    assert " ".join(trozos).split() == parrafo.split()


# ---------------------------------------------------------------- audio

def test_unir_mp3_con_y_sin_pausa(tmp_path):
    cuadro = app.CUADRO_SILENCIO
    trozos = []
    for i, n in enumerate((10, 20, 30)):
        r = tmp_path / f"t{i}.mp3"
        r.write_bytes(cuadro * n)
        trozos.append(r)
    salida = tmp_path / "salida.mp3"
    app.unir_mp3(trozos, salida, 0)
    assert salida.read_bytes() == cuadro * 60
    app.unir_mp3(trozos, salida, 0.48)               # 0,48 s = 20 cuadros, entre los 3 trozos: 2 pausas
    assert len(salida.read_bytes()) == len(cuadro) * (60 + 2 * 20)


def test_cuadro_de_silencio_es_mp3_valido():
    c = app.CUADRO_SILENCIO
    assert len(c) == 144 and c[:2] == b"\xff\xf3"    # MPEG-2 capa III, 24 kHz, 48 kbps


# ---------------------------------------------------------------- formatos

def test_docx_sin_notas_al_pie():
    lineas = extraer.extraer_lineas(PRUEBAS / "prueba.docx", leer_notas=False)
    texto = "\n".join(lineas)
    assert "Este es el texto principal de prueba." in texto
    assert "nota al pie" not in texto


def test_docx_con_notas_al_pie():
    lineas = extraer.extraer_lineas(PRUEBAS / "prueba.docx", leer_notas=True)
    assert "Nota: Esta nota al pie no se debe leer." in lineas
    # la nota va justo después del párrafo que la llama
    assert lineas[lineas.index("Nota: Esta nota al pie no se debe leer.") - 1].startswith("Este es el texto")


def test_imagen_con_ocr(monkeypatch, tmp_path):
    monkeypatch.setattr(extraer, "CACHE_OCR", tmp_path)   # sin caché: que reconozca de verdad
    lineas = extraer.extraer_lineas(PRUEBAS / "prueba.png", avisar=lambda _t: None)
    assert "imagen de prueba" in " ".join(lineas)


def test_txt_con_renglones_cortados(tmp_path):
    archivo = tmp_path / "texto.txt"
    archivo.write_text("Primer párrafo que sigue en el ren-\nglón de abajo.\n\nSegundo párrafo.\n", encoding="utf-8")
    assert extraer.extraer_lineas(archivo) == ["Primer párrafo que sigue en el renglón de abajo.", "Segundo párrafo."]


def test_llamadas_de_nota_pegadas_en_pdf():
    assert extraer._sacar_llamadas_pegadas("la idea de sensación».25 Las imágenes") == \
        "la idea de sensación». Las imágenes"
    assert extraer._sacar_llamadas_pegadas("en 1945 y en el año 2000") == "en 1945 y en el año 2000"
