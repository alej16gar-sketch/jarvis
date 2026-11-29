#!/bin/bash
# Instalación de Jarvis en un Mac nuevo (Apple Silicon).
# Requisitos previos: Claude Code instalado y con sesión iniciada (`claude` en el PATH)
# La voz (Edge «Álvaro») es gratis; ElevenLabs es opcional (ELEVENLABS_API_KEY en ~/jarvis/.env y JARVIS_TTS=elevenlabs).
set -e
AQUI="$(cd "$(dirname "$0")" && pwd)"
cd "$AQUI"

# 1. uv (gestor de Python) si no está
if ! command -v uv >/dev/null 2>&1; then
  echo "→ Instalando uv…"
  curl -LsSf https://astral.sh/uv/install.sh | sh
  export PATH="$HOME/.local/bin:$PATH"
fi

# 2. Entorno virtual con Python 3.12 y dependencias
echo "→ Creando .venv e instalando dependencias (tarda unos minutos)…"
uv venv --python 3.12 .venv
uv pip install --python .venv/bin/python -r requirements.txt

# 3. Modelos de la palabra de activación
.venv/bin/python -c "import openwakeword.utils as u; u.download_models(['hey_jarvis'])"

# 3b. Modelos grandes (no van en git): huella de voz y voz local de respaldo
mkdir -p modelos/piper sonidos
[ -f modelos/voz.onnx ] || .venv/bin/python -c "import shutil; from huggingface_hub import hf_hub_download as d; shutil.copy(d('Wespeaker/wespeaker-voxceleb-resnet34-LM', 'voxceleb_resnet34_LM.onnx'), 'modelos/voz.onnx')"
for e in onnx onnx.json; do
  [ -f "modelos/piper/es_ES-davefx-medium.$e" ] || curl -sL -o "modelos/piper/es_ES-davefx-medium.$e" "https://huggingface.co/rhasspy/piper-voices/resolve/main/es/es_ES/davefx/medium/es_ES-davefx-medium.$e"
done

# 4. Lanzador en el PATH
mkdir -p "$HOME/.local/bin" state salidas
ln -sf "$AQUI/jarvis" "$HOME/.local/bin/jarvis"

# 5. Servicio de fondo (launchd) con las rutas de este usuario
PLIST="$HOME/Library/LaunchAgents/com.jarvis.asistente.plist"
mkdir -p "$HOME/Library/LaunchAgents"
cat > "$PLIST" <<PL
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>com.jarvis.asistente</string>
  <key>ProgramArguments</key>
  <array>
    <string>$AQUI/.venv/bin/python</string>
    <string>$AQUI/jarvis.py</string>
  </array>
  <key>WorkingDirectory</key><string>$AQUI</string>
  <key>EnvironmentVariables</key>
  <dict>
    <key>PATH</key><string>$HOME/.local/bin:$HOME/.local/node/bin:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin</string>
    <key>HOME</key><string>$HOME</string>
    <key>PYTHONUNBUFFERED</key><string>1</string>
  </dict>
  <key>RunAtLoad</key><true/>
  <key>KeepAlive</key>
  <dict>
    <key>PathState</key>
    <dict>
      <key>$AQUI/state/despierto</key><true/>
    </dict>
  </dict>
  <key>ThrottleInterval</key><integer>10</integer>
  <key>StandardOutPath</key><string>$AQUI/state/jarvis.log</string>
  <key>StandardErrorPath</key><string>$AQUI/state/jarvis.log</string>
</dict>
</plist>
PL

# 6. Atajo de teclado (dos toques a ⌥ derecha), siempre en marcha
cat > "$HOME/Library/LaunchAgents/com.jarvis.tecla.plist" <<PL
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>com.jarvis.tecla</string>
  <key>ProgramArguments</key>
  <array>
    <string>$AQUI/.venv/bin/python</string>
    <string>$AQUI/tecla.py</string>
  </array>
  <key>RunAtLoad</key><true/>
  <key>KeepAlive</key><true/>
  <key>ThrottleInterval</key><integer>10</integer>
  <key>ProcessType</key><string>Interactive</string>
  <key>StandardOutPath</key><string>$AQUI/state/tecla.log</string>
  <key>StandardErrorPath</key><string>$AQUI/state/tecla.log</string>
</dict>
</plist>
PL
launchctl bootstrap "gui/$(id -u)" "$HOME/Library/LaunchAgents/com.jarvis.tecla.plist" 2>/dev/null || true

echo
echo "✓ Jarvis instalado."
echo "  Arranca con:  jarvis          (primer plano)   o   jarvis start   (servicio de fondo)"
echo "  La primera vez macOS pedirá permiso de micrófono; para pantalla y ratón, mira «Permisos de macOS» en el README."
