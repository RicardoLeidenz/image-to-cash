"""Find an icon by image matching, only in the area beside a known label.

plan: "Icons: image match near a known label; read back = the expected
dialog opens". The templates in assets/icons/ were cut from a screenshot at
scale 2.0 (Retina); for another scale they are resized to match.
The match must be strong and unique in the searched area, otherwise we stop.
"""
import os

import cv2

from review import ManualReview

ICON_DIR = os.path.join(os.path.dirname(__file__), "..", "assets", "icons")
TEMPLATE_SCALE = 2.0
THRESHOLD = 0.85


def find_near(shot, lbl, icon_name, below=8, left=2, right=3, above=0):
    """Screen point of the icon near label `lbl` (an OCR Text in shot pixels).

    Search area: from `left` label-widths left of the label to `right` widths
    right of it, and from `above` label-heights over the label's top down to
    `below` label-heights under it.
    """
    template = cv2.imread(os.path.join(ICON_DIR, f"{icon_name}.png"))
    if abs(shot.scale - TEMPLATE_SCALE) > 0.05:   # measured scale wobbles a little (window width in half points)
        f = shot.scale / TEMPLATE_SCALE
        template = cv2.resize(template, None, fx=f, fy=f, interpolation=cv2.INTER_AREA)
    image = cv2.imread(shot.path)
    x0 = int(max(lbl.x - left * lbl.w, 0))
    y0 = int(max(lbl.y - above * lbl.h, 0))
    x1 = int(min(lbl.right + right * lbl.w, image.shape[1]))
    y1 = int(min(lbl.bottom + below * lbl.h, image.shape[0]))
    area = image[y0:y1, x0:x1]

    scores = cv2.matchTemplate(area, template, cv2.TM_CCOEFF_NORMED)
    _, best, _, (bx, by) = cv2.minMaxLoc(scores)
    if best < THRESHOLD:
        raise ManualReview(f"Icon '{icon_name}' not found near '{lbl.text}' (best match {best:.2f})")
    # uniqueness: blank out the best match and look for a second one
    th, tw = template.shape[:2]
    scores[max(by - th // 2, 0):by + th // 2, max(bx - tw // 2, 0):bx + tw // 2] = -1
    second = scores.max()
    if second >= THRESHOLD:
        raise ManualReview(f"Icon '{icon_name}' matches twice near '{lbl.text}' ({best:.2f}, {second:.2f})")
    cx, cy = x0 + bx + tw / 2, y0 + by + th / 2
    return shot.to_screen(cx, cy), best
