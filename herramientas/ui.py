#!/usr/bin/env python3
"""Ver y manejar la interfaz de cualquier app por accesibilidad (sin necesidad de capturar la pantalla).

  ui.py apps                              → apps abiertas con ventanas
  ui.py arbol [App]                       → botones, campos, pestañas, enlaces… de la ventana activa de la app (por defecto la app en primer plano),
                                            con número, nombre, valor y posición en puntos (sirven para raton.py)
  ui.py leer [App]                        → todo el texto visible de la ventana (mensajes, listas, contenido)
  ui.py pulsar "Nombre" [App]             → pulsa el elemento cuyo nombre contiene ese texto (o "#12", el número que dio `arbol`)
  ui.py escribir "texto" [--en "Campo"] [App]  → escribe en el campo indicado (o en el que tiene el foco)
  ui.py menu "Archivo > Nuevo" [App]      → ejecuta una opción de la barra de menús
  ui.py foco "Nombre" [App]               → da el foco a un elemento
  ui.py esperar "Texto" [App]             → espera a que aparezca un elemento o texto (p. ej. tras abrir algo)

pulsar, escribir, foco y esperar ESPERAN solos hasta 6 s a que el elemento aparezca (cambia con --espera N):
no hace falta poner `sleep` antes. Encadena: `open -a Spotify && ui.py pulsar "Buscar" Spotify`.

El nombre de la app es el que aparece en el Dock (WhatsApp, Safari, "Google Chrome", Spotify…). Necesita el permiso de
Accesibilidad para python. Si una app sale sin elementos, está pensada para ratón: usa pantalla.py + raton.py.
"""
import re
import subprocess
import sys
import time
import unicodedata

from ApplicationServices import (
    AXUIElementCopyAttributeValue, AXUIElementCreateApplication, AXUIElementPerformAction, AXUIElementSetAttributeValue,
    AXValueGetValue, kAXChildrenAttribute, kAXDescriptionAttribute, kAXFocusedUIElementAttribute, kAXFocusedWindowAttribute,
    kAXMenuBarAttribute, kAXPositionAttribute, kAXPressAction, kAXRoleAttribute, kAXSizeAttribute, kAXTitleAttribute,
    kAXValueAttribute, kAXWindowsAttribute, kAXValueCGPointType, kAXValueCGSizeType, kAXFocusedAttribute, kAXHelpAttribute,
    kAXRoleDescriptionAttribute, kAXSubroleAttribute, kAXEnabledAttribute,
)
from Quartz import CoreGraphics as CG

INTERACTIVOS = {"AXButton", "AXTextField", "AXTextArea", "AXComboBox", "AXLink", "AXMenuButton", "AXPopUpButton", "AXCheckBox",
                "AXRadioButton", "AXTab", "AXSlider", "AXIncrementor", "AXDisclosureTriangle", "AXMenuItem", "AXCell", "AXRow",
                "AXSearchField", "AXImage", "AXToolbar"}
TEXTO = {"AXStaticText", "AXTextField", "AXTextArea", "AXHeading", "AXLink", "AXButton", "AXCell", "AXRow", "AXMenuItem"}


# ---------- utilidades ----------
def attr(el, nombre):
    err, v = AXUIElementCopyAttributeValue(el, nombre, None)
    return v if err == 0 else None


def limpio(s):
    if s is None:
        return ""
    s = str(s).replace("‎", "").replace("‏", "").strip()
    return s


def normal(s):
    s = unicodedata.normalize("NFD", limpio(s).lower())
    return "".join(c for c in s if unicodedata.category(c) != "Mn")


def punto(v):
    if v is None:
        return None
    ok, p = AXValueGetValue(v, kAXValueCGPointType, None)
    return (int(p.x), int(p.y)) if ok else None


def tamano(v):
    if v is None:
        return None
    ok, s = AXValueGetValue(v, kAXValueCGSizeType, None)
    return (int(s.width), int(s.height)) if ok else None


def nombre_de(el):
    for a in (kAXTitleAttribute, kAXDescriptionAttribute, kAXHelpAttribute):
        n = limpio(attr(el, a))
        if n:
            return n
    v = attr(el, kAXValueAttribute)
    if isinstance(v, str) and v.strip():
        return limpio(v)
    return ""


def pid_de(app=None):
    if app:
        for intento in (["pgrep", "-x", app], ["pgrep", "-i", "-x", app], ["pgrep", "-i", "-f", f"/{app}.app/Contents/MacOS/"]):
            out = subprocess.run(intento, capture_output=True, text=True).stdout.split()
            if out:
                return int(out[0])
        sys.exit(f"No encuentro la app «{app}» abierta. Ábrela con: open -a \"{app}\"")
    asn = subprocess.run(["lsappinfo", "front"], capture_output=True, text=True).stdout.strip()
    info = subprocess.run(["lsappinfo", "info", "-only", "pid", asn], capture_output=True, text=True).stdout
    m = re.search(r"pid\s*=\s*(\d+)", info)
    return int(m.group(1)) if m else 0


def elemento_app(app=None):
    pid = pid_de(app)
    el = AXUIElementCreateApplication(pid)
    # Apps Electron/Chromium (Chrome, VS Code, Spotify, Slack, Discord…) solo exponen su árbol si se les pide
    AXUIElementSetAttributeValue(el, "AXEnhancedUserInterface", True)
    AXUIElementSetAttributeValue(el, "AXManualAccessibility", True)
    return el


def ventana_activa(app_el):
    w = attr(app_el, kAXFocusedWindowAttribute)
    if w is None:
        ws = attr(app_el, kAXWindowsAttribute) or []
        w = ws[0] if ws else None
    if w is None:
        sys.exit("La app no tiene ninguna ventana abierta.")
    return w


def recorrer(el, roles, prof=0, acumulado=None, limite=400):
    if acumulado is None:
        acumulado = []
    if len(acumulado) >= limite or prof > 40:
        return acumulado
    role = attr(el, kAXRoleAttribute)
    nombre = nombre_de(el)
    if role in roles and nombre:
        acumulado.append((el, role, nombre))
    for hijo in attr(el, kAXChildrenAttribute) or []:
        recorrer(hijo, roles, prof + 1, acumulado, limite)
    return acumulado


def describir(el, role, nombre, i=None):
    pos, tam = punto(attr(el, kAXPositionAttribute)), tamano(attr(el, kAXSizeAttribute))
    centro = f"centro={pos[0] + tam[0] // 2},{pos[1] + tam[1] // 2}" if pos and tam else "sin posición"
    val = attr(el, kAXValueAttribute)
    val = f" valor={limpio(val)[:60]!r}" if isinstance(val, str) and limpio(val) and limpio(val) != nombre else ""
    num = f"{i:>3}. " if i is not None else ""
    return f"{num}{role[2:]:<12} {nombre[:70]!r}{val}  [{centro}]"


def buscar(elementos, consulta):
    if consulta.startswith("#") and consulta[1:].isdigit() and 1 <= int(consulta[1:]) <= len(elementos):
        return elementos[int(consulta[1:]) - 1]
    q = normal(consulta)
    exactos = [e for e in elementos if normal(e[2]) == q]
    if exactos:
        return exactos[0]
    parciales = [e for e in elementos if q in normal(e[2])]
    if not parciales:
        sys.exit(f"No hay ningún elemento llamado «{consulta}». Mira la lista con: ui.py arbol")
    # preferir botones y el nombre más corto (más específico)
    parciales.sort(key=lambda e: (e[1] not in ("AXButton", "AXMenuItem", "AXTab", "AXLink"), len(e[2])))
    return parciales[0]


ESPERA_S = 6.0  # cuánto espera pulsar/escribir/foco/esperar a que aparezca el elemento (--espera N)


def buscar_esperando(app, consulta, roles=None, espera=None):
    """Como buscar(), pero si el elemento aún no está (la app está cargando) lo reintenta hasta `espera` segundos.
    Así no hacen falta `sleep` fijos: en cuanto aparece, se pulsa."""
    roles = roles or INTERACTIVOS
    fin = time.time() + (ESPERA_S if espera is None else espera)
    ultimo = None
    while True:
        try:
            w = ventana_activa(elemento_app(app))
            return buscar(recorrer(w, roles, limite=400 if roles is INTERACTIVOS else 1500), consulta)
        except SystemExit as e:
            ultimo = e
        if time.time() >= fin:
            raise ultimo
        time.sleep(0.2)


def clic_centro(el):
    pos, tam = punto(attr(el, kAXPositionAttribute)), tamano(attr(el, kAXSizeAttribute))
    if not pos or not tam:
        return False
    x, y = pos[0] + tam[0] / 2, pos[1] + tam[1] / 2
    CG.CGEventPost(CG.kCGHIDEventTap, CG.CGEventCreateMouseEvent(None, CG.kCGEventMouseMoved, (x, y), CG.kCGMouseButtonLeft))
    time.sleep(0.05)
    for tipo in (CG.kCGEventLeftMouseDown, CG.kCGEventLeftMouseUp):
        CG.CGEventPost(CG.kCGHIDEventTap, CG.CGEventCreateMouseEvent(None, tipo, (x, y), CG.kCGMouseButtonLeft))
        time.sleep(0.03)
    return True


def teclear(texto):
    for ch in texto:
        for abajo in (True, False):
            ev = CG.CGEventCreateKeyboardEvent(None, 0, abajo)
            CG.CGEventKeyboardSetUnicodeString(ev, len(ch), ch)
            CG.CGEventPost(CG.kCGHIDEventTap, ev)
        time.sleep(0.012)


def app_delante():
    asn = subprocess.run(["lsappinfo", "front"], capture_output=True, text=True).stdout.strip()
    info = subprocess.run(["lsappinfo", "info", "-only", "name", asn], capture_output=True, text=True).stdout
    return info.split('"')[-2] if '"' in info else ""


def traer_al_frente(app):
    """Abre o trae al frente la app y ESPERA a que esté realmente en primer plano (hasta 6 s)."""
    if not app:
        return
    subprocess.run(["open", "-a", app])
    for _ in range(30):
        try:
            if pid_de(app) == pid_de(None):  # comparar por PID: el nombre en pantalla puede estar traducido (Calculator → Calculadora)
                time.sleep(0.3)
                return
        except SystemExit:
            pass
        time.sleep(0.2)
    sys.exit(f"No he conseguido poner «{app}» en primer plano (delante está {app_delante()!r}). No escribo nada para no teclear en la app equivocada.")


# ---------- órdenes ----------
def cmd_apps():
    out = subprocess.run(["osascript", "-e", 'tell application "System Events" to get name of every process whose background only is false'],
                         capture_output=True, text=True).stdout
    for n in sorted(out.strip().split(", ")):
        print(n)


def cmd_arbol(app):
    w = ventana_activa(elemento_app(app))
    print(f"Ventana: {limpio(attr(w, kAXTitleAttribute))!r}")
    for i, (el, role, nombre) in enumerate(recorrer(w, INTERACTIVOS), 1):
        print(describir(el, role, nombre, i))


def cmd_leer(app):
    w = ventana_activa(elemento_app(app))
    vistos = set()
    for el, role, nombre in recorrer(w, TEXTO, limite=1500):
        val = attr(el, kAXValueAttribute)
        linea = nombre if not (isinstance(val, str) and limpio(val) and limpio(val) != nombre) else f"{nombre}: {limpio(val)}"
        if linea not in vistos:
            vistos.add(linea)
            print(linea)


def cmd_esperar(consulta, app):
    el, role, nombre = buscar_esperando(app, consulta, roles=INTERACTIVOS | TEXTO)
    print(f"Ya está: {describir(el, role, nombre)}")


def cmd_pulsar(consulta, app):
    traer_al_frente(app)
    el, role, nombre = buscar_esperando(app, consulta)
    err = AXUIElementPerformAction(el, kAXPressAction)
    como = "AXPress"
    if err != 0:
        como = "clic en su centro" if clic_centro(el) else None
    if como is None:
        sys.exit(f"Encontré {role[2:]} {nombre!r} pero no he podido pulsarlo.")
    print(f"Pulsado {role[2:]} {nombre!r} ({como}).")


def cmd_foco(consulta, app):
    traer_al_frente(app)
    el, role, nombre = buscar_esperando(app, consulta)
    if AXUIElementSetAttributeValue(el, kAXFocusedAttribute, True) != 0:
        clic_centro(el)
    print(f"Foco en {role[2:]} {nombre!r}.")


def cmd_escribir(texto, campo, app):
    traer_al_frente(app)
    app_el = elemento_app(app)
    if campo:
        el, role, nombre = buscar_esperando(app, campo)
        if AXUIElementSetAttributeValue(el, kAXFocusedAttribute, True) != 0:
            clic_centro(el)
        time.sleep(0.2)
    teclear(texto)
    print(f"Escrito {len(texto)} caracteres" + (f" en {nombre!r}." if campo else " en el campo con el foco."))


def cmd_menu(ruta, app):
    traer_al_frente(app)
    app_el = elemento_app(app)
    nodo = attr(app_el, kAXMenuBarAttribute)
    if nodo is None:
        sys.exit("La app no expone barra de menús.")
    for parte in [p.strip() for p in ruta.split(">")]:
        hijos = []
        for h in attr(nodo, kAXChildrenAttribute) or []:
            hijos.append(h)
            hijos.extend(attr(h, kAXChildrenAttribute) or [])  # los AXMenu intermedios
        candidatos = [(h, attr(h, kAXRoleAttribute) or "", nombre_de(h)) for h in hijos if nombre_de(h)]
        nodo = buscar(candidatos, parte)[0]
        AXUIElementPerformAction(nodo, kAXPressAction)
        time.sleep(0.15)
    print(f"Menú ejecutado: {ruta}")


def main(argv):
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__)
        return
    global ESPERA_S
    orden, resto = argv[0], argv[1:]
    app = None
    if "--espera" in resto:
        i = resto.index("--espera")
        ESPERA_S = float(resto[i + 1])
        resto = resto[:i] + resto[i + 2:]
    if "--en" in resto:
        i = resto.index("--en")
        campo = resto[i + 1]
        resto = resto[:i] + resto[i + 2:]
    else:
        campo = None
    if orden == "apps":
        cmd_apps()
    elif orden == "arbol":
        cmd_arbol(resto[0] if resto else None)
    elif orden == "leer":
        cmd_leer(resto[0] if resto else None)
    elif orden == "pulsar":
        cmd_pulsar(resto[0], resto[1] if len(resto) > 1 else None)
    elif orden == "esperar":
        cmd_esperar(resto[0], resto[1] if len(resto) > 1 else None)
    elif orden == "foco":
        cmd_foco(resto[0], resto[1] if len(resto) > 1 else None)
    elif orden == "escribir":
        cmd_escribir(resto[0], campo, resto[1] if len(resto) > 1 else None)
    elif orden == "menu":
        cmd_menu(resto[0], resto[1] if len(resto) > 1 else None)
    else:
        sys.exit(f"Orden desconocida: {orden}\n{__doc__}")


if __name__ == "__main__":
    main(sys.argv[1:])
