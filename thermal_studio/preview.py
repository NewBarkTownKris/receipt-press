"""Receipt proof at paper proportions, with a ruler outside the printable area."""

from PIL import Image, ImageDraw, ImageFont
from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QImage, QPainter
from PySide6.QtWidgets import QAbstractScrollArea, QFrame

from .imaging import DPI, HEAD_DOTS


def tone_strip():
    """A short printable reference for shadows, highlights and small detail."""
    image = Image.new("L", (HEAD_DOTS, 304), 255)
    draw = ImageDraw.Draw(image)
    try:
        title = ImageFont.truetype("DejaVuSans-Bold.ttf", 36)
        label = ImageFont.truetype("DejaVuSans.ttf", 18)
        small = ImageFont.truetype("DejaVuSans.ttf", 15)
    except OSError:
        title = label = small = ImageFont.load_default()
    draw.text((12, 6), "Tone test strip", font=title, fill=0)
    draw.text((14, 57), "Shadows", font=label, fill=0)
    draw.text((498, 57), "Highlights", font=label, fill=0, anchor="rt")
    for step in range(11):
        left = 14 + step * 44
        draw.rectangle((left, 88, left + 43, 138), fill=round(step * 25.5))
    draw.rectangle((14, 88, 497, 138), outline=0)
    for x in range(484):
        draw.line((14 + x, 149, 14 + x, 173), fill=round(255 * x / 483))
    draw.line((14, 193, 497, 193), fill=0, width=2)
    draw.text((14, 207), "Fine lines", font=label, fill=0)
    for index, width in enumerate((1, 2, 3)):
        x = 14 + index * 164
        for dx in range(0, 154, width * 2):
            draw.rectangle((x + dx, 240, x + dx + width - 1, 265), fill=0)
        draw.text((x, 274), f"{width} dot" if width == 1 else f"{width} dots",
                  font=small, fill=0)
    return image.convert("RGB")


def as_qimage(image):
    if image.mode == "RGB":
        return QImage(image.tobytes(), image.width, image.height, image.width * 3,
                      QImage.Format.Format_RGB888).copy()
    gray = image.convert("L")
    return QImage(gray.tobytes(), gray.width, gray.height, gray.width,
                  QImage.Format.Format_Grayscale8).copy()


ZOOM_LEVELS = (25, 50, 75, 100, 150, 200, 300, 400)
_PAPER_DOTS = 80 * DPI / 25.4


class ReceiptPreview(QAbstractScrollArea):
    zoomChanged = Signal(str)
    zoomStepsAvailable = Signal(bool, bool)

    def __init__(self):
        super().__init__()
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setAccessibleName("Receipt preview")
        self.setAccessibleDescription("Scroll or drag to pan. Hold Ctrl and scroll to zoom.")
        self.setMinimumSize(100, 80)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.picture = QImage()
        self.message = ""
        self.zoom_mode = "fit"
        self._scale = 1.0
        self._origin = QPointF()  # Roll's left edge and first ink row, before scrolling.
        self._drag_start = None
        self._wheel_steps = 0.0

    def set_image(self, image=None, message=""):
        self.picture = as_qimage(image) if image is not None else QImage()
        self.message = message
        self.update_extent()

    def set_zoom(self, mode, anchor=None):
        mode = str(mode)
        if mode == self.zoom_mode:
            return
        if mode not in ("fit", "width") and mode not in map(str, ZOOM_LEVELS):
            raise ValueError(f"Unknown preview zoom: {mode}")
        if anchor is None:
            anchor = QPointF(self.viewport().rect().center())
        # Keep the same point on the paper underneath the mouse or viewport center.
        paper_point = (anchor - self.paper_origin()) / self._scale
        self.zoom_mode = mode
        self.update_extent()
        scroll = self._origin + paper_point * self._scale - anchor
        self.horizontalScrollBar().setValue(round(scroll.x()))
        self.verticalScrollBar().setValue(round(scroll.y()))
        self.zoomChanged.emit(mode)

    def step_zoom(self, direction, anchor=None):
        percent = round(self._scale * 100, 6)
        if direction > 0:
            next_level = next((n for n in ZOOM_LEVELS if n > percent), None)
        else:
            next_level = next((n for n in reversed(ZOOM_LEVELS) if n < percent), None)
        if next_level is not None:
            self.set_zoom(next_level, anchor)

    def paper_origin(self):
        return self._origin - QPointF(self.horizontalScrollBar().value(), self.verticalScrollBar().value())

    def update_extent(self):
        # Start from the viewport *without* scrollbars. Using its current size
        # here can trap both bars on screen after zooming out at a close fit.
        available = self.maximumViewportSize()
        width, height = max(1, available.width()), max(1, available.height())
        horizontal, vertical = self.horizontalScrollBar(), self.verticalScrollBar()
        vbar_width = vertical.sizeHint().width()
        hbar_height = horizontal.sizeHint().height()
        gutter = min(118, width // 3)
        ends = min(86, height // 3)
        rows = max(1, self.picture.height())
        width_scale = max(1, width - gutter) / _PAPER_DOTS
        height_scale = max(1, height - ends) / rows
        if self.zoom_mode == "fit":
            self._scale = min(width_scale, height_scale)
        elif self.zoom_mode == "width":
            self._scale = width_scale
            if width_scale > height_scale:
                # Near the fit boundary the scrollbar itself can make the image
                # short enough to fit. Use the whole available height in that case.
                narrower = max(1, width - gutter - vbar_width) / _PAPER_DOTS
                self._scale = max(narrower, height_scale)
        else:
            self._scale = int(self.zoom_mode) / 100

        paper_width = _PAPER_DOTS * self._scale
        content_width = round(paper_width + gutter)
        content_height = round(rows * self._scale + ends)
        needs_h = content_width > width
        needs_v = content_height > height - (hbar_height if needs_h else 0)
        needs_h = content_width > width - (vbar_width if needs_v else 0)
        page_w = max(1, width - (vbar_width if needs_v else 0))
        page_h = max(1, height - (hbar_height if needs_h else 0))
        self._origin = QPointF((max(content_width, page_w) - paper_width) / 2, ends / 2)
        for bar, page, extent in ((horizontal, page_w, content_width), (vertical, page_h, content_height)):
            bar.setPageStep(page)
            bar.setRange(0, max(0, extent - page) if not self.picture.isNull() else 0)
        percent = round(self._scale * 100, 6)
        has_image = not self.picture.isNull()
        self.zoomStepsAvailable.emit(has_image and percent > ZOOM_LEVELS[0],
                                     has_image and percent < ZOOM_LEVELS[-1])
        self.update_cursor()
        self.viewport().update()

    def update_cursor(self):
        if self._drag_start is not None:
            cursor = Qt.CursorShape.ClosedHandCursor
        elif self.horizontalScrollBar().maximum() or self.verticalScrollBar().maximum():
            cursor = Qt.CursorShape.OpenHandCursor
        else:
            cursor = Qt.CursorShape.ArrowCursor
        self.viewport().setCursor(cursor)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.update_extent()

    def scrollContentsBy(self, dx, dy):
        self.viewport().update()

    def wheelEvent(self, event):
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier and not self.picture.isNull():
            delta = event.angleDelta().y() / 120 or event.pixelDelta().y() / 40
            self._wheel_steps += delta
            steps = int(self._wheel_steps)
            self._wheel_steps -= steps
            for _ in range(abs(steps)):
                self.step_zoom(steps, event.position())
            event.accept()
        else:
            self._wheel_steps = 0.0
            super().wheelEvent(event)

    def mousePressEvent(self, event):
        if (event.button() == Qt.MouseButton.LeftButton
                and (self.horizontalScrollBar().maximum() or self.verticalScrollBar().maximum())):
            self.setFocus(Qt.FocusReason.MouseFocusReason)
            self._drag_start = event.position()
            self._drag_scroll = QPointF(self.horizontalScrollBar().value(), self.verticalScrollBar().value())
            self.update_cursor()
            event.accept()
        else:
            super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self._drag_start is None:
            super().mouseMoveEvent(event)
            return
        scroll = self._drag_scroll + self._drag_start - event.position()
        self.horizontalScrollBar().setValue(round(scroll.x()))
        self.verticalScrollBar().setValue(round(scroll.y()))
        event.accept()

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self._drag_start is not None:
            self._drag_start = None
            self.update_cursor()
            event.accept()
        else:
            super().mouseReleaseEvent(event)

    def paintEvent(self, event):
        painter = QPainter(self.viewport())
        painter.fillRect(self.viewport().rect(), QColor("#dce3df"))
        if self.picture.isNull():
            painter.setPen(QColor("#324840"))
            area = self.viewport().rect().adjusted(28, 12, -28, -12)
            painter.drawText(area, Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap, self.message)
            return
        scale = self._scale
        paper_width = _PAPER_DOTS * scale
        origin = self.paper_origin()
        x, y = origin.x(), origin.y()
        ink_width = HEAD_DOTS * scale
        ink_height = self.picture.height() * scale
        paper = QRectF(x, y - 10, paper_width, ink_height + 20)
        painter.fillRect(paper.translated(0, 2), QColor("#b3bfb9"))
        painter.fillRect(paper, Qt.GlobalColor.white)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, scale < 1)
        painter.drawImage(QRectF(x + (paper_width - ink_width) / 2, y, ink_width, ink_height), self.picture)
        painter.setPen(QColor("#4b6157"))
        ruler_font = QFont(self.font())
        ruler_font.setPixelSize(11)
        painter.setFont(ruler_font)
        # Keep ruler labels separate even for a two-metre receipt fitted to the window.
        mm = next((n for n in (10, 20, 50, 100, 200, 500, 1000) if n * DPI / 25.4 * scale >= 25), 2000)
        step = mm * DPI / 25.4 * scale
        for i in range(max(0, int(-y / step)), min(int(ink_height / step) + 1,
                       int((self.viewport().height() - y) / step) + 1)):
            tick_y = y + i * step
            painter.drawLine(QPointF(x - 9, tick_y), QPointF(x - 3, tick_y))
            painter.drawText(QRectF(x - 57, tick_y - 9, 44, 18),
                             Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                             "0 mm" if i == 0 else str(i * mm))
