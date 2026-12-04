# Jarvis — asistente de voz del Mac

Dices «**Hey Jarvis**», esperas el tintineo, das la orden y Jarvis la ejecuta con Claude Code y te contesta hablando.

```
Hey Jarvis … ábreme una conversación nueva en VS Code
Hey Jarvis … revisa mis correos y pásamelos al mail
Hey Jarvis … ¿qué tengo mañana en la agenda?
Hey Jarvis … abre Safari con YouTube Studio
```

## Instalación en un Mac nuevo

Necesitas un Mac con Apple Silicon y [Claude Code](https://claude.com/claude-code) instalado y con sesión iniciada (`claude` debe funcionar en la terminal). Para que Jarvis lea tu correo o agenda, tus conectores de Gmail, Calendar y Drive tienen que estar activos en tu cuenta de claude.ai.

```bash
git clone <url-del-repo> ~/jarvis
cd ~/jarvis
./instalar.sh
```

El script instala `uv`, crea el `.venv` con Python 3.12 y las dependencias, descarga el modelo de «Hey Jarvis», pone `jarvis` en el PATH, genera los dos servicios de launchd (Jarvis y el atajo de teclado ⌥ derecha) con tus rutas, crea las mini apps de Siri y te importa los atajos «Jarvis», «Despierta a Jarvis» y «Apaga Jarvis» (acepta el diálogo de cada uno).

Voz: por defecto la voz gratis «Álvaro» de Microsoft Edge (con internet), con Piper local de respaldo. ElevenLabs es opcional: `~/jarvis/.env` con `ELEVENLABS_API_KEY=tu_clave` y `JARVIS_TTS=elevenlabs`.

## Cómo funciona

| Paso | Herramienta | Dónde |
|---|---|---|
| Palabra de activación «Hey Jarvis» | openWakeWord (local, sin internet) | `jarvis.py` |
| Grabar hasta que callas | sounddevice + detector de silencio | `jarvis.py` |
| Voz → texto en español | Whisper large-v3-turbo con MLX (local, Apple Silicon) | `jarvis.py` |
| Entender y ejecutar | Claude Code (proceso `claude -p` siempre arrancado y esperando; Sonnet por defecto, Opus si dices «a fondo» o «piénsalo bien») con tus conectores de Gmail, Calendar y Drive, y con ojos y manos: `herramientas/pantalla.py` (captura) y `herramientas/raton.py` (clic, teclado, scroll) | `brain.py` |
| Texto → voz | ElevenLabs (voz «daniel») o, si falla, la voz Mónica del sistema | `jarvis.py` |

**Herramientas rápidas** (`herramientas/`): `spotify.py poner "…"` pone música en 1-3 s (primero mira tus listas de Tu biblioteca). `whatsapp.py mensaje|llamar|leer|abrir "Contacto"` abre cualquier chat en unos 1 s, encuentra el contacto aunque el nombre llegue mal y, si duda entre varios, no escribe. `ui.py` espera sola a que aparezcan los botones (sin `sleep`).

**Órdenes instantáneas** (`rapido.py`, sin Claude): «pon X en Spotify», «ponme la canción…», «manda un mensaje a X diciendo…», «llama a X», «videollamada a X», abrir o cerrar cualquier app («ábreme WhatsApp», «cierra Spotify»), volumen («sube el volumen», «pon el volumen al 30», «silencio»), música en Spotify o Música («pausa», «siguiente canción», «anterior», «reanuda») y conversación nueva en VS Code. Si la orden es compuesta («abre WhatsApp y llama a…») o no la reconoce, la manda a Claude. Para probarlas sin ejecutar nada: `.venv/bin/python rapido.py --seco "ábreme la calculadora"`.

**Velocidad**: Jarvis deja un proceso de Claude arrancado y esperando, así cada orden se ahorra el arranque (tarea sencilla: unos 2 s de Claude, unos 4 s desde que callas hasta que contesta). Las frases cortas que repite («Abro WhatsApp.», «Un momento…») se guardan en `state/voz-cache/` y suenan al instante.

Jarvis recuerda la conversación durante 20 minutos sin uso (`state/sesion.json`); una sesión larga hace a Claude más lento y caro. Como Siri, cuando termina una tarea se calla y vuelve a esperar «Hey Jarvis» (así la música o la tele no le cuelan órdenes). Solo si te hace una pregunta sigue escuchando 6 segundos para tu respuesta. Mientras te escucha baja Spotify o Música al 15 % y las vuelve a subir al acabar. Deja de escuchar cuando callas 1 s, aunque haya ruido de fondo, porque compara con tu propio volumen de voz; como mucho graba 12 s. Un «pop» indica que ya no escucha. «Apágate», «apárate» u «off» en una frase corta lo apagan al momento, sin pasar por Claude. Con cada orden le llega la hora y la app que tienes en primer plano.

Todo lo que oye y responde queda en `state/historial.jsonl`, con el coste de cada orden.


## Cómo llamarlo (modo por defecto: micro apagado)

Mientras no le hablas, Jarvis tiene el micrófono **cerrado**, sin punto naranja. Para llamarlo:

- **«Oye Siri, Jarvis»**: suena el «tin» y le das la orden directamente.
- **«Oye Siri, despierta a Jarvis»** hace lo mismo y, si estaba dormido, lo arranca.
- Clic en el orbe, si está visible, o Enter en la terminal.

Cuando termina la orden, y si te hizo una pregunta cuando le contestas, vuelve a cerrar el micro. Los atajos «Jarvis» y «Despierta a Jarvis» abren la app `~/Applications/Despierta a Jarvis.app`, que crea `state/llamar` (y `state/despierto`). Para volver a la palabra «Hey Jarvis» con el micro siempre abierto: `JARVIS_MODO=palabra`. Para tener las dos formas: `JARVIS_MODO=ambos`.

## Usarlo

```bash
jarvis                     # en primer plano, en la terminal (Ctrl+C para salir)
jarvis start               # servicio de fondo: arranca solo al iniciar sesión
jarvis despierta           # despertarlo cuando se ha apagado solo
jarvis stop | status | log
jarvis --texto "¿qué hora es?"   # orden escrita, sin micrófono
jarvis --sin-voz --texto "..."   # solo imprime
jarvis --micros            # listar micrófonos
```

En la terminal donde corre: **Enter** = escuchar sin decir «Hey Jarvis»; escribir una orden + Enter = orden por teclado.

Órdenes especiales (solo si es toda la frase): «cancela» / «nada», «empieza de cero» o «borra tu memoria» (olvida el contexto), «Jarvis off» / «apágate» / «vete a descansar» (reposo: deja de escuchar). Cualquier otra forma de pedirle que se apague también vale: Claude lo entiende y responde con la señal JARVIS_OFF.

## Cara (el orbe)

Al decir «Hey Jarvis» aparece abajo a la derecha un orbe animado, al estilo del modo de voz de ChatGPT:
- **Escuchando**: azul, late con tu voz.
- **Pensando**: las nubes giran más rápido y el tono pasa a lavanda.
- **Hablando**: crece y brilla al ritmo de la voz de Jarvis.
- **Reposo**: desaparece.

Un clic en el orbe equivale a decir «Hey Jarvis». Se puede arrastrar a otro sitio y recuerda la posición (`state/cara.json`). Archivos: `cara/orbe.html` (el dibujo, un shader WebGL) y `cara/cara.py` (la ventana flotante). Variables: `JARVIS_CARA=0` la desactiva; `JARVIS_CARA_SIEMPRE=1` la deja visible y tenue también en reposo. Vista previa en el navegador: abre `cara/orbe.html?demo`.

## Convivencia con Siri

macOS no abre Siri con «Oye Siri» mientras otra app graba el micrófono, y Jarvis lo tiene siempre abierto para oír «Hey Jarvis». Por eso Jarvis vigila en el registro del sistema el momento en que Siri acepta «Oye Siri»: entonces suelta el micrófono, abre Siri él mismo y vuelve a escuchar cuando Siri se cierra.
- Di «Oye Siri», espera a que aparezca Siri y haz tu pregunta. Lo que digas pegado a «Oye Siri» se pierde, porque Siri se abre con un segundo de retraso.
- También: «Hey Jarvis, pásame a Siri».
- Con Jarvis apagado, «Oye Siri» funciona como siempre (por eso «Oye Siri, despierta a Jarvis» va directo).

## Reposo automático

Si pasan **20 minutos sin órdenes** (variable `JARVIS_REPOSO_MIN`; `0` para que no se apague nunca), Jarvis se despide, cierra el micrófono y se apaga del todo: cero CPU y nada escuchando. También puedes mandarlo a dormir con «Hey Jarvis, off» (o «apágate»).

Para despertarlo:
- Con Siri: **«Oye Siri, despierta a Jarvis»** (atajo ya instalado; responde «Aquí estoy»). También «Oye Siri, apaga Jarvis».
- En la terminal: `jarvis despierta`.
- Al iniciar sesión arranca solo.

Los atajos de Siri abren dos mini apps de `~/Applications`: «Despierta a Jarvis.app» y «Apaga Jarvis.app» (hechas con `osacompile`; los `.shortcut` firmados están en `state/atajos/`). Si Siri no los reconoce, abre la app Atajos y comprueba que están.

Cómo funciona: el servicio de launchd solo mantiene vivo a Jarvis mientras existe el archivo `state/despierto`; al dormirse lo borra, y al crearlo de nuevo launchd lo vuelve a arrancar.

## Ajustes (variables de entorno)

| Variable | Por defecto | Para qué |
|---|---|---|
| `JARVIS_MODEL` | `claude-sonnet-5-5` | modelo de Claude para todo (unos 2 s por orden; `claude-opus-5-5` piensa más pero tarda el doble) |
| `JARVIS_MODEL_A_FONDO` | `claude-opus-5-5` | modelo para las órdenes con «a fondo», «piénsalo bien», «con Opus» |
| `JARVIS_UMBRAL` | `0.25` | sensibilidad de «Hey Jarvis» (bájalo a 0.35 si no te oye; súbelo si se activa solo) |
| `JARVIS_TTS` | `elevenlabs` si hay clave | `say` para usar la voz del sistema y no gastar créditos |
| `JARVIS_VOZ_ELEVEN` | `E3gU1I86D0XjvRrEszPm` (daniel) | id de voz de ElevenLabs |
| `JARVIS_VOZ_SAY` | `Mónica` | voz del sistema |
| `JARVIS_WHISPER` | `mlx-community/whisper-large-v3-turbo` | modelo de transcripción |
| `JARVIS_REPOSO_MIN` | `20` | minutos sin órdenes hasta apagarse solo (`0` = nunca) |
| `JARVIS_SEGUIMIENTO` | `0` | segundos que sigue escuchando tras responder sin «Hey Jarvis» (`0` = como Siri) |
| `JARVIS_EFFORT` | `low` | esfuerzo de Claude (`low` responde antes; `medium`/`high` piensa más) |
| `JARVIS_SESION_HORAS` | `0.34` | horas sin uso tras las que olvida la conversación |
| `JARVIS_SILENCIO` | `1.0` | segundos callado para dar la orden por terminada |
| `JARVIS_MODO` | `siri` | `siri`: micro apagado, se le llama con «Oye Siri, Jarvis»; `palabra`: «Hey Jarvis» con el micro siempre abierto; `ambos` |
| `JARVIS_VOLUMEN_MIN` | `35` | si el Mac está silenciado o más bajo, Jarvis lo sube mientras le hablas y luego lo deja como estaba |
| `JARVIS_MAX_ORDEN` | `12` | segundos máximos de grabación por orden |
| `JARVIS_BAJAR_MUSICA` | `1` | bajar Spotify/Música mientras escucha (`0` para no tocarla) |
| `JARVIS_PREGUNTA` | `6` | segundos que espera tu respuesta cuando Jarvis te pregunta algo |
| `JARVIS_SIN_LIMITES` | — | `1` para saltarse por completo el sistema de permisos de Claude Code (ojo) |
| `ELEVENLABS_API_KEY` | se lee de `redes-sociales/.env` | clave de ElevenLabs |

Para el servicio de fondo, añade las variables en el `<dict>` `EnvironmentVariables` de `~/Library/LaunchAgents/com.jarvis.asistente.plist`.

## Permisos de Claude

`settings.json` permite Bash, archivos, web, skills, subagentes y los conectores de Gmail, Calendar, Drive, Docs, Canva y Nexlev, así que en la práctica Claude no pide permiso para nada; prohíbe `rm -r`, `sudo`, apagar, `dd`, `diskutil`, `killall`… Además `system-prompt.md` le ordena no borrar nada ni escribir a terceros salvo petición explícita. Edita ambos a tu gusto.

## Permisos de macOS que necesita «python»

Para que Jarvis vea la pantalla y maneje el ratón, en Ajustes → Privacidad y seguridad hay que activar **python** (el de `~/jarvis/.venv/bin/python`) en:
- **Micrófono** (ya concedido al arrancar).
- **Grabación de pantalla y audio del sistema**: para `pantalla.py`. Sin él, Jarvis dirá que no puede capturar.
- **Accesibilidad**: para `ui.py` y `raton.py` (pulsar, teclear, menús). Sin él, los clics no hacen nada. Jarvis lo pide solo al arrancar.

Con Accesibilidad basta para manejar casi todo: `ui.py` lee los botones y textos de cualquier app por el árbol de accesibilidad y los pulsa por nombre, sin capturar la pantalla. La Grabación de pantalla solo hace falta para apps que no exponen su interfaz.
Si «python» no aparece en la lista, pulsa «+» y añade la ruta que da `readlink -f ~/jarvis/.venv/bin/python`.

## Si algo falla

- **No reacciona a «Hey Jarvis»**: mira `jarvis log` o la terminal. Si dice «el micrófono no da señal», ve a Ajustes → Privacidad y seguridad → Micrófono y activa Terminal (o la app desde la que lo lanzaste). Prueba a pronunciarlo a la inglesa («jei yárvis») o baja `JARVIS_UMBRAL`.
- **Se activa solo**: sube `JARVIS_UMBRAL` a 0.6-0.7.
- **Tarda**: la primera transcripción tras arrancar carga el modelo (2-3 s); las siguientes van en menos de un segundo. Las tareas de correo pueden tardar un minuto; Jarvis avisa «estoy en ello».
- **Respuesta rara de Claude**: el detalle está en `state/historial.jsonl`.

## Archivos

```
jarvis/
├── jarvis            lanzador (también en ~/.local/bin/jarvis)
├── jarvis.py         oído, voz y bucle principal
├── brain.py          puente con Claude Code
├── settings.json     permisos de Claude
├── system-prompt.md  personalidad y recetas de Jarvis
├── cara/            orbe.html (dibujo del orbe) y cara.py (ventana flotante)
├── herramientas/     ui.py (ver y pulsar por accesibilidad), raton.py (ratón y teclado), pantalla.py (captura), permisos.py
├── salidas/          informes largos que Jarvis guarda
└── state/            sesión, historial y registro
```

## Oír bien (29/11)
- Tin corto (`sonidos/ok.wav`, 0,3 s) y lo que suena durante el tin no se graba ni cuenta como voz.
- Mientras escucha baja el volumen de **todo** el Mac al 20 % (música, YouTube, vídeos) y lo devuelve al acabar.
- El fondo de ruido se mide en cada grabación; corta tras `JARVIS_SILENCIO` (1,2 s) callado.
- Frase a medias («mira si…», «pon la de…»): sigue escuchando hasta `JARVIS_SILENCIO_DUDA` (2,5 s) sin pitar y transcribe todo junto.
- Vocabulario para Whisper: `vocabulario.txt` (a mano, o Jarvis lo apunta cuando le corriges un nombre) + `state/vocabulario-auto.txt` (chats de WhatsApp y Tu biblioteca de Spotify, cada 30 min con `herramientas/vocabulario.py`, solo si la ventana está abierta).
- Filtro de alucinaciones (repeticiones, ruido, palabras sueltas sin confianza) y sin reintentos a temperatura alta.
- Las últimas 30 órdenes quedan en `state/audios/` (wav + texto) para revisar qué oyó.

## Solo tu voz (29/11)
- «Jarvis, aprende mi voz»: te pide repetir 5 frases y guarda tu huella de voz en `state/mi-voz.npy` (modelo WeSpeaker ResNet34 en `modelos/voz.onnx`, código en `mivoz.py`).
- Con perfil, cada orden se trocea: solo se transcriben los trozos con tu voz; si no hablaste tú, no hace nada (log «voz ajena»). También ignora la propia voz de Jarvis.
- El perfil se ajusta solo con las órdenes en las que está muy seguro (parecido ≥ 0,7).
- «Jarvis, olvida mi voz» lo borra (o borra `state/mi-voz.npy`). Umbral: `JARVIS_UMBRAL_VOZ` (0,5); desactivar: `JARVIS_SOLO_MI_VOZ=0`.

## Voz gratis (29/11)
- Por defecto `JARVIS_TTS=edge`: voz neuronal de Microsoft «Álvaro» (`es-ES-AlvaroNeural`, gratis, con internet; ~1-2 s por frase nueva, las cortas quedan en `state/voz-cache` y luego suenan al instante; al arrancar precarga las frases típicas).
- Si falla internet: Piper local (`modelos/piper/es_ES-davefx-medium.onnx`, ~0,4 s), y si no, `say`.
- Otras opciones: `JARVIS_TTS=elevenlabs` (de pago, con Edge de respaldo), `piper`, `say`. Cambiar voz de Edge: `JARVIS_VOZ_EDGE` (p. ej. `es-ES-XimenaNeural`), velocidad `JARVIS_VOZ_EDGE_VELOCIDAD` (+8%).

## Más rápido y sin rayarse (29/11)
- **Atajo de teclado:** dos toques a **⌥ derecha** → Jarvis te escucha al instante (también lo despierta si estaba dormido). Servicio `com.jarvis.tecla` (`tecla.py`, log en `state/tecla.log`).
- **Cortarle:** la misma tecla, tocar el orbe o «Oye Siri, Jarvis» lo callan al momento y te escucha. Si le cortas mientras piensa, no suelta la respuesta (queda en `state/historial.jsonl`).
- **Respuestas cortas:** regla de máximo ~30 palabras en el prompt; si aun así pasa de `JARVIS_MAX_PALABRAS` (45), dice lo esencial + la pregunta final y guarda el texto entero en `salidas/AAAA-MM-DD-HHMM-respuesta.md`.
- **Frases a medias:** también sigue escuchando si acabas en «es», «quiero», «puedes», «hacer»…
- **Micro a prueba de cuelgues:** abrir/cerrar el micro va con vigilancia de 3 s; si Core Audio se bloquea, Jarvis se reinicia solo. En modo siri, «Oye Siri» solo le cede el micro.
- **Tu voz:** perfil creado a partir de tus órdenes guardadas (umbral 0,42).

## Micro del MacBook aunque conectes los AirPods (29/11)
- `tecla.py` vigila cada segundo la entrada de sonido y, si macOS la pasa al micro de los AirPods (u otros auriculares), la devuelve al «Micrófono del MacBook Air» (`herramientas/microfono.py`, CoreAudio directo). La salida no se toca: sigues oyendo por los AirPods, y además en calidad normal (no la de llamada).
- No fuerza nada con la tapa cerrada. Desactivar: `touch ~/jarvis/state/no-forzar-micro`; reactivar: borrar ese archivo. Ver estado: `.venv/bin/python herramientas/microfono.py`.
