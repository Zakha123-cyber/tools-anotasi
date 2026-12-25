from pathlib import Path

REAL_DATASET = Path(r"D:\SKRIPSI\DATASET")

import cv2
import numpy as np


class FakeSegmenter:
    """Segmenter palsu: mask lingkaran radius 20 px di titik positif pertama."""

    def __init__(self, shape=(1728, 1728)):
        self.shape = shape
        self.path = None

    def set_image(self, path):
        self.path = path

    def segment(self, pos, neg):
        mask = np.zeros(self.shape, np.uint8)
        if pos:
            cv2.circle(mask, (int(round(pos[0][0])), int(round(pos[0][1]))), 20, 1, -1)
        return mask.astype(bool)
