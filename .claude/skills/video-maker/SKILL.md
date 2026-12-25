---
name: video-maker
description: Genera Shorts verticales 1080x1920 a 30fps para enseñar pronunciación de inglés a brasileños con HTML/CSS animado, Playwright, FFmpeg y narración bilingüe edge-tts. Incluye subida automática a Gofile y registro del enlace en link.txt. Usar cuando el usuario pida crear un video de pronunciación, short de inglés, reel o video educativo vertical.
---

# Video Maker — Shorts de pronunciación de inglés para brasileños

Genera Shorts verticales 1080x1920 a 30 fps que enseñan pronunciación de inglés a
brasileños. Renderiza una página HTML/CSS animada cuadro por cuadro con Playwright
(Chromium), graba narración bilingüe con `edge-tts`, une todo con FFmpeg, sube el video
a Gofile y guarda el enlace de descarga en `link.txt`.

## Reglas fijas de todos los videos

- **Formato**: vertical 1080x1920, 30 fps, H.264 `yuv420p`, audio AAC, `-movflags +faststart`.
- **Fondo**: cuaderno cuadriculado (papel claro `#fdfcf5` con rejilla azul de 60 px y línea
  de margen roja a la izquierda).
- **Zonas seguras de YouTube Shorts** (no pongas texto importante fuera de aquí):
  - Margen superior: 250 px (la cabecera de Shorts tapa esa zona).
  - Margen inferior: 420 px (título, canal y descripción tapan esa zona).
  - Margen lateral: 80 px; evita la franja derecha de 150 px en la mitad inferior
    (botones de Me gusta, comentarios y compartir).
  - Zona útil recomendada: x 80–1000, y 250–1500.
- **Etiquetas de error y acierto**:
  - Error: tarjeta roja (`#dc2626`, fondo `#fef2f2`) con "❌ ERRADO" y la pronunciación
    incorrecta.
  - Acierto: tarjeta verde (`#16a34a`, fondo `#f0fdf4`) con "✅ CERTO" y la pronunciación
    correcta.
- **Marca de agua**: `@Inglésnapracticamafh` siempre visible, dentro de la zona segura
  (esquina superior izquierda, y≈250 px).
- **Final abrupto**: sin despedida, sin outro y sin fade largo. El video termina justo
  después del último ejemplo en inglés. Deja solo ~0.2 s de margen.
- **Gancho rápido**: los primeros 3–5 s deben presentar el tema con una promesa clara
  ("Você pronuncia estas 5 marcas errado...").
- **Narración bilingüe con edge-tts**:
  - `pt-BR-AntonioNeural` con `rate=-10%` para explicaciones en portugués.
  - `en-US-AndrewNeural` con `rate=-15%` para ejemplos en inglés.
  - Genera un audio por frase para conocer su duración exacta y sincronizar subtítulos.
  - La voz en inglés dice SOLO la palabra real en inglés, de forma suave y natural, sin
    texto previo tipo "Say it like this" ni respellings fonéticos. Ejemplos: `"Nike."`,
    `"Adobe."`, `"Levi's."`, `"Hyundai."`, `"Wi-Fi."`.
  - En las frases en portugués evita guiones y letras sueltas en las palabras imitadas:
    escribe `"Naiki"`, `"Adobi"`, `"Lévis"`, `"Raiundái"`, `"Wifi"`, `"Uaifí"`.
  - Antes de renderizar, revisa TODOS los audios con reconocimiento de voz
    (`faster-whisper`) para detectar palabras duplicadas o letras extra. Si una frase
    suena mal, cambia el texto y vuelve a revisar antes de generar el video.
- **Subtítulos**: en la parte baja pero dentro de la zona segura (`bottom: 430px`),
  caja oscura semitransparente, texto blanco grueso, sincronizados con cada frase.
- **Subida automática a Gofile** y enlace guardado siempre en `link.txt`:

```bash
# Crea una cuenta invitada y sube con su token para que el archivo quede accesible
TOKEN=$(curl -sS -X POST https://api.gofile.io/accounts | python3 -c "import sys,json; print(json.load(sys.stdin)['data']['token'])")
RESP=$(curl -sS -H "Authorization: Bearer $TOKEN" -F "file=@salida.mp4" https://upload.gofile.io/uploadfile)
LINK=$(echo "$RESP" | python3 -c "import sys,json; print(json.load(sys.stdin)['data']['downloadPage'])")
echo "$LINK" > link.txt
# Verifica que la página muestre el archivo antes de compartir el enlace
# (abre el enlace en Playwright y confirma que aparece el nombre del archivo)
git add . && git commit -m "video listo" && git push
```

> Nota: 0x0.st desactiva subidas con frecuencia. Usa Gofile como servicio principal.

## Dependencias

```bash
python3 --version
pip install --quiet edge-tts playwright
python3 -m playwright install chromium
python3 -m playwright install-deps chromium   # en Linux si faltan librerías
which ffmpeg || (sudo apt-get update -qq && sudo apt-get install -y -qq ffmpeg)
```

## Flujo de trabajo

1. **Guion bilingüe**: escribe las frases en orden. Cada frase indica voz (`pt` o `en`),
   texto y, si aplica, a qué marca pertenece. Estructura recomendada por marca:
   explicación en portugués → ejemplo en inglés → consejo corto en portugués.
   La última marca termina con el ejemplo en inglés para lograr el final abrupto.
2. **Narración** (`edge-tts`): por cada frase:
   ```bash
   edge-tts --voice pt-BR-AntonioNeural --rate=-10% --text "..." --write-media f.mp3
   edge-tts --voice en-US-AndrewNeural --rate=-15% --text "..." --write-media f.mp3
   ffmpeg -y -i f.mp3 -ar 24000 -ac 1 -c:a pcm_s16le f.wav
   ```
   Mide la duración con `ffprobe` y concatena los WAV con pausas de ~0.15 s usando el
   módulo `wave` de Python. La duración total del video es el fin del último audio + 0.2 s.
3. **Escena HTML** (`video.html`):
   - Fondo de cuaderno cuadriculado, marca de agua y todo dentro de la zona segura.
   - `window.DATA` inyectado por el generador con: duración, fin del gancho, lista de
     marcas (`name`, `wrong`, `correct`, `start`, `end`, `correctStart`) y subtítulos
     (`text`, `start`).
   - `window.renderFrame(t)` fija de forma determinista el estado visual para el instante
     `t` en segundos: animación del gancho, tarjeta roja al inicio de cada marca, tarjeta
     verde desde `correctStart`, subtítulo activo y corte final sin transición.
4. **Render con Playwright**:
   - Viewport `1080x1920`, `device_scale_factor=1`.
   - Para cada cuadro `i` de `0` a `duration * 30 - 1`: `renderFrame(i / 30)` y
     `page.screenshot(type="jpeg", quality=92)`.
5. **Ensamblaje con FFmpeg**:
   ```bash
   ffmpeg -y -framerate 30 -i frames/frame_%05d.jpg -i narracion.wav \
     -c:v libx264 -preset medium -crf 20 -pix_fmt yuv420p -r 30 \
     -c:a aac -b:a 128k -t DURACION -shortest -movflags +faststart salida.mp4
   ```
6. **Verificación**:
   ```bash
   ffprobe -v error -show_entries format=duration:stream=codec_name,width,height,r_frame_rate -of default=nw=1 salida.mp4
   ```
   Confirma 1080x1920, 30 fps, audio AAC y duración esperada.
7. **Publicación**:
   - Sube a Gofile, guarda `downloadPage` en `link.txt`.
   - Limpia los temporales (`frames/`, `audio_tmp/`, `narracion.wav`).
   - `git add . && git commit -m "<video>.mp4 listo" && git push`.
   - Entrega el enlace de `link.txt` al usuario.

## Voces y respellings

- Portugués: `pt-BR-AntonioNeural` (`--rate=-10%`).
- Inglés: `en-US-AndrewNeural` (`--rate=-15%`).
- Ejemplos de respellings útiles: Nike → "Nye-kee", Adobe → "uh-DOH-bee",
  Levi's → "Lee-vize", Hyundai → "Hyun-day", Wi-Fi → "Wy-fye".
- En pantalla muestra la aproximación para brasileños: NÁI-ki, a-DÔU-bi, LÍ-vais,
  HÂN-dei, UÁI-fai. La etiqueta roja muestra el error típico: Nái-ki, A-dó-bi, Lé-vis,
  Hi-undái, Wi-fí.

## Archivos del proyecto

- `video.html` — escena HTML/CSS animada con `renderFrame(t)`.
- `generate_video.py` — guion, edge-tts, Playwright, FFmpeg y subida a Gofile.
- `frames/`, `audio_tmp/`, `narracion.wav` — temporales (se borran al terminar).
- `salida.mp4` — video final.
- `link.txt` — enlace de descarga en Gofile del último video.
