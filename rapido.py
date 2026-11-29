#!/usr/bin/env python3
"""Órdenes instantáneas: las más comunes se resuelven aquí en menos de un segundo, sin pasar por Claude.

intentar(orden) → texto para decir en voz alta si la ha resuelto, o None para mandársela a Claude.
Solo actúa cuando la orden es corta y clara («ábreme WhatsApp», «sube el volumen», «pausa la música»);
cualquier cosa compuesta («abre WhatsApp y llama a…») o dudosa va a Claude.

Prueba sin ejecutar nada:  .venv/bin/python rapido.py --seco "ábreme la calculadora"
"""
import difflib
import re
import subprocess
import sys
import unicodedata
from pathlib import Path

CARPETAS = ["/Applications", str(Path.home() / "Applications"), "/System/Applications",
            "/System/Applications/Utilities", "/System/Library/CoreServices/Applications"]
EXCLUIR = {"Siri", "Siri AI", "Apaga Jarvis", "Despierta a Jarvis"}
ALIAS = {  # cómo se dicen de palabra → nombre del .app
    "ajustes": "System Settings", "configuracion": "System Settings", "preferencias": "System Settings",
    "ajustes del sistema": "System Settings", "vs code": "Visual Studio Code", "vscode": "Visual Studio Code",
    "versus code": "Visual Studio Code", "visual studio": "Visual Studio Code", "visual": "Visual Studio Code",
    "code": "Visual Studio Code", "chrome": "Google Chrome", "google": "Google Chrome", "navegador": "Safari",
    "correo": "Mail", "el correo": "Mail", "guasap": "WhatsApp", "wasap": "WhatsApp", "whatsapp": "WhatsApp",
    "musica": "Music", "apple music": "Music", "mensajes": "Messages", "notas": "Notes", "fotos": "Photos",
    "calendario": "Calendar", "recordatorios": "Reminders", "terminal": "Terminal", "consola": "Terminal",
    "finder": "Finder", "archivos": "Finder", "monitor de actividad": "Activity Monitor", "tiempo": "Weather",
    "el tiempo": "Weather", "reloj": "Clock", "mapas": "Maps", "contactos": "Contacts", "vista previa": "Preview",
    "atajos": "Shortcuts", "podcasts": "Podcasts", "spotify": "Spotify", "instagram": "Instagram",
}
_apps = None


def normal(t):
    t = unicodedata.normalize("NFD", t.lower())
    t = "".join(c for c in t if unicodedata.category(c) != "Mn")
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9ñ ]", " ", t)).strip()


def apps():
    """{nombre normalizado: (ruta, nombre para decir)} con los nombres en inglés y en español."""
    global _apps
    if _apps is not None:
        return _apps
    rutas = []
    for c in CARPETAS:
        p = Path(c)
        if p.is_dir():
            rutas += [x for x in p.glob("*.app") if x.stem not in EXCLUIR]
    rutas.append(Path("/System/Library/CoreServices/Finder.app"))
    _apps = {}
    try:
        salida = subprocess.run(["mdls", "-name", "kMDItemDisplayName", "-raw", *map(str, rutas)],
                                capture_output=True, text=True, timeout=10).stdout.split("\0")
    except Exception:
        salida = []
    for i, r in enumerate(rutas):
        local = salida[i].removesuffix(".app") if i < len(salida) and salida[i] not in ("", "(null)") else r.stem
        for nombre in (r.stem, local):
            _apps.setdefault(normal(nombre), (str(r), local))
    return _apps


def buscar_app(dicho):
    x = normal(dicho)
    x = re.sub(r"^(la|el|los|las|una|un|mi)\s+", "", x)
    x = re.sub(r"^(app|aplicacion|aplicaciones|programa)\s+(de\s+)?", "", x)
    x = re.sub(r"\s+(por favor|porfa|ya|ahora|jarvis)$", "", x).strip()
    if not x or len(x.split()) > 4:
        return None
    a = apps()
    if x in ALIAS:
        objetivo = normal(ALIAS[x])
        if objetivo in a:
            return a[objetivo]
    if x in a:
        return a[x]
    sin_espacios = {k.replace(" ", ""): v for k, v in a.items()}
    if x.replace(" ", "") in sin_espacios:
        return sin_espacios[x.replace(" ", "")]
    parecido = difflib.get_close_matches(x, list(a), n=1, cutoff=0.82)
    return a[parecido[0]] if parecido else None


def sh(*cmd):
    return subprocess.run(cmd, capture_output=True, text=True, timeout=10)


def osa(script):
    return sh("osascript", "-e", script).stdout.strip()


def reproductor():
    """Spotify si está abierto; si no, Música si está abierta."""
    for app in ("Spotify", "Music"):
        if osa(f'application "{app}" is running') == "true":
            return app
    return None


# ---------- reglas ----------
VERBO_ABRIR = r"(abre|abreme|abrir|abrirme|lanza|lanzame|arranca|arrancame|inicia|ejecuta|a verme|abre me)"
VERBO_CERRAR = r"(cierra|cierrame|cerrar|cierre|sal de|quita|mata)"


HERRAMIENTAS = Path(__file__).resolve().parent / "herramientas"
PY = str(Path(__file__).resolve().parent / ".venv/bin/python")
NO_SPOTIFY = {"ultima", "ultimo", "nueva", "nuevo", "reciente", "volumen", "alarma", "temporizador", "recordatorio",
              "video", "youtube", "pelicula", "serie", "netflix", "musica", "cancion", "lista", "playlist"}


def herramienta(nombre, *args, timeout=25):
    r = subprocess.run([PY, str(HERRAMIENTAS / nombre), *args], capture_output=True, text=True, timeout=timeout)
    return r.returncode == 0, (r.stdout or r.stderr).strip()


def spotify(o, seco):
    """«pon Christmas hits en Spotify», «ponme la canción Contigo de Lucho RK», «reproduce Bad Bunny»…"""
    o = re.sub(r"^(abre|abreme|abrir)( la app de| la aplicacion de)? spotify y ", "", o)
    if " y " in f" {o} ":
        return None
    m = re.fullmatch(r"(pon|ponme|pon me|pone|reproduce|reproduceme|reproducir|play|quiero escuchar|escuchar|dale a)\s+(?P<q>.+?)(\s+((en|de|por|desde)\s+)?spotify)?", o)
    if not m:
        return None
    q, verbo = m.group("q"), m.group(1)
    tipo = "auto"
    m2 = re.match(r"(la cancion|el tema|la playlist|mi playlist|la lista|mi lista|el disco|el album|musica de|algo de|canciones de|un poco de)( de)?\s+(.+)$", q)
    if m2:
        tipo = "cancion" if m2.group(1) in ("la cancion", "el tema") else "lista" if "lista" in m2.group(1) or "playlist" in m2.group(1) else "auto"
        q = m2.group(3)
    elif "spotify" not in o and verbo in ("pon", "ponme", "pon me", "pone"):
        return None  # «pon una alarma», «ponme YouTube»…: que lo decida Claude
    if not q or set(q.split()) & NO_SPOTIFY or len(q.split()) > 8:
        return None
    if seco:
        return f"[spotify {tipo}] {q}"
    ok, _ = herramienta("spotify.py", "poner", q, *(["--cancion"] if tipo == "cancion" else ["--lista"] if tipo == "lista" else []))
    return "" if ok else None  # la música ya contesta; si falla, Claude lo intenta


def whatsapp(orden, seco):
    """«manda un mensaje a Juan diciéndole hola», «llama a Ana», «videollamada a Pepe»."""
    t = orden.strip().lstrip("¿¡ ")
    t = re.sub(r"^(oye |hey |eh )?jarvis[,.]?\s*", "", t, flags=re.I)
    m = re.match(r"(?:env[ií](?:[aeé]|ale|ele)(?:le)?|m[aá]nda(?:le)?|escr[ií]be(?:le)?)\s+(?:un\s+)?(?:mensaje|whatsapp|wasap|guasap)\s+"
                 r"(?:por\s+whatsapp\s+)?a\s+(?P<c>.+?)\s*(?:por\s+whatsapp)?\s*[,:]?\s+"
                 r"(?:dici[eé]ndo(?:le)?|que\s+diga|que\s+ponga|que|con\s+el\s+texto|poniendo)\s*[,:]?\s+(?P<t>.+)$", t, re.I)
    if m:
        contacto, texto = m.group("c").strip(" ,"), m.group("t").strip().strip("«»\"'")
        if len(contacto.split()) > 4 or re.search(r"\d", contacto) or not texto:
            return None
        if seco:
            return f"[whatsapp mensaje] {contacto} ← {texto}"
        ok, out = herramienta("whatsapp.py", "mensaje", contacto, texto)
        if ok and out.startswith("Enviado a "):
            return out.split(":")[0] + "."
        return None
    m = re.match(r"(?:(?:haz(?:le)?|inicia|lanza|ponle)\s+(?:una\s+)?videollamada\s+(?:a|con)|videoll[aá]ma(?:le)?\s+a)\s+(?P<c>.+?)(?:\s+por\s+whatsapp)?[.!]*$", t, re.I)
    video = bool(m)
    if not m:
        m = re.match(r"(?:ll[aá]ma(?:le)?|haz(?:le)?\s+una\s+llamada)\s+a\s+(?P<c>.+?)(?:\s+por\s+whatsapp)?[.!]*$", t, re.I)
    if m:
        contacto = m.group("c").strip(" ,")
        if len(contacto.split()) > 4 or re.search(r"\d|[uú]ltim|siri|jarvis", contacto, re.I):
            return None
        if seco:
            return f"[whatsapp {'video' if video else 'voz'}] {contacto}"
        ok, out = herramienta("whatsapp.py", "llamar", contacto, *(["--video"] if video else []))
        if ok and out.startswith("Llamando a "):
            return re.sub(r"\s*\(.*\)", "", out)
        return None
    return None


def intentar(orden, seco=False):
    for f in (lambda: whatsapp(orden, seco), lambda: spotify(normal_orden(orden), seco)):
        r = f()
        if r is not None:
            return r
    return intentar_simple(orden, seco)


def normal_orden(orden):
    o = normal(orden)
    o = re.sub(r"^(oye |hey |ey |eh )?jarvis\s*", "", o)
    o = re.sub(r"^(puedes|podrias|me puedes|quiero que|por favor)\s+", "", o)
    return re.sub(r"\s+(por favor|porfa)$", "", o)


def intentar_simple(orden, seco=False):
    o = normal(orden)
    o = re.sub(r"^(oye |hey |ey |eh )?jarvis\s*", "", o)
    o = re.sub(r"^(puedes|podrias|me puedes|quiero que|por favor)\s+", "", o)
    o = re.sub(r"\s+(por favor|porfa)$", "", o)
    if not o or " y " in f" {o} " or len(o.split()) > 9:
        return None
    hacer = (lambda f: None) if seco else (lambda f: f())

    # Conversación nueva de Claude Code en VS Code
    if re.fullmatch(rf"({VERBO_ABRIR}|crea|creame|nueva|pon|ponme)?\s*(una )?(nueva )?conversacion( nueva)? (en|de) (el )?(vs ?code|versus code|visual( studio)?( code)?|claude( code)?)", o):
        hacer(lambda: sh("open", "vscode://anthropic.claude-code/open"))
        return "Hecho, conversación nueva en VS Code."

    # Volumen
    m = re.fullmatch(r"(pon|ponme|deja|sube|baja)?\s*(el )?volumen (al?|en) (\d{1,3})( por ciento|%)?", o)
    if m:
        n = max(0, min(100, int(m.group(4))))
        hacer(lambda: osa(f"set volume output volume {n} without output muted"))
        return f"Volumen al {n}."
    if re.fullmatch(r"(sube|subeme|sube me) (el |un poco el |mas el )?volumen( un poco| mas)?|mas volumen|mas alto", o):
        hacer(lambda: osa("set volume output volume ((output volume of (get volume settings)) + 15) without output muted"))
        return "Subido."
    if re.fullmatch(r"(baja|bajame|baja me) (el |un poco el )?volumen( un poco)?|menos volumen|mas bajo", o):
        hacer(lambda: osa("set volume output volume ((output volume of (get volume settings)) - 15)"))
        return "Bajado."
    if re.fullmatch(r"(silencia|silencio|mutea|quita el sonido|sin sonido|mute)( el (sonido|ordenador|mac))?", o):
        hacer(lambda: osa("set volume with output muted"))
        return ""  # silenciado: ni siquiera habla
    if re.fullmatch(r"(quita el silencio|desmutea|activa el sonido|pon el sonido|vuelve a poner el sonido)", o):
        hacer(lambda: osa("set volume without output muted"))
        return "Sonido activado."

    # Música (Spotify o Música, el que esté abierto)
    acciones = {
        "pausa": r"(pausa|pausala|pausa la (musica|cancion)|para la (musica|cancion)|deten la musica|quita la musica|stop musica)",
        "play": r"(reanuda|continua|sigue|dale al play|play|vuelve a poner)( la musica| la cancion)?|pon la musica",
        "siguiente": r"(siguiente|la siguiente|pasa|salta|cambia)( de)?( la)?( cancion| tema)?|(siguiente|otra) cancion",
        "anterior": r"(anterior|la anterior|vuelve atras|cancion anterior|pon la anterior)( cancion)?",
    }
    for accion, patron in acciones.items():
        if re.fullmatch(patron, o):
            app = "Spotify" if seco else reproductor()
            if not app:
                return None  # no hay reproductor abierto: que decida Claude
            orden_as = {"pausa": "pause", "play": "play", "siguiente": "next track", "anterior": "previous track"}[accion]
            hacer(lambda: osa(f'tell application "{app}" to {orden_as}'))
            return ""  # la música ya responde por sí sola

    # Abrir y cerrar apps
    m = re.fullmatch(rf"{VERBO_ABRIR}\s*(me )?(.+)", o)
    if m:
        app = buscar_app(m.group(m.lastindex))
        if app:
            ruta, nombre = app
            hacer(lambda: sh("open", ruta))
            return f"Abro {nombre}."
        return None
    m = re.fullmatch(rf"{VERBO_CERRAR}\s*(me )?(.+)", o)
    if m:
        app = buscar_app(m.group(m.lastindex))
        if app:
            ruta, nombre = app
            hacer(lambda: osa(f'tell application "{ruta}" to quit'))
            return f"Cierro {nombre}."
    return None


if __name__ == "__main__":
    seco = "--seco" in sys.argv
    args = [a for a in sys.argv[1:] if a != "--seco"]
    for frase in args:
        print(f"{frase!r} → {intentar(frase, seco=seco)!r}")
