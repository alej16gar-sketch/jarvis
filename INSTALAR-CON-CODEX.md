# Prompt para Codex: montar Jarvis en este Mac exactamente como el original

Copia todo lo que hay debajo de la raya y pégaselo a Codex (o a Claude Code) en el Mac nuevo.

---

Quiero montar en este Mac el asistente de voz **Jarvis** exactamente igual que lo tiene mi colega. El código completo está en el repositorio privado `https://github.com/alej16gar-sketch/jarvis` (ya tengo acceso). No reescribas nada ni "mejores" nada: clona, instala con el script que trae y deja cada pieza funcionando. Hazlo en este orden y no pases al siguiente paso hasta comprobar el anterior.

## Qué es Jarvis (para que sepas qué estás montando)

Un asistente de voz para macOS Apple Silicon escrito en Python 3.12 que vive en `~/jarvis`:
- Se le llama con «Oye Siri, Jarvis» (atajo de Siri que abre una mini app) o con dos toques a la tecla ⌥ derecha (`tecla.py`, servicio launchd `com.jarvis.tecla`). El micro está cerrado mientras no se le llama (`JARVIS_MODO=siri` por defecto). También acepta «Hey Jarvis» con openWakeWord si se cambia el modo.
- Transcribe en español con Whisper large-v3-turbo sobre MLX (local).
- Entiende y ejecuta con Claude Code: `brain.py` deja un proceso `claude -p` siempre arrancado (Sonnet por defecto, Opus si dices «a fondo»), con `settings.json` y `system-prompt.md` del repo. Órdenes sencillas (Spotify, WhatsApp, abrir apps, volumen) van por `rapido.py` sin pasar por Claude.
- Habla con la voz gratis de Microsoft Edge «Álvaro» (`edge-tts`), con Piper local de respaldo y `say` si todo falla.
- Reconoce solo la voz del dueño (`mivoz.py`, modelo WeSpeaker en `modelos/voz.onnx`).
- Muestra un orbe animado (`cara/`), y el servicio launchd `com.jarvis.asistente` lo mantiene vivo mientras exista `state/despierto`.

## Pasos

1. **Requisitos previos.** Comprueba que es un Mac con Apple Silicon (`uname -m` = arm64) y que Claude Code está instalado y con sesión iniciada: `claude --version` y `claude -p "di hola"` deben funcionar. Si no, instala Claude Code y pídeme que inicie sesión antes de seguir. Comprueba también que `git` y `curl` existen.

2. **Clonar.** `git clone https://github.com/alej16gar-sketch/jarvis ~/jarvis`. Tiene que quedar en `~/jarvis` exactamente: los servicios, las mini apps de Siri y el lanzador usan esa ruta.

3. **Leer antes de instalar.** Lee `README.md` e `instalar.sh` completos. El script hace todo: instala `uv`, crea `.venv` con Python 3.12 e instala `requirements.txt`, descarga el modelo de «Hey Jarvis», el modelo de voz WeSpeaker y la voz Piper, enlaza `jarvis` en `~/.local/bin`, genera los dos plist de launchd (`com.jarvis.asistente` y `com.jarvis.tecla`) con las rutas de este usuario, compila las mini apps «Despierta a Jarvis.app» y «Apaga Jarvis.app» en `~/Applications` y firma e importa los tres atajos de Siri («Jarvis», «Despierta a Jarvis», «Apaga Jarvis»).

4. **Instalar.** `cd ~/jarvis && ./instalar.sh`. Tarda varios minutos (torch y mlx pesan). Si falla algún paso, arréglalo en este Mac (no cambies la lógica del script) y vuelve a lanzarlo: es seguro repetirlo. Al abrir cada atajo, macOS mostrará un diálogo «Añadir atajo»: avísame para que lo acepte.

5. **Archivos propios de este usuario** (no vienen en el repo, el `.gitignore` los excluye):
   - `cp system-prompt.local.ejemplo.md system-prompt.local.md` y rellénalo con mis carpetas y proyectos (pregúntame).
   - `cp vocabulario.ejemplo.txt vocabulario.txt` y añade los nombres de mis contactos y artistas habituales (pregúntame).
   - Voz de ElevenLabs: no hace falta. Solo si yo te doy una clave, crea `~/jarvis/.env` con `ELEVENLABS_API_KEY=...` y `JARVIS_TTS=elevenlabs`.

6. **Permisos de macOS.** Guíame para activar el `python` del venv (ruta: `readlink -f ~/jarvis/.venv/bin/python`) en Ajustes → Privacidad y seguridad → **Micrófono**, **Accesibilidad** y **Grabación de pantalla y audio del sistema**. Sin Accesibilidad, el atajo ⌥ derecha y los clics no funcionan. Si «python» no aparece en la lista, se añade con «+» y esa ruta.

7. **Primera prueba en primer plano.** `jarvis --sin-voz --texto "¿qué hora es?"` debe responder por texto. Luego `jarvis --texto "¿qué hora es?"` debe hablar con la voz de Edge. Luego `jarvis` en la terminal, pulsa Enter y di una orden: debe transcribir y responder. Ctrl+C para salir.

8. **Servicios de fondo.** `jarvis start` y comprueba `jarvis status` → «Jarvis despierto y escuchando». `launchctl print gui/$(id -u)/com.jarvis.tecla` debe existir. Mira `jarvis log` si algo falla.

9. **Siri y tecla.** Pídeme que diga «Oye Siri, Jarvis»: debe sonar un «tin» y escucharme. Después dos toques a ⌥ derecha: lo mismo. Y «Oye Siri, apaga Jarvis» debe apagarlo con una notificación. Si Siri no reconoce los atajos, abre la app Atajos y comprueba que los tres están y apuntan a las apps de `~/Applications`.

10. **Mi voz.** Con Jarvis escuchando, dile «Jarvis, aprende mi voz» y sigue sus instrucciones (5 frases). Comprueba que aparece `state/mi-voz.npy`.

11. **Conectores.** Para que Jarvis lea mi correo o agenda, los conectores de Gmail, Calendar y Drive tienen que estar activos en mi cuenta de claude.ai (no en la de mi colega). Si `jarvis --texto "¿qué tengo mañana en la agenda?"` no los encuentra, dime qué tengo que activar.

Al terminar, dame un resumen corto: qué funciona, qué permiso o diálogo quedó pendiente de mi parte, y nada más.
