"""The offers that take the place of the page while he writes in the line of the bar."""
from __future__ import annotations

from PyQt6.QtCore import QRectF, Qt, pyqtSignal
from PyQt6.QtGui import QPainter, QPainterPath
from PyQt6.QtWidgets import QWidget

from core.bar_find import Offer
from gui.widgets.bar_parts import CARD, DIM, RAISED, TEXT, Sized, accent, icon, write

ROWS, TALL, GAP = 4, 38, 5


class Finds(Sized, QWidget):
    """Two columns; the first one is always to ask her, and it is the one Enter takes unless he moves."""

    picked = pyqtSignal(object)     # an Offer
    asked = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.offers, self.at, self.text, self.faces = [], 0, "", {}
        self.hide()

    def put(self, text: str, offers: list) -> None:
        kept = self.offers[self.at - 1] if 0 < self.at <= len(self.offers) else None
        self.text, self.offers = text, list(offers)
        self.at = self.offers.index(kept) + 1 if kept in self.offers else 0
        self.update()

    def move_by(self, step: int) -> None:
        self.at = (self.at + step) % (len(self.offers) + 1)
        self.update()

    def take(self) -> None:
        """Do the one that is marked."""
        self.asked.emit() if not self.at else self.picked.emit(self.offers[self.at - 1])

    def box(self, at: int) -> QRectF:
        wide = (self.width() - 10) / 2
        return QRectF(at // ROWS * (wide + 10), at % ROWS * (TALL + GAP), wide, TALL)

    def under(self, spot) -> int | None:
        return next((at for at in range(len(self.offers) + 1) if self.box(at).contains(spot)), None)

    def mouseMoveEvent(self, event):  # noqa: N802 (Qt name)
        at = self.under(self.spot(event))
        if at is not None and at != self.at:
            self.at = at
            self.update()

    def mousePressEvent(self, event):  # noqa: N802
        event.accept()  # it is not the bar that is being dragged

    def mouseReleaseEvent(self, event):  # noqa: N802
        at = self.under(self.spot(event))
        if at is not None and event.button() == Qt.MouseButton.LeftButton:
            self.at = at
            self.take()

    def paintEvent(self, _event):  # noqa: N802
        p = self.painter()
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        ask = Offer("ask", "", f"Pedirle a Eris «{self.text}»", "Enter" if not self.at else "", "send")
        for at, offer in enumerate([ask, *self.offers]):
            box, marked = self.box(at), at == self.at
            path = QPainterPath()
            path.addRoundedRect(box, 12, 12)
            p.fillPath(path, RAISED if marked else CARD)
            spot = QRectF(box.left() + 12, box.top() + (TALL - 20) / 2, 20, 20)
            face = self.faces.get(offer.what) if offer.kind == "app" else None
            if face is not None:
                p.drawImage(spot, face, QRectF(face.rect()))
            else:
                icon(p, offer.drawing or "grid", spot.adjusted(1, 1, -1, -1), accent() if marked else DIM)
            hint = 74 if offer.hint else 0
            write(p, offer.words, QRectF(box.left() + 42, box.top(), box.width() - 54 - hint, TALL), 13.5, TEXT, marked or offer.kind == "sum")
            if hint:
                write(p, "Enter" if marked else offer.hint, QRectF(box.right() - 12 - hint, box.top(), hint, TALL), 11.5, DIM,
                      align=Qt.AlignmentFlag.AlignRight)
        p.end()
