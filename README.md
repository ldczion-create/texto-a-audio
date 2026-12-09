# Texto a audio

Convierte un documento en un MP3 leído por una voz natural (uruguaya o argentina).
Formatos: `.docx`, `.pdf` (también escaneados), `.odt`, `.doc`, `.rtf`, `.epub`, `.html`, `.md`, `.txt`
y fotos o imágenes de páginas (`.jpg`, `.png`, `.tif`…), que se leen con reconocimiento de texto (OCR).

## Windows

1. Bajar **TextoAAudio.exe** de la sección [Releases](../../releases/latest).
2. Abrirlo con doble clic. No hace falta instalar nada.

La primera vez, Windows puede mostrar «Windows protegió su PC», porque el programa no está firmado:
clic en **Más información → Ejecutar de todas formas**.

Solo para archivos `.doc` y `.rtf` hace falta tener instalado [LibreOffice](https://es.libreoffice.org)
(o guardar el documento como `.docx` desde Word).

## Linux (Ubuntu 22.04 o más nuevo)

1. Bajar **texto-a-audio_…_amd64.deb** de [Releases](../../releases/latest).
2. Abrirlo con doble clic (se instala con el Centro de software) o, en una terminal:
   `sudo apt install ./texto-a-audio_*.deb`.
3. Queda en el menú de aplicaciones como **Texto a audio**.

Trae todo lo que necesita adentro: no hace falta instalar nada más.

Para correrlo desde el código, en cambio:

```bash
sudo apt install python3-tk
pip install --user -r requirements.txt
python3 texto_a_audio.py
```

Opcional: `sudo apt install tesseract-ocr tesseract-ocr-spa` hace el OCR de PDFs escaneados más rápido
(procesa varias páginas a la vez). Sin eso, se usa el OCR incluido.

## Uso

1. **Abrir documento o imágenes…** y elegirlo. Se pueden elegir varias imágenes juntas (por ejemplo
   fotos de páginas): se leen en orden de nombre (`pag01.jpg`, `pag02.jpg`…).
2. **Qué se lee:**
   - *Empieza en el título* / *Termina antes del título*: palabras con las que empiezan esos títulos
     (por defecto «Introducción» y «Bibliografía, Referencias»; se pueden poner varias separadas por coma).
     Si la palabra aparece también en el índice, se toma la del texto. Vacío = desde el principio / hasta el final.
   - *Leer las notas al pie*: apagado no las lee; prendido las lee después del párrafo que las llama,
     precedidas de «Nota:».
   - También se puede hacer clic en una línea y **Empezar acá** / **Terminar antes de acá**.
     Lo que queda en gris no se lee.
3. Elegir la voz (50 voces: 25 de mujer y 25 de hombre; el filtro «Mujeres / Hombres» acorta la lista),
   la velocidad (en %, 0 = normal) y la pausa entre párrafos (por defecto 0: los párrafos van seguidos,
   con la pausa natural del punto). **Probar voz** reproduce una frase de ejemplo («Hola, soy Valentina…»).
4. **Generar MP3…** y elegir dónde guardarlo.

La configuración (voz, velocidad, pausa, títulos, notas) se recuerda para la próxima vez.
Si se corta internet o se cancela, lo generado queda guardado y al volver a generar sigue desde donde quedó.
Lo guardado que no se usa hace más de 30 días se borra solo.

## Audio a texto (desgrabar)

El botón **Audio a texto…** abre otra ventana que hace lo inverso: pasa una grabación a texto
(una entrevista, una clase, un audio de WhatsApp…). Lee MP3, M4A, OGG/OPUS, WAV, FLAC, WMA, AAC y
el sonido de videos (MP4, MKV, WEBM, MOV…).

1. **Abrir audio…** y elegir la grabación.
2. Elegir la **calidad** y el **idioma** (por defecto, español), y si se quiere el minuto de cada
   párrafo al principio («[12:30] …»), útil para volver a escuchar una parte.
3. **Desgrabar**. El texto va apareciendo mientras escucha, con el tiempo que falta.
4. Corregir lo que haga falta en el mismo cuadro y **Guardar texto…** (Word, .txt u .odt) o **Copiar**.

El texto sale en párrafos: empieza uno nuevo cuando la persona hace una pausa larga.

El reconocimiento de voz (Whisper) funciona en la propia computadora: lo que se graba no sale de ella
y no tiene costo. Solo la primera vez que se usa cada calidad necesita internet para bajarla:

| Calidad | Se baja una vez | Tiempo aproximado para 1 hora de audio* |
|---|---|---|
| Rápida | 145 MB | 6 a 10 min |
| Buena (por defecto) | 480 MB | 15 a 25 min |
| Muy buena (lenta) | 1,5 GB | 45 a 75 min |

\* En una computadora común de 4 núcleos; depende de la máquina y de cuánto silencio tenga la grabación.

## Voces

50 voces, mitad de mujer y mitad de hombre:

- **45 voces en español** de 22 países: Uruguay, Argentina, Bolivia, Chile, Colombia, Costa Rica, Cuba,
  Ecuador, El Salvador, España, Estados Unidos, Guatemala, Guinea Ecuatorial, Honduras, México, Nicaragua,
  Panamá, Paraguay, Perú, Puerto Rico, República Dominicana y Venezuela.
- **5 voces multilingües** (Ava, Emma, Brian, Giuseppe y Hyunsu): son de otro idioma de origen pero
  leen en español; completan la paridad (en español hay 23 de mujer y 22 de hombre).

Todas se probaron transcribiendo lo que leen con un reconocedor de voz (Whisper): las 55 candidatas
leyeron en español sin pasarse a otro idioma, con 0 a 6 % de palabras distintas al texto original.
Las 5 multilingües se eligieron entre 10 por tener los mejores resultados en un texto difícil
(rr, ñ, ll, j), donde rindieron igual que las nativas.

## PDF

Un PDF no dice qué es nota al pie: el programa la reconoce por la letra más chica al pie de la página.
También saca encabezados, números de página, guiones de corte de palabra y números de llamada pegados
al texto. Funciona bien en libros y monografías comunes, pero conviene mirar el texto antes de generar.

Si el PDF está escaneado (páginas sin texto), primero se le reconoce el texto con OCR, en español.
Tarda de 1 a 2 segundos por página; el resultado queda guardado, así que la segunda vez que se abre
el mismo PDF es instantáneo. El OCR puede confundir alguna letra en escaneos de mala calidad.

## A tener en cuenta

- Para generar el audio necesita internet: el texto se envía al servicio de voz de Microsoft Edge.
- Ese servicio es el que usa el navegador Edge para leer en voz alta; no es un servicio oficial para uso
  comercial. Para vender el programa, la alternativa es Azure Speech (las mismas voces, con plan gratuito mensual).

## Licencia

AGPL-3.0 (la misma que PyMuPDF, que va incluido en el programa). Usa
[edge-tts](https://github.com/rany2/edge-tts), [PyMuPDF](https://pymupdf.readthedocs.io),
[pandoc](https://pandoc.org) y los datos de idioma de [Tesseract](https://github.com/tesseract-ocr/tessdata).
