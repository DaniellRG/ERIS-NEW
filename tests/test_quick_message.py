"""The quick message bar: type to ERIS without a chat window; she answers by voice."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PyQt6.QtCore import QRect
from PyQt6.QtWidgets import QApplication, QTextEdit

import ui


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def bar(app):
    sent = []
    b = ui._QuickMessage(sent.append)
    b.sent = sent
    yield b
    b.close()


def test_it_is_a_small_bar_without_a_chat_history(bar):
    assert bar.height() <= 60
    assert bar.findChildren(QTextEdit) == []


def test_enter_sends_the_text_and_clears_the_field(bar):
    bar._inp.setText("  hola eris  ")
    bar._send()
    assert bar.sent == ["hola eris"]
    assert bar._inp.text() == ""
    assert bar._inp.placeholderText() == ui._QuickMessage.SENT_HINT


def test_an_empty_message_is_not_sent(bar):
    bar._inp.setText("   ")
    bar._send()
    assert bar.sent == []


def test_it_opens_next_to_the_small_orb(app):
    area = QApplication.primaryScreen().availableGeometry()
    orb = QRect(area.center().x() - 100, area.center().y() - 100, 200, 200)
    b = ui._QuickMessage(None, anchor=orb)
    try:
        assert abs(b.geometry().center().x() - orb.center().x()) <= 2
        assert b.geometry().bottom() <= orb.center().y()
    finally:
        b.close()


class _Win:
    on_text_command = None

    def _floating_one(self):
        return None


def test_the_chat_petal_opens_the_bar_once(app):
    w = _Win()
    ui.MainWindow._wheel_chat(w)
    first = w._quick_msg
    ui.MainWindow._wheel_chat(w)
    assert w._quick_msg is first
    first.close()
