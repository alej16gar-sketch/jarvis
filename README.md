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

El script instala `uv`, crea el `.venv` con Python 3.12 y las dependencias, descarga el modelo de «Hey Jarvis», pone `jarvis` en el PATH y genera el servicio de launchd con tus rutas.

Voz de ElevenLabs (opcional): crea `~/jarvis/.env` con `ELEVENLABS_API_KEY=tu_clave`. Sin clave, Jarvis habla con la voz Mónica del sistema.

## Cómo funciona

| Paso | Herramienta | Dónde |
|---|---|---|
| Palabra de activación «Hey Jarvis» | openWakeWord (local, sin internet) | `jarvis.py` |
| Grabar hasta que callas | sounddevice + detector de silencio | `jarvis.py` |
| Voz → texto en español | Whisper large-v3-turbo con MLX (local, Apple Silicon) | `jarvis.py` |
| Entender y ejecutar | Claude Code (`claude -p`, modelo Opus) con tus conectores de Gmail, Calendar y Drive, y con ojos y manos: `herramientas/pantalla.py` (captura) y `herramientas/raton.py` (clic, teclado, scroll) | `brain.py` |
| Texto → voz | ElevenLabs (voz «daniel») o, si falla, la voz Mónica del sistema | `jarvis.py` |

Jarvis recuerda la conversación durante 8 horas sin uso (`state/sesion.json`). Tras cada respuesta sigue escuchando 3 segundos (6 si te ha hecho una pregunta), así puedes encadenar órdenes sin repetir «Hey Jarvis». Con cada orden le llega la hora y la app que tienes en primer plano.

Todo lo que oye y responde queda en `state/historial.jsonl`, con el coste de cada orden.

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

Órdenes especiales (solo si es toda la frase): «cancela» / «nada», «empieza de cero» o «borra tu memoria» (olvida el contexto), «apágate» / «vete a descansar» (reposo).

## Reposo automático

Si pasan **20 minutos sin órdenes** (variable `JARVIS_REPOSO_MIN`; `0` para que no se apague nunca), Jarvis se despide, cierra el micrófono y se apaga del todo: cero CPU y nada escuchando. También puedes mandarlo a dormir con «Hey Jarvis, apágate».

Para despertarlo:
- En la terminal: `jarvis despierta`.
- Con Siri: crea un atajo en la app Atajos con la acción «Ejecutar script de shell» y el comando `touch ~/jarvis/state/despierto`; llámalo «Despierta a Jarvis» y di «Oye Siri, despierta a Jarvis».
- Al iniciar sesión arranca solo.

Cómo funciona: el servicio de launchd solo mantiene vivo a Jarvis mientras existe el archivo `state/despierto`; al dormirse lo borra, y al crearlo de nuevo launchd lo vuelve a arrancar.

## Ajustes (variables de entorno)

| Variable | Por defecto | Para qué |
|---|---|---|
| `JARVIS_MODEL` | `claude-opus-5-5` | modelo de Claude (`claude-sonnet-5-5` es más rápido y barato; `claude-fable-5-1` el más potente) |
| `JARVIS_UMBRAL` | `0.35` | sensibilidad de «Hey Jarvis» (bájalo a 0.35 si no te oye; súbelo si se activa solo) |
| `JARVIS_TTS` | `elevenlabs` si hay clave | `say` para usar la voz del sistema y no gastar créditos |
| `JARVIS_VOZ_ELEVEN` | `E3gU1I86D0XjvRrEszPm` (daniel) | id de voz de ElevenLabs |
| `JARVIS_VOZ_SAY` | `Mónica` | voz del sistema |
| `JARVIS_WHISPER` | `mlx-community/whisper-large-v3-turbo` | modelo de transcripción |
| `JARVIS_REPOSO_MIN` | `20` | minutos sin órdenes hasta apagarse solo (`0` = nunca) |
| `JARVIS_SEGUIMIENTO` | `3` | segundos que sigue escuchando tras responder (`0` para desactivarlo) |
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
├── herramientas/     ui.py (ver y pulsar por accesibilidad), raton.py (ratón y teclado), pantalla.py (captura), permisos.py
├── salidas/          informes largos que Jarvis guarda
└── state/            sesión, historial y registro
```
