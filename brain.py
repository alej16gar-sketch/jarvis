#!/usr/bin/env python3
"""Cerebro de Jarvis: manda la orden a Claude Code y devuelve la respuesta.

Para ir rápido mantiene un proceso de Claude Code arrancado y esperando (`claude -p --input-format stream-json`):
así cada orden se ahorra el arranque, la conexión de los conectores y la caché fría (de ~7 s a ~2 s).
Tras JARVIS_SESION_HORAS sin uso cierra ese proceso y deja otro limpio esperando (conversación nueva:
una conversación larga hace a Claude más lento y caro).

Por defecto usa Sonnet (rápido). Si la orden pide pensar («a fondo», «piénsalo bien», «con Opus»),
esa orden la hace Opus sobre la misma conversación.

Uso directo para probar sin micrófono:  .venv/bin/python brain.py "abre una conversación nueva en vs code"
"""
import json
import os
import queue
import re
import subprocess
import sys
import threading
import time
from pathlib import Path

AQUI = Path(__file__).resolve().parent
ESTADO = AQUI / "state"
SESION = ESTADO / "sesion.json"
HISTORIAL = ESTADO / "historial.jsonl"
MODELO = os.environ.get("JARVIS_MODEL", "claude-sonnet-5-5")
MODELO_A_FONDO = os.environ.get("JARVIS_MODEL_A_FONDO", "claude-opus-5-5")
ESFUERZO = os.environ.get("JARVIS_EFFORT", "low")  # low = responde antes; medium/high para pensar más
CADUCIDAD_H = float(os.environ.get("JARVIS_SESION_HORAS", "0.34"))  # tras 20 min sin uso empieza de cero
TIMEOUT_S = int(os.environ.get("JARVIS_TIMEOUT", "900"))
A_FONDO = re.compile(r"\b(a fondo|pi[eé]nsa(lo)? bien|con calma|en profundidad|con opus|usa opus|modo opus)\b", re.I)


def _claude_de_vscode():
    """El binario de la extensión de VS Code más reciente. La extensión se actualiza sola y borra la carpeta
    de la versión anterior, así que un enlace fijo a ella se rompe (pasó el 1/12 con 2.1.332 → 2.1.333)."""
    def version(p):
        m = re.search(r"anthropic\.claude-code-([\d.]+)", str(p))
        return tuple(int(x) for x in m.group(1).split(".") if x) if m else ()
    candidatos = sorted((Path.home() / ".vscode/extensions").glob("anthropic.claude-code-*/resources/native-binary/claude"),
                        key=version)
    if not candidatos:
        return None
    nuevo = candidatos[-1]
    enlace = Path.home() / ".local/bin/claude"
    try:  # deja el enlace de ~/.local/bin apuntando a la versión nueva para la próxima vez
        if enlace.is_symlink() and not enlace.exists():
            enlace.unlink()
            enlace.symlink_to(nuevo)
    except OSError:
        pass
    return str(nuevo)


def _claude():
    for c in (os.environ.get("JARVIS_CLAUDE"), Path.home() / ".local/bin/claude", "/usr/local/bin/claude", "/opt/homebrew/bin/claude"):
        if c and Path(c).exists():
            return str(c)
    return _claude_de_vscode() or "claude"


def _entorno():
    env = dict(os.environ)
    casa = str(Path.home())
    env["PATH"] = f"{casa}/.local/bin:{casa}/.local/node/bin:/opt/homebrew/bin:/usr/local/bin:" + env.get("PATH", "")
    env.pop("CLAUDECODE", None)  # por si Jarvis se lanza desde dentro de otra sesión de Claude
    return env


def _log(**campos):
    ESTADO.mkdir(exist_ok=True)
    campos["hora"] = time.strftime("%Y-%m-%d %H:%M:%S")
    with HISTORIAL.open("a") as f:
        f.write(json.dumps(campos, ensure_ascii=False) + "\n")


def _contexto():
    """Contexto que Claude no puede saber solo: hora y app en primer plano."""
    partes = [time.strftime("%A %d/%m/%Y %H:%M")]
    try:
        asn = subprocess.run(["lsappinfo", "front"], capture_output=True, text=True, timeout=3).stdout.strip()
        info = subprocess.run(["lsappinfo", "info", "-only", "name", asn], capture_output=True, text=True, timeout=3).stdout
        if '"' in info:
            partes.append("app en primer plano: " + info.split('"')[-2])
    except Exception:
        pass
    return "; ".join(partes)


def _instrucciones():
    """system-prompt.md + system-prompt.local.md (lo propio de este usuario, que no se sube a git)."""
    base, local = AQUI / "system-prompt.md", AQUI / "system-prompt.local.md"
    if not local.exists():
        return base
    ESTADO.mkdir(exist_ok=True)
    junto = ESTADO / "system-prompt.completo.md"
    junto.write_text(base.read_text().rstrip() + "\n\n" + local.read_text())
    return junto


class Proceso:
    """Un `claude -p` en modo stream-json que se queda vivo entre órdenes."""

    def __init__(self, modelo, reanudar=None):
        cmd = [_claude(), "-p", "--input-format", "stream-json", "--output-format", "stream-json", "--verbose",
               "--model", modelo, "--effort", ESFUERZO,
               "--settings", str(AQUI / "settings.json"),
               "--append-system-prompt-file", str(_instrucciones())]
        if os.environ.get("JARVIS_SIN_LIMITES") == "1":
            cmd.append("--dangerously-skip-permissions")
        if reanudar:
            cmd += ["--resume", reanudar]
        self.modelo = modelo
        self.sid = reanudar
        self.coste = 0.0
        self.ultimo_uso = time.time()
        self.p = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                  text=True, env=_entorno(), cwd=str(Path.home()), bufsize=1)
        self.lineas = queue.Queue()
        self.errores = []
        threading.Thread(target=self._leer, daemon=True).start()
        threading.Thread(target=self._leer_err, daemon=True).start()

    def _leer(self):
        for linea in self.p.stdout:
            self.lineas.put(linea)
        self.lineas.put(None)

    def _leer_err(self):
        for linea in self.p.stderr:
            self.errores = (self.errores + [linea])[-20:]

    def vivo(self):
        return self.p.poll() is None

    def caducado(self):
        return time.time() - self.ultimo_uso > CADUCIDAD_H * 3600

    def preguntar(self, texto, timeout=TIMEOUT_S):
        """Devuelve el evento «result» de Claude, o lanza RuntimeError/TimeoutError."""
        msg = {"type": "user", "message": {"role": "user", "content": texto}}
        try:
            self.p.stdin.write(json.dumps(msg, ensure_ascii=False) + "\n")
            self.p.stdin.flush()
        except (BrokenPipeError, OSError) as e:
            raise RuntimeError(f"el proceso de Claude se ha cerrado: {e}")
        fin = time.time() + timeout
        while True:
            resto = fin - time.time()
            if resto <= 0:
                self.cerrar()
                raise TimeoutError
            try:
                linea = self.lineas.get(timeout=resto)
            except queue.Empty:
                continue
            if linea is None:
                raise RuntimeError("Claude se ha cerrado a mitad: " + "".join(self.errores)[-500:])
            try:
                d = json.loads(linea)
            except json.JSONDecodeError:
                continue
            if d.get("session_id"):
                self.sid = d["session_id"]
            if d.get("type") == "result":
                self.ultimo_uso = time.time()
                total = d.get("total_cost_usd") or 0.0
                d["coste_orden"] = round(max(0.0, total - self.coste), 4)
                self.coste = total
                return d

    def cerrar(self):
        try:
            self.p.stdin.close()
        except Exception:
            pass
        try:
            self.p.wait(timeout=3)
        except Exception:
            self.p.kill()


_lock = threading.RLock()
_proceso = None


def _guardar_sesion(sid):
    ESTADO.mkdir(exist_ok=True)
    SESION.write_text(json.dumps({"id": sid, "ultimo_uso": time.time()}))


_vigilante = None


def _vigilar():
    """Cada minuto: si la conversación ha caducado o el proceso murió, deja uno limpio esperando."""
    while True:
        time.sleep(60)
        try:
            precalentar()
        except Exception:
            pass


def precalentar():
    """Deja un proceso de Claude arrancado esperando la próxima orden."""
    global _proceso, _vigilante
    if _vigilante is None:
        _vigilante = threading.Thread(target=_vigilar, daemon=True)
        _vigilante.start()
    with _lock:
        if _proceso and _proceso.vivo() and not _proceso.caducado():
            return
        if _proceso:
            _proceso.cerrar()
        _proceso = Proceso(MODELO)


def nueva_sesion():
    global _proceso
    with _lock:
        if _proceso:
            _proceso.cerrar()
        _proceso = None
        SESION.unlink(missing_ok=True)
    threading.Thread(target=precalentar, daemon=True).start()


def cerrar():
    global _proceso
    with _lock:
        if _proceso:
            _proceso.cerrar()
        _proceso = None


def _responder(proc, texto, t0, modelo):
    d = proc.preguntar(texto)
    respuesta = (d.get("result") or "").strip()
    if proc.sid:
        _guardar_sesion(proc.sid)
    _log(orden=texto.split("\n", 1)[-1], respuesta=respuesta, segundos=round(time.time() - t0, 1), modelo=modelo,
         coste=d.get("coste_orden"), turnos=d.get("num_turns"), error=d.get("is_error") or None)
    if d.get("is_error") and not respuesta:
        return "Algo ha fallado al hacerlo."
    return respuesta or "Hecho."


def preguntar(texto: str) -> str:
    """Devuelve el texto que Jarvis debe decir en voz alta."""
    global _proceso
    t0 = time.time()
    entrada = f"[Contexto automático: {_contexto()}. Orden dictada por voz, puede traer errores de transcripción]\n{texto}"
    with _lock:
        try:
            if A_FONDO.search(texto):  # esta orden la piensa Opus, sobre la misma conversación
                sid = _proceso.sid if _proceso and not _proceso.caducado() else None
                if _proceso:
                    _proceso.cerrar()
                    _proceso = None
                opus = Proceso(MODELO_A_FONDO, reanudar=sid)
                try:
                    respuesta = _responder(opus, entrada, t0, MODELO_A_FONDO)
                finally:
                    opus.cerrar()
                _proceso = Proceso(MODELO, reanudar=opus.sid)  # vuelve a Sonnet con lo hablado
                return respuesta

            if not (_proceso and _proceso.vivo()) or _proceso.caducado():
                if _proceso:
                    _proceso.cerrar()
                _proceso = Proceso(MODELO)
            try:
                return _responder(_proceso, entrada, t0, MODELO)
            except RuntimeError as e:  # se cayó: uno nuevo y otra vez
                _log(orden=texto, error=str(e)[-500:])
                _proceso = Proceso(MODELO)
                return _responder(_proceso, entrada, t0, MODELO)
        except TimeoutError:
            _proceso = None
            _log(orden=texto, error="timeout")
            return "Se me ha hecho demasiado largo y lo he dejado. Pídemelo otra vez, quizá en pasos más pequeños."
        except Exception as e:
            _proceso = None
            _log(orden=texto, error=repr(e)[-800:])
            return "He tenido un problema hablando con Claude. Mira el historial en la carpeta de Jarvis."
        finally:
            threading.Thread(target=precalentar, daemon=True).start()  # el siguiente ya esperando


if __name__ == "__main__":
    orden = " ".join(sys.argv[1:]) or sys.stdin.read()
    print(preguntar(orden))
    cerrar()
