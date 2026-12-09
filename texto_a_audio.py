#!/usr/bin/env python3
"""Texto a audio: convierte un documento (.docx, .pdf, .odt, .doc, .txt, imágenes, ...) en un MP3
leído con voces neuronales (edge-tts).

- Las notas al pie se saltean o se leen, según la opción (ver extraer.py).
- El inicio y el fin de la lectura se detectan por palabras configurables
  («Introducción», «Bibliografía») y se pueden ajustar con un clic.
- Parte el texto por párrafos, genera un MP3 por trozo (con caché y reintentos)
  y los une con un silencio corto entre párrafos.
- Recuerda la configuración (Linux: ~/.config/texto-a-audio, Windows: %APPDATA%\\texto-a-audio).
- Funciona en Linux y Windows sin programas externos (ver extraer.py para OCR y .doc).
"""

import asyncio
import base64
import hashlib
import json
import os
import queue
import re
import subprocess
import sys
import threading
import time
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox
from tkinter import font as tkfont

import edge_tts
import ttkbootstrap as ttk

from desgrabar import CALIDADES, IDIOMAS
from extraer import CACHE, EN_WINDOWS, FORMATOS, extraer_varios
from ventana_desgrabar import VentanaDesgrabar
from voces import GENERO, NOMBRES, VOCES

CONFIG_DEFECTO = {
    "voz": "Valentina — mujer, Uruguay",
    "velocidad": 0,                        # en %: 0 = velocidad normal de la voz
    "leer_notas": False,
    "marca_inicio": "Introducción",
    "marca_fin": "Bibliografía, Referencias",
    "carpeta": str(Path.home()),
    "pausa": 0.0,                          # segundos de silencio extra entre párrafos
    # audio a texto (ventana_desgrabar.py)
    "desgrabar_calidad": "Buena",
    "desgrabar_idioma": "Español",
    "desgrabar_tiempos": False,
    "desgrabar_carpeta": "",
}
MAX_CARACTERES = 2500           # tamaño máximo de cada trozo
EN_PARALELO = 4                 # pedidos simultáneos al servicio
REINTENTOS = 3
DIAS_CACHE = 30                # los trozos de audio guardados que no se usan hace más de esto se borran
if EN_WINDOWS:
    ARCHIVO_CONFIG = Path(os.environ.get("APPDATA", Path.home())) / "texto-a-audio" / "config.json"
else:
    ARCHIVO_CONFIG = Path.home() / ".config" / "texto-a-audio" / "config.json"
# Un cuadro MP3 de silencio (MPEG-2 capa III, 24 kHz mono 48 kbps, 24 ms): el mismo formato que entrega
# Edge, así la pausa entre párrafos se arma repitiéndolo, sin ffmpeg. Hecho con ffmpeg/lame sin reservorio.
CUADRO_SILENCIO = base64.b64decode(
    "//NkxAAAAANIAAAAAExBTUUzLjEwMAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA")
DURACION_CUADRO = 576 / 24000
TEXTO_PRUEBA = "Hola, soy {nombre}. Así suena mi voz leyendo tu documento, con pausas en las comas y en los puntos."


# ---------------------------------------------------------------- configuración

def cargar_config() -> dict:
    config = dict(CONFIG_DEFECTO)
    try:
        config.update(json.loads(ARCHIVO_CONFIG.read_text()))
    except (OSError, ValueError):
        pass
    for clave, validos in (("voz", VOCES), ("desgrabar_calidad", CALIDADES), ("desgrabar_idioma", IDIOMAS)):
        if config[clave] not in validos:
            config[clave] = CONFIG_DEFECTO[clave]
    return config


def guardar_config(config: dict):
    try:
        ARCHIVO_CONFIG.parent.mkdir(parents=True, exist_ok=True)
        ARCHIVO_CONFIG.write_text(json.dumps(config, ensure_ascii=False, indent=2))
    except OSError:
        pass


# ---------------------------------------------------------------- texto

def _marcas(texto: str) -> list[str]:
    return [m.strip().lower() for m in texto.split(",") if m.strip()]


def detectar_rango(lineas: list[str], marca_inicio: str, marca_fin: str) -> tuple[int, int]:
    """Busca títulos (líneas cortas) que empiecen con alguna de las marcas (separadas por coma).
    Fin: el último título de fin. Inicio: el último título de inicio antes del fin
    (el primero suele ser la entrada del índice). Sin marca o sin coincidencia: todo el texto."""
    inicios, fines = _marcas(marca_inicio), _marcas(marca_fin)

    def es_titulo(linea, marcas):
        return len(linea) < 80 and linea.lower().startswith(tuple(marcas)) if marcas else False

    fin = len(lineas)
    candidatos_fin = [i for i, l in enumerate(lineas) if es_titulo(l, fines)]
    candidatos_inicio = [i for i, l in enumerate(lineas) if es_titulo(l, inicios)]
    if candidatos_fin:
        fin = candidatos_fin[-1]
    antes_del_fin = [i for i in candidatos_inicio if i < fin]
    inicio = antes_del_fin[-1] if antes_del_fin else 0
    if candidatos_fin and fin <= inicio:
        fin = len(lineas)
    return inicio, fin


def partir_parrafo(parrafo: str) -> list[str]:
    """Si el párrafo es muy largo lo corta entre oraciones."""
    if len(parrafo) <= MAX_CARACTERES:
        return [parrafo]
    trozos, actual = [], ""
    for oracion in re.split(r"(?<=[.!?…;:])\s+", parrafo):
        while len(oracion) > MAX_CARACTERES:        # oración enorme (sin puntos): corte por espacios
            corte = oracion.rfind(" ", 0, MAX_CARACTERES)
            corte = corte if corte > 0 else MAX_CARACTERES
            if actual:
                trozos.append(actual)
                actual = ""
            trozos.append(oracion[:corte])
            oracion = oracion[corte:].strip()
        if actual and len(actual) + len(oracion) + 1 > MAX_CARACTERES:
            trozos.append(actual)
            actual = oracion
        else:
            actual = f"{actual} {oracion}".strip()
    if actual:
        trozos.append(actual)
    return trozos


# ---------------------------------------------------------------- audio

def ruta_cache(texto: str, voz: str, velocidad: str) -> Path:
    h = hashlib.sha1(f"{voz}|{velocidad}|{texto}".encode()).hexdigest()
    return CACHE / f"{h}.mp3"


async def sintetizar(texto: str, destino: Path, voz: str, velocidad: str):
    ultimo_error = None
    for intento in range(REINTENTOS):
        try:
            tmp = destino.with_suffix(".part")
            await edge_tts.Communicate(texto, voz, rate=velocidad).save(str(tmp))
            tmp.replace(destino)
            return
        except Exception as e:  # corte de red, servicio ocupado, etc.
            ultimo_error = e
            await asyncio.sleep(2 + 3 * intento)
    raise RuntimeError(f"No se pudo generar un trozo después de {REINTENTOS} intentos: {ultimo_error}")


async def generar_trozos(trozos, voz, velocidad, avisar, cancelado):
    """Genera los MP3 que falten en la caché. avisar(hechos, total)."""
    CACHE.mkdir(parents=True, exist_ok=True)
    rutas = [ruta_cache(t, voz, velocidad) for t in trozos]
    # Párrafos repetidos (por ejemplo dos títulos iguales) comparten archivo: se generan una sola vez.
    pendientes = {}
    for texto, ruta in zip(trozos, rutas):
        if ruta.exists():
            ruta.touch()          # en uso: que la limpieza de lo viejo no lo borre
        else:
            pendientes[ruta] = texto
    total = len(set(rutas))
    hechos = total - len(pendientes)
    avisar(hechos, total)
    sem = asyncio.Semaphore(EN_PARALELO)

    async def uno(ruta, texto):
        nonlocal hechos
        async with sem:
            if cancelado.is_set():
                return
            await sintetizar(texto, ruta, voz, velocidad)
            hechos += 1
            avisar(hechos, total)

    await asyncio.gather(*(uno(r, t) for r, t in pendientes.items()))
    return rutas


def unir_mp3(rutas: list[Path], salida: Path, pausa: float = 0.0):
    """Une los trozos, con `pausa` segundos de silencio entre medio (0 = seguidos).
    Los MP3 de Edge son cuadros MP3 sin encabezados, todos del mismo formato: alcanza con pegarlos."""
    silencio = CUADRO_SILENCIO * round(pausa / DURACION_CUADRO) if pausa > 0 else b""
    tmp = salida.with_name(salida.name + ".part")
    with tmp.open("wb") as f:
        for i, r in enumerate(rutas):
            if i and silencio:
                f.write(silencio)
            f.write(r.read_bytes())
    tmp.replace(salida)


def abrir_con_el_sistema(ruta: Path):
    """Abre un archivo o carpeta con el programa que corresponda (reproductor, explorador)."""
    if EN_WINDOWS:
        os.startfile(ruta)
    elif sys.platform == "darwin":
        subprocess.Popen(["open", str(ruta)])
    else:
        subprocess.Popen(["xdg-open", str(ruta)])


def reproducir(ruta: Path):
    if not EN_WINDOWS and subprocess.run(["which", "ffplay"], capture_output=True).returncode == 0:
        subprocess.Popen(["ffplay", "-nodisp", "-autoexit", "-loglevel", "quiet", str(ruta)])
    else:
        abrir_con_el_sistema(ruta)


def limpiar_cache():
    """Borra los trozos de audio que no se usan hace más de DIAS_CACHE días."""
    limite = time.time() - DIAS_CACHE * 86400
    for archivo in CACHE.glob("*.mp3"):
        try:
            if archivo.stat().st_mtime < limite:
                archivo.unlink()
        except OSError:
            pass


# ---------------------------------------------------------------- interfaz

TEMA = "flatly"
COLOR_FUERA = "#b0b8c1"       # texto que no se lee
COLOR_MARCADA = "#fff3cd"     # línea elegida con el clic
COLOR_NOTA = "#7b5ea7"        # notas al pie


class App(ttk.Window):
    def __init__(self):
        # className: el nombre que Linux usa para juntar la ventana con su ícono en la barra
        super().__init__(title="Texto a audio", themename=TEMA, className="texto-a-audio")
        alto = min(780, self.winfo_screenheight() - 80)     # que entre en pantallas chicas
        self.geometry(f"1080x{alto}")
        self.minsize(820, 560)

        self.config_app = cargar_config()
        self.documentos: list[Path] = []
        self.lineas: list[str] = []
        self.inicio = 0
        self.fin = 0
        self.linea_marcada: int | None = None
        self.ocupado = False
        self.cancelado = threading.Event()
        self.mensajes: queue.Queue = queue.Queue()

        self._armar()
        self.protocol("WM_DELETE_WINDOW", self.cerrar)
        self.after(100, self._leer_mensajes)

    def _armar(self):
        c = self.config_app
        base = tkfont.nametofont("TkDefaultFont").actual()["family"]
        fuente_titulo = (base, 18, "bold")
        fuente_texto = (base, 11)

        cuerpo = ttk.Frame(self, padding=(20, 16, 20, 12))
        cuerpo.pack(fill="both", expand=True)

        # ---- encabezado
        encabezado = ttk.Frame(cuerpo)
        encabezado.pack(fill="x")
        titulos = ttk.Frame(encabezado)
        titulos.pack(side="left")
        ttk.Label(titulos, text="Texto a audio", font=fuente_titulo, bootstyle="primary").pack(anchor="w")
        self.lbl_archivo = ttk.Label(titulos, text="Abrí un documento (Word, PDF, imágenes…) para empezar",
                                     bootstyle="secondary")
        self.lbl_archivo.pack(anchor="w")
        ttk.Button(encabezado, text="Abrir documento o imágenes…", command=self.abrir,
                   bootstyle="primary", padding=(16, 8)).pack(side="right")
        ttk.Button(encabezado, text="Audio a texto…", command=self.abrir_desgrabar,
                   bootstyle="primary-outline", padding=(16, 8)).pack(side="right", padx=(0, 8))
        ttk.Separator(cuerpo).pack(fill="x", pady=12)

        # ---- tarjetas: voz | qué se lee
        tarjetas = ttk.Frame(cuerpo)
        tarjetas.pack(fill="x")
        tarjetas.columnconfigure(1, weight=1)

        voz = ttk.Labelframe(tarjetas, text=" Voz ", padding=(14, 8))
        voz.grid(row=0, column=0, sticky="nsew", padx=(0, 12))
        ttk.Label(voz, text="Mostrar").grid(row=0, column=0, sticky="w", pady=4)
        filtro = ttk.Frame(voz)
        filtro.grid(row=0, column=1, columnspan=2, sticky="w", padx=(10, 0), pady=4)
        self.filtro_genero = tk.StringVar(value="todas")
        for valor, texto in (("todas", "Todas (50)"), ("mujer", "Mujeres (25)"), ("hombre", "Hombres (25)")):
            ttk.Radiobutton(filtro, text=texto, value=valor, variable=self.filtro_genero,
                            command=self.filtrar_voces, bootstyle="info-outline-toolbutton",
                            padding=(8, 3)).pack(side="left")
        ttk.Label(voz, text="Voz").grid(row=1, column=0, sticky="w", pady=4)
        self.voz = tk.StringVar(value=c["voz"])
        self.cmb_voz = ttk.Combobox(voz, textvariable=self.voz, values=list(VOCES), state="readonly",
                                    width=34, height=20)
        self.cmb_voz.grid(row=1, column=1, columnspan=2, sticky="ew", padx=(10, 0), pady=4)
        ttk.Label(voz, text="Velocidad (%)").grid(row=2, column=0, sticky="w", pady=4)
        self.velocidad = tk.IntVar(value=c["velocidad"])
        ttk.Spinbox(voz, from_=-50, to=50, increment=1, textvariable=self.velocidad,
                    width=6).grid(row=2, column=1, sticky="w", padx=(10, 0), pady=4)
        ttk.Label(voz, text="0 = normal", bootstyle="secondary").grid(row=2, column=2, sticky="w", padx=8)
        ttk.Label(voz, text="Pausa entre párrafos (s)").grid(row=3, column=0, sticky="w", pady=4)
        self.pausa = tk.DoubleVar(value=c["pausa"])
        ttk.Spinbox(voz, from_=0, to=3, increment=0.1, textvariable=self.pausa, format="%.1f",
                    width=6).grid(row=3, column=1, sticky="w", padx=(10, 0), pady=4)
        self.btn_probar = ttk.Button(voz, text="▶  Probar voz", command=self.probar_voz,
                                     bootstyle="info-outline")
        self.btn_probar.grid(row=4, column=0, columnspan=3, sticky="ew", pady=(8, 2))

        opciones = ttk.Labelframe(tarjetas, text=" Qué se lee ", padding=(14, 8))
        opciones.grid(row=0, column=1, sticky="nsew")
        opciones.columnconfigure(1, weight=1)
        ttk.Label(opciones, text="Empieza en el título").grid(row=0, column=0, sticky="w", pady=4)
        self.marca_inicio = tk.StringVar(value=c["marca_inicio"])
        e1 = ttk.Entry(opciones, textvariable=self.marca_inicio)
        e1.grid(row=0, column=1, sticky="ew", padx=(10, 0), pady=4)
        ttk.Label(opciones, text="Termina antes del título").grid(row=1, column=0, sticky="w", pady=4)
        self.marca_fin = tk.StringVar(value=c["marca_fin"])
        e2 = ttk.Entry(opciones, textvariable=self.marca_fin)
        e2.grid(row=1, column=1, sticky="ew", padx=(10, 0), pady=4)
        for e in (e1, e2):
            e.bind("<Return>", lambda _e: self.aplicar_marcas())
            e.bind("<FocusOut>", lambda _e: self.aplicar_marcas())
        ttk.Label(opciones, bootstyle="secondary", wraplength=380, justify="left",
                  text="Varias palabras separadas por coma. Vacío = desde el principio / hasta el final.").grid(
            row=2, column=0, columnspan=2, sticky="w", pady=(0, 6))
        self.leer_notas = tk.BooleanVar(value=c["leer_notas"])
        ttk.Checkbutton(opciones, text="Leer las notas al pie (después del párrafo que las llama)",
                        variable=self.leer_notas, command=self.recargar,
                        bootstyle="round-toggle").grid(row=3, column=0, columnspan=2, sticky="w", pady=4)

        # Lo de abajo se empaqueta antes que el texto: si la ventana es chica, se achica el texto
        # y no se esconden los botones.
        # ---- generar
        abajo = ttk.Frame(cuerpo)
        abajo.pack(side="bottom", fill="x")
        ttk.Separator(cuerpo).pack(side="bottom", fill="x", pady=12)
        self.btn_generar = ttk.Button(abajo, text="Generar MP3…", command=self.generar, state="disabled",
                                      bootstyle="success", padding=(22, 10))
        self.btn_generar.pack(side="left")
        self.btn_cancelar = ttk.Button(abajo, text="Cancelar", command=self.cancelado.set, state="disabled",
                                       bootstyle="danger-outline", padding=(14, 10))
        self.btn_cancelar.pack(side="left", padx=8)
        estado = ttk.Frame(abajo)
        estado.pack(side="left", fill="x", expand=True, padx=(8, 0))
        self.progreso = ttk.Progressbar(estado, mode="determinate", bootstyle="success-striped")
        self.progreso.pack(fill="x", pady=(4, 4))
        self.lbl_estado = ttk.Label(estado, text="", bootstyle="secondary")
        self.lbl_estado.pack(fill="x")

        marcas = ttk.Frame(cuerpo)
        marcas.pack(side="bottom", fill="x", pady=(8, 0))
        ttk.Button(marcas, text="Empezar acá", command=self.marcar_inicio,
                   bootstyle="secondary-outline").pack(side="left")
        ttk.Button(marcas, text="Terminar antes de acá", command=self.marcar_fin,
                   bootstyle="secondary-outline").pack(side="left", padx=6)
        ttk.Button(marcas, text="Leer todo", command=self.leer_todo,
                   bootstyle="secondary-outline").pack(side="left")
        self.lbl_rango = ttk.Label(marcas, text="", bootstyle="primary")
        self.lbl_rango.pack(side="right")

        # ---- vista previa del texto
        cabecera_texto = ttk.Frame(cuerpo)
        cabecera_texto.pack(fill="x", pady=(16, 6))
        ttk.Label(cabecera_texto, text="Texto", font=(base, 12, "bold")).pack(side="left")
        ttk.Label(cabecera_texto, bootstyle="secondary",
                  text="   Hacé clic en una línea para marcarla como inicio o fin. "
                       "Lo que queda en gris no se lee.").pack(side="left")

        marco = ttk.Frame(cuerpo, bootstyle="light", padding=1)   # borde fino alrededor del texto
        marco.pack(fill="both", expand=True)
        self.texto = tk.Text(marco, wrap="word", cursor="arrow", font=fuente_texto, relief="flat",
                             borderwidth=0, highlightthickness=0, padx=14, pady=10,
                             spacing1=3, spacing3=3, background="white", foreground="#2c3e50")
        barra = ttk.Scrollbar(marco, command=self.texto.yview, bootstyle="round")
        self.texto.configure(yscrollcommand=barra.set, state="disabled")
        barra.pack(side="right", fill="y")
        self.texto.pack(side="left", fill="both", expand=True)
        self.texto.tag_configure("fuera", foreground=COLOR_FUERA)
        self.texto.tag_configure("marcada", background=COLOR_MARCADA)
        self.texto.tag_configure("limite", font=(base, 11, "bold"))
        self.texto.tag_configure("nota", foreground=COLOR_NOTA)
        self.texto.bind("<Button-1>", self._clic_linea)

    # ---- configuración

    def _config_actual(self) -> dict:
        c = self.config_app
        c["voz"] = self.voz.get()
        try:
            c["velocidad"] = int(self.velocidad.get())
        except (tk.TclError, ValueError):
            pass
        try:
            c["pausa"] = max(0.0, min(3.0, float(self.pausa.get())))
        except (tk.TclError, ValueError):
            pass
        c["leer_notas"] = bool(self.leer_notas.get())
        c["marca_inicio"] = self.marca_inicio.get()
        c["marca_fin"] = self.marca_fin.get()
        return c

    def cerrar(self):
        v = getattr(self, "ventana_desgrabar", None)
        if v is not None and v.winfo_exists():
            v.cerrar()
            if v.winfo_exists():         # eligió no cerrar: sigue desgrabando
                return
        guardar_config(self._config_actual())
        self.destroy()

    # ---- documento

    def abrir(self):
        patrones = " ".join(f"*{e} *{e.upper()}" for e in FORMATOS)
        # Se pueden elegir varios archivos (por ejemplo fotos de páginas): se leen en orden de nombre
        rutas = filedialog.askopenfilenames(
            initialdir=self.config_app["carpeta"],
            filetypes=[("Documentos e imágenes", patrones), ("Todos los archivos", "*")])
        if rutas:
            rutas = sorted(Path(r) for r in rutas)
            self.config_app["carpeta"] = str(rutas[0].parent)
            self._cargar(rutas)

    def abrir_desgrabar(self):
        """Ventana aparte para desgrabar audios; si ya está abierta, la trae adelante."""
        v = getattr(self, "ventana_desgrabar", None)
        if v is not None and v.winfo_exists():
            v.deiconify()
            v.lift()
            return
        self.ventana_desgrabar = VentanaDesgrabar(self, self._config_actual(), guardar_config)

    def recargar(self):
        if self.documentos and not self.ocupado:
            self._cargar(self.documentos, conservar_posicion=True)

    def _cargar(self, rutas: list[Path], conservar_posicion=False):
        """Extrae el texto en segundo plano (un PDF grande o un .doc pueden tardar unos segundos)."""
        self._ocupar(True)
        nombre = rutas[0].name if len(rutas) == 1 else f"{len(rutas)} archivos"
        self.lbl_estado.config(text=f"Leyendo {nombre}…")
        self.progreso.config(mode="indeterminate")
        self.progreso.start(15)
        leer_notas = bool(self.leer_notas.get())
        posicion = self.texto.yview()[0] if conservar_posicion else None

        def tarea():
            try:
                lineas = extraer_varios(rutas, leer_notas, lambda t: self.mensajes.put(("estado", t)))
                if not lineas:
                    raise RuntimeError("No se encontró texto en el documento.")
                self.mensajes.put(("abierto", (rutas, lineas, posicion)))
            except Exception as e:
                self.mensajes.put(("no_abierto", f"No se pudo leer {nombre}.\n\n{e}"))

        threading.Thread(target=tarea, daemon=True).start()

    def _abierto(self, rutas, lineas, posicion):
        self.documentos = rutas
        self.lineas = lineas
        self.lbl_archivo.config(
            text=rutas[0].name if len(rutas) == 1 else f"{len(rutas)} archivos: {rutas[0].name} … {rutas[-1].name}")
        self.linea_marcada = None
        self.inicio, self.fin = detectar_rango(lineas, self.marca_inicio.get(), self.marca_fin.get())
        self._mostrar_texto()
        if posicion is not None:
            self.texto.yview_moveto(posicion)
        else:
            self.texto.see(f"{self.inicio + 1}.0")
        notas = sum(l.startswith("Nota:") for l in lineas)
        aviso = f" · {notas} notas al pie incluidas" if notas else ""
        if any(r.suffix.lower() == ".pdf" for r in rutas):
            aviso += " · PDF: notas, encabezados y números de página se detectan por formato, revisá el texto"
        self.lbl_estado.config(text=f"{len(lineas)} párrafos{aviso}")

    def aplicar_marcas(self):
        if not self.lineas or self.ocupado:
            return
        self.inicio, self.fin = detectar_rango(self.lineas, self.marca_inicio.get(), self.marca_fin.get())
        self._pintar()
        self.texto.see(f"{self.inicio + 1}.0")

    def _mostrar_texto(self):
        self.texto.config(state="normal")
        self.texto.delete("1.0", "end")
        self.texto.insert("1.0", "\n".join(self.lineas))
        for i, l in enumerate(self.lineas):
            if l.startswith("Nota:"):
                self.texto.tag_add("nota", f"{i + 1}.0", f"{i + 1}.end")
        self.texto.config(state="disabled")
        self._pintar()

    def _pintar(self):
        t = self.texto
        for tag in ("fuera", "marcada", "limite"):
            t.tag_remove(tag, "1.0", "end")
        if self.inicio > 0:
            t.tag_add("fuera", "1.0", f"{self.inicio + 1}.0")
        if self.fin < len(self.lineas):
            t.tag_add("fuera", f"{self.fin + 1}.0", "end")
        t.tag_add("limite", f"{self.inicio + 1}.0", f"{self.inicio + 1}.end")
        t.tag_raise("fuera")
        if self.linea_marcada is not None:
            n = self.linea_marcada + 1
            t.tag_add("marcada", f"{n}.0", f"{n}.end")
        caracteres = sum(len(l) for l in self.lineas[self.inicio:self.fin])
        # ~1020 caracteres por minuto a velocidad normal (medido: 980 con Mateo a -4 %)
        try:
            factor = max(0.5, 1 + int(self.velocidad.get()) / 100)
        except (tk.TclError, ValueError):
            factor = 1
        minutos = caracteres / (1020 * factor)
        duracion = f"{minutos / 60:.1f} h" if minutos >= 90 else f"{minutos:.0f} min"
        self.lbl_rango.config(
            text=f"Se leen los párrafos {self.inicio + 1} a {self.fin} · ~{duracion} de audio")

    def _clic_linea(self, evento):
        if not self.lineas:
            return "break"
        self.linea_marcada = int(self.texto.index(f"@{evento.x},{evento.y}").split(".")[0]) - 1
        self._pintar()
        return "break"

    def marcar_inicio(self):
        if self.linea_marcada is None:
            return
        self.inicio = self.linea_marcada
        if self.fin <= self.inicio:
            self.fin = len(self.lineas)
        self._pintar()

    def marcar_fin(self):
        if self.linea_marcada is None or self.linea_marcada <= self.inicio:
            messagebox.showinfo("Fin", "El fin tiene que estar después del inicio.")
            return
        self.fin = self.linea_marcada
        self._pintar()

    def leer_todo(self):
        self.inicio, self.fin = 0, len(self.lineas)
        self._pintar()

    # ---- audio

    def filtrar_voces(self):
        """Muestra solo las voces de mujer, de hombre o todas. Si la voz elegida queda afuera,
        pasa a la primera de la lista filtrada."""
        filtro = self.filtro_genero.get()
        valores = [e for e in VOCES if filtro == "todas" or GENERO[e] == filtro]
        self.cmb_voz.configure(values=valores)
        if self.voz.get() not in valores:
            self.voz.set(valores[0])

    def _voz_y_velocidad(self):
        c = self._config_actual()
        return VOCES[c["voz"]], f"{c['velocidad']:+d}%"

    def probar_voz(self):
        voz, velocidad = self._voz_y_velocidad()
        texto = TEXTO_PRUEBA.format(nombre=NOMBRES[self.config_app["voz"]])
        self.btn_probar.config(state="disabled")

        def tarea():
            try:
                ruta = ruta_cache(texto, voz, velocidad)
                if not ruta.exists():
                    CACHE.mkdir(parents=True, exist_ok=True)
                    asyncio.run(sintetizar(texto, ruta, voz, velocidad))
                reproducir(ruta)
            except Exception as e:
                self.mensajes.put(("error", f"No se pudo probar la voz (¿hay internet?).\n\n{e}"))
            self.mensajes.put(("probar_listo", None))

        threading.Thread(target=tarea, daemon=True).start()

    def _ocupar(self, ocupado: bool):
        self.ocupado = ocupado
        self.btn_generar.config(state="disabled" if ocupado or not self.lineas else "normal")

    def generar(self):
        guardar_config(self._config_actual())
        salida = filedialog.asksaveasfilename(
            initialdir=self.documentos[0].parent, initialfile=f"{self.documentos[0].stem}.mp3",
            defaultextension=".mp3", filetypes=[("Audio MP3", "*.mp3")])
        if not salida:
            return
        trozos = [t for l in self.lineas[self.inicio:self.fin] for t in partir_parrafo(l)]
        voz, velocidad = self._voz_y_velocidad()
        pausa = self.config_app["pausa"]
        self.cancelado.clear()
        self._ocupar(True)
        self.btn_cancelar.config(state="normal")
        self.progreso.config(mode="determinate", maximum=len(set(trozos)), value=0)

        def avisar(hechos, total):
            self.mensajes.put(("avance", (hechos, total)))

        def tarea():
            try:
                rutas = asyncio.run(generar_trozos(trozos, voz, velocidad, avisar, self.cancelado))
                if self.cancelado.is_set():
                    self.mensajes.put(("fin", "Cancelado. Lo generado queda guardado: "
                                              "si volvés a generar, sigue desde donde quedó."))
                    return
                self.mensajes.put(("estado", "Uniendo los trozos en un solo MP3…"))
                unir_mp3(rutas, Path(salida), pausa)
                self.mensajes.put(("fin", f"Listo: {salida}"))
                self.mensajes.put(("listo", salida))
            except Exception as e:
                self.mensajes.put(("error", f"Se cortó la generación (¿hay internet?).\n"
                                            f"Lo ya generado queda guardado; podés volver a intentar.\n\n{e}"))
                self.mensajes.put(("fin", "Interrumpido."))

        threading.Thread(target=tarea, daemon=True).start()

    def _leer_mensajes(self):
        while not self.mensajes.empty():
            tipo, dato = self.mensajes.get()
            if tipo == "avance":
                hechos, total = dato
                self.progreso.config(value=hechos)
                self.lbl_estado.config(text=f"Generando trozo {hechos} de {total}…")
            elif tipo == "estado":
                self.lbl_estado.config(text=dato)
            elif tipo == "abierto":
                self.progreso.stop()
                self.progreso.config(mode="determinate", value=0)
                self._abierto(*dato)
                self._ocupar(False)
            elif tipo == "no_abierto":
                self.progreso.stop()
                self.progreso.config(mode="determinate", value=0)
                self._ocupar(False)
                self.lbl_estado.config(text="")
                messagebox.showerror("No se pudo abrir", dato)
            elif tipo == "fin":
                self.lbl_estado.config(text=dato)
                self._ocupar(False)
                self.btn_cancelar.config(state="disabled")
            elif tipo == "error":
                messagebox.showerror("Error", dato)
            elif tipo == "listo":
                if messagebox.askyesno("Audio listo", f"Se generó el audio:\n{dato}\n\n¿Abrir la carpeta?"):
                    abrir_con_el_sistema(Path(dato).parent)
            elif tipo == "probar_listo":
                self.btn_probar.config(state="normal")
        self.after(100, self._leer_mensajes)


def main():
    # Uso oculto, para la prueba automática del .exe en GitHub:
    #   texto_a_audio --extraer ENTRADA SALIDA.txt [--notas]
    if len(sys.argv) >= 4 and sys.argv[1] == "--extraer":
        salida = Path(sys.argv[3])
        try:
            lineas = extraer_varios([Path(sys.argv[2])], "--notas" in sys.argv, avisar=lambda _t: None)
            salida.write_text("\n".join(lineas), encoding="utf-8")
        except Exception as e:     # sin ventana de error: la prueba automática no tiene a quién mostrarla
            salida.write_text(f"ERROR: {e!r}", encoding="utf-8")
            sys.exit(1)
        return
    # Desgrabar sin ventana, para la prueba automática de los instaladores (baja el modelo «Rápida»):
    #   texto_a_audio --desgrabar AUDIO SALIDA.txt
    if len(sys.argv) >= 4 and sys.argv[1] == "--desgrabar":
        import desgrabar
        salida = Path(sys.argv[3])
        try:
            modelo = desgrabar.cargar_modelo(desgrabar.CALIDADES["Rápida"])
            trozos = desgrabar.desgrabar(modelo, Path(sys.argv[2]), "es", lambda *_: None, threading.Event())
            salida.write_text(desgrabar.como_texto(desgrabar.en_parrafos(trozos), True), encoding="utf-8")
        except Exception as e:
            salida.write_text(f"ERROR: {e!r}", encoding="utf-8")
            sys.exit(1)
        return
    # Otro uso oculto para la prueba automática: abre la ventana, la dibuja y la cierra.
    #   texto_a_audio --probar-ventana SALIDA.txt
    if len(sys.argv) >= 3 and sys.argv[1] == "--probar-ventana":
        salida = Path(sys.argv[2])
        try:
            app = App()
            app.update()
            app.abrir_desgrabar()
            app.update()
            import faster_whisper
            salida.write_text(f"ok {len(app.cmb_voz.cget('values'))} voces · audio a texto ok", encoding="utf-8")
            app.destroy()
        except Exception as e:
            salida.write_text(f"ERROR: {e!r}", encoding="utf-8")
            sys.exit(1)
        return
    threading.Thread(target=limpiar_cache, daemon=True).start()
    App().mainloop()


if __name__ == "__main__":
    main()
