#!/usr/bin/env python3
"""Poner música en Spotify de un golpe (sin sleeps: espera solo lo justo a que cargue).

  spotify.py poner "consulta"              → lo que Spotify da como mejor resultado (canción, lista, artista, álbum)
  spotify.py poner "consulta" --cancion    → la primera canción que encaje («Contigo Lucho RK»)
  spotify.py poner "consulta" --lista      → una lista: primero las tuyas de Tu biblioteca, si no, la mejor de Spotify
  spotify.py ahora                         → qué está sonando

Si en Tu biblioteca hay una lista, artista o álbum con ese nombre, se pone esa (salvo con --cancion).
Al terminar imprime «Sonando: canción — artista». Sale con error si no lo consigue.
"""
import difflib
import re
import subprocess
import sys
import time
import urllib.parse
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from ui import (INTERACTIVOS, AXUIElementPerformAction, attr, elemento_app, kAXPositionAttribute,  # noqa: E402
                kAXPressAction, kAXSizeAttribute, kAXValueAttribute, kAXWindowsAttribute, normal, punto, recorrer,
                tamano)

TIPOS_BIBLIOTECA = r"\s+(Fijada\s+)?(Lista|Artista|Álbum|Sencillo|EP|Pódcast)\b.*$"


def osa(script):
    return subprocess.run(["osascript", "-e", script], capture_output=True, text=True).stdout.strip()


def ahora():
    r = osa('tell application "Spotify" to return (player state as text) & "|" & name of current track & "|" & artist of current track & "|" & (player position as integer)')
    partes = r.split("|")
    return partes if len(partes) == 4 else ["", "", "", "0"]


def resultados_visibles():
    els, _ = elementos()
    return tuple(e[2] for e in els if e[1] == "AXRow" and e[3] > 60)


def elementos():
    """[(el, rol, nombre, x, y)] de la ventana de Spotify."""
    app = elemento_app("Spotify")
    ventanas = attr(app, kAXWindowsAttribute) or []
    if not ventanas:
        return [], 0
    w = ventanas[0]
    alto = (tamano(attr(w, kAXSizeAttribute)) or (0, 0))[1]
    oy = (punto(attr(w, kAXPositionAttribute)) or (0, 0))[1]
    out = []
    for el, rol, nombre in recorrer(w, INTERACTIVOS | {"AXRow"}, limite=700):
        p = punto(attr(el, kAXPositionAttribute)) or (0, 0)
        out.append((el, rol, nombre, p[0], p[1] - oy))
    return out, alto


def esperar(buscador, espera=8.0):
    fin = time.time() + espera
    while time.time() < fin:
        try:
            r = buscador(*elementos())
        except Exception:
            r = None
        if r is not None:
            return r
        time.sleep(0.15)
    return None


def pulsar(el):
    if AXUIElementPerformAction(el, kAXPressAction) != 0:
        sys.exit("No he podido pulsar el botón en Spotify.")


def abrir_spotify():
    if osa('application "Spotify" is running') != "true":
        subprocess.run(["open", "-a", "Spotify"])
        if esperar(lambda els, alto: True if els else None, 15) is None:
            sys.exit("Spotify no ha terminado de abrirse.")


def de_biblioteca(consulta):
    """Botón de Tu biblioteca (barra lateral) cuyo nombre coincide con la consulta."""
    q = normal(consulta)
    q = re.sub(r"^(mi|la|el|lista|playlist|mi lista|mi playlist)\s+", "", q)
    q = re.sub(r"\s+(playlist|lista)$", "", q)
    els, _ = elementos()
    mejor, nota = None, 0.0
    for el, rol, nombre, x, y in els:
        if rol != "AXButton" or x > 80:
            continue
        titulo = re.sub(TIPOS_BIBLIOTECA, "", nombre).strip()
        n = normal(titulo)
        if not n:
            continue
        r = 1.0 if n == q else difflib.SequenceMatcher(None, n, q).ratio()
        if r > nota:
            mejor, nota = (el, titulo), r
    return mejor if nota >= 0.85 else None


def poner_biblioteca(el, titulo):
    pulsar(el)
    objetivo = normal(f"Reproducir {titulo}")
    boton = esperar(lambda els, alto: next((e[0] for e in els if e[1] == "AXButton" and normal(e[2]) == objetivo and e[3] > 80), None))
    if boton is None:
        sys.exit(f"He abierto «{titulo}» pero no encuentro su botón de reproducir.")
    pulsar(boton)


def buscar(consulta):
    previos = resultados_visibles()
    subprocess.run(["open", "spotify:search:" + urllib.parse.quote(consulta)])
    q = normal(consulta)
    # esperar a que el buscador muestre esta consulta (si no, veríamos los resultados de antes)
    ok = esperar(lambda els, alto: True if any(e[1] == "AXComboBox" and normal(str(attr(e[0], kAXValueAttribute) or "").replace("+", " ")) == q
                                                for e in els) else None, 10)
    if ok is None:
        sys.exit("Spotify no ha mostrado la búsqueda.")
    # y a que los resultados sean los nuevos (si no, pulsaríamos los de la búsqueda anterior)
    esperar(lambda els, alto: True if (r := tuple(e[2] for e in els if e[1] == "AXRow" and e[3] > 60)) and r != previos else None, 3)
    time.sleep(0.15)


def poner_mejor_resultado():
    def mejor(els, alto):
        # el botón «Reproducir» del mejor resultado es el que está más arriba (el de la barra inferior es el del reproductor)
        cands = [e for e in els if e[1] == "AXButton" and e[2] == "Reproducir" and e[4] < alto - 120]
        return min(cands, key=lambda e: e[4])[0] if cands else None
    boton = esperar(mejor)
    if boton is None:
        sys.exit("No hay resultados en Spotify para eso.")
    pulsar(boton)


def poner_cancion():
    chip = esperar(lambda els, alto: next((e[0] for e in els if e[1] == "AXLink" and e[2] == "Canciones"), None))
    if chip is None:
        sys.exit("No encuentro el filtro de canciones.")
    pulsar(chip)

    def primera(els, alto):
        for i, e in enumerate(els):
            if e[1] == "AXRow" and e[2].startswith("1 Reproducir "):
                return next((x[0] for x in els[i + 1:i + 4] if x[1] == "AXButton" and x[2].startswith("Reproducir ")), None)
        return None
    boton = esperar(primera)
    if boton is None:
        sys.exit("No hay canciones en Spotify para eso.")
    pulsar(boton)


def confirmar(antes):
    """Vale si suena otra canción, o la misma desde el principio (si pidió la que ya estaba)."""
    fin = time.time() + 2.5
    while time.time() < fin:
        estado, cancion, artista, pos = ahora()
        nueva = (cancion, artista) != (antes[1], antes[2]) or (pos.isdigit() and int(pos) <= 2 and int(antes[3] or 0) > 3)
        if estado == "playing" and nueva:
            print(f"Sonando: {cancion} — {artista}")
            return
        time.sleep(0.2)
    estado, cancion, artista, _ = ahora()
    if estado == "playing":  # era la misma canción que ya estaba puesta (pausada): ha seguido por donde iba
        print(f"Sonando: {cancion} — {artista}")
        return
    sys.exit(f"No he conseguido poner la música: Spotify está en «{estado}» con «{cancion}» de {artista}.")


def main(argv):
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__)
        return
    if argv[0] == "ahora":
        estado, cancion, artista, _ = ahora()
        print(f"{estado}: {cancion} — {artista}")
        return
    if argv[0] != "poner" or len(argv) < 2:
        sys.exit(__doc__)
    consulta = argv[1]
    tipo = "cancion" if "--cancion" in argv else "lista" if "--lista" in argv else "auto"
    abrir_spotify()
    antes = ahora()
    if tipo != "cancion":
        b = de_biblioteca(consulta)
        if b:
            poner_biblioteca(*b)
            return confirmar(antes)
    buscar(consulta)
    if tipo == "cancion":
        poner_cancion()
    else:
        poner_mejor_resultado()
    confirmar(antes)


if __name__ == "__main__":
    main(sys.argv[1:])
