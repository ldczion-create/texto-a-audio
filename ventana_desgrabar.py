"""Ventana «Audio a texto»: elegir una grabación, desgrabarla, corregir el texto y guardarlo."""

import queue
import threading
import time
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox
from tkinter import font as tkfont

import ttkbootstrap as ttk

import desgrabar as d

_modelos = {}            # modelo ya cargado, por nombre: la segunda desgrabación arranca enseguida


class VentanaDesgrabar(ttk.Toplevel):
    def __init__(self, padre, config: dict, guardar_config):
        super().__init__(title="Audio a texto", transient=padre)
        alto = min(720, self.winfo_screenheight() - 80)
        self.geometry(f"900x{alto}")
        self.minsize(700, 480)
        self.config_app = config
        self.guardar_config = guardar_config
        self.audio: Path | None = None
        self.trozos: list[d.Trozo] = []
        self.ocupado = False
        self.cancelado = threading.Event()
        self.mensajes: queue.Queue = queue.Queue()
        self._armar()
        self.protocol("WM_DELETE_WINDOW", self.cerrar)
        self.after(100, self._leer_mensajes)

    def _armar(self):
        c = self.config_app
        base = tkfont.nametofont("TkDefaultFont").actual()["family"]
        cuerpo = ttk.Frame(self, padding=(20, 16, 20, 12))
        cuerpo.pack(fill="both", expand=True)

        encabezado = ttk.Frame(cuerpo)
        encabezado.pack(fill="x")
        titulos = ttk.Frame(encabezado)
        titulos.pack(side="left")
        ttk.Label(titulos, text="Audio a texto", font=(base, 18, "bold"), bootstyle="primary").pack(anchor="w")
        self.lbl_archivo = ttk.Label(titulos, bootstyle="secondary",
                                     text="Abrí una grabación (MP3, audio de WhatsApp, video…) para desgrabarla")
        self.lbl_archivo.pack(anchor="w")
        self.btn_abrir = ttk.Button(encabezado, text="Abrir audio…", command=self.abrir,
                                    bootstyle="primary", padding=(16, 8))
        self.btn_abrir.pack(side="right")
        ttk.Separator(cuerpo).pack(fill="x", pady=12)

        opciones = ttk.Frame(cuerpo)
        opciones.pack(fill="x")
        ttk.Label(opciones, text="Calidad").pack(side="left")
        self.calidad = tk.StringVar(value=c["desgrabar_calidad"])
        ttk.Combobox(opciones, textvariable=self.calidad, values=list(d.CALIDADES), state="readonly",
                     width=17).pack(side="left", padx=(8, 20))
        ttk.Label(opciones, text="Idioma").pack(side="left")
        self.idioma = tk.StringVar(value=c["desgrabar_idioma"])
        ttk.Combobox(opciones, textvariable=self.idioma, values=list(d.IDIOMAS), state="readonly",
                     width=13).pack(side="left", padx=(8, 20))
        self.con_tiempos = tk.BooleanVar(value=c["desgrabar_tiempos"])
        ttk.Checkbutton(opciones, text="Marcar el minuto de cada párrafo", variable=self.con_tiempos,
                        command=self._cambiar_tiempos, bootstyle="round-toggle").pack(side="left")

        # Abajo, antes que el texto: si la ventana es chica se achica el texto, no los botones.
        abajo = ttk.Frame(cuerpo)
        abajo.pack(side="bottom", fill="x")
        ttk.Separator(cuerpo).pack(side="bottom", fill="x", pady=12)
        self.btn_desgrabar = ttk.Button(abajo, text="Desgrabar", command=self.desgrabar, state="disabled",
                                        bootstyle="success", padding=(22, 10))
        self.btn_desgrabar.pack(side="left")
        self.btn_cancelar = ttk.Button(abajo, text="Cancelar", command=self.cancelado.set, state="disabled",
                                       bootstyle="danger-outline", padding=(14, 10))
        self.btn_cancelar.pack(side="left", padx=8)
        self.btn_guardar = ttk.Button(abajo, text="Guardar texto…", command=self.guardar, state="disabled",
                                      bootstyle="success-outline", padding=(14, 10))
        self.btn_guardar.pack(side="right")
        self.btn_copiar = ttk.Button(abajo, text="Copiar", command=self.copiar, state="disabled",
                                     bootstyle="secondary-outline", padding=(14, 10))
        self.btn_copiar.pack(side="right", padx=8)
        estado = ttk.Frame(abajo)
        estado.pack(side="left", fill="x", expand=True, padx=(8, 8))
        self.progreso = ttk.Progressbar(estado, mode="determinate", bootstyle="success-striped")
        self.progreso.pack(fill="x", pady=(4, 4))
        self.lbl_estado = ttk.Label(estado, text="", bootstyle="secondary")
        self.lbl_estado.pack(fill="x")

        cabecera = ttk.Frame(cuerpo)
        cabecera.pack(fill="x", pady=(16, 6))
        ttk.Label(cabecera, text="Texto", font=(base, 12, "bold")).pack(side="left")
        ttk.Label(cabecera, bootstyle="secondary",
                  text="   Se puede corregir acá antes de guardarlo.").pack(side="left")
        marco = ttk.Frame(cuerpo, bootstyle="light", padding=1)
        marco.pack(fill="both", expand=True)
        self.texto = tk.Text(marco, wrap="word", font=(base, 11), relief="flat", borderwidth=0,
                             highlightthickness=0, padx=14, pady=10, spacing1=3, spacing3=3,
                             background="white", foreground="#2c3e50", undo=True)
        barra = ttk.Scrollbar(marco, command=self.texto.yview, bootstyle="round")
        self.texto.configure(yscrollcommand=barra.set)
        barra.pack(side="right", fill="y")
        self.texto.pack(side="left", fill="both", expand=True)

    # ---- configuración

    def _config_actual(self) -> dict:
        c = self.config_app
        c["desgrabar_calidad"] = self.calidad.get()
        c["desgrabar_idioma"] = self.idioma.get()
        c["desgrabar_tiempos"] = bool(self.con_tiempos.get())
        return c

    def cerrar(self):
        if self.ocupado:
            pregunta = "Todavía está desgrabando. ¿Cerrar igual? Se pierde lo que va."
        elif self.texto.edit_modified():
            pregunta = "El texto no está guardado. ¿Cerrar igual?"
        else:
            pregunta = None
        if pregunta and not messagebox.askyesno("Audio a texto", pregunta, parent=self):
            return
        self.cancelado.set()
        self.guardar_config(self._config_actual())
        self.destroy()

    # ---- acciones

    def abrir(self):
        patrones = " ".join(f"*{e} *{e.upper()}" for e in d.FORMATOS_AUDIO)
        ruta = filedialog.askopenfilename(
            parent=self, initialdir=self.config_app.get("desgrabar_carpeta") or self.config_app["carpeta"],
            filetypes=[("Audio y video", patrones), ("Todos los archivos", "*")])
        if not ruta:
            return
        if self.texto.edit_modified() and not self._descartar_texto():
            return
        self.audio = Path(ruta)
        self.config_app["desgrabar_carpeta"] = str(self.audio.parent)
        self.lbl_archivo.config(text=self.audio.name)
        self.trozos = []
        self._poner_texto("")
        self.lbl_estado.config(text="")
        self.progreso.config(value=0)
        self._ocupar(False)

    def _descartar_texto(self) -> bool:
        return messagebox.askyesno("Texto sin guardar", "¿Descartar el texto desgrabado?", parent=self)

    def _poner_texto(self, texto: str):
        self.texto.config(state="normal")
        self.texto.delete("1.0", "end")
        self.texto.insert("1.0", texto)
        self.texto.edit_reset()
        self.texto.edit_modified(False)

    def _cambiar_tiempos(self):
        if not self.trozos or self.ocupado:
            return
        if self.texto.edit_modified() and not messagebox.askyesno(
                "Marcas de tiempo", "Para cambiar las marcas se vuelve a armar el texto y se pierden "
                                    "las correcciones que hiciste. ¿Seguir?", parent=self):
            self.con_tiempos.set(not self.con_tiempos.get())
            return
        self._poner_texto(d.como_texto(d.en_parrafos(self.trozos), self.con_tiempos.get()))

    def _ocupar(self, ocupado: bool):
        self.ocupado = ocupado
        hay_texto = bool(self.trozos)
        self.btn_desgrabar.config(state="disabled" if ocupado or not self.audio else "normal")
        self.btn_abrir.config(state="disabled" if ocupado else "normal")
        self.btn_cancelar.config(state="normal" if ocupado else "disabled")
        self.texto.config(state="disabled" if ocupado else "normal")    # que no se corrija mientras escribe
        for b in (self.btn_guardar, self.btn_copiar):
            b.config(state="normal" if hay_texto and not ocupado else "disabled")

    def desgrabar(self):
        if self.texto.edit_modified() and not self._descartar_texto():
            return
        c = self._config_actual()
        self.guardar_config(c)
        modelo = d.CALIDADES[c["desgrabar_calidad"]]
        idioma = d.IDIOMAS[c["desgrabar_idioma"]]
        audio = self.audio
        self.trozos = []
        self._poner_texto("")
        self.cancelado.clear()
        self._ocupar(True)
        self.progreso.config(mode="indeterminate")
        self.progreso.start(15)

        def tarea():
            try:
                if modelo not in _modelos:
                    if d.modelo_bajado(modelo):
                        self.mensajes.put(("estado", "Preparando el reconocimiento de voz…"))
                    else:
                        self.mensajes.put(("estado", f"Bajando el reconocimiento de voz ({d.TAMANIO[modelo]}, "
                                                     "solo la primera vez; necesita internet)…"))
                    _modelos[modelo] = d.cargar_modelo(modelo)
                if self.cancelado.is_set():
                    self.mensajes.put(("fin", "Cancelado."))
                    return
                self.mensajes.put(("estado", "Escuchando el principio…"))
                inicio = time.monotonic()

                def avisar(hecho, total, trozo):
                    self.mensajes.put(("trozo", (hecho, total, time.monotonic() - inicio, trozo)))

                d.desgrabar(_modelos[modelo], audio, idioma, avisar, self.cancelado)
                self.mensajes.put(("fin", "Cancelado: queda lo desgrabado hasta ahí." if self.cancelado.is_set()
                                   else "Listo. Revisá el texto y guardalo."))
            except Exception as e:
                self.mensajes.put(("error", f"No se pudo desgrabar {audio.name}.\n\n{e}"))
                self.mensajes.put(("fin", "Interrumpido."))

        threading.Thread(target=tarea, daemon=True).start()

    def copiar(self):
        self.clipboard_clear()
        self.clipboard_append(self.texto.get("1.0", "end-1c"))
        self.lbl_estado.config(text="Texto copiado: se puede pegar en Word, un mail, etc.")

    def guardar(self):
        salida = filedialog.asksaveasfilename(
            parent=self, initialdir=self.audio.parent, initialfile=f"{self.audio.stem}.docx",
            defaultextension=".docx",
            filetypes=[("Documento de Word", "*.docx"), ("Texto", "*.txt"), ("LibreOffice", "*.odt")])
        if not salida:
            return
        try:
            d.guardar(self.texto.get("1.0", "end-1c").strip(), Path(salida))
        except Exception as e:
            messagebox.showerror("No se pudo guardar", str(e), parent=self)
            return
        self.texto.edit_modified(False)
        self.lbl_estado.config(text=f"Guardado: {salida}")

    # ---- mensajes del trabajo en segundo plano

    def _leer_mensajes(self):
        if not self.winfo_exists():
            return
        while not self.mensajes.empty():
            tipo, dato = self.mensajes.get()
            if tipo == "estado":
                self.lbl_estado.config(text=dato)
            elif tipo == "trozo":
                hecho, total, transcurrido, trozo = dato
                if str(self.progreso.cget("mode")) == "indeterminate":
                    self.progreso.stop()
                    self.progreso.config(mode="determinate", maximum=max(total, 1))
                self.progreso.config(value=hecho)
                self.trozos.append(trozo)
                self._agregar_en_vivo(trozo)
                texto = f"Desgrabando: {d.hora(hecho)} de {d.hora(total)}"
                if hecho > 30 and transcurrido > 10:
                    falta = transcurrido / hecho * (total - hecho)
                    texto += f" · faltan ~{max(1, round(falta / 60))} min"
                self.lbl_estado.config(text=texto)
            elif tipo == "fin":
                self.progreso.stop()
                self.progreso.config(mode="determinate")
                if self.trozos:
                    self.progreso.config(value=self.progreso.cget("maximum"))
                    # se rearma con los párrafos bien cortados (en vivo se ve de a frases)
                    self._poner_texto(d.como_texto(d.en_parrafos(self.trozos), self.con_tiempos.get()))
                    self.texto.edit_modified(True)      # sin guardar: que pregunte antes de descartarlo
                elif not self.cancelado.is_set() and dato.startswith("Listo"):
                    dato = "No se oyó nada que se pueda pasar a texto."
                self.lbl_estado.config(text=dato)
                self._ocupar(False)
            elif tipo == "error":
                messagebox.showerror("Error", dato, parent=self)
        self.after(100, self._leer_mensajes)

    def _agregar_en_vivo(self, trozo: d.Trozo):
        """Mientras desgraba, cada frase se agrega al final y se muestra (si el usuario no subió a leer)."""
        al_final = self.texto.yview()[1] > 0.98
        separador = "" if len(self.trozos) == 1 else " "
        self.texto.config(state="normal")
        self.texto.insert("end", separador + trozo.texto)
        self.texto.config(state="disabled")
        if al_final:
            self.texto.see("end")
