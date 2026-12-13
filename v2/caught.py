"""The end screen ("Pokemon Caught / Choose the one Pokemon you'd like to keep!"): one capsule per catch on the right, each with the
name, and a red female or blue male symbol (none when genderless). Some species look different as a female (Jellicent, Frillish,
Meowstic, Hippowdon...), and so does the shiny, so the console needs the gender to show the right one."""
import cv2
import numpy as np

NAME_X = (1270, 1545)       # 1920x1080: the name line inside a capsule
SYM_X = (1550, 1640)        # the gender symbol right of the name


def rows(img):
    """[(y0, y1)] of each capsule (top to bottom), in the picture's own pixels. A capsule row is mostly not the screen's pink."""
    h, w = img.shape[:2]
    k = w / 1920.0
    hsv = cv2.cvtColor(img[:, int(1180 * k):int(1720 * k)], cv2.COLOR_BGR2HSV)
    pink = (hsv[..., 1] > 110) & (hsv[..., 2] > 70) & (hsv[..., 0] > 140)   # also while the screen fades in
    frac = 1.0 - pink.mean(1)
    out, y, y_end = [], int(250 * k), int(1000 * k)
    while y < y_end:
        if frac[y] > 0.6:
            y0 = y
            while y < y_end and frac[y] > 0.6:
                y += 1
            if y - y0 > 90 * k:
                out.append((y0, y))
        y += 1
    return out


def gender(img, y0, y1):
    """'f', 'm' or None from the symbol's colour in the top half of a capsule."""
    k = img.shape[1] / 1920.0
    r = img[y0:y0 + (y1 - y0) // 2 + int(6 * k), int(SYM_X[0] * k):int(SYM_X[1] * k)].astype(int)
    B, G, R = r[..., 0], r[..., 1], r[..., 2]
    red = int(((R > 170) & (G < 110) & (B < 140)).sum())
    blue = int(((B > 170) & (R < 110) & (G < 190)).sum())
    need = 40 * k * k
    if red > need and red > 2 * blue:
        return 'f'
    if blue > need and blue > 2 * red:
        return 'm'
    return None


def name_boxes(img, caps):
    """One-line OCR boxes for each capsule's name (in the picture's pixels)."""
    k = img.shape[1] / 1920.0
    return [(int(NAME_X[0] * k), y0 + int(4 * k), int(NAME_X[1] * k), y0 + (y1 - y0) // 2 + int(2 * k)) for y0, y1 in caps]
