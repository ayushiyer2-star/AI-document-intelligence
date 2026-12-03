"""Mobile scanning: auto-crop phone photos of documents (OpenCV) and combine pages into one PDF."""

import logging

log = logging.getLogger(__name__)
MAX_SIDE = 2400


def order_points(pts):
    import numpy as np

    pts = np.asarray(pts, dtype="float32").reshape(4, 2)
    s, d = pts.sum(axis=1), np.diff(pts, axis=1).ravel()
    return np.array([pts[np.argmin(s)], pts[np.argmin(d)], pts[np.argmax(s)], pts[np.argmax(d)]], dtype="float32")


def auto_crop(image):
    """Find the page outline (largest 4-sided contour) and warp it flat. Returns the input if none found."""
    import cv2
    import numpy as np

    h, w = image.shape[:2]
    scale = 1000 / max(h, w)
    small = cv2.resize(image, None, fx=scale, fy=scale) if scale < 1 else image.copy()
    gray = cv2.GaussianBlur(cv2.cvtColor(small, cv2.COLOR_BGR2GRAY), (5, 5), 0)
    edges = cv2.dilate(cv2.Canny(gray, 50, 150), np.ones((3, 3), np.uint8), iterations=2)
    contours, _ = cv2.findContours(edges, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    area = small.shape[0] * small.shape[1]
    for cnt in sorted(contours, key=cv2.contourArea, reverse=True)[:5]:
        approx = cv2.approxPolyDP(cnt, 0.02 * cv2.arcLength(cnt, True), True)
        if len(approx) == 4 and cv2.contourArea(approx) > 0.25 * area:
            quad = order_points(approx / (scale if scale < 1 else 1))
            (tl, tr, br, bl) = quad
            width = int(max(np.linalg.norm(br - bl), np.linalg.norm(tr - tl)))
            height = int(max(np.linalg.norm(tr - br), np.linalg.norm(tl - bl)))
            if width < 200 or height < 200:
                break
            dst = np.array([[0, 0], [width - 1, 0], [width - 1, height - 1], [0, height - 1]], dtype="float32")
            return cv2.warpPerspective(image, cv2.getPerspectiveTransform(quad, dst), (width, height))
    return image


def images_to_pdf(images: list[bytes], crop: bool = True) -> tuple[bytes, int]:
    """Combine photos into a multi-page PDF (one page per photo). Returns (pdf bytes, pages cropped)."""
    import cv2
    import numpy as np
    import pymupdf

    pdf, cropped = pymupdf.open(), 0
    for data in images:
        img = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
        if img is None:
            raise ValueError("One of the files is not a readable image")
        if crop:
            out = auto_crop(img)
            cropped += out.shape != img.shape
            img = out
        h, w = img.shape[:2]
        if max(h, w) > MAX_SIDE:
            f = MAX_SIDE / max(h, w)
            img = cv2.resize(img, None, fx=f, fy=f, interpolation=cv2.INTER_AREA)
            h, w = img.shape[:2]
        ok, jpg = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 88])
        page = pdf.new_page(width=w * 72 / 200, height=h * 72 / 200)  # treat photos as 200 DPI
        page.insert_image(page.rect, stream=jpg.tobytes())
    return pdf.tobytes(), cropped
