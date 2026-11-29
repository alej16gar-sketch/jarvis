#!/usr/bin/env python3
"""Mantiene el micrófono del MacBook como entrada de sonido aunque conectes los AirPods (u otros auriculares).

macOS cambia la entrada al micro de los AirPods cada vez que se conectan; eso además baja el sonido de los
auriculares a calidad de llamada. Esto la devuelve al micro interno en cuanto cambia (la salida no se toca:
sigues oyendo por los AirPods).

  microfono.py            → muestra las entradas y cuál está puesta
  microfono.py interno    → pone ya el micro del MacBook
  microfono.py vigilar    → se queda vigilando (lo hace tecla.py, siempre en marcha)

Para desactivarlo: crea el archivo ~/jarvis/state/no-forzar-micro (y bórralo para volver a activarlo).
"""
import ctypes
import ctypes.util
import subprocess
import sys
import time
from pathlib import Path

CA = ctypes.cdll.LoadLibrary("/System/Library/Frameworks/CoreAudio.framework/CoreAudio")
CF = ctypes.cdll.LoadLibrary("/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation")
NO_FORZAR = Path(__file__).resolve().parent.parent / "state" / "no-forzar-micro"


def cc(s):
    return int.from_bytes(s.encode(), "big")


class Direccion(ctypes.Structure):
    _fields_ = [("mSelector", ctypes.c_uint32), ("mScope", ctypes.c_uint32), ("mElement", ctypes.c_uint32)]


SISTEMA = 1
GLOBAL, ENTRADA = cc("glob"), cc("inpt")
CA.AudioObjectGetPropertyDataSize.argtypes = [ctypes.c_uint32, ctypes.POINTER(Direccion), ctypes.c_uint32, ctypes.c_void_p, ctypes.POINTER(ctypes.c_uint32)]
CA.AudioObjectGetPropertyData.argtypes = [ctypes.c_uint32, ctypes.POINTER(Direccion), ctypes.c_uint32, ctypes.c_void_p, ctypes.POINTER(ctypes.c_uint32), ctypes.c_void_p]
CA.AudioObjectSetPropertyData.argtypes = [ctypes.c_uint32, ctypes.POINTER(Direccion), ctypes.c_uint32, ctypes.c_void_p, ctypes.c_uint32, ctypes.c_void_p]
CF.CFStringGetCString.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_long, ctypes.c_uint32]
CF.CFRelease.argtypes = [ctypes.c_void_p]


def _tam(obj, sel, scope=GLOBAL):
    d = Direccion(cc(sel), scope, 0)
    n = ctypes.c_uint32(0)
    if CA.AudioObjectGetPropertyDataSize(obj, ctypes.byref(d), 0, None, ctypes.byref(n)) != 0:
        return 0
    return n.value


def _u32(obj, sel, scope=GLOBAL):
    d = Direccion(cc(sel), scope, 0)
    v, n = ctypes.c_uint32(0), ctypes.c_uint32(4)
    if CA.AudioObjectGetPropertyData(obj, ctypes.byref(d), 0, None, ctypes.byref(n), ctypes.byref(v)) != 0:
        return None
    return v.value


def nombre(dev):
    d = Direccion(cc("lnam"), GLOBAL, 0)
    ref, n = ctypes.c_void_p(), ctypes.c_uint32(8)
    if CA.AudioObjectGetPropertyData(dev, ctypes.byref(d), 0, None, ctypes.byref(n), ctypes.byref(ref)) != 0 or not ref.value:
        return f"dispositivo {dev}"
    buf = ctypes.create_string_buffer(256)
    CF.CFStringGetCString(ref, buf, 256, 0x08000100)  # UTF-8
    CF.CFRelease(ref)
    return buf.value.decode("utf-8", "replace")


def dispositivos():
    n = _tam(SISTEMA, "dev#")
    ids = (ctypes.c_uint32 * (n // 4))()
    d, t = Direccion(cc("dev#"), GLOBAL, 0), ctypes.c_uint32(n)
    CA.AudioObjectGetPropertyData(SISTEMA, ctypes.byref(d), 0, None, ctypes.byref(t), ids)
    return list(ids)


def entradas():
    """[(id, nombre, es_interno)] de los dispositivos con micrófono."""
    out = []
    for dev in dispositivos():
        if _tam(dev, "stm#", ENTRADA) > 0:
            out.append((dev, nombre(dev), _u32(dev, "tran") == cc("bltn")))
    return out


def entrada_actual():
    return _u32(SISTEMA, "dIn ")


def poner_entrada(dev):
    d = Direccion(cc("dIn "), GLOBAL, 0)
    v = ctypes.c_uint32(dev)
    return CA.AudioObjectSetPropertyData(SISTEMA, ctypes.byref(d), 0, None, 4, ctypes.byref(v)) == 0


def tapa_cerrada():
    """Con la tapa cerrada (pantalla externa) el micro interno no oye: entonces no se fuerza."""
    try:
        r = subprocess.run(["ioreg", "-r", "-k", "AppleClamshellState", "-d", "4"], capture_output=True, text=True, timeout=3).stdout
        return '"AppleClamshellState" = Yes' in r
    except Exception:
        return False


def asegurar_interno(log=print):
    """Si la entrada no es el micro del MacBook, la pone. Devuelve True si ha cambiado algo."""
    if NO_FORZAR.exists():
        return False
    actual = entrada_actual()
    ents = entradas()
    interno = next((d for d, _, i in ents if i), None)
    if interno is None or actual == interno:
        return False
    if tapa_cerrada():
        return False
    antes = next((n for d, n, _ in ents if d == actual), f"dispositivo {actual}")
    if poner_entrada(interno):
        log(f"entrada de sonido: «{antes}» → micrófono del MacBook")
        return True
    log(f"no he podido cambiar la entrada de «{antes}» al micro del MacBook")
    return False


def vigilar(log=print, cada=1.0):
    while True:
        try:
            asegurar_interno(log)
        except Exception as e:
            log(f"micro: {e!r}")
        time.sleep(cada)


if __name__ == "__main__":
    orden = sys.argv[1] if len(sys.argv) > 1 else ""
    if orden == "interno":
        print("cambiado" if asegurar_interno() else "ya estaba en el micro del MacBook (o no se puede)")
    elif orden == "vigilar":
        vigilar()
    else:
        actual = entrada_actual()
        for d, n, i in entradas():
            print(("→ " if d == actual else "  ") + n + ("  (interno)" if i else ""))
