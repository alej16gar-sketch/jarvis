#!/usr/bin/env python3
"""Permisos de macOS que Jarvis necesita para ver la pantalla y pulsar.

  permisos.py          → imprime el estado (del proceso que lo ejecuta)
  permisos.py --pedir  → además dispara los avisos del sistema (añaden «python» a las listas) y abre los paneles

Devuelve código 0 si están los dos permisos, 1 si falta alguno.
"""
import subprocess
import sys

from ApplicationServices import AXIsProcessTrusted, AXIsProcessTrustedWithOptions, kAXTrustedCheckOptionPrompt
from Quartz import CoreGraphics as CG

PANEL_ACCESIBILIDAD = "x-apple.systempreferences:com.apple.preference.security?Privacy_Accessibility"
PANEL_PANTALLA = "x-apple.systempreferences:com.apple.preference.security?Privacy_ScreenCapture"


def estado():
    return {"accesibilidad": bool(AXIsProcessTrusted()), "pantalla": bool(CG.CGPreflightScreenCaptureAccess())}


def pedir(e):
    if not e["accesibilidad"]:
        AXIsProcessTrustedWithOptions({kAXTrustedCheckOptionPrompt: True})
    if not e["pantalla"]:
        CG.CGRequestScreenCaptureAccess()
    # Abrir el panel del primero que falte (el segundo se abre al cerrar el primero no es posible: abrimos ambos)
    for falta, panel in ((not e["accesibilidad"], PANEL_ACCESIBILIDAD), (not e["pantalla"], PANEL_PANTALLA)):
        if falta:
            subprocess.run(["open", panel])


def main(argv):
    e = estado()
    faltan = [n for n, ok in e.items() if not ok]
    if "--pedir" in argv and faltan:
        pedir(e)
    print("accesibilidad (pulsar y teclear):", "sí" if e["accesibilidad"] else "NO")
    print("grabación de pantalla (ver):      ", "sí" if e["pantalla"] else "NO")
    sys.exit(1 if faltan else 0)


if __name__ == "__main__":
    main(sys.argv[1:])
