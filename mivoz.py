#!/usr/bin/env python3
"""Reconoce la voz del dueño para que Jarvis ignore a la gente de alrededor.

Usa un modelo de huella de voz (WeSpeaker ResNet34, ONNX, en modelos/voz.onnx): cada trozo de audio se convierte
en un vector de 256 números y se compara con el perfil del dueño (state/mi-voz.npy). Se parecen = es él.

  filtrar(audio)   → se queda solo con los trozos de la grabación que son del dueño (o None si no habló él)
  aprender([audios]) → crea el perfil a partir de varias frases del dueño
"""
import os
from pathlib import Path

import numpy as np

AQUI = Path(__file__).resolve().parent
MODELO = AQUI / "modelos" / "voz.onnx"
PERFIL = AQUI / "state" / "mi-voz.npy"
FS = 16000
UMBRAL = float(os.environ.get("JARVIS_UMBRAL_VOZ", "0.42"))  # parecido mínimo (coseno) para aceptar que eres tú
VENTANA_S, PASO_S = 1.5, 0.25

_sesion = None
_perfil = None
_perfil_mtime = None


def _modelo():
    global _sesion
    if _sesion is None:
        import onnxruntime as ort
        _sesion = ort.InferenceSession(str(MODELO), providers=["CPUExecutionProvider"])
    return _sesion


def _fbank(audio):
    import kaldi_native_fbank as knf
    opts = knf.FbankOptions()
    opts.frame_opts.samp_freq = FS
    opts.frame_opts.frame_length_ms = 25
    opts.frame_opts.frame_shift_ms = 10
    opts.frame_opts.dither = 0.0
    opts.mel_opts.num_bins = 80
    f = knf.OnlineFbank(opts)
    f.accept_waveform(FS, (audio * 32768.0).astype(np.float32).tolist())
    f.input_finished()
    m = np.array([f.get_frame(i) for i in range(f.num_frames_ready)], dtype=np.float32)
    return m - m.mean(axis=0, keepdims=True)  # normalización de media (CMN), como en el entrenamiento


def huella(audio):
    """Vector de voz (normalizado) de un audio float32 a 16 kHz."""
    feats = _fbank(np.asarray(audio, dtype=np.float32))
    s = _modelo()
    e = s.run(None, {s.get_inputs()[0].name: feats[None]})[0][0]
    return e / (np.linalg.norm(e) + 1e-9)


def hay_perfil():
    return PERFIL.exists() and MODELO.exists()


def perfil():
    global _perfil, _perfil_mtime
    if not hay_perfil():
        return None
    m = PERFIL.stat().st_mtime
    if _perfil is None or m != _perfil_mtime:
        _perfil, _perfil_mtime = np.load(PERFIL), m
    return _perfil


def aprender(audios):
    """Crea el perfil con varias frases del dueño. Devuelve el parecido medio entre ellas (calidad del perfil)."""
    hs = [huella(a) for a in audios if len(a) > FS * 0.8]
    if len(hs) < 2:
        raise ValueError("hacen falta al menos dos frases")
    p = np.mean(hs, axis=0)
    p /= np.linalg.norm(p)
    PERFIL.parent.mkdir(exist_ok=True)
    np.save(PERFIL, p)
    return float(np.mean([h @ p for h in hs]))


def parecido(audio):
    p = perfil()
    return None if p is None else float(huella(audio) @ p)


def filtrar(audio, umbral=UMBRAL):
    """Devuelve (audio solo con los trozos del dueño o None, nota máxima, notas por ventana).
    Sin perfil devuelve el audio tal cual."""
    p = perfil()
    if p is None:
        return audio, None, []
    n, v, paso = len(audio), int(VENTANA_S * FS), int(PASO_S * FS)
    if n <= v:
        nota = float(huella(audio) @ p)
        return (audio if nota >= umbral else None), nota, [nota]
    # se puntúan ventanas de 1,5 s cada 0,25 s; cada cuarto de segundo se queda con la media de las ventanas que lo
    # cubren (así la frontera entre dos personas cae donde toca, no 1,5 s más allá)
    rms = np.sqrt(np.convolve(audio ** 2, np.ones(paso) / paso, mode="same"))
    fondo = float(np.percentile(rms, 20))
    nb = (n + paso - 1) // paso  # bloques de 0,25 s
    suma, cuenta = np.zeros(nb), np.zeros(nb)
    notas = []
    for ini in range(0, max(1, n - v + paso), paso):
        trozo = audio[ini:ini + v]
        if len(trozo) < FS * 0.8 or float(np.sqrt(np.mean(trozo ** 2))) < max(fondo * 2.0, 0.006):
            continue
        nota = float(huella(trozo) @ p)
        notas.append(nota)
        b0, b1 = ini // paso, min(nb, (ini + len(trozo)) // paso)
        suma[b0:b1] += nota
        cuenta[b0:b1] += 1
    media = np.where(cuenta > 0, suma / np.maximum(cuenta, 1), -1.0)
    bloques = media >= umbral
    if not bloques.any():
        return None, (max(notas) if notas else 0.0), notas
    # las fronteras se llevan a la pausa más cercana (entre dos personas casi siempre hay un respiro): hacia atrás
    # hasta 1 s para no comerse tus primeras palabras, hacia delante hasta 0,6 s
    c = np.concatenate([[0.0], np.cumsum(audio.astype(np.float64) ** 2)])
    w = int(0.03 * FS)
    energia = np.sqrt(np.maximum(0, (c[w:] - c[:-w]) / w))  # energía en ventanas de 30 ms
    pausa = energia < max(float(np.percentile(energia, 25)) * 2.0, 0.004)
    cambios = np.flatnonzero(np.diff(np.concatenate([[0], bloques.astype(np.int8), [0]])))
    partes = []
    for b0, b1 in zip(cambios[::2], cambios[1::2]):
        ini, fin = b0 * paso, min(n, b1 * paso)
        atras = np.flatnonzero(pausa[max(0, ini - FS):ini])
        ini = max(0, ini - FS) + atras[-1] if len(atras) else max(0, ini - FS // 2)
        delante = np.flatnonzero(pausa[fin:min(len(pausa), fin + int(0.6 * FS))])
        fin = fin + delante[0] if len(delante) else min(n, fin + int(0.3 * FS))
        partes += [audio[ini:fin], np.zeros(int(0.25 * FS), dtype=np.float32)]
    return np.concatenate(partes), max(notas), notas


def reforzar(audio, peso=0.08):
    """Cuando una orden es claramente del dueño, ajusta un poco el perfil (se adapta a distancias y tonos)."""
    p = perfil()
    if p is None or len(audio) < FS:
        return
    q = (1 - peso) * p + peso * huella(audio)
    np.save(PERFIL, q / np.linalg.norm(q))
