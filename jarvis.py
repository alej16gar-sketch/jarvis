#!/usr/bin/env python3
"""Jarvis: asistente de voz para el Mac.

Escucha «Hey Jarvis» → graba la orden → la transcribe con Whisper → se la pasa a Claude Code (brain.py)
→ lee la respuesta en voz alta (ElevenLabs si hay clave, si no la voz del sistema).

Atajos en la terminal donde corre: Enter = escuchar sin decir «Hey Jarvis»; escribir una orden + Enter = orden escrita.
"""
import argparse
import json
import os
import queue
import re
import socket
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

import numpy as np

import mivoz
import rapido

AQUI = Path(__file__).resolve().parent
FS = 16000
CHUNK = 1280  # 80 ms, el tamaño que espera openWakeWord
UMBRAL_WAKE = float(os.environ.get("JARVIS_UMBRAL", "0.25"))
WHISPER = os.environ.get("JARVIS_WHISPER", "mlx-community/whisper-large-v3-turbo")
VOZ_SAY = os.environ.get("JARVIS_VOZ_SAY", "Mónica")
VOZ_EDGE = os.environ.get("JARVIS_VOZ_EDGE", "es-ES-AlvaroNeural")  # voz gratis de Microsoft (necesita internet)
VOZ_EDGE_VELOCIDAD = os.environ.get("JARVIS_VOZ_EDGE_VELOCIDAD", "+8%")
VOZ_PIPER = AQUI / "modelos" / "piper" / os.environ.get("JARVIS_VOZ_PIPER", "es_ES-davefx-medium.onnx")  # voz local, sin internet
SEGUIMIENTO_S = float(os.environ.get("JARVIS_SEGUIMIENTO", "0"))  # escucha extra tras cada respuesta (0 = como Siri: se calla y espera «Hey Jarvis»)
SILENCIO_FIN = float(os.environ.get("JARVIS_SILENCIO", "1.2"))  # segundos callado para dar la orden por terminada
SILENCIO_DUDA = float(os.environ.get("JARVIS_SILENCIO_DUDA", "2.5"))  # si la frase quedó a medias («mira si…»), espera esto a que sigas
MODO = os.environ.get("JARVIS_MODO", "siri")  # siri: micro apagado, se le llama con «Oye Siri, Jarvis» | palabra: «Hey Jarvis» (micro siempre abierto) | ambos
LLAMAR = AQUI / "state" / "llamar"  # lo crea la app «Despierta a Jarvis» (atajos de Siri «Jarvis» y «Despierta a Jarvis»)
VOLUMEN_MIN = int(os.environ.get("JARVIS_VOLUMEN_MIN", "35"))  # Jarvis siempre se oye: si el Mac está silenciado o más bajo, lo sube mientras habla
MAX_ORDEN_S = float(os.environ.get("JARVIS_MAX_ORDEN", "12"))  # como mucho graba esto por orden (con música no se queda colgado)
BAJAR_MUSICA = os.environ.get("JARVIS_BAJAR_MUSICA", "1") == "1"  # baja el sonido del Mac (música, YouTube…) mientras te escucha, como Siri
VOCABULARIO = AQUI / "vocabulario.txt"  # nombres que Whisper debe reconocer (los editas tú o Jarvis cuando le corriges)
VOCAB_AUTO = AQUI / "state" / "vocabulario-auto.txt"  # contactos de WhatsApp y listas de Spotify, se rellena solo
AUDIOS = AQUI / "state" / "audios"  # las últimas órdenes grabadas, para revisar qué oyó
SOLO_MI_VOZ = os.environ.get("JARVIS_SOLO_MI_VOZ", "1") == "1"  # con perfil de voz (state/mi-voz.npy), ignora a los demás
FRASES_VOZ = ["Jarvis, ábreme WhatsApp y mira mis mensajes", "Ponme algo de música en Spotify, que me apetece",
              "Qué tiempo va a hacer mañana por la tarde", "Búscame en YouTube el último vídeo que ha salido",
              "Recuérdame que tengo que llamar a mi madre a las seis"]
PREGUNTA_S = float(os.environ.get("JARVIS_PREGUNTA", "6"))       # si Jarvis te pregunta algo, espera tu respuesta este tiempo
REPOSO_S = float(os.environ.get("JARVIS_REPOSO_MIN", "20")) * 60  # minutos sin órdenes hasta apagarse solo (0 = nunca)
DESPIERTO = AQUI / "state" / "despierto"  # mientras existe, launchd mantiene a Jarvis en marcha
VOZ_ELEVEN = os.environ.get("JARVIS_VOZ_ELEVEN", "E3gU1I86D0XjvRrEszPm")  # «daniel», español de España
MODELO_ELEVEN = os.environ.get("JARVIS_MODELO_ELEVEN", "eleven_flash_v2_5")
SONIDOS = {"ok": "/System/Library/Sounds/Glass.aiff", "fin": "/System/Library/Sounds/Pop.aiff", "error": "/System/Library/Sounds/Basso.aiff"}
for _n in ("ok", "fin"):  # versiones cortas (0,3 s): el Glass entero dura 1,6 s y se colaba en la grabación
    if (AQUI / "sonidos" / f"{_n}.wav").exists():
        SONIDOS[_n] = str(AQUI / "sonidos" / f"{_n}.wav")
TIN_S = 0.4  # lo que se ignora al empezar a grabar (el «tin» de aviso)
ALUCINACIONES = ("subtítulos", "amara.org", "gracias por ver", "suscríbete", "suscribe", "www.", ".com")
# si la frase acaba en una de estas palabras, se ha quedado a medias: sigue escuchando
A_MEDIAS = set("que si de del a al y e o u ni en el la los las lo un una unos unas con para por mi mis tu tus su sus me te le les se nos pero porque cuando como donde sobre hasta desde entre hacia sin muy es son era fue sea está están estaba hay quiero quería queremos necesito necesitamos puedes podrías podemos tienes tengo vamos hacer ver poner mirar decir buscar abrir mandar enviar llamar escribir".split())


def a_medias(texto):
    t = texto.strip()
    if not t or t.endswith(("?", "!")):
        return False
    if t.endswith(("...", "…", ",", ":")):
        return True
    palabras = [w.strip("¿?¡!.,;:«»\"").lower() for w in t.split()]
    if palabras[-1] == "sí":  # Whisper escribe «mira si…» como «mira sí»; «dile que sí» o «sí» a secas sí son completas
        return len(palabras) > 2 and palabras[-2] not in ("que", "di", "dile", "claro", "pues", "eh", "vale")
    return palabras[-1] in A_MEDIAS


def log(msg):
    print(time.strftime("%H:%M:%S"), msg, flush=True)


def sonido(nombre):
    subprocess.Popen(["afplay", SONIDOS[nombre]], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def clave_elevenlabs():
    k = os.environ.get("ELEVENLABS_API_KEY", "")
    if k:
        return k
    extra = [Path(os.path.expanduser(os.environ["JARVIS_ENV"]))] if os.environ.get("JARVIS_ENV") else []
    for f in [AQUI / ".env"] + extra:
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
    t = re.sub(r"([.!?…])(\s*\.)+", r"\1", t)  # «lo de autónomo.. Además» → un solo punto
    return re.sub(r"\s{2,}", " ", t).strip()


MAX_PALABRAS = int(os.environ.get("JARVIS_MAX_PALABRAS", "45"))  # más que esto no se lee en voz alta


def acortar(texto):
    """Si la respuesta es larga, dice solo lo esencial (las primeras frases y la pregunta final, si la hay)
    y guarda el texto entero en salidas/. Devuelve (lo que se dice, ruta del texto completo o None)."""
    limpio = limpiar_para_voz(texto)
    if len(limpio.split()) <= MAX_PALABRAS:
        return texto, None
    frases = re.findall(r"[^.!?]+[.!?]+|[^.!?]+$", limpio)
    pregunta = frases[-1].strip() if limpio.endswith("?") else ""
    dicho, n = [], len(pregunta.split())
    for f in frases:
        f = f.strip()
        if f == pregunta:
            break
        if dicho and n + len(f.split()) > MAX_PALABRAS - 10:
            break
        dicho.append(f)
        n += len(f.split())
    ruta = AQUI / "salidas" / time.strftime("%Y-%m-%d-%H%M-respuesta.md")
    ruta.parent.mkdir(exist_ok=True)
    ruta.write_text(texto.strip() + "\n")
    corto = " ".join(dicho) + " El resto te lo dejo escrito en la carpeta de salidas." + (" " + pregunta if pregunta else "")
    return corto, ruta


def limpiar_orden(texto):
    t = texto.strip().lstrip("¡¿ ")
    t = re.sub(r"^(hey|oye|ey|eh|hola)?[\s,]*(jarvis|yarvis|charvis|jarbis|yarbis)[\s,.!]*", "", t, flags=re.I)
    return t.strip(" .")


def envolvente(ruta, fps=30):
    """Volumen de un audio a `fps` muestras por segundo (0..1), para que el orbe se mueva con la voz."""
    try:
        raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(ruta), "-f", "s16le", "-ac", "1", "-ar", "8000", "-"],
                             capture_output=True, timeout=15).stdout
        a = np.frombuffer(raw, dtype=np.int16).astype(np.float32)
        paso = 8000 // fps
        n = len(a) // paso
        if n == 0:
            return []
        rms = np.sqrt(np.mean(a[:n * paso].reshape(n, paso) ** 2, axis=1))
        ref = float(np.percentile(rms, 95)) or 1.0
        return [round(float(x), 2) for x in np.clip(rms / ref, 0, 1) ** 0.8]
    except Exception:
        return []


class CaraCliente:
    """Habla con la ventana del orbe (cara/cara.py) por UDP local."""
    PUERTO_CARA = 47811
    PUERTO_JARVIS = 47812

    def __init__(self):
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.proc = None

    def arrancar(self, al_clic):
        if os.environ.get("JARVIS_CARA", "1") == "0":
            return
        try:
            registro = open(AQUI / "state" / "cara.log", "a")
            self.proc = subprocess.Popen([sys.executable, str(AQUI / "cara" / "cara.py"), str(os.getpid())],
                                         stdout=registro, stderr=registro)
            threading.Thread(target=self._clics, args=(al_clic,), daemon=True).start()
        except Exception as e:
            log(f"cara: no arranca ({e!r})")

    def _clics(self, al_clic):
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            s.bind(("127.0.0.1", self.PUERTO_JARVIS))
        except OSError:
            return
        while True:
            datos, _ = s.recvfrom(1024)
            if b"clic" in datos:
                al_clic()

    def enviar(self, e, **datos):
        try:
            self.sock.sendto(json.dumps(dict(e=e, **datos)).encode("utf-8"), ("127.0.0.1", self.PUERTO_CARA))
        except Exception:
            pass

    def parar(self):
        self.enviar("salir")
        if self.proc:
            try:
                self.proc.wait(timeout=1.5)
            except Exception:
                self.proc.terminate()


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
        self.vol_bajado = None  # volumen del Mac antes de bajarlo para escuchar
        self.ultimo_casi = 0.0
        self.ultima_actividad = time.time()
        self.clave_eleven = clave_elevenlabs()
        self.tts = tts or os.environ.get("JARVIS_TTS") or "edge"  # edge (gratis) | elevenlabs | piper | say
        if self.tts == "elevenlabs" and not self.clave_eleven:
            self.tts = "say"
        self.oww = None
        self.stream = None
        self.mic_lock = threading.Lock()
        self.en_siri = threading.Event()      # micro cedido a Siri
        self.siri_cerrada = threading.Event()
        self.ultimo_siri = 0.0
        self.cara = CaraCliente()
        self.estado_cara = "reposo"

    def cara_estado(self, e, enviar=True):
        self.estado_cara = e
        if enviar:
            self.cara.enviar(e)

    # ---------- audio ----------
    def _callback(self, indata, frames, tiempo, status):
        self.cola.put(indata[:, 0].copy())

    def arrancar_audio(self):
        import sounddevice as sd
        from openwakeword.model import Model
        if MODO != "siri":
            self.oww = Model(wakeword_models=["hey_jarvis"], inference_framework="onnx")
            self.abrir_micro()

    def _sin_colgarse(self, accion, que):
        """Core Audio a veces se bloquea al abrir o cerrar el micro (sobre todo si Siri lo coge a la vez) y el hilo
        se queda esperando para siempre. Se hace aparte: si en 3 s no ha terminado, Jarvis se reinicia (launchd lo
        vuelve a arrancar en segundos) y el sistema suelta el micro."""
        hecho = threading.Event()
        error = []

        def correr():
            try:
                accion()
            except Exception as e:
                error.append(e)
            hecho.set()
        threading.Thread(target=correr, daemon=True).start()
        if not hecho.wait(3.0):
            log(f"Core Audio se ha bloqueado al {que} el micro: me reinicio para soltarlo")
            os._exit(3)
        if error:
            raise error[0]

    def abrir_micro(self):
        import sounddevice as sd
        t = time.time()
        while self.en_siri.is_set() and time.time() - t < 2.5:  # Siri está soltando el micro
            time.sleep(0.05)
        if self.en_siri.is_set():  # Siri sigue con el micro: no se lo quitamos
            return
        with self.mic_lock:
            if self.stream is None:
                def abrir():
                    st = sd.InputStream(samplerate=FS, channels=1, dtype="int16", blocksize=CHUNK,
                                        device=self.dispositivo, callback=self._callback)
                    st.start()
                    self.stream = st
                self._sin_colgarse(abrir, "abrir")
        self.vaciar_cola()
        if self.oww:
            self.oww.reset()

    def soltar_micro(self):
        with self.mic_lock:
            st, self.stream = self.stream, None
            if st is not None:
                def cerrar():
                    st.abort()
                    st.close()
                try:
                    self._sin_colgarse(cerrar, "cerrar")
                except Exception as e:
                    log(f"cerrar el micro: {e!r}")
        self.vaciar_cola()

    # ---------- convivencia con Siri ----------
    # macOS no abre Siri con «Oye Siri» mientras otra app graba el micrófono. Jarvis vigila en el registro del sistema
    # cuándo Siri acepta «Oye Siri», suelta el micro, abre Siri él mismo y vuelve a escuchar cuando Siri se cierra.
    def vigilar_siri(self):
        pred = ('(process == "corespeechd" AND eventMessage CONTAINS "_handleSecondPassSuccess") OR '
                '(process == "SiriNCService" AND eventMessage CONTAINS "Alert dismissed")')
        while True:
            try:
                inicio = time.time()
                proc = subprocess.Popen(["/usr/bin/log", "stream", "--style", "compact", "--predicate", pred],
                                        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
                for linea in proc.stdout:
                    # `log stream` reenvía al empezar mensajes de hace unos segundos: solo valen los posteriores al arranque
                    try:
                        cuando = time.mktime(time.strptime(linea[:19], "%Y-%m-%d %H:%M:%S"))
                    except ValueError:
                        continue
                    if cuando < inicio - 1:
                        continue
                    if "_handleSecondPassSuccess" in linea:
                        self.siri_cerrada.clear()  # Siri se está abriendo
                        if self.stream is not None and not self.en_siri.is_set() and time.time() - self.ultimo_siri > 5:
                            self.ultimo_siri = time.time()
                            # Siri ya se está abriendo sola: en modo siri solo le dejamos el micro (abrirla otra vez la cancela)
                            objetivo = self.ceder_a_siri if MODO == "siri" else self.pasar_a_siri
                            threading.Thread(target=objetivo, args=("«Oye Siri»",), daemon=True).start()
                    elif "Alert dismissed" in linea:
                        self.siri_cerrada.set()
                proc.wait()
            except Exception as e:
                log(f"vigilancia de Siri: {e!r}")
            time.sleep(5)

    def ceder_a_siri(self, motivo):
        """Has dicho «Oye Siri» mientras Jarvis escuchaba: suelta el micro y no lo vuelve a coger hasta que Siri se cierre."""
        if self.en_siri.is_set():
            return
        self.en_siri.set()
        try:
            log(f"dejo el micro a Siri ({motivo})")
            self.soltar_micro()
            self.siri_cerrada.wait(timeout=60)
            time.sleep(0.5)
        finally:
            self.en_siri.clear()
            self.ultima_actividad = time.time()

    def pasar_a_siri(self, motivo):
        if self.en_siri.is_set():
            return
        self.en_siri.set()
        try:
            log(f"paso el micro a Siri ({motivo})")
            self.cara.enviar("ocultar")
            self.soltar_micro()
            self.siri_cerrada.clear()
            subprocess.run(["open", "-b", "com.apple.Siri"])
            self.siri_cerrada.wait(timeout=120)  # Siri se cierra sola al terminar
            time.sleep(0.6)
        finally:
            if MODO != "siri":
                self.abrir_micro()
            self.ultima_actividad = time.time()
            self.en_siri.clear()
            log("Siri cerrada: vuelvo a escuchar")

    def vaciar_cola(self):
        while True:
            try:
                self.cola.get_nowait()
            except queue.Empty:
                return

    def llamado(self):
        """¿Te ha llamado alguien? Devuelve 'tecla' (doble ⌥ derecha u orbe), 'siri' («Oye Siri, Jarvis») o None."""
        if LLAMAR.exists():
            try:
                quien = LLAMAR.read_text().strip()
            except OSError:
                quien = ""
            LLAMAR.unlink(missing_ok=True)
            return "tecla" if quien == "tecla" else "siri"
        return None

    def pedir_atencion(self):
        """Tecla u orbe: si está hablando o pensando, se calla; y en cuanto pueda, te escucha."""
        LLAMAR.parent.mkdir(exist_ok=True)
        LLAMAR.write_text("tecla")

    def esperar_llamada(self):
        """Modo siri: micro cerrado (sin punto naranja) hasta que le llames con «Oye Siri, Jarvis», el orbe o Enter."""
        self.soltar_micro()
        while True:
            if REPOSO_S > 0 and time.time() - self.ultima_actividad > REPOSO_S:
                self.dormir(f"{REPOSO_S / 60:.0f} min sin órdenes", en_silencio=True)
            if not self.ordenes_escritas.empty():
                return self.ordenes_escritas.get()
            if self.disparo_manual.is_set():
                self.disparo_manual.clear()
                return "manual"
            quien = self.llamado()
            if quien:
                log("llamada desde Siri" if quien == "siri" else "llamada con la tecla")
                return quien
            time.sleep(0.1)

    def esperar_wake(self):
        """Bloquea hasta oír «Hey Jarvis» (o Enter / una orden escrita). Devuelve 'voz', 'manual' o el texto escrito."""
        if MODO == "siri":
            return self.esperar_llamada()
        self.abrir_micro()
        self.oww.reset()
        ignorar = 0
        while True:
            if REPOSO_S > 0 and time.time() - self.ultima_actividad > REPOSO_S:
                self.dormir(f"{REPOSO_S / 60:.0f} min sin órdenes", en_silencio=True)
            if not self.ordenes_escritas.empty():
                return self.ordenes_escritas.get()
            if self.disparo_manual.is_set():
                self.disparo_manual.clear()
                return "manual"
            quien = self.llamado()
            if quien:
                return quien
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

    def bajar_sonido(self, retraso=0.0):
        """Baja el volumen de todo el Mac (Spotify, YouTube, vídeos…) mientras escucha, como Siri."""
        if not BAJAR_MUSICA:
            return
        if retraso:
            time.sleep(retraso)  # que acabe el «tin» antes
        try:
            r = subprocess.run(["osascript", "-e", "set v to get volume settings",
                                "-e", "return ((output volume of v) as text) & \",\" & ((output muted of v) as text)"],
                               capture_output=True, text=True, timeout=2).stdout.strip()
            vol, mudo = r.split(",")
            vol = int(vol)
        except Exception:
            return
        if mudo == "true" or vol <= 10:
            return
        self.vol_bajado = vol
        subprocess.run(["osascript", "-e", f"set volume output volume {max(4, round(vol * 0.2))}"], timeout=2)

    def subir_sonido(self):
        vol, self.vol_bajado = self.vol_bajado, None
        if vol:
            subprocess.run(["osascript", "-e", f"set volume output volume {vol}"], timeout=2)

    def oir(self, espera_inicio=4.0, tras_tin=False):
        """Graba la orden con el sonido del Mac bajado y la transcribe. Si la frase se ha quedado a medias
        («mira si…»), sigue escuchando sin pitar. Devuelve (texto, segundos de transcripción) o (None, 0)."""
        hilo = threading.Thread(target=self.bajar_sonido, args=(0.3 if tras_tin else 0.0,), daemon=True)
        hilo.start()
        try:
            audio = self.grabar_orden(espera_inicio=espera_inicio, ignorar_s=TIN_S if tras_tin else 0.0)
            if audio is None:
                return None, 0
            self.cara_estado("pensando")
            t = time.time()
            texto = self.transcribir_mio(audio)
            for _ in range(2):
                if not a_medias(texto):
                    break
                log(f"a medias: {texto!r}; sigo escuchando")
                self.cara_estado("escuchando")
                mas = self.grabar_orden(espera_inicio=SILENCIO_DUDA, vaciar=False)
                if mas is None:
                    break
                audio = np.concatenate([audio, mas])
                self.cara_estado("pensando")
                texto = self.transcribir_mio(audio)
            segundos = time.time() - t
            sonido("fin")  # ya no escucha
            threading.Thread(target=self.guardar_audio, args=(audio, texto), daemon=True).start()
            return texto, segundos
        finally:
            hilo.join(timeout=3)
            self.subir_sonido()
            LLAMAR.unlink(missing_ok=True)  # pulsar la tecla mientras te escucha no cuenta como cortarle

    def transcribir_mio(self, audio):
        """Transcribe solo los trozos que son de tu voz (si hay perfil): la gente de alrededor no cuenta."""
        if SOLO_MI_VOZ and mivoz.hay_perfil():
            try:
                t = time.time()
                mio, nota, notas = mivoz.filtrar(audio)
                if mio is None:
                    log(f"voz ajena, la ignoro (parecido con la tuya {nota:.2f}, mínimo {mivoz.UMBRAL})")
                    return ""
                log(f"tu voz: parecido {nota:.2f}, me quedo {len(mio) / FS:.1f}s de {len(audio) / FS:.1f}s ({time.time() - t:.2f}s)")
                if nota >= 0.7:
                    threading.Thread(target=mivoz.reforzar, args=(mio,), daemon=True).start()
                audio = mio
            except Exception as e:
                log(f"filtro de voz falló ({e!r}): transcribo todo")
        return self.transcribir(audio)

    def aprender_voz(self):
        """«Jarvis, aprende mi voz»: graba 5 frases tuyas y crea el perfil para ignorar a los demás."""
        self.hablar("Vale, voy a aprender tu voz. Después de cada tin, repite la frase que te diga, con tu voz normal.")
        audios = []
        for frase in FRASES_VOZ:
            for intento in range(2):
                self.hablar(frase if intento == 0 else "No te he oído. Otra vez: " + frase)
                self.abrir_micro()
                sonido("ok")
                self.cara_estado("escuchando")
                a = self.grabar_orden(espera_inicio=6.0, ignorar_s=TIN_S)
                self.cara_estado("pensando")
                if a is not None and len(a) > FS:
                    audios.append(a)
                    break
        if len(audios) < 3:
            self.hablar("No he podido grabarte bien. Pídemelo otra vez cuando haya menos ruido.")
            return
        calidad = mivoz.aprender(audios)
        log(f"perfil de voz creado con {len(audios)} frases (parecido medio {calidad:.2f})")
        self.hablar("Listo, ya conozco tu voz. A partir de ahora solo te hago caso a ti, aunque haya gente hablando alrededor.")

    def guardar_audio(self, audio, texto):
        """Guarda las últimas 30 órdenes (wav + lo que entendió) en state/audios, para revisar fallos."""
        import wave
        try:
            AUDIOS.mkdir(parents=True, exist_ok=True)
            base = AUDIOS / time.strftime("%Y%m%d-%H%M%S")
            with wave.open(str(base) + ".wav", "wb") as w:
                w.setnchannels(1)
                w.setsampwidth(2)
                w.setframerate(FS)
                w.writeframes((np.clip(audio, -1, 1) * 32767).astype(np.int16).tobytes())
            Path(str(base) + ".txt").write_text(texto or "")
            for viejo in sorted(AUDIOS.glob("*.wav"))[:-30]:
                viejo.unlink(missing_ok=True)
                viejo.with_suffix(".txt").unlink(missing_ok=True)
        except Exception as e:
            log(f"no he podido guardar el audio: {e!r}")

    def grabar_orden(self, espera_inicio=4.0, silencio_fin=SILENCIO_FIN, maximo=MAX_ORDEN_S, ignorar_s=0.0, vaciar=True):
        """Graba hasta que el usuario calla. Devuelve audio float32 a 16 kHz, o None si no dijo nada.
        El ruido de fondo se mide en esta misma grabación (los trozos más flojos), y «callar» es bajar de ese fondo
        o quedarse muy por debajo de su propio volumen de voz (así con música o tele de fondo también corta)."""
        if vaciar:
            self.vaciar_cola()
        frames, niveles, niveles_voz = [], [], []
        hablando, t0, ult_voz = False, time.time(), None
        while True:
            try:
                chunk = self.cola.get(timeout=2)
            except queue.Empty:
                return None
            ahora = time.time()
            if ahora - t0 < ignorar_s:  # el «tin» de aviso: ni se graba ni cuenta como voz
                continue
            frames.append(chunk)
            rms = float(np.sqrt(np.mean(chunk.astype(np.float32) ** 2)))
            niveles.append(rms)
            fondo = float(np.percentile(niveles, 15)) if len(niveles) >= 3 else self.ruido
            self.cara.enviar("nivel", v=round(min(1.0, max(0.0, np.log10(max(rms, 1.0) / max(fondo, 30.0)) / 1.4)), 2))
            ref = float(np.percentile(niveles_voz, 80)) if len(niveles_voz) >= 4 else 0.0
            if rms > max(fondo * 3.0, 300.0, ref * 0.25):
                hablando, ult_voz = True, ahora
                niveles_voz.append(rms)
            if not hablando and ahora - t0 > espera_inicio:
                return None
            if hablando and ahora - ult_voz > silencio_fin:
                break
            if ahora - t0 > maximo:
                break
        if len(niveles) >= 3:
            self.ruido = float(np.percentile(niveles, 15))
        audio = np.concatenate(frames).astype(np.float32) / 32768.0
        return audio if len(audio) > FS * 0.4 else None

    def prompt_whisper(self):
        """Pista para Whisper con los nombres que debe reconocer (vocabulario.txt + contactos y listas)."""
        nombres, vistos = [], set()
        for f in (VOCABULARIO, VOCAB_AUTO):
            try:
                for linea in f.read_text().splitlines():
                    n = linea.split("#", 1)[0].strip()
                    if n and n.lower() not in vistos:
                        vistos.add(n.lower())
                        nombres.append(n)
            except FileNotFoundError:
                pass
        lista = ""
        for n in nombres:  # Whisper solo admite una pista corta (~220 tokens)
            if len(lista) + len(n) > 480:
                break
            lista += n + ", "
        return ("Órdenes habladas para Jarvis, el asistente del Mac: VS Code, Claude Code, Gmail, YouTube, WhatsApp, Spotify, Safari. "
                + (f"Nombres: {lista.rstrip(', ')}." if lista else ""))

    def transcribir(self, audio):
        import mlx_whisper
        r = mlx_whisper.transcribe(audio, path_or_hf_repo=WHISPER, language="es", fp16=True,
                                   initial_prompt=self.prompt_whisper(), condition_on_previous_text=False,
                                   temperature=(0.0, 0.3))  # sin reintentos a temperatura alta: tardan y se inventan cosas
        segs = r.get("segments") or []
        buenos = []
        for s in segs:
            txt = s.get("text", "").strip()
            ruido = (s.get("compression_ratio", 0) > 2.4  # «2. 2. 2. 2…»: repetición = alucinación
                     or (s.get("no_speech_prob", 0) > 0.6 and s.get("avg_logprob", 0) < -0.7)
                     or (len(txt.split()) <= 1 and s.get("avg_logprob", 0) < -1.0))  # «arek»
            if ruido:
                log(f"descartado como ruido: {txt!r} (sin voz {s.get('no_speech_prob', 0):.2f}, "
                    f"confianza {s.get('avg_logprob', 0):.2f}, repetición {s.get('compression_ratio', 0):.1f})")
            elif txt:
                buenos.append(txt)
        texto = limpiar_orden(" ".join(buenos) if segs else r.get("text", ""))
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
            # cada voz, y si falla (sin internet, sin saldo…), la siguiente: nunca se queda mudo
            orden = {"elevenlabs": [self._hablar_elevenlabs, self._hablar_edge], "edge": [self._hablar_edge],
                     "piper": []}.get(self.tts, [])
            for voz in orden + [self._hablar_piper]:
                if voz(texto):
                    break
            else:
                self._hablar_say(texto)
        self.vaciar_cola()  # no procesar nuestra propia voz

    def asegurar_sonido(self):
        """Si el Mac está silenciado o casi sin volumen, lo sube para que Jarvis se oiga. Devuelve cómo dejarlo."""
        try:
            r = subprocess.run(["osascript", "-e", "set v to get volume settings",
                                "-e", "return ((output volume of v) as text) & \",\" & ((output muted of v) as text)"],
                               capture_output=True, text=True, timeout=2).stdout.strip()
            vol, mudo = r.split(",")
            vol, mudo = int(vol), mudo == "true"
        except Exception:
            return None
        if not mudo and vol >= VOLUMEN_MIN:
            return None
        log(f"el Mac estaba {'silenciado' if mudo else f'al {vol} %'}: lo subo mientras hablo")
        subprocess.run(["osascript", "-e", f"set volume output volume {max(vol, VOLUMEN_MIN)} without output muted"], timeout=2)
        return vol, mudo

    def restaurar_sonido(self, antes):
        if antes:
            vol, mudo = antes
            subprocess.run(["osascript", "-e", f"set volume output volume {vol}" + (" with output muted" if mudo else "")], timeout=2)

    def _reproducir(self, ruta):
        self.cara.enviar("hablando", env=envolvente(ruta), fps=30)
        antes = self.asegurar_sonido()
        try:
            if LLAMAR.exists():  # ya le habías cortado
                return
            reproductor = subprocess.Popen(["afplay", str(ruta)])
            while reproductor.poll() is None:
                if LLAMAR.exists():  # tecla, orbe o «Oye Siri, Jarvis»: se calla al momento
                    reproductor.kill()
                    log("me callo: me has cortado")
                    break
                time.sleep(0.05)
        finally:
            self.restaurar_sonido(antes)
        self.cara.enviar("fin_habla", siguiente=self.estado_cara)

    def _hablar_say(self, texto):
        with tempfile.NamedTemporaryFile(suffix=".aiff", delete=False) as f:
            ruta = f.name
        subprocess.run(["say", "-v", VOZ_SAY, "-r", "185", "-o", ruta, texto])
        self._reproducir(ruta)
        os.unlink(ruta)

    def _edge_a_archivo(self, texto):
        """Genera el mp3 con la voz de Edge (Álvaro). Devuelve (ruta, es_temporal) o None si falla.
        Las frases cortas se guardan en caché: la próxima vez suenan al instante."""
        import asyncio
        import hashlib
        try:
            import edge_tts
        except ImportError:
            return None
        cache = AQUI / "state" / "voz-cache" / (hashlib.sha1(f"edge|{VOZ_EDGE}|{VOZ_EDGE_VELOCIDAD}|{texto}".encode()).hexdigest() + ".mp3")
        if cache.exists():
            return cache, False
        ruta = cache if len(texto) <= 80 else Path(tempfile.mktemp(suffix=".mp3"))
        ruta.parent.mkdir(parents=True, exist_ok=True)
        tmp = Path(tempfile.mktemp(suffix=".mp3", dir=ruta.parent))
        try:
            asyncio.run(asyncio.wait_for(edge_tts.Communicate(texto, VOZ_EDGE, rate=VOZ_EDGE_VELOCIDAD).save(str(tmp)), 12))
            if not tmp.exists() or tmp.stat().st_size < 1000:
                raise RuntimeError("audio vacío")
            tmp.rename(ruta)
        except Exception as e:
            tmp.unlink(missing_ok=True)
            log(f"voz de Edge falló ({e!r})")
            return None
        return ruta, ruta != cache

    def _hablar_edge(self, texto):
        r = self._edge_a_archivo(texto)
        if not r:
            return False
        ruta, temporal = r
        self._reproducir(str(ruta))
        if temporal:
            ruta.unlink(missing_ok=True)
        return True

    def precargar_frases(self):
        """Deja en caché las frases que Jarvis más repite, para que suenen sin esperar a internet."""
        if self.tts != "edge":
            return
        frases = ["Vale.", "Hecho.", "Un momento, estoy en ello.", "Empezamos de cero.", "Jarvis off. Hasta luego.", "Aquí estoy."]
        for app in ("WhatsApp", "Spotify", "Safari", "Google Chrome", "Visual Studio Code", "Finder", "Notas", "Mail", "Calendario",
                    "Música", "Fotos", "Ajustes del Sistema", "Terminal", "Mensajes", "FaceTime", "Calculadora", "YouTube"):
            frases += [f"Abro {app}.", f"Cierro {app}."]
        for f in frases:
            try:
                self._edge_a_archivo(f)
            except Exception:
                pass

    def _hablar_piper(self, texto):
        """Voz neuronal local (Piper): sin internet, instantánea."""
        piper = Path(sys.executable).parent / "piper"
        if not (piper.exists() and VOZ_PIPER.exists()):
            return False
        ruta = tempfile.mktemp(suffix=".wav")
        try:
            subprocess.run([str(piper), "-m", str(VOZ_PIPER), "-f", ruta], input=texto, text=True,
                           capture_output=True, timeout=20, check=True)
            self._reproducir(ruta)
            return True
        except Exception as e:
            log(f"voz local falló ({e!r}) → voz del sistema")
            return False
        finally:
            Path(ruta).unlink(missing_ok=True)

    def _hablar_elevenlabs(self, texto):
        import hashlib
        import requests
        cache = AQUI / "state" / "voz-cache" / (hashlib.sha1(f"{VOZ_ELEVEN}|{MODELO_ELEVEN}|{texto}".encode()).hexdigest() + ".mp3")
        if cache.exists():  # frases repetidas («Abro WhatsApp.», «Un momento…»): sin esperar a ElevenLabs
            self._reproducir(str(cache))
            return True
        try:
            r = requests.post(
                f"https://api.elevenlabs.io/v1/text-to-speech/{VOZ_ELEVEN}?output_format=mp3_22050_32",
                headers={"xi-api-key": self.clave_eleven, "Content-Type": "application/json"},
                json={"text": texto, "model_id": MODELO_ELEVEN, "language_code": "es",
                      "voice_settings": {"stability": 0.45, "similarity_boost": 0.8, "speed": 1.05}},
                timeout=30)
            if r.status_code != 200:
                log(f"ElevenLabs {r.status_code}: {r.text[:120]} → uso la voz del sistema")
                return False
            if len(texto) <= 80:
                cache.parent.mkdir(parents=True, exist_ok=True)
                cache.write_bytes(r.content)
                self._reproducir(str(cache))
                return True
            with tempfile.NamedTemporaryFile(suffix=".mp3", delete=False) as f:
                f.write(r.content)
            self._reproducir(f.name)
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
        if re.search(r"\b(aprende|apréndete|aprendete|memoriza|reconoce|graba|enséñate|ensenate)\b.{0,25}\bmi voz\b", o):
            self.aprender_voz()
            return None
        if re.search(r"\b(olvida|borra)\b.{0,15}\bmi voz\b", o):
            mivoz.PERFIL.unlink(missing_ok=True)
            self.hablar("Hecho, he olvidado tu voz. Vuelvo a hacer caso a cualquiera.")
            return None
        if re.fullmatch(r"(jarvis[, ]*)?((pásame|pasame|ponme|abre|ábreme|abreme|activa|llama a|quiero hablar con|habla con)( con)?( a)? )?siri[.! ]*", o):
            self.pasar_a_siri("orden")
            return None
        if re.fullmatch(r"(jarvis[, ]*)?(off|of|apagado|apágate|apagate|apagar|stop|cierra jarvis|desconéctate|desconectate|desconecta|hasta luego( jarvis)?|vete a descansar|duérmete|duermete)( jarvis)?[.! ]*", o):
            self.dormir("Jarvis off. Hasta luego.")
        palabras = re.findall(r"[a-záéíóúñ]+", o)
        if len(palabras) <= 6 and (set(palabras) & {"apágate", "apagate", "apárate", "aparate", "duérmete", "duermete", "desconéctate", "desconectate"}
                                   or (palabras and palabras[-1] in ("off", "of"))):
            self.dormir("Jarvis off. Hasta luego.")  # «off. Hey Jarvis, apágate», «Eh Jarvis, apárate»…
        try:  # órdenes instantáneas (abrir/cerrar apps, volumen, música…): sin pasar por Claude
            rapida = rapido.intentar(orden)
        except Exception as e:
            log(f"rápido falló ({e!r}) → se lo paso a Claude")
            rapida = None
        if rapida is not None:
            log(f"instantánea: {orden!r}")
            self.cara_estado("reposo", enviar=False)
            if rapida:
                self.hablar(rapida)
            return None

        self.cara_estado("pensando")
        aviso = threading.Timer(9.0, lambda: self.hablar("Un momento, estoy en ello."))
        aviso.daemon = True
        aviso.start()
        try:
            respuesta = self.brain.preguntar(orden)
        finally:
            aviso.cancel()
        if "JARVIS_OFF" not in respuesta and "JARVIS_SIRI" not in respuesta:
            respuesta, completo = acortar(respuesta)
            if completo:
                log(f"respuesta larga: la entera está en {completo}")
        pregunta = respuesta.rstrip().endswith("?")
        # al terminar de hablar: si preguntó algo, sigue escuchando; si no, se retira (la cara desaparece)
        self.cara_estado("escuchando" if pregunta or SEGUIMIENTO_S > 0 else "reposo", enviar=False)
        if "JARVIS_OFF" in respuesta:  # Claude ha entendido que el usuario quiere apagarlo
            self.dormir("Jarvis off. Hasta luego.")
        if "JARVIS_SIRI" in respuesta:  # Claude ha entendido que el usuario quiere usar Siri
            self.pasar_a_siri("orden")
            return None
        if LLAMAR.exists():
            log(f"me has cortado: no digo la respuesta ({respuesta[:80]!r}…)")
            return None
        self.hablar(respuesta)
        return respuesta

    def ciclo(self, modo):
        antes = self.asegurar_sonido() if modo in ("voz", "manual", "siri", "tecla") else None  # que se oigan el tin y la respuesta
        try:
            self._ciclo(modo)
        finally:
            self.subir_sonido()  # por si algo falló a mitad de escuchar
            self.restaurar_sonido(antes)
            if not self.en_siri.is_set():
                self.cara_estado("reposo")
            if MODO == "siri":
                self.soltar_micro()  # hecha la tarea, micro apagado

    def _ciclo(self, modo):
        """Un turno completo: escuchar, transcribir, actuar, hablar. Encadena si Jarvis hizo una pregunta."""
        if modo not in ("voz", "manual", "siri", "tecla"):
            orden = modo  # orden escrita
        else:
            if modo == "siri":  # que Siri termine de cerrarse antes de escuchar (si no, oiríamos su «hecho»)
                t = time.time()
                while time.time() - t < 1.5 and not self.siri_cerrada.is_set():
                    time.sleep(0.05)
            self.abrir_micro()
            sonido("ok")
            self.cara_estado("escuchando")
            orden, seg = self.oir(tras_tin=True)
            if orden is None:
                log("no he oído nada")
                return
            log(f"oído ({seg:.1f}s): {orden!r}")
            if not orden:
                return
        self.ultima_actividad = time.time()
        respuesta = self.atender(orden)
        self.ultima_actividad = time.time()
        # Como Siri: hecha la tarea, se calla y vuelve a esperar «Hey Jarvis».
        # Solo sigue escuchando sin la palabra clave si Jarvis te ha hecho una pregunta.
        while respuesta:
            if LLAMAR.exists():  # le has cortado: el siguiente turno te escucha desde cero
                return
            espera = PREGUNTA_S if respuesta.rstrip().endswith("?") else SEGUIMIENTO_S
            if espera <= 0:
                return
            self.cara_estado("escuchando")
            orden, _ = self.oir(espera_inicio=espera)
            if orden is None:
                return
            log(f"oído: {orden!r}")
            if not orden:
                return
            self.ultima_actividad = time.time()
            respuesta = self.atender(orden)
            self.ultima_actividad = time.time()

    def dormir(self, despedida, en_silencio=False):
        """Apaga Jarvis del todo (cero CPU, micrófono cerrado). Vuelve con «jarvis despierta» o el atajo de Siri.
        en_silencio: al apagarse solo por no usarlo, no dice nada ni avisa en pantalla."""
        log("reposo: " + despedida)
        if not en_silencio:
            self.hablar(despedida)
            subprocess.Popen(["osascript", "-e", 'display notification "En reposo. Para despertarlo: «jarvis despierta» en la terminal o «Oye Siri, despierta a Jarvis»" with title "Jarvis"'])
        DESPIERTO.unlink(missing_ok=True)  # launchd deja de mantenerlo vivo
        self.brain.cerrar()
        self.cara.parar()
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
            # Sin Accesibilidad no puede pulsar: esto sí es urgente, se pide en voz alta y se abre el panel
            AXIsProcessTrustedWithOptions({kAXTrustedCheckOptionPrompt: True})
            subprocess.run(["open", "x-apple.systempreferences:com.apple.preference.security?Privacy_Accessibility"])
            subprocess.Popen(["osascript", "-e", 'display notification "Activa python en Accesibilidad y luego ejecuta: jarvis despierta" with title "Jarvis necesita permisos"'])
            self.hablar("Para poder pulsar necesito que actives python en Accesibilidad, en el panel que te he abierto. Cuando lo hagas, reiníciame con jarvis despierta.")
            return
        # Solo falta Grabación de pantalla: es opcional (sirve para apps sin accesibilidad). Se avisa una vez, sin hablar.
        marca = AQUI / "state" / "aviso-pantalla"
        if not marca.exists():
            marca.touch()
            CG.CGRequestScreenCaptureAccess()
            subprocess.Popen(["osascript", "-e", 'display notification "Opcional: activa python en Grabación de pantalla para que Jarvis vea apps sin accesibilidad" with title "Jarvis"'])

    def comprobar_micro(self):
        """Avisa si el micrófono no entrega señal (normalmente, falta el permiso de micrófono)."""
        if self.en_siri.is_set() or self.stream is None:
            return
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

    def precalentar(self):
        """Carga Whisper y la lista de apps antes de la primera orden (ahorra ~1,5 s la primera vez)."""
        try:
            self.brain.precalentar()  # Claude arrancado y esperando: cada orden se ahorra el arranque
            rapido.apps()
            self.transcribir(np.zeros(FS, dtype=np.float32))
            if mivoz.hay_perfil():
                mivoz.huella(np.zeros(FS, dtype=np.float32))  # carga el modelo de voz
            log("listo: Claude, Whisper y apps precargados" + ("; solo hago caso a tu voz" if SOLO_MI_VOZ and mivoz.hay_perfil() else "; aún no conozco tu voz (di «aprende mi voz»)"))
        except Exception as e:
            log(f"precarga falló: {e!r}")
        threading.Thread(target=self.vigilar_vocabulario, daemon=True).start()
        threading.Thread(target=self.precargar_frases, daemon=True).start()

    def vigilar_vocabulario(self):
        """Cada 30 min apunta los nombres de tus chats de WhatsApp y listas de Spotify para que Whisper los entienda."""
        while True:
            try:
                subprocess.run([sys.executable, str(AQUI / "herramientas" / "vocabulario.py")],
                               capture_output=True, timeout=30)
            except Exception:
                pass
            time.sleep(1800)

    def correr(self):
        DESPIERTO.parent.mkdir(exist_ok=True)
        DESPIERTO.touch()
        self.arrancar_audio()
        threading.Thread(target=self.leer_teclado, daemon=True).start()
        threading.Thread(target=self.vigilar_siri, daemon=True).start()
        self.cara.arrancar(al_clic=self.pedir_atencion)
        if MODO == "siri":
            log(f"Jarvis listo con el micro apagado (voz {self.tts}, modelo {self.brain.MODELO}). Llámalo con «Oye Siri, Jarvis», el orbe o Enter.")
        else:
            log(f"Jarvis escuchando (umbral {UMBRAL_WAKE}, voz {self.tts}, modelo {self.brain.MODELO}). Di «Hey Jarvis» o pulsa Enter.")
        if REPOSO_S > 0:
            log(f"se apagará solo tras {REPOSO_S / 60:.0f} min sin órdenes")
        self.comprobar_micro()
        self.comprobar_permisos()
        threading.Thread(target=self.precalentar, daemon=True).start()
        saludo = AQUI / "state" / "saludo"  # lo deja la app «Despierta a Jarvis» (atajo de Siri)
        if saludo.exists():
            saludo.unlink()
            self.hablar("Aquí estoy.")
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
