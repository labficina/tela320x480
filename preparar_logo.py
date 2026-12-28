"""Converte o vídeo da logo em logo.npz, no formato da telinha.
Uso: python preparar_logo.py video_da_logo.mp4"""
import sys
from pathlib import Path

import cv2
import numpy as np

from calendario import FUNDO

FPS = 15
video = cv2.VideoCapture(sys.argv[1])
passo = round(video.get(cv2.CAP_PROP_FPS) / FPS)
quadros, vazio, n = [], None, 0
while True:
    ok, q = video.read()
    if not ok:
        break
    if n % passo == 0:
        # recorta em volta da logo e troca o fundo do vídeo pelo fundo liso das outras telas
        q = cv2.resize(q[90:950, 330:1620], (480, 320), interpolation=cv2.INTER_AREA)
        q = q[..., ::-1].astype(np.int16)
        if vazio is None:
            vazio = q
        dif = q - vazio
        dif[np.abs(dif).max(axis=2) < 10] = 0
        q = np.clip(dif + np.array(FUNDO), 0, 255).astype(np.uint16)
        quadros.append((q[..., 0] >> 3) << 11 | (q[..., 1] >> 2) << 5 | q[..., 2] >> 3)
    n += 1
np.savez_compressed(Path(__file__).with_name("logo.npz"), quadros=np.array(quadros, np.uint16), fps=FPS)
print(len(quadros), "quadros")
