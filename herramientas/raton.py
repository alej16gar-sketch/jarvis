#!/usr/bin/env python3
"""Ratón y teclado para Jarvis (coordenadas en PUNTOS de pantalla, las mismas que devuelve pantalla.py).

  raton.py pos                         → posición del ratón y tamaño de la pantalla
  raton.py clic X Y [--doble] [--derecho]
  raton.py mover X Y
  raton.py arrastrar X1 Y1 X2 Y2
  raton.py escribir "texto"            → teclea el texto en la app activa (admite acentos y emojis)
  raton.py tecla cmd+shift+p           → combinación: cmd, shift, alt/option, ctrl + letra o nombre
                                          nombres: enter, esc, tab, space, delete, supr, arriba, abajo, izquierda, derecha, inicio, fin, f1..f12
  raton.py scroll N [X Y]              → N positivo = hacia arriba, negativo = hacia abajo

Necesita el permiso de Accesibilidad para el proceso que lo lanza (Ajustes → Privacidad y seguridad → Accesibilidad).
"""
import sys
import time

from Quartz import CoreGraphics as CG

TECLAS = {
    "a": 0, "s": 1, "d": 2, "f": 3, "h": 4, "g": 5, "z": 6, "x": 7, "c": 8, "v": 9, "b": 11, "q": 12, "w": 13, "e": 14,
    "r": 15, "y": 16, "t": 17, "1": 18, "2": 19, "3": 20, "4": 21, "6": 22, "5": 23, "=": 24, "9": 25, "7": 26, "-": 27,
    "8": 28, "0": 29, "]": 30, "o": 31, "u": 32, "[": 33, "i": 34, "p": 35, "enter": 36, "return": 36, "intro": 36,
    "l": 37, "j": 38, "'": 39, "k": 40, ";": 41, "\\": 42, ",": 43, "/": 44, "n": 45, "m": 46, ".": 47, "tab": 48,
    "space": 49, "espacio": 49, "`": 50, "delete": 51, "borrar": 51, "backspace": 51, "esc": 53, "escape": 53,
    "f1": 122, "f2": 120, "f3": 99, "f4": 118, "f5": 96, "f6": 97, "f7": 98, "f8": 100, "f9": 101, "f10": 109,
    "f11": 103, "f12": 111, "izquierda": 123, "left": 123, "derecha": 124, "right": 124, "abajo": 125, "down": 125,
    "arriba": 126, "up": 126, "inicio": 115, "home": 115, "fin": 119, "end": 119, "pageup": 116, "pagedown": 121,
    "supr": 117, "forwarddelete": 117,
}
MODIFICADORES = {
    "cmd": CG.kCGEventFlagMaskCommand, "command": CG.kCGEventFlagMaskCommand, "comando": CG.kCGEventFlagMaskCommand,
    "shift": CG.kCGEventFlagMaskShift, "mayus": CG.kCGEventFlagMaskShift,
    "alt": CG.kCGEventFlagMaskAlternate, "option": CG.kCGEventFlagMaskAlternate, "opcion": CG.kCGEventFlagMaskAlternate,
    "ctrl": CG.kCGEventFlagMaskControl, "control": CG.kCGEventFlagMaskControl,
    "fn": CG.kCGEventFlagMaskSecondaryFn,
}


def _post(ev):
    CG.CGEventPost(CG.kCGHIDEventTap, ev)


def pos():
    b = CG.CGDisplayBounds(CG.CGMainDisplayID())
    p = CG.CGEventGetLocation(CG.CGEventCreate(None))
    print(f"raton: {int(p.x)} {int(p.y)} | pantalla: {int(b.size.width)}x{int(b.size.height)} puntos")


def mover(x, y):
    _post(CG.CGEventCreateMouseEvent(None, CG.kCGEventMouseMoved, (x, y), CG.kCGMouseButtonLeft))
    time.sleep(0.05)


def clic(x, y, doble=False, derecho=False):
    mover(x, y)
    if derecho:
        abajo, arriba, boton = CG.kCGEventRightMouseDown, CG.kCGEventRightMouseUp, CG.kCGMouseButtonRight
    else:
        abajo, arriba, boton = CG.kCGEventLeftMouseDown, CG.kCGEventLeftMouseUp, CG.kCGMouseButtonLeft
    for n in range(2 if doble else 1):
        for tipo in (abajo, arriba):
            ev = CG.CGEventCreateMouseEvent(None, tipo, (x, y), boton)
            CG.CGEventSetIntegerValueField(ev, CG.kCGMouseEventClickState, n + 1)
            _post(ev)
            time.sleep(0.03)


def arrastrar(x1, y1, x2, y2):
    mover(x1, y1)
    _post(CG.CGEventCreateMouseEvent(None, CG.kCGEventLeftMouseDown, (x1, y1), CG.kCGMouseButtonLeft))
    pasos = 20
    for i in range(1, pasos + 1):
        x = x1 + (x2 - x1) * i / pasos
        y = y1 + (y2 - y1) * i / pasos
        _post(CG.CGEventCreateMouseEvent(None, CG.kCGEventLeftMouseDragged, (x, y), CG.kCGMouseButtonLeft))
        time.sleep(0.02)
    _post(CG.CGEventCreateMouseEvent(None, CG.kCGEventLeftMouseUp, (x2, y2), CG.kCGMouseButtonLeft))


def escribir(texto):
    for ch in texto:
        for abajo in (True, False):
            ev = CG.CGEventCreateKeyboardEvent(None, 0, abajo)
            CG.CGEventKeyboardSetUnicodeString(ev, len(ch), ch)
            _post(ev)
        time.sleep(0.012)


def tecla(combo):
    partes = [p.strip().lower() for p in combo.replace(" ", "").split("+") if p.strip()]
    flags = 0
    letra = None
    for p in partes:
        if p in MODIFICADORES:
            flags |= MODIFICADORES[p]
        else:
            letra = p
    if letra is None:
        sys.exit("falta la tecla principal, p. ej. cmd+n")
    if letra not in TECLAS:
        sys.exit(f"tecla desconocida: {letra}")
    codigo = TECLAS[letra]
    for abajo in (True, False):
        ev = CG.CGEventCreateKeyboardEvent(None, codigo, abajo)
        CG.CGEventSetFlags(ev, flags)
        _post(ev)
        time.sleep(0.03)


def scroll(n, x=None, y=None):
    if x is not None:
        mover(x, y)
    for _ in range(abs(int(n))):
        _post(CG.CGEventCreateScrollWheelEvent(None, CG.kCGScrollEventUnitLine, 1, 3 if n > 0 else -3))
        time.sleep(0.02)


def main(argv):
    if not argv:
        print(__doc__)
        return
    orden, args = argv[0], argv[1:]
    if orden == "pos":
        pos()
    elif orden == "mover":
        mover(float(args[0]), float(args[1]))
    elif orden == "clic":
        clic(float(args[0]), float(args[1]), doble="--doble" in args, derecho="--derecho" in args)
    elif orden == "arrastrar":
        arrastrar(*map(float, args[:4]))
    elif orden == "escribir":
        escribir(" ".join(args))
    elif orden == "tecla":
        tecla(args[0])
    elif orden == "scroll":
        scroll(int(args[0]), *map(float, args[1:3]))
    else:
        sys.exit(f"orden desconocida: {orden}\n{__doc__}")


if __name__ == "__main__":
    main(sys.argv[1:])
