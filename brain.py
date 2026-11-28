#!/usr/bin/env python3
"""Cerebro de Jarvis: manda la orden a Claude Code (`claude -p`) y devuelve la respuesta.

Uso directo para probar sin micrófono:  .venv/bin/python brain.py "abre una conversación nueva en vs code"
"""
import json
import os
import subprocess
import sys
import time
from pathlib import Path

AQUI = Path(__file__).resolve().parent
ESTADO = AQUI / "state"
SESION = ESTADO / "sesion.json"
HISTORIAL = ESTADO / "historial.jsonl"
MODELO = os.environ.get("JARVIS_MODEL", "claude-opus-5-5")
CADUCIDAD_H = float(os.environ.get("JARVIS_SESION_HORAS", "8"))  # tras este tiempo sin uso se empieza de cero
TIMEOUT_S = int(os.environ.get("JARVIS_TIMEOUT", "900"))


def _claude():
    for c in (os.environ.get("JARVIS_CLAUDE"), Path.home() / ".local/bin/claude", "/usr/local/bin/claude", "/opt/homebrew/bin/claude"):
        if c and Path(c).exists():
            return str(c)
    return "claude"


def _entorno():
    env = dict(os.environ)
    casa = str(Path.home())
    env["PATH"] = f"{casa}/.local/bin:{casa}/.local/node/bin:/opt/homebrew/bin:/usr/local/bin:" + env.get("PATH", "")
    env.pop("CLAUDECODE", None)  # por si Jarvis se lanza desde dentro de otra sesión de Claude
    return env


def sesion_actual():
    try:
        d = json.loads(SESION.read_text())
        if time.time() - d["ultimo_uso"] < CADUCIDAD_H * 3600:
            return d["id"]
    except Exception:
        pass
    return None


def nueva_sesion():
    SESION.unlink(missing_ok=True)


def _guardar_sesion(sid):
    ESTADO.mkdir(exist_ok=True)
    SESION.write_text(json.dumps({"id": sid, "ultimo_uso": time.time()}))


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


def _ejecutar(texto, sid):
    texto = f"[Contexto automático: {_contexto()}. Orden dictada por voz, puede traer errores de transcripción]\n{texto}"
    cmd = [_claude(), "-p", texto, "--output-format", "json", "--model", MODELO,
           "--settings", str(AQUI / "settings.json"),
           "--append-system-prompt-file", str(AQUI / "system-prompt.md")]
    if os.environ.get("JARVIS_SIN_LIMITES") == "1":
        cmd.append("--dangerously-skip-permissions")
    if sid:
        cmd += ["--resume", sid]
    return subprocess.run(cmd, capture_output=True, text=True, env=_entorno(), cwd=str(Path.home()), timeout=TIMEOUT_S)


def preguntar(texto: str) -> str:
    """Devuelve el texto que Jarvis debe decir en voz alta."""
    sid = sesion_actual()
    t0 = time.time()
    try:
        r = _ejecutar(texto, sid)
        if r.returncode != 0 and sid and ("No conversation found" in r.stderr or "No conversation found" in r.stdout):
            nueva_sesion()
            r = _ejecutar(texto, None)
    except subprocess.TimeoutExpired:
        _log(orden=texto, error="timeout")
        return "Se me ha hecho demasiado largo y lo he dejado. Pídemelo otra vez, quizá en pasos más pequeños."

    try:
        datos = json.loads(r.stdout)
    except json.JSONDecodeError:
        _log(orden=texto, error=(r.stderr or r.stdout)[-800:], codigo=r.returncode)
        return "He tenido un problema hablando con Claude. Mira el historial en la carpeta de Jarvis."

    respuesta = (datos.get("result") or "").strip()
    if datos.get("session_id"):
        _guardar_sesion(datos["session_id"])
    _log(orden=texto, respuesta=respuesta, segundos=round(time.time() - t0, 1),
         coste=datos.get("total_cost_usd"), turnos=datos.get("num_turns"), error=datos.get("is_error") or None)
    if datos.get("is_error") and not respuesta:
        return "Algo ha fallado al hacerlo."
    return respuesta or "Hecho."


if __name__ == "__main__":
    orden = " ".join(sys.argv[1:]) or sys.stdin.read()
    print(preguntar(orden))
