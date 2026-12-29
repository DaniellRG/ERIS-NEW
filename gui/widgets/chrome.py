"""Window chrome widgets shared by the ERIS desktop UI."""


from PyQt6.QtCore import QEvent, QPointF, QRectF, QTimer, Qt, pyqtSignal
from PyQt6.QtGui import (
    QColor,
    QKeySequence,
    QLinearGradient,
    QPainter,
    QPen,
    QShortcut,
)
from PyQt6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)



class _QuickMessage(QWidget):
    """Small one-line bar to write to ERIS when you cannot talk.

    No chat history: you type, press Enter, and ERIS answers by voice like
    any other turn. Esc or the x closes it; drag it from its edge.
    """

    _W, _H = 440, 54
    SENT_HINT = "Enviado: te contesto por voz"
    PLACEHOLDER = "Escribile a ERIS..."

    def __init__(self, on_command=None, parent=None, anchor=None):
        super().__init__(parent)
        self._on_command = on_command
        self._drag = None
        self.setWindowTitle("Mensaje a ERIS")
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setFixedSize(self._W, self._H)
        row = QHBoxLayout(self)
        row.setContentsMargins(20, 9, 9, 9)
        row.setSpacing(8)
        self._inp = QLineEdit()
        self._inp.setPlaceholderText(self.PLACEHOLDER)
        self._inp.setStyleSheet(
            "QLineEdit{background:transparent;border:none;color:#e6ebf5;"
            "font-family:'Segoe UI';font-size:14px;selection-background-color:#2d6fb0;}"
        )
        self._inp.returnPressed.connect(self._send)
        self._inp.installEventFilter(self)
        row.addWidget(self._inp, 1)
        self._btn = QPushButton("\u27a4")
        self._btn.setToolTip("Enviar (Enter)")
        self._btn.setFixedSize(36, 36)
        self._btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._btn.setStyleSheet(
            "QPushButton{background:#1f5f9e;color:#fff;border:none;border-radius:18px;font-size:15px;}"
            "QPushButton:hover{background:#2b7cc9;}QPushButton:pressed{background:#184a7a;}"
        )
        self._btn.clicked.connect(self._send)
        row.addWidget(self._btn)
        close = QPushButton("\u00d7")
        close.setToolTip("Cerrar (Esc)")
        close.setFixedSize(24, 24)
        close.setCursor(Qt.CursorShape.PointingHandCursor)
        close.setStyleSheet(
            "QPushButton{background:transparent;color:#8792a6;border:none;font-size:17px;}"
            "QPushButton:hover{color:#ffffff;}"
        )
        close.clicked.connect(self.close)
        row.addWidget(close)
        QShortcut(QKeySequence("Escape"), self).activated.connect(self.close)
        self._hint_timer = QTimer(self)
        self._hint_timer.setSingleShot(True)
        self._hint_timer.timeout.connect(lambda: self._inp.setPlaceholderText(self.PLACEHOLDER))
        self._place(anchor)

    def _place(self, anchor):
        """Above the small orb when it is on screen, else bottom centre."""
        from PyQt6.QtWidgets import QApplication as _QA
        area = _QA.primaryScreen().availableGeometry()
        if anchor is not None:
            x = anchor.center().x() - self._W // 2
            y = anchor.top() - self._H + 40
            if y < area.top():
                y = anchor.bottom() - 40
        else:
            x = area.center().x() - self._W // 2
            y = area.bottom() - self._H - 40
        x = max(area.left() + 8, min(x, area.right() - self._W - 8))
        y = max(area.top() + 8, min(y, area.bottom() - self._H - 8))
        self.move(x, y)

    def open(self):
        self.show()
        self.raise_()
        self.activateWindow()
        self._inp.setFocus()

    def _send(self):
        text = self._inp.text().strip()
        if not text:
            return
        self._inp.clear()
        if self._on_command:
            self._on_command(text)
        self._inp.setPlaceholderText(self.SENT_HINT)
        self._hint_timer.start(2500)

    def eventFilter(self, obj, e):
        if obj is self._inp and e.type() in (QEvent.Type.FocusIn, QEvent.Type.FocusOut):
            self.update()  # the border lights up while you type
        return super().eventFilter(obj, e)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        grad = QLinearGradient(0, 0, 0, self.height())
        grad.setColorAt(0, QColor(24, 30, 42, 238))
        grad.setColorAt(1, QColor(10, 13, 20, 238))
        p.setBrush(grad)
        focus = self._inp.hasFocus()
        p.setPen(QPen(QColor(110, 170, 235, 170) if focus else QColor(185, 200, 225, 90), 1.2))
        radius = rect.height() / 2
        p.drawRoundedRect(rect, radius, radius)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(110, 170, 235, 220) if focus else QColor(185, 200, 225, 140))
        p.drawEllipse(QPointF(11, rect.center().y()), 2.5, 2.5)
        p.end()

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self._drag = e.globalPosition().toPoint() - self.frameGeometry().topLeft()

    def mouseMoveEvent(self, e):
        if self._drag is not None and e.buttons() & Qt.MouseButton.LeftButton:
            self.move(e.globalPosition().toPoint() - self._drag)

    def mouseReleaseEvent(self, e):
        self._drag = None


class _FloatingTerminal(QWidget):
    """Terminal petal: the permission gate judges each command as ``shell_session``.

    Only an allowed command runs (cmd, 15 s timeout). The check and the command
    run on a worker thread (the gate may ask the owner) and the answer comes
    back to the window through ``_answered``.
    """

    _answered = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Terminal - ERIS")
        self.setWindowFlags(Qt.WindowType.Window | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.WindowCloseButtonHint)
        self.setFixedSize(540, 360)
        self.setStyleSheet("background:#050505;color:#00ff88;font-family:'Consolas','Courier New',monospace;")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(10, 10, 10, 10)
        lay.setSpacing(6)
        hdr = QLabel("TERMINAL ERIS")
        hdr.setStyleSheet("color:#00cc66;font-weight:bold;font-size:12px;letter-spacing:1px;")
        lay.addWidget(hdr)
        self._out = QTextEdit()
        self._out.setReadOnly(True)
        self._out.setStyleSheet("background:#0a0a0a;border:1px solid #0f4020;border-radius:6px;color:#00ff88;font-size:12px;padding:6px;")
        self._out.append("<span style='color:#00cc66'>[ERIS terminal ready]</span>")
        lay.addWidget(self._out, 1)
        row = QHBoxLayout()
        row.setSpacing(6)
        self._inp = QLineEdit()
        self._inp.setPlaceholderText("$ comando...")
        self._inp.setStyleSheet("background:#0a0a0a;color:#00ff88;border:1px solid #0f4020;border-radius:6px;padding:5px 10px;font-size:12px;")
        self._inp.returnPressed.connect(self._run)
        btn = QPushButton("RUN")
        btn.setFixedSize(44, 30)
        btn.setStyleSheet("background:#0f4020;color:#00ff88;border:none;border-radius:6px;font-size:12px;font-weight:bold;")
        btn.clicked.connect(self._run)
        row.addWidget(self._inp, 1)
        row.addWidget(btn)
        lay.addLayout(row)
        from PyQt6.QtWidgets import QApplication as _QA
        sg = _QA.primaryScreen().geometry()
        self.move((sg.width()-self.width())//2+100, (sg.height()-self.height())//2+60)
        self._answered.connect(self._show_answer)

    @staticmethod
    def _start(fn):
        import threading
        threading.Thread(target=fn, daemon=True, name="eris-terminal-petal").start()

    def _show_answer(self, text):
        import html
        text = (text or "").strip() or "sin salida"
        denied = text.startswith(("[PERMISO DENEGADO]", "[ERROR]"))
        color = "#ff6666" if denied else "#00ff88"
        self._out.append(f"<span style='color:{color};white-space:pre-wrap'>"
                         + html.escape(text) + "</span>")
        sb = self._out.verticalScrollBar()
        if sb: sb.setValue(sb.maximum())

    def _run(self):
        cmd = self._inp.text().strip()
        if not cmd: return
        self._inp.clear()
        import html
        self._out.append("<span style='color:#88ffcc'>$ " + html.escape(cmd) + "</span>")

        def work():
            import subprocess
            from core import agent_architecture
            denied = agent_architecture._permission_denied(
                "shell_session", {"action": "run", "command": cmd, "shell": "cmd"})
            if denied:
                self._answered.emit(denied)
                return
            try:
                r = subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=15)
                answer = "\n".join(x for x in ((r.stdout or "").strip(), (r.stderr or "").strip()) if x)
            except Exception as ex:
                answer = f"[ERROR] {ex}"
            self._answered.emit(answer)
        self._start(work)
    def append_log(self, text):
        self._out.append("<span style='color:#88ddff'>" + text + "</span>")
        sb = self._out.verticalScrollBar()
        if sb: sb.setValue(sb.maximum())
