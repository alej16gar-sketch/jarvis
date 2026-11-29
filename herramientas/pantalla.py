#!/usr/bin/env python3
"""Captura la pantalla para que Jarvis la vea.

  pantalla.py                → guarda ~/jarvis/state/pantalla.png (a tamaño de PUNTOS, para que las coordenadas
                               que se vean en la imagen sirvan directamente para raton.py) e imprime la ruta
  pantalla.py --ventana      → solo la ventana en primer plano
  pantalla.py --app Nombre   → trae esa app al frente y la captura

Necesita el permiso de Grabación de pantalla para el proceso que lo lanza; sin él solo sale el fondo de escritorio.
"""
import re
import subprocess
import sys
import time
from pathlib import Path

from Quartz import CoreGraphics as CG

SALIDA = Path.home() / "jarvis/state/pantalla.png"


def main(argv):
    if "--app" in argv:
        subprocess.run(["open", "-a", argv[argv.index("--app") + 1]])
        time.sleep(1.0)
    cmd = ["screencapture", "-x"]
    if "--ventana" in argv:
        # id de la ventana frontal: la primera en pantalla cuyo dueño es la app activa
        asn = subprocess.run(["lsappinfo", "front"], capture_output=True, text=True).stdout.strip()
        pid_txt = subprocess.run(["lsappinfo", "info", "-only", "pid", asn], capture_output=True, text=True).stdout
        m = re.search(r"pid\s*=\s*(\d+)", pid_txt)
        pid = int(m.group(1)) if m else 0
        ventanas = CG.CGWindowListCopyWindowInfo(CG.kCGWindowListOptionOnScreenOnly | CG.kCGWindowListExcludeDesktopElements, CG.kCGNullWindowID)
        for v in ventanas:
            if v.get("kCGWindowOwnerPID") == pid and v.get("kCGWindowLayer") == 0:
                cmd += ["-l", str(v["kCGWindowNumber"])]
                break
    cmd.append(str(SALIDA))
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0 or not SALIDA.exists():
        sys.exit("SIN PERMISO DE GRABACIÓN DE PANTALLA: no puedo capturar. El usuario debe ir a Ajustes → Privacidad y seguridad "
                 "→ Grabación de pantalla y audio del sistema, y activar «python» (o la app desde la que corre Jarvis). "
                 f"Detalle: {r.stderr.strip()}")
    # Reescalar de píxeles Retina a puntos para que las coordenadas coincidan con raton.py
    b = CG.CGDisplayBounds(CG.CGMainDisplayID())
    if "--ventana" not in argv:
        subprocess.run(["sips", "--resampleWidth", str(int(b.size.width)), str(SALIDA)], capture_output=True)
    else:
        info = subprocess.run(["sips", "-g", "pixelWidth", str(SALIDA)], capture_output=True, text=True).stdout
        ancho = int(info.split()[-1])
        subprocess.run(["sips", "--resampleWidth", str(ancho // 2), str(SALIDA)], capture_output=True)
    print(f"{SALIDA} (pantalla {int(b.size.width)}x{int(b.size.height)} puntos; usa estas coordenadas con raton.py)")


if __name__ == "__main__":
    main(sys.argv[1:])
