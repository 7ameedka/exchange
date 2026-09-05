# -*- coding: utf-8 -*-
"""
يبني أيقونة البرنامج من الشعار نفسه.

قرارات التصميم:
* **الرمز الدائري فقط، بلا نص.** كلمة «الصرافة / SARAFA» في الشعار الكامل
  تصير بضعة بكسلات غير مقروءة عند 16×16 (حجم الأيقونة في شريط المهام وقوائم
  الملفات)، فتتحول إلى ضوضاء بصرية.
* **خلفية مربعة بزوايا دائرية** بأسلوب أيقونات ويندوز 11، بدل شعار عائم بخلفية
  شفافة: الشعار الشفاف يذوب على خلفيات سطح المكتب الفاتحة ولا يُرى.
* **خلفية فاتحة**، لأن الرمز يحوي عناصر كحلية داكنة تختفي على خلفية داكنة.
* **أحجام متعددة داخل ملف .ico واحد** حتى يختار ويندوز الأنسب لكل موضع بدل
  تصغير صورة واحدة كبيرة (وهو ما يُنتج حوافّ مهترئة).
"""
import os
import struct
import sys

APP = r"<مسار المشروع> المكتب\sarafa_app"
OUT = r"<مسار المشروع>"

from PySide6.QtCore import QBuffer, QByteArray, QRectF, Qt
from PySide6.QtGui import (QColor, QImage, QLinearGradient, QPainter, QPainterPath,
                           QPen)
from PySide6.QtWidgets import QApplication

app = QApplication(sys.argv)

SIZES = [16, 20, 24, 32, 40, 48, 64, 128, 256]

# ألوان مأخوذة من الشعار نفسه
NAVY = QColor("#16243f")
PLATE_TOP = QColor("#ffffff")
PLATE_BOTTOM = QColor("#eef1f7")
EDGE = QColor(22, 36, 63, 38)


def emblem():
    """يقصّ الرمز الدائري وحده (فوق الفجوة الشفافة التي تفصله عن النص)"""
    source = QImage(os.path.join(APP, "logo.png"))
    width, height = source.width(), source.height()

    # تغطية كل صف بالبكسلات المرئية، لإيجاد الفجوة الفاصلة
    coverage = []
    for y in range(height):
        coverage.append(sum(1 for x in range(0, width, 2)
                            if source.pixelColor(x, y).alpha() > 8))

    first = next(y for y, c in enumerate(coverage) if c)
    # أول فجوة كاملة بعد بداية الرسم = نهاية الرمز وبداية النص
    gap = next((y for y in range(first + 20, height) if coverage[y] == 0), height)

    left, right = width, -1
    for y in range(first, gap):
        for x in range(width):
            if source.pixelColor(x, y).alpha() > 8:
                left = min(left, x)
                right = max(right, x)
    return source.copy(left, first, right - left + 1, gap - first)


MARK = emblem()
print(f"الرمز المقصوص: {MARK.width()} x {MARK.height()}")


def render(size):
    canvas = QImage(size, size, QImage.Format_ARGB32)
    canvas.fill(Qt.transparent)

    painter = QPainter(canvas)
    painter.setRenderHint(QPainter.Antialiasing)
    painter.setRenderHint(QPainter.SmoothPixmapTransform)

    # لوحة مربعة بزوايا دائرية بنسبة ثابتة من الحجم
    radius = size * 0.22
    inset = max(size * 0.02, 0.5)
    plate = QRectF(inset, inset, size - inset * 2, size - inset * 2)

    gradient = QLinearGradient(plate.topLeft(), plate.bottomLeft())
    gradient.setColorAt(0.0, PLATE_TOP)
    gradient.setColorAt(1.0, PLATE_BOTTOM)

    path = QPainterPath()
    path.addRoundedRect(plate, radius, radius)
    painter.fillPath(path, gradient)

    # حافة رفيعة تفصل الأيقونة عن الخلفيات البيضاء
    if size >= 24:
        pen = QPen(EDGE)
        pen.setWidthF(max(size * 0.012, 0.6))
        painter.setPen(pen)
        painter.drawPath(path)

    # الرمز في الوسط. الهامش يضيق كلما صغُر الحجم: عند 16 بكسل كل بكسل يهمّ،
    # والهامش الواسع يترك الرمز نقطة غير مقروءة
    if size <= 24:
        margin = 0.07
    elif size <= 32:
        margin = 0.10
    elif size <= 48:
        margin = 0.14
    else:
        margin = 0.19
    box = size * (1 - margin * 2)
    scale = min(box / MARK.width(), box / MARK.height())
    w, h = MARK.width() * scale, MARK.height() * scale
    target = QRectF((size - w) / 2, (size - h) / 2, w, h)

    scaled = MARK.scaled(max(int(w), 1), max(int(h), 1),
                         Qt.KeepAspectRatio, Qt.SmoothTransformation)
    painter.drawImage(target, scaled)
    painter.end()
    return canvas


def png_bytes(image):
    # لا تمرّر QByteArray مؤقتاً إلى QBuffer: يُتلَف فور انتهاء التعبير فيبقى
    # المؤشر معلّقاً ويتعطّل المفسّر (Segmentation fault)
    storage = QByteArray()
    buffer = QBuffer(storage)
    buffer.open(QBuffer.WriteOnly)
    image.save(buffer, "PNG")
    buffer.close()
    return bytes(storage)


def write_ico(path, images):
    """حاوية ICO بحمولات PNG - الصيغة التي تستخدمها أيقونات ويندوز الحديثة"""
    payloads = [png_bytes(im) for im in images]
    count = len(images)
    header = struct.pack("<HHH", 0, 1, count)
    offset = 6 + 16 * count

    directory = b""
    for image, data in zip(images, payloads):
        side = 0 if image.width() >= 256 else image.width()
        directory += struct.pack("<BBBBHHII", side, side, 0, 0, 1, 32,
                                 len(data), offset)
        offset += len(data)

    with open(path, "wb") as handle:
        handle.write(header + directory + b"".join(payloads))


images = [render(s) for s in SIZES]
target = os.path.join(OUT, "app_icon_new.ico")
write_ico(target, images)
print(f"كُتبت الأيقونة: {os.path.getsize(target)} بايت | الأحجام: {SIZES}")

# لوحة معاينة: كل حجم على خلفية فاتحة وأخرى داكنة
preview = QImage(760, 230, QImage.Format_ARGB32)
preview.fill(QColor("#ffffff"))
p = QPainter(preview)
p.fillRect(0, 118, 760, 112, QColor("#1b1b22"))
x = 16
for size, image in zip(SIZES, images):
    shown = image if size <= 96 else image.scaled(96, 96, Qt.KeepAspectRatio,
                                                  Qt.SmoothTransformation)
    p.drawImage(x, 60 - shown.height() // 2, shown)
    p.drawImage(x, 174 - shown.height() // 2, shown)
    p.setPen(QColor("#666"))
    p.drawText(x, 112, f"{size}")
    x += shown.width() + 18
p.end()
preview.save(os.path.join(OUT, "icon_preview.png"))
print("saved icon_preview.png")

zoom = QImage(660, 260, QImage.Format_ARGB32)
zoom.fill(QColor("#ffffff"))
z = QPainter(zoom)
z.fillRect(0, 130, 660, 130, QColor("#1b1b22"))
x = 20
for size in (16, 20, 24, 32, 48):
    image = images[SIZES.index(size)]
    big = image.scaled(110, 110, Qt.KeepAspectRatio, Qt.FastTransformation)
    z.drawImage(x, 8, big)
    z.drawImage(x, 140, big)
    z.setPen(QColor("#444"))
    z.drawText(x + 36, 128, str(size))
    x += 126
z.end()
zoom.save(os.path.join(OUT, "icon_zoom.png"))
print("saved icon_zoom.png")
