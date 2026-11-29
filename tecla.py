#!/usr/bin/env python3
"""Atajo de teclado de Jarvis: pulsa dos veces seguidas la tecla ⌥ (Opción) DERECHA.

- Si Jarvis está callado: se pone a escucharte al momento (más rápido que «Oye Siri, Jarvis»).
- Si Jarvis está hablando o pensando: se calla y te escucha.
- Si Jarvis está dormido: lo despierta y te escucha en cuanto arranca.

Además vigila la entrada de sonido: si macOS la cambia al micro de los AirPods (pasa cada vez que los conectas),
la devuelve al micrófono del MacBook (herramientas/microfono.py; se desactiva creando state/no-forzar-micro).

Va siempre en marcha (launchd: com.jarvis.tecla), gasta casi nada y no lee lo que escribes: solo mira cuándo se
pulsan y sueltan las teclas modificadoras (⌘ ⌥ ⇧ ⌃). Necesita el permiso de Accesibilidad de python (el mismo de Jarvis).
"""
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

import AppKit
from PyObjCTools import AppHelper

AQUI = Path(__file__).resolve().parent
sys.path.insert(0, str(AQUI / "herramientas"))
LLAMAR = AQUI / "state" / "llamar"
DESPIERTO = AQUI / "state" / "despierto"
TECLA = 61  # ⌥ derecha (la izquierda es la 58)
DOBLE_S = 0.45  # tiempo máximo entre las dos pulsaciones


def log(msg):
    print(time.strftime("%H:%M:%S"), msg, flush=True)


def jarvis_vivo():
    return subprocess.run(["pgrep", "-qf", "[j]arvis/jarvis[.]py"]).returncode == 0


def llamar():
    LLAMAR.parent.mkdir(exist_ok=True)
    LLAMAR.write_text("tecla")
    if not jarvis_vivo():
        DESPIERTO.touch()
        uid = os.getuid()
        subprocess.Popen(["launchctl", "kickstart", f"gui/{uid}/com.jarvis.asistente"],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        log("Jarvis dormido: lo despierto")
    else:
        log("llamada")


class Vigilante:
    def __init__(self):
        self.abajo = False      # ⌥ derecha pulsada ahora
        self.limpia = True      # entre pulsar y soltar no se ha tocado nada más
        self.ultima = 0.0       # cuándo se soltó la última pulsación limpia

    def evento(self, ev):
        tipo = ev.type()
        if tipo != AppKit.NSEventTypeFlagsChanged:  # cualquier otra tecla rompe el doble toque
            self.limpia, self.ultima = False, 0.0
            return
        codigo = ev.keyCode()
        if codigo != TECLA:
            self.limpia, self.ultima = False, 0.0
            return
        pulsada = bool(ev.modifierFlags() & AppKit.NSEventModifierFlagOption)
        if pulsada and not self.abajo:
            self.abajo, self.limpia = True, True
        elif not pulsada and self.abajo:
            self.abajo = False
            if not self.limpia:
                return
            ahora = time.time()
            if ahora - self.ultima <= DOBLE_S:
                self.ultima = 0.0
                llamar()
            else:
                self.ultima = ahora


def main():
    app = AppKit.NSApplication.sharedApplication()
    app.setActivationPolicy_(AppKit.NSApplicationActivationPolicyProhibited)
    v = Vigilante()
    mascara = AppKit.NSEventMaskFlagsChanged | AppKit.NSEventMaskKeyDown
    AppKit.NSEvent.addGlobalMonitorForEventsMatchingMask_handler_(mascara, v.evento)

    def local(ev):
        v.evento(ev)
        return ev
    AppKit.NSEvent.addLocalMonitorForEventsMatchingMask_handler_(mascara, local)
    try:
        import microfono
        threading.Thread(target=microfono.vigilar, kwargs={"log": log}, daemon=True).start()
        log("vigilando la entrada de sonido: siempre el micrófono del MacBook")
    except Exception as e:
        log(f"no puedo vigilar el micro: {e!r}")
    log("atajo listo: dos toques a ⌥ derecha llaman a Jarvis")
    AppHelper.runEventLoop(installInterrupt=True)


if __name__ == "__main__":
    main()
