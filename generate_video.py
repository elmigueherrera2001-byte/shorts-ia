#!/usr/bin/env python3
"""Genera Shorts de pronunciación: HTML/CSS + Playwright + FFmpeg + voz bilingüe edge-tts.

Salida por defecto: marcas.mp4 (1080x1920, 30 fps), subida a Gofile y enlace en link.txt.
"""
import asyncio
import json
import shutil
import subprocess
import wave
from pathlib import Path

import edge_tts
from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parent
FRAMES_DIR = ROOT / "frames"
AUDIO_DIR = ROOT / "audio_tmp"
OUTPUT = ROOT / "marcas.mp4"
HTML = ROOT / "video.html"
LINK_FILE = ROOT / "link.txt"

FPS = 30
WIDTH, HEIGHT = 1080, 1920
GAP = 0.15
END_HOLD = 0.22  # final abrupto: solo un margen mínimo tras el último audio

VOICES = {
    "pt": ("pt-BR-AntonioNeural", "-10%"),
    "en": ("en-US-AndrewNeural", "-15%"),
}

BRANDS = [
    {"name": "NIKE", "wrong": "Nái-ki", "correct": "NÁI-kii"},
    {"name": "ADOBE", "wrong": "A-dó-bi", "correct": "a-DÔU-bii"},
    {"name": "LEVI'S", "wrong": "Lé-vis", "correct": "LÍ-vais"},
    {"name": "HYUNDAI", "wrong": "Hi-undái", "correct": "HÂN-dei"},
    {"name": "WI-FI", "wrong": "Wi-fí", "correct": "UÁI-fai"},
]

# Cada frase: (marca o None, voz "pt"/"en", texto)
PHRASES = [
    (None, "pt", "Você pronuncia estas cinco marcas errado."),
    (None, "pt", "Fica até o final!"),

    # Nike
    (0, "pt", "Nike não é Naiki. O som é diferente."),
    (0, "en", "Nike."),
    (0, "pt", "A força está na primeira sílaba."),

    # Adobe
    (1, "pt", "Adobe não é Adobi. O acento é no meio."),
    (1, "en", "Adobe."),
    (1, "pt", "O começo é fraco: uh."),

    # Levi's
    (2, "pt", "Levi's não é Lévis. O i é longo, como eve."),
    (2, "en", "Levi's."),
    (2, "pt", "No final, som de z. Nada de s."),

    # Hyundai
    (3, "pt", "Hyundai não é Raiundái. A pronúncia é curta."),
    (3, "en", "Hyundai."),
    (3, "pt", "São duas sílabas: rân e dei."),

    # Wi-Fi — termina en inglés para el final abrupto
    (4, "pt", "Wifi não é Uaifí. O acento é na primeira."),
    (4, "en", "Wi-Fi."),
]


def run(cmd):
    return subprocess.run(cmd, check=True, capture_output=True, text=True)


def probe_duration(path: Path) -> float:
    out = run([
        "ffprobe", "-v", "error", "-show_entries", "format=duration",
        "-of", "default=nw=1:nk=1", str(path),
    ]).stdout.strip()
    return float(out)


async def synth_phrases():
    AUDIO_DIR.mkdir(exist_ok=True)
    clips = []
    for i, (brand, lang, text) in enumerate(PHRASES):
        voice, rate = VOICES[lang]
        mp3 = AUDIO_DIR / f"phrase_{i:02d}.mp3"
        wav = AUDIO_DIR / f"phrase_{i:02d}.wav"
        for attempt in range(4):
            try:
                await edge_tts.Communicate(text, voice, rate=rate).save(str(mp3))
                break
            except Exception as e:
                if attempt == 3:
                    raise
                print(f"  reintento TTS ({attempt + 1}) para: {text[:40]}... ({type(e).__name__})", flush=True)
                await asyncio.sleep(2 + attempt * 2)
        run(["ffmpeg", "-y", "-i", str(mp3), "-ar", "24000", "-ac", "1",
             "-c:a", "pcm_s16le", str(wav)])
        dur = probe_duration(wav)
        clips.append({"brand": brand, "lang": lang, "text": text,
                      "wav": wav, "duration": dur})
    return clips


def review_clips(clips):
    """Revisa todos los audios con reconocimiento de voz antes de renderizar."""
    try:
        import numpy as np
        from faster_whisper import WhisperModel
    except ImportError:
        print("AVISO: faster-whisper no instalado; se omite la revisión de audios.", flush=True)
        return
    model = WhisperModel("small", device="cpu", compute_type="int8")
    print("Revisando audios con reconocimiento de voz...", flush=True)
    for i, c in enumerate(clips):
        raw_bytes = subprocess.run(
            ["ffmpeg", "-v", "error", "-i", str(c["wav"]), "-ar", "16000",
             "-ac", "1", "-f", "f32le", "-"], capture_output=True, check=True
        ).stdout
        audio = np.frombuffer(raw_bytes, dtype=np.float32)
        lang = "pt" if c["lang"] == "pt" else "en"
        segs, _ = model.transcribe(audio, language=lang, beam_size=5)
        heard = " ".join(s.text.strip() for s in segs)
        print(f"  {i:02d} [{c['lang']}] TTS: {c['text']}\n       STT: {heard}", flush=True)


def build_timeline(clips):
    """Calcula tiempos de audio, subtítulos y marcas; escribe narracion.wav."""
    chunks = []
    t = 0.0
    subtitles = []
    brand_times = [{"start": None, "end": None, "correctStart": None} for _ in BRANDS]

    for c in clips:
        start = t
        end = t + c["duration"]
        subtitles.append({
            "text": c["text"],
            "start": round(start, 3),
            "end": round(end + GAP - 0.02, 3),
            "clipEnd": end,
        })
        if c["brand"] is not None:
            bt = brand_times[c["brand"]]
            if bt["start"] is None:
                bt["start"] = start
            bt["end"] = end + GAP
            if c["lang"] == "en" and bt["correctStart"] is None:
                bt["correctStart"] = start
        with wave.open(str(c["wav"]), "rb") as w:
            chunks.append(w.readframes(w.getnframes()))
        chunks.append(b"\x00\x00" * int(24000 * GAP))
        t = end + GAP

    last_end = t - GAP
    duration = last_end + END_HOLD
    brands = []
    for i, b in enumerate(BRANDS):
        bt = brand_times[i]
        brands.append({
            "name": b["name"], "wrong": b["wrong"], "correct": b["correct"],
            "start": round(bt["start"], 3),
            "end": round(bt["end"], 3),
            "correctStart": round(bt["correctStart"], 3),
        })

    # Ajusta el fin de cada subtítulo al inicio del siguiente
    for i, s in enumerate(subtitles):
        if i + 1 < len(subtitles):
            s["end"] = round(subtitles[i + 1]["start"] - 0.02, 3)
        else:
            s["end"] = round(last_end + END_HOLD, 3)
        del s["clipEnd"]

    # Audio: concatena y rellena silencio hasta duration
    total_frames = int(24000 * duration)
    pcm = b"".join(chunks)
    if len(pcm) // 2 < total_frames:
        pcm += b"\x00\x00" * (total_frames - len(pcm) // 2)
    else:
        pcm = pcm[: total_frames * 2]

    wav_path = ROOT / "narracion.wav"
    with wave.open(str(wav_path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(24000)
        w.writeframes(pcm)

    data = {
        "duration": round(duration, 3),
        "hookEnd": round(brands[0]["start"], 3),
        "brands": brands,
        "subtitles": subtitles,
    }
    return wav_path, data


async def render_frames(data):
    if FRAMES_DIR.exists():
        shutil.rmtree(FRAMES_DIR)
    FRAMES_DIR.mkdir()
    total_frames = int(round(data["duration"] * FPS))
    async with async_playwright() as p:
        browser = await p.chromium.launch()
        page = await browser.new_page(
            viewport={"width": WIDTH, "height": HEIGHT}, device_scale_factor=1
        )
        await page.goto(HTML.as_uri())
        await page.wait_for_load_state("networkidle")
        await page.evaluate("(d) => { window.DATA = d; }", data)
        for i in range(total_frames):
            t = i / FPS
            await page.evaluate("(t) => window.renderFrame(t)", t)
            await page.screenshot(
                path=str(FRAMES_DIR / f"frame_{i:05d}.jpg"),
                type="jpeg", quality=92,
            )
            if i % 300 == 0:
                print(f"frame {i}/{total_frames}", flush=True)
        await browser.close()
    return total_frames


def assemble(wav_path: Path, total_frames: int):
    cmd = [
        "ffmpeg", "-y",
        "-framerate", str(FPS), "-i", str(FRAMES_DIR / "frame_%05d.jpg"),
        "-i", str(wav_path),
        "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-pix_fmt", "yuv420p",
        "-r", str(FPS),
        "-c:a", "aac", "-b:a", "128k",
        "-t", f"{total_frames / FPS:.3f}",
        "-shortest", "-movflags", "+faststart",
        str(OUTPUT),
    ]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        print(r.stderr[-3000:])
        raise SystemExit(r.returncode)


def upload_gofile():
    # Crea una cuenta invitada y sube con su token para que el archivo sea accesible.
    acc = subprocess.run(
        ["curl", "-sS", "--max-time", "60", "-X", "POST",
         "https://api.gofile.io/accounts"],
        capture_output=True, text=True, check=True,
    )
    token = json.loads(acc.stdout)["data"]["token"]
    r = subprocess.run(
        ["curl", "-sS", "--max-time", "180", "-H", f"Authorization: Bearer {token}",
         "-F", f"file=@{OUTPUT}", "https://upload.gofile.io/uploadfile"],
        capture_output=True, text=True, check=True,
    )
    resp = json.loads(r.stdout)
    link = resp["data"]["downloadPage"]
    LINK_FILE.write_text(link + "\n", encoding="utf-8")
    return link


def cleanup():
    for p in (FRAMES_DIR, AUDIO_DIR):
        if p.exists():
            shutil.rmtree(p)
    for name in ("narracion.wav",):
        f = ROOT / name
        if f.exists():
            f.unlink()


async def main():
    print("Sintetizando voz bilingüe...", flush=True)
    clips = await synth_phrases()
    for c in clips:
        print(f"  [{c['lang']}] {c['duration']:.2f}s  {c['text']}")
    review_clips(clips)
    wav_path, data = build_timeline(clips)
    print(f"Duración total: {data['duration']:.2f}s | gancho: {data['hookEnd']:.2f}s", flush=True)
    print("Renderizando cuadros con Playwright (JPEG)...", flush=True)
    total_frames = await render_frames(data)
    print("Ensamblando con FFmpeg...", flush=True)
    assemble(wav_path, total_frames)
    print(f"Listo: {OUTPUT}", flush=True)
    print("Subiendo a Gofile...", flush=True)
    link = upload_gofile()
    print(f"Enlace guardado en link.txt: {link}", flush=True)
    cleanup()


if __name__ == "__main__":
    asyncio.run(main())
