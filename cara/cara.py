#!/usr/bin/env python3
"""Cara de Jarvis: ventana flotante transparente con el orbe animado (orbe.html).

Recibe estados de Jarvis por UDP en 127.0.0.1:47811 (JSON: {"e": "escuchando" | "nivel" | "pensando" | "hablando" |
"fin_habla" | "reposo" | "ocultar", ...}) y avisa a Jarvis de los clics en 127.0.0.1:47812.

  cara.py [PID_DE_JARVIS]   → se cierra sola si ese proceso muere
  cara.py --demo            → ventana de prueba que recorre los estados
"""
import json
import os
import socket
import sys
import threading
import time
from pathlib import Path

import AppKit
import objc
import WebKit
from Foundation import NSURL, NSMakeRect, NSObject
from PyObjCTools import AppHelper

AQUI = Path(__file__).resolve().parent
ESTADO = AQUI.parent / "state"
POSICION = ESTADO / "cara.json"
PUERTO_CARA = 47811
PUERTO_JARVIS = 47812
LADO = 220            # tamaño de la ventana en puntos
MARGEN = 28
SIEMPRE = os.environ.get("JARVIS_CARA_SIEMPRE") == "1"   # visible (tenue) también en reposo


class Mensajes(NSObject, protocols=[objc.protocolNamed("WKScriptMessageHandler")]):
    """Recibe clics y arrastres desde la página."""

    def initWithCara_(self, cara):
        self = objc.super(Mensajes, self).init()
        self.cara = cara
        return self

    def userContentController_didReceiveScriptMessage_(self, ctrl, mensaje):
        try:
            datos = json.loads(str(mensaje.body()))
        except Exception:
            return
        self.cara.raton(datos.get("t"))


class Cara:
    def __init__(self, pid_jarvis=None, demo=False):
        self.pid_jarvis = pid_jarvis
        self.demo = demo
        self.generacion = 0
        self.visible = False
        self.arrastre = None
        self.sock_salida = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)

        app = AppKit.NSApplication.sharedApplication()
        app.setActivationPolicy_(AppKit.NSApplicationActivationPolicyAccessory)  # sin icono en el Dock

        estilo = AppKit.NSWindowStyleMaskBorderless | AppKit.NSWindowStyleMaskNonactivatingPanel
        self.ventana = AppKit.NSPanel.alloc().initWithContentRect_styleMask_backing_defer_(
            NSMakeRect(0, 0, LADO, LADO), estilo, AppKit.NSBackingStoreBuffered, False)
        v = self.ventana
        v.setOpaque_(False)
        v.setBackgroundColor_(AppKit.NSColor.clearColor())
        v.setHasShadow_(False)
        v.setLevel_(AppKit.NSStatusWindowLevel)
        v.setHidesOnDeactivate_(False)
        v.setBecomesKeyOnlyIfNeeded_(True)
        v.setCollectionBehavior_(AppKit.NSWindowCollectionBehaviorCanJoinAllSpaces
                                 | AppKit.NSWindowCollectionBehaviorStationary
                                 | AppKit.NSWindowCollectionBehaviorFullScreenAuxiliary
                                 | AppKit.NSWindowCollectionBehaviorIgnoresCycle)
        self.colocar()

        config = WebKit.WKWebViewConfiguration.alloc().init()
        self.mensajes = Mensajes.alloc().initWithCara_(self)
        config.userContentController().addScriptMessageHandler_name_(self.mensajes, "cara")
        self.web = WebKit.WKWebView.alloc().initWithFrame_configuration_(NSMakeRect(0, 0, LADO, LADO), config)
        self.web.setValue_forKey_(False, "drawsBackground")
        self.web.setAutoresizingMask_(AppKit.NSViewWidthSizable | AppKit.NSViewHeightSizable)
        url = NSURL.fileURLWithPath_(str(AQUI / "orbe.html"))
        if demo:
            url = NSURL.URLWithString_(url.absoluteString() + "?demo")
        self.web.loadFileURL_allowingReadAccessToURL_(url, NSURL.fileURLWithPath_(str(AQUI)))
        v.setContentView_(self.web)

        if demo or SIEMPRE:
            self.mostrar()
        else:
            v.setIgnoresMouseEvents_(True)

        threading.Thread(target=self.escuchar, daemon=True).start()
        if pid_jarvis:
            threading.Thread(target=self.vigilar_padre, daemon=True).start()

    # ---------- ventana ----------
    def colocar(self):
        pantalla = AppKit.NSScreen.mainScreen().visibleFrame()
        x = pantalla.origin.x + pantalla.size.width - LADO - MARGEN
        y = pantalla.origin.y + MARGEN
        try:
            p = json.loads(POSICION.read_text())
            x, y = p["x"], p["y"]
        except Exception:
            pass
        self.ventana.setFrameOrigin_((x, y))

    def mostrar(self):
        self.generacion += 1
        if not self.visible:
            self.visible = True
            self.ventana.setIgnoresMouseEvents_(False)
            self.ventana.orderFrontRegardless()

    def ocultar_luego(self, segundos):
        self.generacion += 1
        gen = self.generacion

        def quitar():
            if gen == self.generacion and self.visible:
                self.visible = False
                self.ventana.setIgnoresMouseEvents_(True)
                self.ventana.orderOut_(None)
        AppHelper.callLater(segundos, quitar)

    def js(self, datos):
        self.web.evaluateJavaScript_completionHandler_(f"window.jarvis({json.dumps(datos)})", None)

    def aplicar(self, datos):
        e = datos.get("e")
        if e in ("escuchando", "pensando", "hablando"):
            self.mostrar()
        elif e == "fin_habla" and datos.get("siguiente", "reposo") == "reposo" and not SIEMPRE:
            self.ocultar_luego(0.9)
        elif e in ("reposo", "ocultar"):
            if SIEMPRE and e == "reposo":
                datos = dict(datos, visible=True)
            else:
                self.ocultar_luego(0.9 if e == "reposo" else 0.5)
        self.js(datos)

    # ---------- ratón ----------
    def raton(self, tipo):
        donde = AppKit.NSEvent.mouseLocation()
        if tipo == "down":
            o = self.ventana.frame().origin
            self.arrastre = (donde.x, donde.y, o.x, o.y)
        elif tipo == "move" and self.arrastre:
            mx, my, ox, oy = self.arrastre
            self.ventana.setFrameOrigin_((ox + donde.x - mx, oy + donde.y - my))
        elif tipo == "drop":
            o = self.ventana.frame().origin
            ESTADO.mkdir(exist_ok=True)
            POSICION.write_text(json.dumps({"x": o.x, "y": o.y}))
            self.arrastre = None
        elif tipo == "clic":
            self.arrastre = None
            self.sock_salida.sendto(b'{"t":"clic"}', ("127.0.0.1", PUERTO_JARVIS))

    # ---------- hilos ----------
    def escuchar(self):
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        for _ in range(40):  # si queda una cara anterior cerrándose, esperar a que suelte el puerto
            try:
                s.bind(("127.0.0.1", PUERTO_CARA))
                break
            except OSError:
                time.sleep(0.25)
        else:
            AppHelper.callAfter(AppKit.NSApp().terminate_, None)
            return
        while True:
            datos, _ = s.recvfrom(65535)
            try:
                msg = json.loads(datos.decode("utf-8"))
            except Exception:
                continue
            if msg.get("e") == "salir":
                AppHelper.callAfter(AppKit.NSApp().terminate_, None)
                return
            AppHelper.callAfter(self.aplicar, msg)

    def vigilar_padre(self):
        while True:
            time.sleep(2)
            try:
                os.kill(self.pid_jarvis, 0)
            except OSError:
                AppHelper.callAfter(AppKit.NSApp().terminate_, None)
                return


def main():
    demo = "--demo" in sys.argv
    pid = next((int(a) for a in sys.argv[1:] if a.isdigit()), None)
    Cara(pid_jarvis=pid, demo=demo)
    AppHelper.runEventLoop(installInterrupt=True)


if __name__ == "__main__":
    main()
