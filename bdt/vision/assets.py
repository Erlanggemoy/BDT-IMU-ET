"""Gambar label sisi balok (FILES/LABEL_50x50) yang ditempel di pojok tiap balok pada preview kamera."""
import os
import cv2
from bdt.config import BASE_DIR

LABEL_DIR = os.path.join(BASE_DIR, 'FILES', 'LABEL_50x50')

def load_face_overlays():
    """{state 1..6: (mask, gambar BGR)}. Mask = piksel tidak hitam pada gambar label."""
    overlays = {}
    for state in range(1, 7):
        face = cv2.imread(os.path.join(LABEL_DIR, f'{state:02d}.png'), cv2.IMREAD_COLOR)
        gray = cv2.cvtColor(face, cv2.COLOR_BGR2GRAY)
        _, mask = cv2.threshold(gray, 1, 255, cv2.THRESH_BINARY)
        overlays[state] = (mask, face)
    return overlays
