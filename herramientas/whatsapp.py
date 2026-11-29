#!/usr/bin/env python3
"""WhatsApp de un golpe (app nativa del Mac), sin sleeps: espera lo justo a que cada cosa aparezca.

  whatsapp.py abrir "Contacto"                  → abre el chat (lista de chats o buscador)
  whatsapp.py leer "Contacto" [N]               → abre el chat e imprime los últimos N mensajes (10 por defecto)
  whatsapp.py mensaje "Contacto" "texto"        → abre el chat, escribe y envía; comprueba que salió
  whatsapp.py llamar "Contacto" [--video]       → llamada de voz (o videollamada)

El contacto se busca por parecido («juan pe» encuentra «Juanpe»). Si hay dos parecidos y ninguno
claro, sale con error y la lista de candidatos, sin abrir ninguno: nunca escribe en un chat dudoso.
"""
import difflib
import re
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from ui import (INTERACTIVOS, TEXTO, AXUIElementPerformAction, AXUIElementSetAttributeValue, attr,  # noqa: E402
                clic_centro, elemento_app, kAXFocusedAttribute, kAXPositionAttribute, kAXPressAction,
                kAXValueAttribute, kAXWindowsAttribute, normal, punto, recorrer, teclear, traer_al_frente)
from Quartz import CoreGraphics as CG  # noqa: E402

FIJOS = {"tu", "editar", "mas", "nuevo chat", "cerrar busqueda", "fotos", "gif", "enlaces", "videos", "documentos", "audio"}


def elementos(roles=None, limite=600):
    app = elemento_app("WhatsApp")
    ws = attr(app, kAXWindowsAttribute) or []
    if not ws:
        return []
    out = []
    for el, rol, nombre in recorrer(ws[0], roles or INTERACTIVOS, limite=limite):
        p = punto(attr(el, kAXPositionAttribute)) or (0, 0)
        out.append((el, rol, nombre, p[0], p[1]))
    return out


def esperar(fn, espera=6.0, roles=None, limite=600):
    fin = time.time() + espera
    while time.time() < fin:
        try:
            r = fn(elementos(roles, limite))
        except Exception:
            r = None
        if r:
            return r
        time.sleep(0.12)
    return None


def pulsar(el):
    if AXUIElementPerformAction(el, kAXPressAction) != 0 and not clic_centro(el):
        sys.exit("No he podido pulsar en WhatsApp.")


def tecla(codigo):
    for abajo in (True, False):
        CG.CGEventPost(CG.kCGHIDEventTap, CG.CGEventCreateKeyboardEvent(None, codigo, abajo))
        time.sleep(0.02)


def nombre_chat(n):
    n = re.sub(r"[‪‬‎‏]", "", n)
    n = re.sub(r",\s*\d+\s+mensajes? no le[ií]dos?.*$", "", n)
    n = re.sub(r",\s*etiquetas.*$", "", n)
    return n.strip()


def parecido(a, b):
    a, b = normal(a), normal(b)
    if not a or not b:
        return 0.0
    if a == b or a.replace(" ", "") == b.replace(" ", ""):
        return 1.0
    r = difflib.SequenceMatcher(None, a.replace(" ", ""), b.replace(" ", "")).ratio()
    if all(p in b.split() for p in a.split()):  # «juan» dentro de «juan el del gym»
        r = max(r, 0.86)
    return r


def elegir(candidatos, contacto):
    """Mejor chat para `contacto` entre [(el, nombre)], o sale con error si es dudoso."""
    notas = sorted(((parecido(contacto, nombre_chat(n)), n, el) for el, n in candidatos), key=lambda x: -x[0])
    if not notas or notas[0][0] < 0.75:
        return None
    if len(notas) > 1 and notas[1][0] >= notas[0][0] - 0.03 and notas[0][0] < 1.0 and nombre_chat(notas[1][1]) != nombre_chat(notas[0][1]):
        dudas = ", ".join(nombre_chat(n) for _, n, _ in notas[:3])
        sys.exit(f"DUDA: hay varios chats parecidos a «{contacto}»: {dudas}. Pregunta cuál.")
    return notas[0][2], nombre_chat(notas[0][1])


def chats_de_lista(els):
    return [(e[0], e[2]) for e in els if e[1] == "AXButton" and e[3] < 600 and e[4] > 130
            and normal(e[2]) not in FIJOS and not e[2].startswith(("Archivados", "De "))]


def abrir(contacto):
    traer_al_frente("WhatsApp")
    els = esperar(lambda els: els if any(e[2] == "Nuevo chat" for e in els) else None, 10)
    if not els:
        sys.exit("WhatsApp no ha terminado de abrirse.")
    # ¿ya está abierto ese chat? (el chat abierto sale en la lista como texto, no como botón)
    for e in elementos(TEXTO | {"AXGroup"}, 1500):
        m = re.match(r"Mensajes en el chat con (.+)$", e[2])
        if m and e[1] == "AXGroup" and parecido(contacto, nombre_chat(m.group(1))) >= 0.85:
            return nombre_chat(m.group(1))
    cerrar = next((e for e in els if e[2] == "Cerrar búsqueda"), None)
    if cerrar:
        pulsar(cerrar[0])
        els = esperar(lambda els: els if not any(e[2] == "Cerrar búsqueda" for e in els) else None, 3) or elementos()
    elegido = elegir(chats_de_lista(els), contacto)
    if not elegido:  # no está entre los chats recientes: al buscador
        buscar = next((e for e in elementos(TEXTO | INTERACTIVOS) if e[2] == "Buscar" and e[3] < 600), None)
        if not buscar:
            sys.exit("No encuentro el buscador de WhatsApp.")
        clic_centro(buscar[0])
        esperar(lambda els: any(e[2] == "Cerrar búsqueda" for e in els), 3)
        teclear(contacto)

        def resultados(els):
            i = next((k for k, e in enumerate(els) if e[2] == "Cerrar búsqueda"), None)
            if i is None:
                return None
            fin = next((k for k, e in enumerate(els) if k > i and e[2].startswith(("Archivados", "De "))), len(els))
            res = [(e[0], e[2]) for e in els[i + 1:fin] if e[1] == "AXButton" and normal(e[2]) not in FIJOS]
            return res or None
        res = esperar(resultados, 2.5)
        elegido = elegir(res or [], contacto)
        if not elegido:
            tecla(53)  # esc
            sys.exit(f"No encuentro a «{contacto}» en WhatsApp.")
    el, nombre = elegido
    pulsar(el)
    grupo = f"mensajes en el chat con {normal(nombre)}"
    ok = esperar(lambda els: any(normal(e[2]) == grupo for e in els), 5, roles=TEXTO | {"AXGroup"}, limite=1500)
    if not ok:
        sys.exit(f"He pulsado «{nombre}» pero no se ha abierto su chat.")
    return nombre


def leer(contacto, n=10):
    nombre = abrir(contacto)
    textos = [e[2] for e in elementos(TEXTO, 3000) if e[1] == "AXStaticText" and e[3] > 600]
    vistos, salida = set(), []
    for t in textos:
        if t not in vistos:
            vistos.add(t)
            salida.append(t)
    print(f"Chat con {nombre} (últimos {n}):")
    for t in salida[-n:]:
        print("  " + t)


def mensaje(contacto, texto):
    nombre = abrir(contacto)
    campo = esperar(lambda els: next((e[0] for e in els if e[2] == "Escribir mensaje"), None), 4)
    if not campo:
        sys.exit("No encuentro el campo para escribir.")
    if AXUIElementSetAttributeValue(campo, kAXFocusedAttribute, True) != 0:
        clic_centro(campo)
    time.sleep(0.1)
    teclear(texto)
    escrito = str(attr(campo, kAXValueAttribute) or "")
    if normal(texto)[:20] not in normal(escrito):
        sys.exit(f"Lo escrito no coincide ({escrito[:60]!r}); no lo envío.")
    tecla(36)  # enter
    corto = normal(texto)[:25]
    salio = esperar(lambda els: not normal(str(attr(campo, kAXValueAttribute) or "")) and
                    any(corto in normal(e[2]) for e in els if e[3] > 600), 4, roles=TEXTO, limite=3000)
    print(f"Enviado a {nombre}: «{texto}»" if salio else f"Escrito y pulsado Enter en el chat de {nombre}, pero no he podido confirmar que saliera.")


def llamar(contacto, video=False):
    nombre = abrir(contacto)
    directo = next((e for e in elementos() if e[2].startswith("Iniciar llamada con")), None)
    if directo and not video:
        pulsar(directo[0])
        print(f"Llamando a {nombre} (voz).")
        return
    boton = next((e for e in elementos() if e[2] == "Llamar" and e[3] > 600), None)
    if not boton:
        sys.exit("No encuentro el botón de llamar.")
    pulsar(boton[0])
    quiero = ("videollamada",) if video else ("llamada de voz", "voz")
    app = elemento_app("WhatsApp")

    def opcion(_):
        for el, rol, n in recorrer(app, INTERACTIVOS | {"AXMenuItem", "AXStaticText"}, limite=800):
            if any(q in normal(n) for q in quiero) and rol != "AXStaticText":
                return el
        return None
    el = esperar(opcion, 3)
    if not el:
        tecla(53)
        sys.exit("No encuentro la opción de " + ("videollamada" if video else "llamada de voz") + ".")
    pulsar(el)
    print(f"Llamando a {nombre} ({'videollamada' if video else 'voz'}).")


def main(argv):
    if len(argv) < 2 or argv[0] in ("-h", "--help"):
        print(__doc__)
        return
    orden, contacto = argv[0], argv[1]
    if orden == "abrir":
        print(f"Abierto el chat con {abrir(contacto)}.")
    elif orden == "leer":
        leer(contacto, int(argv[2]) if len(argv) > 2 and argv[2].isdigit() else 10)
    elif orden == "mensaje" and len(argv) > 2:
        mensaje(contacto, argv[2])
    elif orden == "llamar":
        llamar(contacto, video="--video" in argv)
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
