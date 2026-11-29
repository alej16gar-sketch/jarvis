#!/usr/bin/env python3
"""Recoge los nombres que Whisper debe reconocer al oír a Jarvis: tus chats de WhatsApp y Tu biblioteca de Spotify.
Los guarda en state/vocabulario-auto.txt (sin abrir ninguna app: solo mira las que ya están abiertas).
Los nombres que quieras añadir a mano van en ~/jarvis/vocabulario.txt.

  vocabulario.py          → actualiza y muestra cuántos nombres ha encontrado
"""
import re
import subprocess
import sys
from pathlib import Path

AQUI = Path(__file__).resolve().parent
sys.path.insert(0, str(AQUI))
SALIDA = AQUI.parent / "state" / "vocabulario-auto.txt"


def abierta(app):
    return subprocess.run(["pgrep", "-xq", app]).returncode == 0


def de_whatsapp():
    if not abierta("WhatsApp"):
        return []
    import whatsapp
    return [whatsapp.nombre_chat(n) for _, n in whatsapp.chats_de_lista(whatsapp.elementos())]


def de_spotify():
    if not abierta("Spotify"):
        return []
    import spotify
    els, _ = spotify.elementos()
    return [re.sub(spotify.TIPOS_BIBLIOTECA, "", e[2]).strip() for e in els if e[1] == "AXButton" and e[3] <= 80]


def main():
    viejos = SALIDA.read_text().splitlines() if SALIDA.exists() else []
    nuevos = []
    for fuente in (de_whatsapp, de_spotify):
        try:
            nuevos += fuente()
        except Exception as e:
            print(f"{fuente.__name__}: {e!r}", file=sys.stderr)
    nombres, vistos = [], set()
    for n in nuevos + viejos:  # los recientes primero; se conservan los de antes (por si la app estaba cerrada)
        n = re.sub(r"[^\w\s'&.-]", "", n).strip()  # fuera emojis
        if 2 <= len(n) <= 40 and not re.search(r"\d{4,}|^\+|^Tu biblioteca|^Crear|^Buscar|^Ahora no$|^Enviar$|^Cancelar$|^Aceptar$|^Archivados", n) and n.lower() not in vistos:
            vistos.add(n.lower())
            nombres.append(n)
    SALIDA.parent.mkdir(exist_ok=True)
    SALIDA.write_text("\n".join(nombres[:80]) + "\n")
    print(f"{len(nombres[:80])} nombres en {SALIDA}")


if __name__ == "__main__":
    main()
