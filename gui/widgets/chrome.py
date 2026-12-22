"""Window chrome widgets shared by the ERIS desktop UI."""

import os

from PyQt6.QtCore import QEvent, QPointF, QRect, QRectF, QTimer, Qt, pyqtSignal
from PyQt6.QtGui import (
    QBrush,
    QColor,
    QKeySequence,
    QLinearGradient,
    QPainter,
    QPen,
    QShortcut,
)
from PyQt6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from gui.styles import C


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


class _SnapHint(QWidget):
    """Translucent preview of the snap target shown while dragging.

    It is a frameless, input-transparent, always-on-top overlay so it never
    steals focus or the mouse from the window being dragged.
    """

    def __init__(self):
        super().__init__(
            None,
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowDoesNotAcceptFocus
            | Qt.WindowType.WindowTransparentForInput,
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self._fill = QColor(C.PRI_LIGHT)
        self._fill.setAlpha(55)
        self._border = QColor(C.PRI_LIGHT)
        self._border.setAlpha(200)

    def show_at(self, rect: QRect):
        self.setGeometry(rect)
        self.show()
        self.raise_()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        r = self.rect().adjusted(2, 2, -2, -2)
        p.setBrush(QBrush(self._fill))
        pen = QPen(self._border)
        pen.setWidth(2)
        p.setPen(pen)
        p.drawRoundedRect(r, 10, 10)


class _SubtitleLabel(QLabel):
    """Subtle subtitle under the orb with ERIS's latest words; fades when idle."""

    MAX_CHARS = 180
    IDLE_MS = 7000

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("erisSubtitle")
        self.setWordWrap(True)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setStyleSheet(
            "#erisSubtitle { color: #d4d4d8; background: transparent;"
            " font-size: 15px; padding: 4px 48px 18px 48px; }"
        )
        self.setMaximumHeight(90)
        self._hide_timer = QTimer(self)
        self._hide_timer.setSingleShot(True)
        self._hide_timer.setInterval(self.IDLE_MS)
        self._hide_timer.timeout.connect(self.clear_text)
        self.hide()

    def show_text(self, text: str):
        text = " ".join(str(text or "").split())
        if not text:
            return
        if len(text) > self.MAX_CHARS:
            text = "…" + text[-self.MAX_CHARS:].lstrip()
        self.setText(text)
        self.show()
        self._hide_timer.start()

    def clear_text(self):
        self._hide_timer.stop()
        self.setText("")
        self.hide()


class _WindowTitleBar(QWidget):
    """Thin drag bar for the frameless main window.

    Drag anywhere on the bar to move the window (snapping to screen edges
    like a normal window), double click to toggle fullscreen, and use the
    two buttons to minimize or quit. It dims out of the way (transparent)
    until the pointer enters it.
    """

    def __init__(self, host):
        super().__init__(host)
        self._host = host
        self._drag_offset = None
        self._drag_moved = False
        self.setObjectName("erisTitleBar")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setFixedHeight(36)
        self.setCursor(Qt.CursorShape.OpenHandCursor)

        lay = QHBoxLayout(self)
        lay.setContentsMargins(14, 0, 8, 0)
        lay.setSpacing(6)

        self._title = QLabel("ERIS")
        self._title.setObjectName("erisTitle")
        self._title.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        lay.addWidget(self._title)

        # Live status pill: colored dot + state label
        self._status = QWidget()
        self._status.setObjectName("erisStatus")
        self._status.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self._status.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        s_lay = QHBoxLayout(self._status)
        s_lay.setContentsMargins(10, 3, 12, 3)
        s_lay.setSpacing(7)
        self._status_dot = QLabel()
        self._status_dot.setFixedSize(8, 8)
        self._status_text = QLabel()
        self._status_text.setObjectName("erisStatusText")
        s_lay.addWidget(self._status_dot)
        s_lay.addWidget(self._status_text)
        lay.addSpacing(6)
        lay.addWidget(self._status)
        lay.addStretch(1)

        self._btn_mute = self._make_button(self._ICONS["mic"], False)
        self._btn_mute.setCheckable(True)
        self._btn_mute.clicked.connect(lambda _=False: host._toggle_mute())
        lay.addWidget(self._btn_mute)

        self._btn_settings = self._make_button(self._ICONS["settings"], False)
        self._btn_settings.setToolTip("Configuraci\u00f3n")
        self._btn_settings.clicked.connect(lambda _=False: host._open_settings())
        lay.addWidget(self._btn_settings)

        self._btn_full = self._make_button(self._ICONS["full"], False)
        self._btn_full.setToolTip("Pantalla completa (F11)")
        self._btn_full.clicked.connect(lambda _=False: host._toggle_fullscreen())
        lay.addWidget(self._btn_full)

        lay.addSpacing(4)
        self._btn_min = self._make_button(self._ICONS["min"], False)
        self._btn_min.setToolTip("Minimizar")
        self._btn_min.clicked.connect(lambda _=False: host.showMinimized())
        lay.addWidget(self._btn_min)

        self._btn_close = self._make_button(self._ICONS["close"], True)
        self._btn_close.setToolTip("Cerrar ERIS")
        self._btn_close.clicked.connect(lambda _=False: host._quit_app())
        lay.addWidget(self._btn_close)

        self.setStyleSheet(
            f"""
            #erisTitleBar {{ background: #000000; border: none; }}
            #erisTitleBar[hovered="true"] {{
                background-color: #0b0b0f;
                border-bottom: 1px solid #1c1c24;
            }}
            #erisTitle {{
                color: #f4f4f5; background: transparent;
                font-size: 12px; font-weight: 700; letter-spacing: 4px;
            }}
            #erisStatus {{
                background: #111116; border: 1px solid #22222b; border-radius: 11px;
            }}
            #erisStatusText {{
                color: #a1a1aa; background: transparent; font-size: 11px; font-weight: 600;
            }}
            QPushButton#erisTbBtn, QPushButton#erisTbClose {{
                color: #a1a1aa; background: transparent; border: none;
                border-radius: 8px; font-family: {self._ICON_FONT}; font-size: 13px;
            }}
            QPushButton#erisTbBtn:hover {{ color: #ffffff; background: #1d1d24; }}
            QPushButton#erisTbBtn:checked {{ color: #f87171; background: #2a1215; }}
            QPushButton#erisTbClose:hover {{ color: #ffffff; background: #c42b1c; }}
            """
        )
        self.set_status("IDLE")

    # Segoe Fluent/MDL2 icon glyphs on Windows; plain symbols elsewhere.
    _WIN_ICONS = {"mic": "\ue720", "settings": "\ue713", "full": "\ue740",
                  "min": "\ue921", "close": "\ue8bb"}
    _TEXT_ICONS = {"mic": "\u25cf", "settings": "\u2699", "full": "\u2922",
                   "min": "\u2013", "close": "\u2715"}
    _ICONS = _WIN_ICONS if os.name == "nt" else _TEXT_ICONS
    _ICON_FONT = "'Segoe Fluent Icons', 'Segoe MDL2 Assets'" if os.name == "nt" else "sans-serif"

    _STATUS = {
        "IDLE": ("En espera", "#71717a"),
        "INITIATING": ("Iniciando", "#a1a1aa"),
        "LISTENING": ("Escuchando", "#4ade80"),
        "THINKING": ("Pensando", "#fbbf24"),
        "SPEAKING": ("Hablando", "#60a5fa"),
        "MUTED": ("Silenciada", "#f87171"),
        "ERROR": ("Error", "#ef4444"),
    }

    def set_status(self, state: str):
        """Update the status pill and the mute button from an ERIS state."""
        key = str(state).upper()
        label, color = self._STATUS.get(key, self._STATUS["IDLE"])
        self._status_text.setText(label)
        self._status_dot.setStyleSheet(f"background: {color}; border-radius: 4px;")
        muted = key == "MUTED"
        self._btn_mute.setChecked(muted)
        self._btn_mute.setToolTip(
            "Activar micr\u00f3fono (Ctrl+M)" if muted else "Silenciar micr\u00f3fono (Ctrl+M)")

    def _make_button(self, text: str, is_close: bool) -> QPushButton:
        btn = QPushButton(text)
        btn.setObjectName("erisTbClose" if is_close else "erisTbBtn")
        btn.setFixedSize(34, 26)
        btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        return btn

    def _repolish(self):
        style = self.style()
        if style is not None:
            style.unpolish(self)
            style.polish(self)

    def enterEvent(self, e):
        self.setProperty("hovered", True)
        self._repolish()
        super().enterEvent(e)

    def leaveEvent(self, e):
        self.setProperty("hovered", False)
        self._repolish()
        super().leaveEvent(e)

    def mousePressEvent(self, e):
        if e.button() != Qt.MouseButton.LeftButton:
            return super().mousePressEvent(e)
        self._drag_offset = (
            e.globalPosition().toPoint() - self._host.frameGeometry().topLeft()
        )
        self._drag_moved = False
        self.setCursor(Qt.CursorShape.ClosedHandCursor)
        e.accept()

    def mouseMoveEvent(self, e):
        if self._drag_offset is not None and (e.buttons() & Qt.MouseButton.LeftButton):
            self._host.move(e.globalPosition().toPoint() - self._drag_offset)
            self._drag_moved = True
            self._host._update_snap_hint(e.globalPosition().toPoint())
            e.accept()
            return
        super().mouseMoveEvent(e)

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton and self._drag_offset is not None:
            self._drag_offset = None
            self.setCursor(Qt.CursorShape.OpenHandCursor)
            moved = self._drag_moved
            self._drag_moved = False
            self._host._hide_snap_hint()
            if moved:
                self._host._maybe_snap(e.globalPosition().toPoint())
            e.accept()
            return
        super().mouseReleaseEvent(e)

    def mouseDoubleClickEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self._host._hide_snap_hint()
            self._host._toggle_fullscreen()
            e.accept()
            return
        super().mouseDoubleClickEvent(e)
