#!/usr/bin/env python3
"""Jarvis: asistente de voz para el Mac.

Escucha «Hey Jarvis» → graba la orden → la transcribe con Whisper → se la pasa a Claude Code (brain.py)
→ lee la respuesta en voz alta (ElevenLabs si hay clave, si no la voz del sistema).

Atajos en la terminal donde corre: Enter = escuchar sin decir «Hey Jarvis»; escribir una orden + Enter = orden escrita.
"""
import argparse
import os
import queue
import re
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

import numpy as np

AQUI = Path(__file__).resolve().parent
FS = 16000
CHUNK = 1280  # 80 ms, el tamaño que espera openWakeWord
UMBRAL_WAKE = float(os.environ.get("JARVIS_UMBRAL", "0.35"))
WHISPER = os.environ.get("JARVIS_WHISPER", "mlx-community/whisper-large-v3-turbo")
VOZ_SAY = os.environ.get("JARVIS_VOZ_SAY", "Mónica")
SEGUIMIENTO_S = float(os.environ.get("JARVIS_SEGUIMIENTO", "3"))  # segundos de escucha tras cada respuesta
REPOSO_S = float(os.environ.get("JARVIS_REPOSO_MIN", "20")) * 60  # minutos sin órdenes hasta apagarse solo (0 = nunca)
DESPIERTO = AQUI / "state" / "despierto"  # mientras existe, launchd mantiene a Jarvis en marcha
VOZ_ELEVEN = os.environ.get("JARVIS_VOZ_ELEVEN", "E3gU1I86D0XjvRrEszPm")  # «daniel», español de España
MODELO_ELEVEN = os.environ.get("JARVIS_MODELO_ELEVEN", "eleven_flash_v2_5")
SONIDOS = {"ok": "/System/Library/Sounds/Glass.aiff", "fin": "/System/Library/Sounds/Pop.aiff", "error": "/System/Library/Sounds/Basso.aiff"}
ALUCINACIONES = ("subtítulos", "amara.org", "gracias por ver", "suscríbete")


def log(msg):
    print(time.strftime("%H:%M:%S"), msg, flush=True)


def sonido(nombre):
    subprocess.Popen(["afplay", SONIDOS[nombre]], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def clave_elevenlabs():
    k = os.environ.get("ELEVENLABS_API_KEY", "")
    if k:
        return k
    for f in (AQUI / ".env", Path.home() / "UNIVERSO-STARTER/redes-sociales/.env"):
        try:
            for linea in f.read_text().splitlines():
                if linea.startswith("ELEVENLABS_API_KEY=") and len(linea) > 25:
                    return linea.split("=", 1)[1].strip().strip('"')
        except FileNotFoundError:
            pass
    return ""


def limpiar_para_voz(texto):
    t = re.sub(r"```.*?```", " ", texto, flags=re.S)
    t = re.sub(r"https?://\S+", "un enlace", t)
    t = re.sub(r"[`*_#>|]+", "", t)
    t = re.sub(r"^\s*[-•]\s+", "", t, flags=re.M)
    t = re.sub(r"\n{2,}", ". ", t)
    t = re.sub(r"\s*\n\s*", " ", t)
    return re.sub(r"\s{2,}", " ", t).strip()


def limpiar_orden(texto):
    t = texto.strip()
    t = re.sub(r"^(hey|oye|ey|eh|hola)?[\s,]*(jarvis|yarvis|charvis|jarbis|yarbis)[\s,.!]*", "", t, flags=re.I)
    return t.strip(" .")


class Jarvis:
    def __init__(self, sin_voz=False, dispositivo=None, tts=None):
        import brain
        self.brain = brain
        self.sin_voz = sin_voz
        self.dispositivo = dispositivo
        self.cola = queue.Queue()
        self.disparo_manual = threading.Event()
        self.ordenes_escritas = queue.Queue()
        self.hablando = threading.Lock()
        self.ruido = 150.0  # RMS de fondo (int16), se adapta solo
        self.ultimo_casi = 0.0
        self.ultima_actividad = time.time()
        self.clave_eleven = clave_elevenlabs()
        self.tts = tts or os.environ.get("JARVIS_TTS") or ("elevenlabs" if self.clave_eleven else "say")
        if self.tts == "elevenlabs" and not self.clave_eleven:
            self.tts = "say"
        self.oww = None
        self.stream = None

    # ---------- audio ----------
    def _callback(self, indata, frames, tiempo, status):
        self.cola.put(indata[:, 0].copy())

    def arrancar_audio(self):
        import sounddevice as sd
        from openwakeword.model import Model
        self.oww = Model(wakeword_models=["hey_jarvis"], inference_framework="onnx")
        self.stream = sd.InputStream(samplerate=FS, channels=1, dtype="int16", blocksize=CHUNK,
                                     device=self.dispositivo, callback=self._callback)
        self.stream.start()

    def vaciar_cola(self):
        while True:
            try:
                self.cola.get_nowait()
            except queue.Empty:
                return

    def esperar_wake(self):
        """Bloquea hasta oír «Hey Jarvis» (o Enter / una orden escrita). Devuelve 'voz', 'manual' o el texto escrito."""
        self.oww.reset()
        ignorar = 0
        while True:
            if REPOSO_S > 0 and time.time() - self.ultima_actividad > REPOSO_S:
                self.dormir(f"Llevo {REPOSO_S / 60:.0f} minutos sin órdenes, me retiro a descansar. Cuando me necesites, despiértame.")
            if not self.ordenes_escritas.empty():
                return self.ordenes_escritas.get()
            if self.disparo_manual.is_set():
                self.disparo_manual.clear()
                return "manual"
            try:
                chunk = self.cola.get(timeout=0.5)
            except queue.Empty:
                continue
            rms = float(np.sqrt(np.mean(chunk.astype(np.float32) ** 2)))
            if rms < self.ruido * 3:
                self.ruido = 0.98 * self.ruido + 0.02 * max(rms, 30.0)
            puntos = self.oww.predict(chunk)["hey_jarvis"]
            if ignorar:
                ignorar -= 1
                continue
            if puntos > UMBRAL_WAKE:
                log(f"wake ({puntos:.2f})")
                return "voz"
            if puntos > 0.08 and time.time() - self.ultimo_casi > 1.0:
                self.ultimo_casi = time.time()
                log(f"casi: puntuación {puntos:.2f} (umbral {UMBRAL_WAKE}); pico de audio {int(np.abs(chunk).max())}")

    def grabar_orden(self, espera_inicio=4.0, silencio_fin=1.4, maximo=40.0):
        """Graba hasta que el usuario calla. Devuelve audio float32 a 16 kHz, o None si no dijo nada."""
        self.vaciar_cola()
        frames, hablando, t0, ult_voz = [], False, time.time(), None
        umbral = max(self.ruido * 3.5, 350.0)
        while True:
            try:
                chunk = self.cola.get(timeout=2)
            except queue.Empty:
                return None
            frames.append(chunk)
            rms = float(np.sqrt(np.mean(chunk.astype(np.float32) ** 2)))
            ahora = time.time()
            if rms > umbral:
                hablando, ult_voz = True, ahora
            if not hablando and ahora - t0 > espera_inicio:
                return None
            if hablando and ahora - ult_voz > silencio_fin:
                break
            if ahora - t0 > maximo:
                break
        audio = np.concatenate(frames).astype(np.float32) / 32768.0
        return audio if len(audio) > FS * 0.4 else None

    def transcribir(self, audio):
        import mlx_whisper
        r = mlx_whisper.transcribe(audio, path_or_hf_repo=WHISPER, language="es", fp16=True,
                                   initial_prompt="Órdenes habladas para Jarvis, el asistente del Mac: VS Code, Claude Code, Gmail, Google Drive, YouTube, WhatsApp, Remotion, Safari, Finder.",
                                   condition_on_previous_text=False)
        segs = r.get("segments") or []
        if segs and all(s.get("no_speech_prob", 0) > 0.7 for s in segs):
            return ""
        texto = limpiar_orden(r.get("text", ""))
        if any(a in texto.lower() for a in ALUCINACIONES) and len(texto) < 70:
            return ""
        return texto

    # ---------- voz ----------
    def hablar(self, texto):
        texto = limpiar_para_voz(texto)
        if not texto:
            return
        log(f"Jarvis: {texto}")
        if self.sin_voz:
            return
        with self.hablando:
            if self.tts == "elevenlabs" and not self._hablar_elevenlabs(texto):
                self._hablar_say(texto)
            elif self.tts != "elevenlabs":
                self._hablar_say(texto)
        self.vaciar_cola()  # no procesar nuestra propia voz

    def _hablar_say(self, texto):
        subprocess.run(["say", "-v", VOZ_SAY, "-r", "185", texto])

    def _hablar_elevenlabs(self, texto):
        import requests
        try:
            r = requests.post(
                f"https://api.elevenlabs.io/v1/text-to-speech/{VOZ_ELEVEN}?output_format=mp3_44100_128",
                headers={"xi-api-key": self.clave_eleven, "Content-Type": "application/json"},
                json={"text": texto, "model_id": MODELO_ELEVEN, "language_code": "es",
                      "voice_settings": {"stability": 0.45, "similarity_boost": 0.8, "speed": 1.05}},
                timeout=30)
            if r.status_code != 200:
                log(f"ElevenLabs {r.status_code}: {r.text[:120]} → uso la voz del sistema")
                return False
            with tempfile.NamedTemporaryFile(suffix=".mp3", delete=False) as f:
                f.write(r.content)
            subprocess.run(["afplay", f.name])
            os.unlink(f.name)
            return True
        except Exception as e:
            log(f"ElevenLabs error: {e} → uso la voz del sistema")
            return False

    # ---------- lógica ----------
    def atender(self, orden):
        o = orden.lower().strip(" .,!¡¿?")
        if o in ("", "nada", "cancela", "cancelar", "olvídalo", "olvidalo", "déjalo", "dejalo", "no"):
            self.hablar("Vale.")
            return None
        if re.fullmatch(r"(jarvis[, ]*)?(empieza de cero|borra (el|la|tu) (contexto|memoria)|olvida todo( lo anterior)?|reinicia(te| la conversación)?)[.! ]*", o):
            self.brain.nueva_sesion()
            self.hablar("Empezamos de cero.")
            return None
        if re.fullmatch(r"(jarvis[, ]*)?(apágate|apagate|cierra jarvis|desconéctate|desconectate|hasta luego( jarvis)?|vete a descansar|duérmete|duermete)[.! ]*", o):
            self.dormir("Hasta luego, me retiro.")

        aviso = threading.Timer(7.0, lambda: self.hablar("Un momento, estoy en ello."))
        aviso.daemon = True
        aviso.start()
        try:
            respuesta = self.brain.preguntar(orden)
        finally:
            aviso.cancel()
        sonido("fin")
        self.hablar(respuesta)
        return respuesta

    def ciclo(self, modo):
        """Un turno completo: escuchar, transcribir, actuar, hablar. Encadena si Jarvis hizo una pregunta."""
        if modo not in ("voz", "manual"):
            orden = modo  # orden escrita
        else:
            sonido("ok")
            audio = self.grabar_orden()
            if audio is None:
                log("no he oído nada")
                return
            t = time.time()
            orden = self.transcribir(audio)
            log(f"oído ({time.time() - t:.1f}s): {orden!r}")
            if not orden:
                return
        self.ultima_actividad = time.time()
        respuesta = self.atender(orden)
        self.ultima_actividad = time.time()
        # Tras responder seguimos escuchando unos segundos sin exigir «Hey Jarvis» (más si Jarvis preguntó algo)
        while respuesta:
            espera = 6.0 if respuesta.rstrip().endswith("?") else SEGUIMIENTO_S
            if espera <= 0:
                return
            audio = self.grabar_orden(espera_inicio=espera)
            if audio is None:
                return
            orden = self.transcribir(audio)
            log(f"oído: {orden!r}")
            if not orden:
                return
            self.ultima_actividad = time.time()
            respuesta = self.atender(orden)
            self.ultima_actividad = time.time()

    def dormir(self, despedida):
        """Apaga Jarvis del todo (cero CPU, micrófono cerrado). Vuelve con «jarvis despierta» o el atajo de Siri."""
        log("reposo: " + despedida)
        self.hablar(despedida)
        subprocess.Popen(["osascript", "-e", 'display notification "En reposo. Para despertarlo: «jarvis despierta» en la terminal o «Oye Siri, despierta a Jarvis»" with title "Jarvis"'])
        DESPIERTO.unlink(missing_ok=True)  # launchd deja de mantenerlo vivo
        if self.stream:
            self.stream.stop()
        raise SystemExit(0)

    def comprobar_permisos(self):
        """Pide a macOS los permisos de Accesibilidad y Grabación de pantalla si faltan (aparecen los avisos del sistema)."""
        try:
            from ApplicationServices import AXIsProcessTrusted, AXIsProcessTrustedWithOptions, kAXTrustedCheckOptionPrompt
            from Quartz import CoreGraphics as CG
        except ImportError:
            return
        acces, pantalla = bool(AXIsProcessTrusted()), bool(CG.CGPreflightScreenCaptureAccess())
        log(f"permisos: accesibilidad {'sí' if acces else 'NO'}, grabación de pantalla {'sí' if pantalla else 'NO'}")
        if acces and pantalla:
            return
        if not acces:
            AXIsProcessTrustedWithOptions({kAXTrustedCheckOptionPrompt: True})
            subprocess.run(["open", "x-apple.systempreferences:com.apple.preference.security?Privacy_Accessibility"])
        if not pantalla:
            CG.CGRequestScreenCaptureAccess()
            if acces:
                subprocess.run(["open", "x-apple.systempreferences:com.apple.preference.security?Privacy_ScreenCapture"])
        que = " y ".join(n for n, ok in (("Accesibilidad", acces), ("Grabación de pantalla", pantalla)) if not ok)
        subprocess.Popen(["osascript", "-e", f'display notification "Activa python en {que} y luego ejecuta: jarvis despierta" with title "Jarvis necesita permisos"'])
        self.hablar(f"Para poder pulsar y ver la pantalla necesito que actives python en {que}, en el panel que te he abierto. Cuando lo hagas, reiníciame con jarvis despierta.")

    def comprobar_micro(self):
        """Avisa si el micrófono no entrega señal (normalmente, falta el permiso de micrófono)."""
        frames = []
        t0 = time.time()
        while time.time() - t0 < 1.5:
            try:
                frames.append(self.cola.get(timeout=1))
            except queue.Empty:
                pass
        maximo = int(np.abs(np.concatenate(frames)).max()) if frames else 0
        if maximo == 0:
            log("AVISO: el micrófono no da señal. Revisa Ajustes → Privacidad y seguridad → Micrófono.")
            subprocess.Popen(["osascript", "-e", 'display notification "El micrófono no da señal: revisa Privacidad → Micrófono" with title "Jarvis"'])
        else:
            log(f"micro ok (pico {maximo})")

    def leer_teclado(self):
        for linea in sys.stdin:
            linea = linea.strip()
            if linea:
                self.ordenes_escritas.put(linea)
            else:
                self.disparo_manual.set()

    def correr(self):
        DESPIERTO.parent.mkdir(exist_ok=True)
        DESPIERTO.touch()
        self.arrancar_audio()
        threading.Thread(target=self.leer_teclado, daemon=True).start()
        log(f"Jarvis escuchando (umbral {UMBRAL_WAKE}, voz {self.tts}, modelo {self.brain.MODELO}). Di «Hey Jarvis» o pulsa Enter.")
        if REPOSO_S > 0:
            log(f"se apagará solo tras {REPOSO_S / 60:.0f} min sin órdenes")
        self.comprobar_micro()
        self.comprobar_permisos()
        while True:
            try:
                modo = self.esperar_wake()
                self.ciclo(modo)
            except SystemExit:
                raise
            except KeyboardInterrupt:
                raise
            except Exception as e:
                log(f"error: {e!r}")
                sonido("error")
                time.sleep(0.5)
                self.vaciar_cola()


def main():
    ap = argparse.ArgumentParser(description="Jarvis, asistente de voz")
    ap.add_argument("--texto", help="una orden escrita, sin micrófono (la respuesta se habla y se imprime)")
    ap.add_argument("--sin-voz", action="store_true", help="imprimir en vez de hablar")
    ap.add_argument("--tts", choices=["say", "elevenlabs"], help="motor de voz")
    ap.add_argument("--dispositivo", type=int, help="índice del micrófono (ver --micros)")
    ap.add_argument("--micros", action="store_true", help="listar micrófonos y salir")
    a = ap.parse_args()
    if a.micros:
        import sounddevice as sd
        print(sd.query_devices())
        return
    j = Jarvis(sin_voz=a.sin_voz, dispositivo=a.dispositivo, tts=a.tts)
    if a.texto:
        j.atender(a.texto)
        return
    try:
        j.correr()
    except KeyboardInterrupt:
        print()


if __name__ == "__main__":
    main()
