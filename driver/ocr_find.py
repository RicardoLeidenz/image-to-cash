"""OCR with Apple Vision, and finding text in a screenshot.

Vision returns boxes normalised to 0..1 with the origin at the BOTTOM-left.
We convert them to pixel boxes with the origin at the TOP-left, the same as the
screenshot, so they can be passed to Shot.to_screen().
"""
from dataclasses import dataclass

import Quartz
import Vision
from Foundation import NSURL


@dataclass
class Text:
    text: str
    x: float   # left, pixels
    y: float   # top, pixels
    w: float
    h: float
    is_word: bool = False   # True if split out of a longer OCR line

    @property
    def cx(self):
        return self.x + self.w / 2

    @property
    def cy(self):
        return self.y + self.h / 2

    @property
    def right(self):
        return self.x + self.w

    @property
    def bottom(self):
        return self.y + self.h


def _to_pixels(box, width, height):
    """Vision normalised box (bottom-left origin) -> pixel box (top-left origin)."""
    x = box.origin.x * width
    w = box.size.width * width
    h = box.size.height * height
    y = (1 - box.origin.y - box.size.height) * height
    return x, y, w, h


def high_contrast(image_path):
    """Write a black-and-white copy that keeps text readable on selected (blue) rows.

    For each pixel take the darkest of R, G, B: dark text and coloured
    backgrounds go black, white text and white backgrounds go white. Selected
    grid rows (white text on blue) become white-on-black, which OCR reads well.
    Light-grey text (e.g. read-only totals) is lost, so use this only for the grid.
    """
    import cv2

    img = cv2.imread(image_path)
    bw = cv2.threshold(img.min(axis=2), 200, 255, cv2.THRESH_BINARY)[1]
    out = image_path.replace(".png", "_contrast.png")
    cv2.imwrite(out, bw)
    return out


def read_upscaled(image_path, crop=None, factor=2, words=False):
    """OCR one region enlarged `factor` times. Boxes are returned in original
    full-image pixels. Small or two-line text often reads better this way, and
    it gives a second, independent read for cross-checking."""
    import os
    import tempfile

    import cv2

    img = cv2.imread(image_path)
    if crop is None:
        crop = (0, 0, img.shape[1], img.shape[0])
    x, y, w, h = (int(v) for v in crop)
    # keep the crop inside the image (a region near an edge may stick out)
    x2, y2 = min(x + w, img.shape[1]), min(y + h, img.shape[0])
    x, y = max(x, 0), max(y, 0)
    img = img[y:y2, x:x2]
    big = cv2.resize(img, None, fx=factor, fy=factor, interpolation=cv2.INTER_CUBIC)
    fd, tmp = tempfile.mkstemp(suffix=".png")
    os.close(fd)
    cv2.imwrite(tmp, big)
    try:
        texts = read(tmp, words=words)
    finally:
        os.remove(tmp)
    return [Text(t.text, x + t.x / factor, y + t.y / factor, t.w / factor, t.h / factor, t.is_word) for t in texts]


def read(image_path, crop=None, contrast=False, words=False):
    """OCR an image file. Returns a list of Text, one per line Vision found.

    crop: optional (x, y, w, h) in pixels to OCR only part of the image; the
    returned boxes are still in full-image pixels.
    contrast: OCR the high_contrast() copy instead (same pixel coordinates).
    words: also split each line into words, each with its own box, so two grid
    cells that Vision merged into one line ("1.00 fsd") are separated again.
    """
    if contrast:
        image_path = high_contrast(image_path)
    url = NSURL.fileURLWithPath_(image_path)
    src = Quartz.CGImageSourceCreateWithURL(url, None)
    image = Quartz.CGImageSourceCreateImageAtIndex(src, 0, None)
    off_x = off_y = 0
    if crop:
        off_x, off_y, cw, ch = (int(v) for v in crop)
        image = Quartz.CGImageCreateWithImageInRect(image, Quartz.CGRectMake(off_x, off_y, cw, ch))
    width, height = Quartz.CGImageGetWidth(image), Quartz.CGImageGetHeight(image)

    request = Vision.VNRecognizeTextRequest.alloc().init()
    request.setRecognitionLevel_(Vision.VNRequestTextRecognitionLevelAccurate)
    request.setUsesLanguageCorrection_(False)  # SKUs and numbers must not be "corrected"
    handler = Vision.VNImageRequestHandler.alloc().initWithCGImage_options_(image, None)
    ok, err = handler.performRequests_error_([request], None)
    if not ok:
        raise RuntimeError(f"Vision OCR failed: {err}")

    results = []
    for obs in request.results() or []:
        candidate = obs.topCandidates_(1)[0]
        line = str(candidate.string())
        x, y, w, h = _to_pixels(obs.boundingBox(), width, height)
        results.append(Text(line, x + off_x, y + off_y, w, h))
        if words and " " in line.strip():
            results.extend(_split_words(candidate, line, width, height, off_x, off_y))
    return dedupe(results)


def dedupe(texts):
    """Vision sometimes returns overlapping observations of the same text.
    Keep one of any two texts with the same content whose boxes overlap.
    "Same content" uses label_key: the 1x and 2x reads of one label can differ
    only by y/v ("Country" and "Countrv"), and they are still one label. A
    kept data value is still compared strictly later, so a wrong one stops the run."""
    kept = []
    for t in texts:
        if not any(label_key(k.text) == label_key(t.text) and abs(k.cx - t.cx) < max(k.w, t.w) / 2
                   and abs(k.cy - t.cy) < max(k.h, t.h) / 2 for k in kept):
            kept.append(t)
    return kept


def _split_words(candidate, line, width, height, off_x, off_y):
    """One Text per space-separated word, using Vision's box for that character range."""
    out, start = [], 0
    for word in line.split(" "):
        if word:
            box, _ = candidate.boundingBoxForRange_error_((start, len(word)), None)
            if box is not None:
                x, y, w, h = _to_pixels(box.boundingBox(), width, height)
                out.append(Text(word, x + off_x, y + off_y, w, h, is_word=True))
        start += len(word) + 1
    return out


def norm(s):
    """Compare-friendly text: lower case, single spaces, one kind of dash without
    spaces around it (OCR reads "ZIP - City" as "ZIP-City" or "ZIP – City")."""
    import re

    s = " ".join(s.split()).lower().replace("–", "-").replace("—", "-")
    return re.sub(r"\s*-\s*", "-", s)


def label_key(s):
    """norm() for finding UI text on screen (labels, headers, list entries).

    Apple Vision reads a small "y" as "v" at some screen sizes ("Citv",
    "Countrv"; seen 2026-12-21 on a full-size Retina window), so here the two
    letters count as one. Only for locating text: data such as a Debtor's
    name is still compared with the strict norm(), so "Maver" never matches
    "Mayer". Any other misread still stops the run.
    """
    return norm(s).replace("v", "y")


def find(texts, target, exact=True):
    """All OCR lines equal to target (or containing it, if exact=False)."""
    t = label_key(target)
    return [r for r in texts if (label_key(r.text) == t if exact else t in label_key(r.text))]


def find_phrase(texts, target):
    """A label merged with neighbouring text ("ZIP - City 10117"): find its words as
    a consecutive run on one line and return one Text spanning just those words."""
    want = label_key(target)
    words = [t for t in texts if t.is_word]
    hits = []
    for first in words:
        row = sorted((w for w in words if abs(w.cy - first.cy) < first.h / 2 and w.x >= first.x), key=lambda w: w.x)
        for n in range(1, min(6, len(row)) + 1):
            run = row[:n]
            if label_key(" ".join(w.text for w in run)) == want:
                x, y = run[0].x, min(w.y for w in run)
                hits.append(Text(target, x, y, run[-1].right - x, max(w.bottom for w in run) - y, is_word=True))
                break
    return dedupe(hits)


def find_one(texts, target, exact=True):
    """Exactly one match or raise: we never pick between two candidates."""
    hits = find(texts, target, exact)
    if len(hits) != 1:
        raise LookupError(f"Expected one '{target}' on screen, found {len(hits)}: {[h.text for h in hits]}")
    return hits[0]


def below_in_column(texts, header, max_gap=None):
    """OCR lines under a column header, overlapping it horizontally, top to bottom."""
    out = [
        r for r in texts
        if r.y > header.bottom
        and r.x < header.right + header.w and r.right > header.x - header.w  # overlaps the column
        and (max_gap is None or r.y - header.bottom < max_gap)
    ]
    return sorted(out, key=lambda r: r.y)
