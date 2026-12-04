#!/usr/bin/env python3
"""
VoicePanel for Windows 11 — 4-Track Audio Editor & Microphone Studio (PySide6)
Native Windows 11 port of VoicePanel featuring 4 stereo tracks, direct WASAPI/PortAudio
microphone capture & overdubbing, interactive waveform editing with Undo/Redo,
drag-and-drop import, .vpanel session save/load, multi-format export, and the signature
PythonPanel dark-neon UI (+ Light Mode) with the studio mic yoga-pad SVG watermark.
"""

from __future__ import annotations

import ctypes
import os
import sys
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import numpy as np
from PySide6.QtCore import (
    QByteArray,
    QPointF,
    QRectF,
    QSize,
    Qt,
    QTimer,
    Signal,
)
from PySide6.QtGui import (
    QAction,
    QBrush,
    QCloseEvent,
    QColor,
    QDragEnterEvent,
    QDropEvent,
    QFont,
    QIcon,
    QKeyEvent,
    QKeySequence,
    QLinearGradient,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QPolygonF,
    QShortcut,
    QWheelEvent,
)
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSlider,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from audio_engine import (
    AudioDeviceManager,
    AudioPlayer,
    AudioRecorder,
    AudioTrack,
    DEFAULT_SAMPLE_RATE,
    MultiTrackSession,
    NUM_TRACKS,
    SUPPORTED_AUDIO_EXTS,
    TRACK_COLORS,
    sanitize_hex_color,
)


def resource_path(filename: str) -> str:
    """Resolve bundled data file paths cleanly both from source and PyInstaller."""
    candidates: List[Path] = []
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        candidates.append(Path(meipass) / filename)
    if getattr(sys, "frozen", False):
        exe_dir = Path(sys.executable).resolve().parent
        candidates.append(exe_dir / filename)
        candidates.append(exe_dir / "_internal" / filename)
    candidates.append(Path(__file__).resolve().parent / filename)
    for c in candidates:
        if c.is_file():
            return str(c)
    return str(Path(__file__).resolve().parent / filename)


def hex_to_rgb(hex_color: str) -> Tuple[float, float, float]:
    h = sanitize_hex_color(hex_color).lstrip("#")
    return tuple(int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4))


def format_time(seconds: float) -> str:
    seconds = max(0.0, float(seconds))
    mins = int(seconds // 60)
    secs = seconds - (mins * 60)
    return f"{mins:02d}:{secs:05.2f}"


def _hex_to_colorref(hex_color: str) -> int:
    h = hex_color.lstrip("#")
    r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    return (b << 16) | (g << 8) | r


def apply_win11_dwm_frame(widget: QWidget, dark_mode: bool = True) -> None:
    """Style Windows 11 native window titlebar and neon border via DwmSetWindowAttribute."""
    if sys.platform != "win32":
        return
    try:
        hwnd = int(widget.winId())
        dwmapi = ctypes.windll.dwmapi
        dark = ctypes.c_int(1 if dark_mode else 0)
        dwmapi.DwmSetWindowAttribute(hwnd, 20, ctypes.byref(dark), ctypes.sizeof(dark))

        caption_hex = "#0b0f19" if dark_mode else "#f1f5f9"
        text_hex = "#f8fafc" if dark_mode else "#0f172a"
        border_hex = "#00f0ff" if dark_mode else "#0284c7"

        cap = ctypes.c_int(_hex_to_colorref(caption_hex))
        txt = ctypes.c_int(_hex_to_colorref(text_hex))
        brd = ctypes.c_int(_hex_to_colorref(border_hex))
        dwmapi.DwmSetWindowAttribute(hwnd, 35, ctypes.byref(cap), ctypes.sizeof(cap))
        dwmapi.DwmSetWindowAttribute(hwnd, 36, ctypes.byref(txt), ctypes.sizeof(txt))
        dwmapi.DwmSetWindowAttribute(hwnd, 34, ctypes.byref(brd), ctypes.sizeof(brd))
    except Exception:
        pass


def render_svg_pixmap(svg_file: str, size: int) -> Optional[QPixmap]:
    if not svg_file or not os.path.isfile(svg_file):
        return None
    renderer = QSvgRenderer(svg_file)
    if not renderer.isValid():
        return None
    pm = QPixmap(size, size)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
    renderer.render(p, QRectF(0, 0, size, size))
    p.end()
    return pm


def create_voicepanel_icon() -> QIcon:
    svg_file = resource_path("voicepanel.svg")
    icon = QIcon()
    for sz in (16, 24, 32, 48, 64, 128, 256):
        pm = render_svg_pixmap(svg_file, sz)
        if pm and not pm.isNull():
            icon.addPixmap(pm)
    if icon.isNull():
        ico_file = resource_path("voicepanel.ico")
        if os.path.isfile(ico_file):
            icon = QIcon(ico_file)
    return icon


def export_ico_from_svg(svg_path: str, ico_path: str) -> str:
    """Render voicepanel.svg cleanly into a crisp multi-resolution Windows .ico file."""
    from PIL import Image

    pm = render_svg_pixmap(svg_path, 256)
    if pm is None or pm.isNull():
        raise RuntimeError(f"Could not render SVG: {svg_path}")
    out = Path(ico_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp_png = out.with_suffix(".tmp.png")
    pm.save(str(tmp_png), "PNG")
    try:
        with Image.open(tmp_png) as img:
            img.save(
                out,
                format="ICO",
                sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)],
            )
    finally:
        if tmp_png.exists():
            tmp_png.unlink()
    return str(out)


def make_toolbar_icon(kind: str, color: str = "#e2f2ff", size: int = 16) -> QIcon:
    """Draw sharp DPI-independent vector icons for transport and studio controls."""
    pm = QPixmap(size * 2, size * 2)
    pm.setDevicePixelRatio(2.0)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    c = QColor(color)
    pen = QPen(c, 1.7, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.BrushStyle.NoBrush)
    s = float(size)

    if kind == "new":
        path = QPainterPath()
        path.moveTo(s * 0.24, s * 0.14)
        path.lineTo(s * 0.58, s * 0.14)
        path.lineTo(s * 0.78, s * 0.34)
        path.lineTo(s * 0.78, s * 0.86)
        path.lineTo(s * 0.24, s * 0.86)
        path.closeSubpath()
        p.drawPath(path)
        p.drawLine(QPointF(s * 0.50, s * 0.44), QPointF(s * 0.50, s * 0.72))
        p.drawLine(QPointF(s * 0.36, s * 0.58), QPointF(s * 0.64, s * 0.58))
    elif kind == "open":
        path = QPainterPath()
        path.moveTo(s * 0.12, s * 0.28)
        path.lineTo(s * 0.42, s * 0.28)
        path.lineTo(s * 0.50, s * 0.38)
        path.lineTo(s * 0.88, s * 0.38)
        path.lineTo(s * 0.88, s * 0.80)
        path.lineTo(s * 0.12, s * 0.80)
        path.closeSubpath()
        p.drawPath(path)
    elif kind == "save":
        p.drawRoundedRect(QRectF(s * 0.16, s * 0.16, s * 0.68, s * 0.68), 2.0, 2.0)
        p.drawRect(QRectF(s * 0.30, s * 0.16, s * 0.40, s * 0.24))
        p.drawRect(QRectF(s * 0.28, s * 0.54, s * 0.44, s * 0.30))
    elif kind == "undo":
        p.drawArc(QRectF(s * 0.24, s * 0.32, s * 0.56, s * 0.48), -40 * 16, 175 * 16)
        p.drawLine(QPointF(s * 0.22, s * 0.40), QPointF(s * 0.38, s * 0.24))
        p.drawLine(QPointF(s * 0.22, s * 0.40), QPointF(s * 0.40, s * 0.48))
    elif kind == "redo":
        p.drawArc(QRectF(s * 0.20, s * 0.32, s * 0.56, s * 0.48), 45 * 16, 175 * 16)
        p.drawLine(QPointF(s * 0.78, s * 0.40), QPointF(s * 0.62, s * 0.24))
        p.drawLine(QPointF(s * 0.78, s * 0.40), QPointF(s * 0.60, s * 0.48))
    elif kind == "rew":
        p.setBrush(QBrush(c))
        p.drawLine(QPointF(s * 0.22, s * 0.22), QPointF(s * 0.22, s * 0.78))
        p.setPen(Qt.PenStyle.NoPen)
        poly = QPolygonF([QPointF(s * 0.78, s * 0.20), QPointF(s * 0.32, s * 0.50), QPointF(s * 0.78, s * 0.80)])
        p.drawPolygon(poly)
    elif kind == "end":
        p.setBrush(QBrush(c))
        p.drawLine(QPointF(s * 0.78, s * 0.22), QPointF(s * 0.78, s * 0.78))
        p.setPen(Qt.PenStyle.NoPen)
        poly = QPolygonF([QPointF(s * 0.22, s * 0.20), QPointF(s * 0.68, s * 0.50), QPointF(s * 0.22, s * 0.80)])
        p.drawPolygon(poly)
    elif kind == "play":
        p.setBrush(QBrush(c))
        p.setPen(Qt.PenStyle.NoPen)
        poly = QPolygonF([QPointF(s * 0.26, s * 0.18), QPointF(s * 0.82, s * 0.50), QPointF(s * 0.26, s * 0.82)])
        p.drawPolygon(poly)
    elif kind == "stop":
        p.setBrush(QBrush(c))
        p.setPen(Qt.PenStyle.NoPen)
        p.drawRoundedRect(QRectF(s * 0.24, s * 0.24, s * 0.52, s * 0.52), 2.0, 2.0)
    elif kind == "loop":
        p.drawRoundedRect(QRectF(s * 0.18, s * 0.30, s * 0.64, s * 0.40), 4.5, 4.5)
        p.drawLine(QPointF(s * 0.64, s * 0.20), QPointF(s * 0.76, s * 0.30))
        p.drawLine(QPointF(s * 0.64, s * 0.40), QPointF(s * 0.76, s * 0.30))
        p.drawLine(QPointF(s * 0.36, s * 0.60), QPointF(s * 0.24, s * 0.70))
        p.drawLine(QPointF(s * 0.36, s * 0.80), QPointF(s * 0.24, s * 0.70))
    elif kind == "zoom_in":
        p.drawEllipse(QRectF(s * 0.18, s * 0.18, s * 0.50, s * 0.50))
        p.drawLine(QPointF(s * 0.62, s * 0.62), QPointF(s * 0.84, s * 0.84))
        p.drawLine(QPointF(s * 0.43, s * 0.31), QPointF(s * 0.43, s * 0.55))
        p.drawLine(QPointF(s * 0.31, s * 0.43), QPointF(s * 0.55, s * 0.43))
    elif kind == "zoom_out":
        p.drawEllipse(QRectF(s * 0.18, s * 0.18, s * 0.50, s * 0.50))
        p.drawLine(QPointF(s * 0.62, s * 0.62), QPointF(s * 0.84, s * 0.84))
        p.drawLine(QPointF(s * 0.31, s * 0.43), QPointF(s * 0.55, s * 0.43))
    elif kind == "zoom_fit":
        p.drawLine(QPointF(s * 0.18, s * 0.36), QPointF(s * 0.18, s * 0.18))
        p.drawLine(QPointF(s * 0.18, s * 0.18), QPointF(s * 0.36, s * 0.18))
        p.drawLine(QPointF(s * 0.64, s * 0.18), QPointF(s * 0.82, s * 0.18))
        p.drawLine(QPointF(s * 0.82, s * 0.18), QPointF(s * 0.82, s * 0.36))
        p.drawLine(QPointF(s * 0.18, s * 0.64), QPointF(s * 0.18, s * 0.82))
        p.drawLine(QPointF(s * 0.18, s * 0.82), QPointF(s * 0.36, s * 0.82))
        p.drawLine(QPointF(s * 0.64, s * 0.82), QPointF(s * 0.82, s * 0.82))
        p.drawLine(QPointF(s * 0.82, s * 0.82), QPointF(s * 0.82, s * 0.64))
    elif kind == "moon":
        path = QPainterPath()
        path.addEllipse(QRectF(s * 0.20, s * 0.20, s * 0.60, s * 0.60))
        cut = QPainterPath()
        cut.addEllipse(QRectF(s * 0.40, s * 0.14, s * 0.54, s * 0.54))
        crescent = path.subtracted(cut)
        p.setBrush(QBrush(c))
        p.setPen(Qt.PenStyle.NoPen)
        p.drawPath(crescent)
    elif kind == "sun":
        p.drawEllipse(QRectF(s * 0.34, s * 0.34, s * 0.32, s * 0.32))
        for dx, dy in ((0, -1), (0, 1), (-1, 0), (1, 0), (-0.7, -0.7), (0.7, -0.7), (-0.7, 0.7), (0.7, 0.7)):
            p.drawLine(
                QPointF(s * (0.5 + dx * 0.25), s * (0.5 + dy * 0.25)),
                QPointF(s * (0.5 + dx * 0.38), s * (0.5 + dy * 0.38)),
            )
    elif kind == "menu":
        p.drawLine(QPointF(s * 0.20, s * 0.30), QPointF(s * 0.80, s * 0.30))
        p.drawLine(QPointF(s * 0.20, s * 0.50), QPointF(s * 0.80, s * 0.50))
        p.drawLine(QPointF(s * 0.20, s * 0.70), QPointF(s * 0.80, s * 0.70))
    elif kind == "clear":
        p.drawLine(QPointF(s * 0.26, s * 0.26), QPointF(s * 0.74, s * 0.74))
        p.drawLine(QPointF(s * 0.74, s * 0.26), QPointF(s * 0.26, s * 0.74))

    p.end()
    return QIcon(pm)


class NeonComboBox(QComboBox):
    """ComboBox with crisp custom-painted neon chevron arrow."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.dark_mode = True
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        col = QColor("#38bdf8" if self.dark_mode else "#0284c7")
        p.setPen(QPen(col, 1.7, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        cx = float(self.width() - 14)
        cy = float(self.height()) * 0.5
        p.drawLine(QPointF(cx - 4.0, cy - 1.8), QPointF(cx, cy + 2.4))
        p.drawLine(QPointF(cx, cy + 2.4), QPointF(cx + 4.0, cy - 1.8))
        p.end()


class PeakMeter(QWidget):
    """Compact neon LED peak meter widget matching VoicePanel's cyan-emerald-amber-crimson gradient."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.level = 0.0
        self.dark_mode = True
        self.setMinimumSize(72, 14)
        self.setFixedHeight(14)

    def set_level(self, level: float) -> None:
        level = max(0.0, min(1.0, float(level)))
        if abs(level - self.level) > 0.01 or (level == 0.0 and self.level != 0.0):
            self.level = level
            self.update()

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        w = max(1.0, float(self.width()))
        h = max(1.0, float(self.height()))

        bg = QColor("#0a0f1f") if self.dark_mode else QColor("#e0e8f4")
        p.fillRect(QRectF(0, 0, w, h), bg)

        if self.level > 0.005:
            fill_w = w * min(1.0, self.level)
            grad = QLinearGradient(0, 0, w, 0)
            grad.setColorAt(0.0, QColor(0, 240, 255))
            grad.setColorAt(0.65, QColor(16, 185, 129))
            grad.setColorAt(0.85, QColor(245, 158, 11))
            grad.setColorAt(1.0, QColor(244, 63, 94))
            p.fillRect(QRectF(1, 1, max(0.0, fill_w - 2.0), max(1.0, h - 2.0)), QBrush(grad))

        p.setPen(QPen(QColor(56, 189, 248, 90), 1.0))
        p.drawRect(QRectF(0.5, 0.5, w - 1.0, h - 1.0))
        p.end()


class TimelineRuler(QWidget):
    """Interactive time ruler synced with the 4-track waveform viewport."""

    def __init__(self, app_window: "VoicePanelWindow", parent=None):
        super().__init__(parent)
        self.app_window = app_window
        self.setFixedHeight(28)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def _scrub_to_x(self, x: float) -> None:
        sample = self.app_window.x_to_sample(x, self.width())
        self.app_window.set_playhead(sample)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._scrub_to_x(event.position().x())
            event.accept()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if event.buttons() & Qt.MouseButton.LeftButton:
            self._scrub_to_x(event.position().x())
            event.accept()

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        w = max(1.0, float(self.width()))
        h = max(1.0, float(self.height()))
        dark = self.app_window.dark_mode

        p.fillRect(QRectF(0, 0, w, h), QColor("#0d1424") if dark else QColor("#eaf1f9"))

        view_start, view_end = self.app_window.get_view_range()
        sr = self.app_window.session.sample_rate
        span_sec = max(0.05, (view_end - view_start) / float(sr))

        for cand in (0.1, 0.25, 0.5, 1.0, 2.0, 5.0, 10.0, 15.0, 30.0, 60.0, 120.0):
            if span_sec / cand <= 12:
                step_sec = cand
                break
        else:
            step_sec = 300.0

        start_sec = view_start / float(sr)
        end_sec = view_end / float(sr)
        first_tick = int(start_sec / step_sec) * step_sec

        font = QFont("Segoe UI Variable Text", 8)
        font.setWeight(QFont.Weight.DemiBold)
        p.setFont(font)

        tick_pen = QPen(QColor(56, 189, 248, 140 if dark else 180), 1.0)
        text_col = QColor(224, 242, 255, 220) if dark else QColor(15, 23, 42, 220)

        t = first_tick
        while t <= end_sec + step_sec * 0.5:
            s_idx = int(round(t * sr))
            x = self.app_window.sample_to_x(s_idx, int(w))
            if 0 <= x <= w:
                p.setPen(tick_pen)
                p.drawLine(QPointF(x, h - 9), QPointF(x, h))
                lbl = f"{int(t // 60)}:{int(t % 60):02d}" if step_sec >= 1.0 else f"{t:.1f}s"
                p.setPen(text_col)
                p.drawText(QPointF(x + 4, 13), lbl)
            t += step_sec

        # Selection band on ruler
        sel = self.app_window.session.selection
        if sel is not None:
            s0, s1 = sorted(sel)
            x0 = max(0.0, self.app_window.sample_to_x(s0, int(w)))
            x1 = min(w, self.app_window.sample_to_x(s1, int(w)))
            if x1 > x0:
                p.fillRect(QRectF(x0, 0, x1 - x0, h), QColor(0, 240, 255, 64))

        # Playhead triangle marker
        px = self.app_window.sample_to_x(self.app_window.session.playhead_sample, int(w))
        if -8 <= px <= w + 8:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor("#00f0ff"))
            tri = QPolygonF([QPointF(px - 6, 0), QPointF(px + 6, 0), QPointF(px, 11)])
            p.drawPolygon(tri)
            p.setPen(QPen(QColor("#00f0ff"), 1.5))
            p.drawLine(QPointF(px, 10), QPointF(px, h))

        p.setPen(QPen(QColor(0, 240, 255, 78), 1.0))
        p.drawLine(QPointF(0, h - 0.5), QPointF(w, h - 0.5))
        p.end()


class TrackCanvas(QWidget):
    """High-speed QPainter waveform & clip canvas for a single VoicePanel track."""

    def __init__(self, track_index: int, app_window: "VoicePanelWindow", parent=None):
        super().__init__(parent)
        self.track_index = track_index
        self.app_window = app_window
        self._drag_mode: Optional[str] = None
        self._anchor_sample = 0
        self._last_nudge_x = 0.0
        self._nudge_pushed_undo = False
        self._drag_hover = False

        self.setMinimumSize(420, 122)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setAcceptDrops(True)

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if event.mimeData().hasUrls():
            for url in event.mimeData().urls():
                if url.isLocalFile() and os.path.isfile(url.toLocalFile()):
                    self._drag_hover = True
                    self.update()
                    event.acceptProposedAction()
                    return

    def dragLeaveEvent(self, event) -> None:
        self._drag_hover = False
        self.update()

    def dropEvent(self, event: QDropEvent) -> None:
        self._drag_hover = False
        self.update()
        if not event.mimeData().hasUrls():
            return
        for url in event.mimeData().urls():
            if not url.isLocalFile():
                continue
            path = url.toLocalFile()
            if not os.path.isfile(path):
                continue
            if path.lower().endswith(".vpanel"):
                self.app_window.open_project_file(path)
                event.acceptProposedAction()
                return
            self.app_window.import_file_to_track(path, self.track_index)
            event.acceptProposedAction()
            return

    def wheelEvent(self, event: QWheelEvent) -> None:
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            dy = event.angleDelta().y()
            if dy > 0:
                self.app_window.zoom_timeline(factor=0.75)
                event.accept()
                return
            if dy < 0:
                self.app_window.zoom_timeline(factor=1.35)
                event.accept()
                return
        super().wheelEvent(event)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() != Qt.MouseButton.LeftButton:
            return
        self.app_window.select_active_track(self.track_index)
        x = event.position().x()
        sample = self.app_window.x_to_sample(x, self.width())
        shift = bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier)
        track = self.app_window.session.tracks[self.track_index]

        if shift and track.duration_samples > 0:
            self._drag_mode = "nudge"
            self._last_nudge_x = x
            self._nudge_pushed_undo = False
        else:
            self._drag_mode = "select"
            self._anchor_sample = sample
            self.app_window.session.selection = None
            self.app_window.set_playhead(sample)
        event.accept()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if not self._drag_mode:
            return
        w = max(1, self.width())
        x = event.position().x()
        if self._drag_mode == "select":
            cur_s = self.app_window.x_to_sample(x, w)
            if abs(cur_s - self._anchor_sample) > int(self.app_window.session.sample_rate * 0.02):
                self.app_window.session.selection = (
                    min(self._anchor_sample, cur_s),
                    max(self._anchor_sample, cur_s),
                )
            self.app_window.queue_all_redraws()
            self.app_window.update_time_readout()
            event.accept()
        elif self._drag_mode == "nudge":
            dx = x - self._last_nudge_x
            if abs(dx) >= 1.5:
                view_start, view_end = self.app_window.get_view_range()
                samples_per_px = max(1.0, (view_end - view_start) / float(w))
                delta = int(round(dx * samples_per_px))
                if delta != 0:
                    push = not self._nudge_pushed_undo
                    self.app_window.session.nudge_track(self.track_index, delta, push_undo=push)
                    self._nudge_pushed_undo = True
                    self._last_nudge_x = x
                    self.app_window.update_undo_redo_ui()
                    self.app_window.queue_all_redraws()
            event.accept()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if self._drag_mode == "nudge" and self._nudge_pushed_undo:
            self.app_window.update_time_readout()
        self._drag_mode = None
        self._nudge_pushed_undo = False

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

        w = max(1, self.width())
        h = max(1, self.height())
        mid_y = h * 0.5
        session = self.app_window.session
        track: AudioTrack = session.tracks[self.track_index]
        is_active = session.active_track_index == self.track_index
        dark = self.app_window.dark_mode
        rf, gf, bf = hex_to_rgb(track.color_hex)
        ri, gi, bi = int(rf * 255), int(gf * 255), int(bf * 255)

        # 1. Background
        if dark:
            bg = QColor(14, 21, 37) if is_active else QColor(10, 14, 26)
        else:
            bg = QColor(242, 250, 255) if is_active else QColor(255, 255, 255)
        p.fillRect(0, 0, w, h, bg)

        # Center line
        p.setPen(QPen(QColor(ri, gi, bi, 46 if dark else 64), 1.0))
        p.drawLine(QPointF(0, mid_y), QPointF(w, mid_y))

        # 2. VoicePanel Yoga-Pad Studio Mic SVG Watermark
        has_live = self.app_window.recorder.is_recording() and track.armed
        wm_alpha = 0.22 if (track.duration_samples == 0 and not has_live) else 0.08
        wm_pm = self.app_window.get_watermark_pixmap(max(64, int(h * 0.86)))
        if wm_pm is not None and not wm_pm.isNull():
            pw, ph = wm_pm.width(), wm_pm.height()
            wx = w - pw - 20 if track.duration_samples > 0 else (w - pw) * 0.5
            wy = (h - ph) * 0.5
            p.save()
            p.setOpacity(wm_alpha)
            p.drawPixmap(int(wx), int(wy), wm_pm)
            p.restore()

        view_start, view_end = self.app_window.get_view_range()

        # 3. Render track audio clip envelope
        if track.duration_samples > 0:
            x0 = self.app_window.sample_to_x(track.offset_samples, w)
            x1 = self.app_window.sample_to_x(track.end_samples, w)
            cx0 = max(0.0, x0)
            cx1 = min(float(w), x1)
            if cx1 > cx0:
                clip_rect = QRectF(cx0, 4.0, cx1 - cx0, h - 8.0)
                p.fillRect(clip_rect, QColor(ri, gi, bi, 24))
                p.setPen(QPen(QColor(ri, gi, bi, 115), 1.0))
                p.drawRect(clip_rect)

            mins, maxs = track.peak_envelope(view_start, view_end, w)
            amp_scale = (h - 14.0) * 0.5
            alpha_fill = 108 if not track.muted else 40
            alpha_edge = 242 if not track.muted else 90

            # Symmetric filled waveform polygon
            pts: List[QPointF] = [QPointF(float(xi), mid_y - float(maxs[xi]) * amp_scale) for xi in range(w)]
            pts.extend(QPointF(float(xi), mid_y - float(mins[xi]) * amp_scale) for xi in range(w - 1, -1, -1))
            poly = QPolygonF(pts)
            p.setBrush(QColor(ri, gi, bi, alpha_fill))
            p.setPen(QPen(QColor(ri, gi, bi, alpha_edge), 1.1))
            p.drawPolygon(poly)
        elif not has_live:
            font = QFont("Segoe UI Variable Text", 9)
            p.setFont(font)
            hint = f"{track.name} — Press REC (Ctrl+R) to record mic or drop an audio file here"
            p.setPen(QColor(148, 163, 184, 185) if dark else QColor(71, 85, 105, 198))
            p.drawText(QRectF(12, 0, w - 24, h), Qt.AlignmentFlag.AlignCenter, hint)

        # 4. Live crimson recording waveform preview
        if has_live:
            live_samples = self.app_window.recorder.get_live_preview_samples()
            if len(live_samples) > 0:
                rec_start = self.app_window.record_start_sample
                rec_track = AudioTrack(index=self.track_index, samples=live_samples, offset_samples=rec_start)
                mins, maxs = rec_track.peak_envelope(view_start, view_end, w)
                amp_scale = (h - 14.0) * 0.5
                p.setPen(QPen(QColor(244, 63, 94, 230), 1.3))
                for xi in range(w):
                    y_top = mid_y - float(maxs[xi]) * amp_scale
                    y_bot = mid_y - float(mins[xi]) * amp_scale
                    if abs(y_bot - y_top) > 0.5:
                        p.drawLine(QPointF(xi + 0.5, y_top), QPointF(xi + 0.5, y_bot))

        # 5. Time selection highlight
        if session.selection is not None:
            s0, s1 = sorted(session.selection)
            sx0 = max(0.0, self.app_window.sample_to_x(s0, w))
            sx1 = min(float(w), self.app_window.sample_to_x(s1, w))
            if sx1 > sx0:
                p.fillRect(QRectF(sx0, 0, sx1 - sx0, h), QColor(0, 240, 255, 42))
                p.setPen(QPen(QColor(0, 240, 255, 180), 1.0))
                p.drawLine(QPointF(sx0, 0), QPointF(sx0, h))
                p.drawLine(QPointF(sx1, 0), QPointF(sx1, h))

        # 6. Shared playhead line
        px = self.app_window.sample_to_x(session.playhead_sample, w)
        if 0 <= px <= w:
            p.setPen(QPen(QColor(244, 63, 94, 242) if has_live else QColor(0, 240, 255, 235), 1.6))
            p.drawLine(QPointF(px, 0), QPointF(px, h))

        # Drag-drop neon highlight
        if self._drag_hover:
            p.fillRect(QRectF(0, 0, w, h), QColor(0, 240, 255, 36))

        # Outer border highlighting active track
        if self._drag_hover:
            p.setPen(QPen(QColor("#00f0ff"), 2.0, Qt.PenStyle.DashLine))
        elif is_active:
            p.setPen(QPen(QColor(ri, gi, bi, 185), 1.5))
        else:
            p.setPen(QPen(QColor(56, 189, 248, 56), 1.0))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRect(QRectF(0.5, 0.5, w - 1.0, h - 1.0))
        p.end()


class TrackRow(QFrame):
    """Complete control strip + waveform lane for one of the 4 tracks."""

    def __init__(self, track_index: int, app_window: "VoicePanelWindow", parent=None):
        super().__init__(parent)
        self.track_index = track_index
        self.app_window = app_window
        self._syncing = False
        track = app_window.session.tracks[track_index]

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)

        # Left Controls Strip (268px fixed width aligned with ruler header)
        ctrl = QFrame()
        ctrl.setObjectName("TrackControls")
        ctrl.setFixedWidth(268)
        ctrl_lay = QVBoxLayout(ctrl)
        ctrl_lay.setContentsMargins(8, 7, 8, 7)
        ctrl_lay.setSpacing(6)

        # Row 1: Track badge, Editable Name, Import, Clear
        top_row = QHBoxLayout()
        top_row.setContentsMargins(0, 0, 0, 0)
        top_row.setSpacing(5)

        safe_col = sanitize_hex_color(track.color_hex, fallback=TRACK_COLORS[track_index % len(TRACK_COLORS)])
        self.lbl_idx = QLabel(f"T{track_index + 1}")
        self.lbl_idx.setFixedWidth(24)
        self.lbl_idx.setStyleSheet(f"color: {safe_col}; font-weight: 700; font-size: 12.5px;")
        top_row.addWidget(self.lbl_idx)

        self.entry_name = QLineEdit(track.name)
        self.entry_name.setFixedHeight(27)
        self.entry_name.textChanged.connect(self._on_name_changed)
        top_row.addWidget(self.entry_name, 1)

        self.btn_import = QPushButton()
        self.btn_import.setObjectName("MiniIconBtn")
        self.btn_import.setFixedSize(27, 27)
        self.btn_import.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_import.setToolTip(f"Import audio file into Track {track_index + 1}")
        self.btn_import.clicked.connect(lambda: self.app_window.prompt_import_to_track(self.track_index))
        top_row.addWidget(self.btn_import)

        self.btn_clear = QPushButton()
        self.btn_clear.setObjectName("MiniIconBtn")
        self.btn_clear.setFixedSize(27, 27)
        self.btn_clear.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_clear.setToolTip(f"Clear Track {track_index + 1}")
        self.btn_clear.clicked.connect(lambda: self.app_window.clear_track(self.track_index))
        top_row.addWidget(self.btn_clear)

        ctrl_lay.addLayout(top_row)

        # Row 2: ARM, M, S + PeakMeter
        mid_row = QHBoxLayout()
        mid_row.setContentsMargins(0, 0, 0, 0)
        mid_row.setSpacing(4)

        self.btn_arm = QPushButton("● ARM")
        self.btn_arm.setObjectName("ArmBtn")
        self.btn_arm.setCheckable(True)
        self.btn_arm.setChecked(track.armed)
        self.btn_arm.setFixedHeight(25)
        self.btn_arm.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_arm.setToolTip("Arm Track for Microphone Recording")
        self.btn_arm.toggled.connect(self._on_arm_toggled)
        mid_row.addWidget(self.btn_arm)

        self.btn_mute = QPushButton("M")
        self.btn_mute.setObjectName("MuteBtn")
        self.btn_mute.setCheckable(True)
        self.btn_mute.setChecked(track.muted)
        self.btn_mute.setFixedSize(27, 25)
        self.btn_mute.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_mute.setToolTip("Mute Track")
        self.btn_mute.toggled.connect(self._on_mute_toggled)
        mid_row.addWidget(self.btn_mute)

        self.btn_solo = QPushButton("S")
        self.btn_solo.setObjectName("SoloBtn")
        self.btn_solo.setCheckable(True)
        self.btn_solo.setChecked(track.solo)
        self.btn_solo.setFixedSize(27, 25)
        self.btn_solo.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_solo.setToolTip("Solo Track")
        self.btn_solo.toggled.connect(self._on_solo_toggled)
        mid_row.addWidget(self.btn_solo)

        self.meter = PeakMeter()
        mid_row.addWidget(self.meter, 1)

        ctrl_lay.addLayout(mid_row)

        # Row 3: Volume slider + Pan slider
        mix_row = QHBoxLayout()
        mix_row.setContentsMargins(0, 0, 0, 0)
        mix_row.setSpacing(5)

        lbl_vol = QLabel("Vol")
        lbl_vol.setObjectName("TinyLabel")
        mix_row.addWidget(lbl_vol)

        self.scale_vol = QSlider(Qt.Orientation.Horizontal)
        self.scale_vol.setRange(0, 150)
        self.scale_vol.setValue(int(round(track.volume * 100)))
        self.scale_vol.setToolTip("Track Volume (0% - 150%)")
        self.scale_vol.valueChanged.connect(self._on_vol_changed)
        mix_row.addWidget(self.scale_vol, 1)

        lbl_pan = QLabel("Pan")
        lbl_pan.setObjectName("TinyLabel")
        mix_row.addWidget(lbl_pan)

        self.scale_pan = QSlider(Qt.Orientation.Horizontal)
        self.scale_pan.setRange(-100, 100)
        self.scale_pan.setValue(int(round(track.pan * 100)))
        self.scale_pan.setToolTip("Stereo Pan (Left / Center / Right)")
        self.scale_pan.valueChanged.connect(self._on_pan_changed)
        mix_row.addWidget(self.scale_pan, 1)

        ctrl_lay.addLayout(mix_row)
        layout.addWidget(ctrl)

        # Right Waveform Canvas
        self.canvas = TrackCanvas(track_index, app_window)
        layout.addWidget(self.canvas, 1)

    def refresh_icons(self, dark_mode: bool) -> None:
        ic = "#e2f2ff" if dark_mode else "#1e293b"
        self.btn_import.setIcon(make_toolbar_icon("open", ic, 14))
        self.btn_import.setIconSize(QSize(14, 14))
        self.btn_clear.setIcon(make_toolbar_icon("clear", ic, 13))
        self.btn_clear.setIconSize(QSize(13, 13))

    def sync_from_model(self) -> None:
        track = self.app_window.session.tracks[self.track_index]
        self._syncing = True
        try:
            if self.entry_name.text() != track.name:
                self.entry_name.setText(track.name)
            self.btn_arm.setChecked(track.armed)
            self.btn_mute.setChecked(track.muted)
            self.btn_solo.setChecked(track.solo)
            self.scale_vol.setValue(int(round(track.volume * 100)))
            self.scale_pan.setValue(int(round(track.pan * 100)))
            self.meter.dark_mode = self.app_window.dark_mode
            self.meter.update()
        finally:
            self._syncing = False

    def _on_name_changed(self, text: str) -> None:
        if self._syncing:
            return
        self.app_window.session.tracks[self.track_index].name = text

    def _on_arm_toggled(self, checked: bool) -> None:
        if self._syncing:
            return
        if checked:
            self.app_window.arm_track(self.track_index)
        else:
            self.app_window.session.tracks[self.track_index].armed = False
            self.app_window.queue_all_redraws()

    def _on_mute_toggled(self, checked: bool) -> None:
        if self._syncing:
            return
        self.app_window.session.tracks[self.track_index].muted = checked
        self.app_window.queue_all_redraws()

    def _on_solo_toggled(self, checked: bool) -> None:
        if self._syncing:
            return
        self.app_window.session.tracks[self.track_index].solo = checked
        self.app_window.queue_all_redraws()

    def _on_vol_changed(self, value: int) -> None:
        if self._syncing:
            return
        self.app_window.session.tracks[self.track_index].volume = value / 100.0

    def _on_pan_changed(self, value: int) -> None:
        if self._syncing:
            return
        self.app_window.session.tracks[self.track_index].pan = value / 100.0


class VoicePanelWindow(QMainWindow):
    """Main VoicePanel 4-Track Audio Studio Window for Windows 11."""

    APP_NAME = "VoicePanel"
    APP_VERSION = "1.0.0"

    playback_finished_signal = Signal()

    _THEME_PALETTES = {
        True: {
            "win_bg": "#0b0f19",
            "win_fg": "#f8fafc",
            "hb_top": "#111827",
            "hb_bot": "#0b0f19",
            "hb_border": "rgba(0, 240, 255, 0.35)",
            "subtitle_fg": "#38bdf8",
            "btn_bg": "#161f33",
            "btn_fg": "#f8fafc",
            "btn_border": "rgba(56, 189, 248, 0.35)",
            "btn_hover_bg": "#1e2d4a",
            "btn_hover_fg": "#00f0ff",
            "btn_hover_border": "#00f0ff",
            "btn_checked_bg": "#0284c7",
            "btn_checked_fg": "#ffffff",
            "panel_bg": "#0f172a",
            "entry_bg": "#0d1322",
            "entry_fg": "#f8fafc",
            "entry_border": "rgba(56, 189, 248, 0.45)",
            "pop_bg": "#0f172a",
            "pop_fg": "#f8fafc",
            "pop_border": "rgba(0, 240, 255, 0.42)",
            "sel_bg": "#0284c7",
            "sel_fg": "#ffffff",
            "trough_bg": "#162038",
            "muted_fg": "#94a3b8",
        },
        False: {
            "win_bg": "#f1f5f9",
            "win_fg": "#0f172a",
            "hb_top": "#ffffff",
            "hb_bot": "#e2e8f0",
            "hb_border": "rgba(2, 132, 199, 0.35)",
            "subtitle_fg": "#0284c7",
            "btn_bg": "#ffffff",
            "btn_fg": "#0f172a",
            "btn_border": "#cbd5e1",
            "btn_hover_bg": "#e0f2fe",
            "btn_hover_fg": "#0369a1",
            "btn_hover_border": "#0284c7",
            "btn_checked_bg": "#0284c7",
            "btn_checked_fg": "#ffffff",
            "panel_bg": "#e2e8f0",
            "entry_bg": "#ffffff",
            "entry_fg": "#0f172a",
            "entry_border": "#94a3b8",
            "pop_bg": "#ffffff",
            "pop_fg": "#0f172a",
            "pop_border": "#cbd5e1",
            "sel_bg": "#0284c7",
            "sel_fg": "#ffffff",
            "trough_bg": "#cbd5e1",
            "muted_fg": "#475569",
        },
    }

    _watermark_pixmaps: Dict[int, Optional[QPixmap]] = {}

    def __init__(self, initial_files: Optional[List[str]] = None):
        super().__init__()
        self.setWindowTitle(f"{self.APP_NAME} — 4-Track Audio Studio")
        self.setWindowIcon(create_voicepanel_icon())
        self.resize(1220, 760)
        self.setMinimumSize(1020, 620)
        self.setAcceptDrops(True)

        self.dark_mode = True
        self._updating_dark_toggle = False
        self._updating_transport = False

        self.session = MultiTrackSession(sample_rate=DEFAULT_SAMPLE_RATE)
        self.recorder = AudioRecorder(sample_rate=self.session.sample_rate)
        self.player = AudioPlayer(sample_rate=self.session.sample_rate)
        self.record_start_sample = 0
        self.overdub_enabled = True
        self.loop_enabled = False

        self.view_start_sec = 0.0
        self.view_span_sec = 16.0
        self._mic_ids: List[str] = []

        self._ui_timer = QTimer(self)
        self._ui_timer.setInterval(33)
        self._ui_timer.timeout.connect(self._on_ui_tick)
        self.playback_finished_signal.connect(self._on_playback_finished)

        self._build_ui()
        self._setup_shortcuts()
        self._apply_theme(self.dark_mode)
        self.reload_audio_devices(rescan=False)

        if initial_files:
            self._open_initial_files(initial_files)

        self.update_undo_redo_ui()
        self.update_time_readout()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        apply_win11_dwm_frame(self, self.dark_mode)

    @classmethod
    def get_watermark_pixmap(cls, size: int = 128) -> Optional[QPixmap]:
        bucket = max(48, min(320, int(round(size / 16.0) * 16)))
        if bucket not in cls._watermark_pixmaps:
            svg_path = resource_path("voicepanel.svg")
            cls._watermark_pixmaps[bucket] = render_svg_pixmap(svg_path, bucket)
        return cls._watermark_pixmaps[bucket]

    # ------------------------------------------------------------------
    # Theme & Stylesheet
    # ------------------------------------------------------------------
    def _build_qss(self, dark_mode: bool) -> str:
        p = self._THEME_PALETTES[dark_mode]
        clock_fg = "#00f0ff" if dark_mode else "#0369a1"
        return f"""
        QMainWindow, QWidget#CentralRoot {{
            background-color: {p["win_bg"]};
            color: {p["win_fg"]};
            font-family: "Segoe UI Variable Text", "Segoe UI", sans-serif;
            font-size: 12.5px;
        }}
        QFrame#TopBar {{
            background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                stop:0 {p["hb_top"]}, stop:1 {p["hb_bot"]});
            border-bottom: 1px solid {p["hb_border"]};
        }}
        QLabel#AppTitle {{
            font-family: "Segoe UI Variable Display", "Segoe UI", sans-serif;
            font-size: 15px;
            font-weight: 700;
            color: {p["win_fg"]};
        }}
        QLabel#AppSubtitle {{
            font-size: 11px;
            color: {p["subtitle_fg"]};
        }}
        QLabel#RulerHeader {{
            color: {p["subtitle_fg"]};
            font-weight: 700;
            font-size: 11px;
            background-color: {p["panel_bg"]};
            border-bottom: 1px solid {p["hb_border"]};
            border-right: 1px solid {p["hb_border"]};
        }}
        QLabel#TinyLabel {{
            color: {p["muted_fg"]};
            font-size: 11px;
            font-weight: 600;
        }}
        QLabel#TransportClock {{
            font-family: "Cascadia Mono", "Consolas", monospace;
            font-size: 12.5px;
            font-weight: 700;
            color: {clock_fg};
            background-color: {p["panel_bg"]};
            border: 1px solid {p["hb_border"]};
            border-radius: 6px;
            padding: 4px 10px;
        }}
        QLabel#StatusLabel {{
            color: {p["muted_fg"]};
            font-size: 11.5px;
        }}
        QFrame#TrackControls {{
            background-color: {p["panel_bg"]};
            border: 1px solid {p["btn_border"]};
            border-radius: 6px;
        }}
        QPushButton, QToolButton {{
            background-color: {p["btn_bg"]};
            color: {p["btn_fg"]};
            border: 1px solid {p["btn_border"]};
            border-radius: 6px;
            padding: 4px 9px;
            font-weight: 600;
        }}
        QPushButton:hover, QToolButton:hover {{
            background-color: {p["btn_hover_bg"]};
            border-color: {p["btn_hover_border"]};
            color: {p["btn_hover_fg"]};
        }}
        QPushButton:checked, QToolButton:checked {{
            background-color: {p["btn_checked_bg"]};
            border-color: {p["btn_hover_border"]};
            color: {p["btn_checked_fg"]};
        }}
        QPushButton:disabled, QToolButton:disabled {{
            opacity: 0.45;
            color: {p["muted_fg"]};
        }}
        QToolButton::menu-indicator {{
            image: none;
            width: 0px;
        }}
        QPushButton#MiniIconBtn {{
            padding: 2px;
        }}
        QPushButton#ArmBtn, QPushButton#RecBtn {{
            padding: 2px 8px;
            font-weight: 700;
        }}
        QPushButton#ArmBtn:checked, QPushButton#RecBtn:checked {{
            background-color: #e11d48;
            border-color: #fb7185;
            color: #ffffff;
        }}
        QPushButton#MuteBtn {{
            padding: 2px;
            font-weight: 700;
        }}
        QPushButton#MuteBtn:checked {{
            background-color: #d97706;
            border-color: #fbbf24;
            color: #ffffff;
        }}
        QPushButton#SoloBtn {{
            padding: 2px;
            font-weight: 700;
        }}
        QPushButton#SoloBtn:checked {{
            background-color: #0284c7;
            border-color: #00f0ff;
            color: #ffffff;
        }}
        QLineEdit {{
            background-color: {p["entry_bg"]};
            color: {p["entry_fg"]};
            border: 1px solid {p["entry_border"]};
            border-radius: 5px;
            padding: 2px 6px;
        }}
        QLineEdit:focus {{
            border-color: #00f0ff;
        }}
        QComboBox {{
            background-color: {p["btn_bg"]};
            color: {p["btn_fg"]};
            border: 1px solid {p["btn_border"]};
            border-radius: 6px;
            padding: 0px 26px 0px 9px;
            min-height: 29px;
        }}
        QComboBox:hover {{
            border-color: {p["btn_hover_border"]};
        }}
        QComboBox::drop-down {{
            border: none;
            width: 24px;
            background: transparent;
        }}
        QComboBox::down-arrow {{
            image: none;
            border: none;
            width: 0px;
            height: 0px;
        }}
        QComboBox QAbstractItemView {{
            background-color: {p["pop_bg"]};
            color: {p["pop_fg"]};
            border: 1px solid {p["pop_border"]};
            selection-background-color: {p["sel_bg"]};
            selection-color: {p["sel_fg"]};
            outline: none;
        }}
        QCheckBox {{
            color: {p["win_fg"]};
            spacing: 6px;
            font-weight: 600;
        }}
        QSlider::groove:horizontal {{
            background-color: {p["trough_bg"]};
            height: 6px;
            border-radius: 3px;
        }}
        QSlider::sub-page:horizontal {{
            background-color: #0284c7;
            border-radius: 3px;
        }}
        QSlider::handle:horizontal {{
            background-color: #38bdf8;
            border: 1px solid #00f0ff;
            width: 12px;
            height: 12px;
            margin: -4px 0;
            border-radius: 6px;
        }}
        QScrollArea, QWidget#TracksContainer {{
            background-color: {p["win_bg"]};
            border: none;
        }}
        QScrollBar:vertical {{
            background: transparent;
            width: 8px;
        }}
        QScrollBar::handle:vertical {{
            background: rgba(56, 189, 248, 0.40);
            border-radius: 4px;
            min-height: 24px;
        }}
        QScrollBar::handle:vertical:hover {{
            background: rgba(0, 240, 255, 0.72);
        }}
        QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
            height: 0px;
        }}
        QMenu {{
            background-color: {p["pop_bg"]};
            color: {p["pop_fg"]};
            border: 1px solid {p["pop_border"]};
            padding: 4px;
        }}
        QMenu::item {{
            padding: 6px 18px;
            border-radius: 4px;
        }}
        QMenu::item:selected {{
            background-color: {p["sel_bg"]};
            color: {p["sel_fg"]};
        }}
        QToolTip {{
            background-color: {p["pop_bg"]};
            color: {p["pop_fg"]};
            border: 1px solid {p["pop_border"]};
            padding: 4px 7px;
        }}
        """

    def _apply_theme(self, dark_mode: bool) -> None:
        self.dark_mode = bool(dark_mode)
        self.setStyleSheet(self._build_qss(self.dark_mode))
        apply_win11_dwm_frame(self, self.dark_mode)
        self.combo_mic.dark_mode = self.dark_mode
        self._refresh_all_icons()
        for row in self.track_rows:
            row.sync_from_model()
        self.queue_all_redraws()

    def _refresh_all_icons(self) -> None:
        ic = "#e2f2ff" if self.dark_mode else "#0f172a"
        self.btn_new.setIcon(make_toolbar_icon("new", ic, 15))
        self.btn_open.setIcon(make_toolbar_icon("open", ic, 15))
        self.btn_save.setIcon(make_toolbar_icon("save", ic, 15))
        self.btn_undo.setIcon(make_toolbar_icon("undo", ic, 15))
        self.btn_redo.setIcon(make_toolbar_icon("redo", ic, 15))
        self.btn_rew.setIcon(make_toolbar_icon("rew", ic, 15))
        self.btn_end.setIcon(make_toolbar_icon("end", ic, 15))
        self.btn_play.setIcon(make_toolbar_icon("play", ic, 15))
        self.btn_stop.setIcon(make_toolbar_icon("stop", ic, 15))
        self.btn_loop.setIcon(make_toolbar_icon("loop", ic, 15))
        self.btn_z_out.setIcon(make_toolbar_icon("zoom_out", ic, 15))
        self.btn_z_fit.setIcon(make_toolbar_icon("zoom_fit", ic, 15))
        self.btn_z_in.setIcon(make_toolbar_icon("zoom_in", ic, 15))
        self.btn_dark_mode.setIcon(make_toolbar_icon("moon" if self.dark_mode else "sun", ic, 15))
        self.btn_menu.setIcon(make_toolbar_icon("menu", ic, 15))
        for row in self.track_rows:
            row.refresh_icons(self.dark_mode)

    # ------------------------------------------------------------------
    # UI Construction
    # ------------------------------------------------------------------
    def _build_ui(self) -> None:
        central = QWidget()
        central.setObjectName("CentralRoot")
        self.setCentralWidget(central)

        root = QVBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # 1. Top Studio Header Bar
        top_bar = QFrame()
        top_bar.setObjectName("TopBar")
        top_bar.setFixedHeight(52)
        hb = QHBoxLayout(top_bar)
        hb.setContentsMargins(10, 6, 10, 6)
        hb.setSpacing(6)

        # Brand emblem + title
        logo_lbl = QLabel()
        logo_pm = self.get_watermark_pixmap(64)
        if logo_pm:
            logo_lbl.setPixmap(
                logo_pm.scaled(32, 32, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
            )
        logo_lbl.setFixedSize(34, 34)
        hb.addWidget(logo_lbl)

        title_col = QVBoxLayout()
        title_col.setContentsMargins(0, 0, 6, 0)
        title_col.setSpacing(0)
        lbl_title = QLabel(self.APP_NAME)
        lbl_title.setObjectName("AppTitle")
        lbl_sub = QLabel("4-Track Audio Studio")
        lbl_sub.setObjectName("AppSubtitle")
        title_col.addWidget(lbl_title)
        title_col.addWidget(lbl_sub)
        hb.addLayout(title_col)

        # File actions
        self.btn_new = self._make_icon_btn("New 4-Track Project (Ctrl+N)", self.on_new_project)
        self.btn_open = self._make_icon_btn("Open Project (.vpanel) or Import Audio (Ctrl+O)", self.on_open_or_import)
        self.btn_save = self._make_icon_btn("Save VoicePanel Project (.vpanel) (Ctrl+S)", self.on_save_project)
        self.btn_export = QPushButton("Export")
        self.btn_export.setFixedHeight(31)
        self.btn_export.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_export.setToolTip("Export Mixed 4-Track Audio (.wav / .mp3 / .flac / .ogg) (Ctrl+E)")
        self.btn_export.clicked.connect(self.on_export_mix)

        for w in (self.btn_new, self.btn_open, self.btn_save, self.btn_export):
            hb.addWidget(w)

        hb.addSpacing(4)

        # Undo / Redo
        self.btn_undo = self._make_icon_btn("Undo (Ctrl+Z)", self.on_undo)
        self.btn_redo = self._make_icon_btn("Redo (Ctrl+Y)", self.on_redo)
        hb.addWidget(self.btn_undo)
        hb.addWidget(self.btn_redo)

        hb.addSpacing(6)

        # Transport controls
        self.btn_rew = self._make_icon_btn("Move Marker to Beginning (Home / Shift+<)", self.on_rewind)
        self.btn_end = self._make_icon_btn("Move Marker to End (End / Shift+>)", self.on_jump_to_end)

        self.btn_play = self._make_icon_btn("Play / Pause Mix (Space)", None, checkable=True)
        self.btn_play.toggled.connect(self._on_play_toggled)

        self.btn_stop = self._make_icon_btn("Stop Playback / Recording (Esc)", self.stop_all)

        self.btn_record = QPushButton("● REC")
        self.btn_record.setObjectName("RecBtn")
        self.btn_record.setCheckable(True)
        self.btn_record.setFixedHeight(31)
        self.btn_record.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_record.setToolTip("Record Microphone into Armed Track (Ctrl+R)")
        self.btn_record.toggled.connect(self._on_record_toggled)

        self.btn_loop = self._make_icon_btn("Loop Playback", None, checkable=True)
        self.btn_loop.toggled.connect(lambda c: setattr(self, "loop_enabled", c))

        for w in (self.btn_rew, self.btn_end, self.btn_play, self.btn_stop, self.btn_record, self.btn_loop):
            hb.addWidget(w)

        hb.addStretch(1)

        # Microphone input selector
        self.combo_mic = NeonComboBox()
        self.combo_mic.setFixedHeight(31)
        self.combo_mic.setMinimumWidth(185)
        self.combo_mic.setMaximumWidth(260)
        self.combo_mic.setToolTip("Select Microphone Input Source")
        self.combo_mic.currentIndexChanged.connect(self._on_mic_changed)
        hb.addWidget(self.combo_mic)

        # Zoom controls
        self.btn_z_out = self._make_icon_btn("Zoom Out Timeline (Ctrl+-)", lambda: self.zoom_timeline(1.4))
        self.btn_z_fit = self._make_icon_btn("Fit All Tracks to Window", self.zoom_fit)
        self.btn_z_in = self._make_icon_btn("Zoom In Timeline (Ctrl++)", lambda: self.zoom_timeline(0.7))
        for w in (self.btn_z_out, self.btn_z_fit, self.btn_z_in):
            hb.addWidget(w)

        # Dark/Light Mode toggle
        self.btn_dark_mode = self._make_icon_btn("Toggle Dark / Light Mode (Ctrl+Shift+D)", None, checkable=True)
        self.btn_dark_mode.setChecked(True)
        self.btn_dark_mode.toggled.connect(self._on_dark_toggled)
        hb.addWidget(self.btn_dark_mode)

        # Options Menu button
        self.btn_menu = QToolButton()
        self.btn_menu.setFixedSize(32, 31)
        self.btn_menu.setIconSize(QSize(15, 15))
        self.btn_menu.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_menu.setToolTip("VoicePanel Options")
        self.btn_menu.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.btn_menu.setMenu(self._build_options_menu())
        hb.addWidget(self.btn_menu)

        root.addWidget(top_bar)

        # 2. Compact Edit Toolbar + Monospace Transport Clock
        edit_bar = QHBoxLayout()
        edit_bar.setContentsMargins(10, 7, 10, 6)
        edit_bar.setSpacing(6)

        edit_actions = [
            ("Cut", "Cut selected time region (Del)", lambda: self.run_edit("cut")),
            ("Silence", "Mute/Zero selected time region", lambda: self.run_edit("silence")),
            ("Trim", "Keep only selected region on active track", lambda: self.run_edit("trim")),
            ("Copy", "Copy selection (Ctrl+C)", lambda: self.run_edit("copy")),
            ("Paste", "Paste clipboard at playhead (Ctrl+V)", lambda: self.run_edit("paste")),
            ("Fade In", "Apply linear Fade In to selection or track", lambda: self.run_edit("fade_in")),
            ("Fade Out", "Apply linear Fade Out to selection or track", lambda: self.run_edit("fade_out")),
            ("Normalize", "Normalize active track/selection to -1 dBFS", lambda: self.run_edit("normalize")),
            ("Reverse", "Reverse active track/selection", lambda: self.run_edit("reverse")),
        ]
        for label, tip, cb in edit_actions:
            btn = QPushButton(label)
            btn.setFixedHeight(29)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setToolTip(tip)
            btn.clicked.connect(lambda _=False, fn=cb: fn())
            edit_bar.addWidget(btn)

        self.chk_overdub = QCheckBox("Overdub Playback")
        self.chk_overdub.setChecked(True)
        self.chk_overdub.setCursor(Qt.CursorShape.PointingHandCursor)
        self.chk_overdub.setToolTip("Play existing tracks while recording new vocals/audio into the armed track")
        self.chk_overdub.toggled.connect(lambda c: setattr(self, "overdub_enabled", c))
        edit_bar.addSpacing(8)
        edit_bar.addWidget(self.chk_overdub)
        edit_bar.addStretch(1)

        self.lbl_clock = QLabel("00:00.00 / 00:00.00")
        self.lbl_clock.setObjectName("TransportClock")
        edit_bar.addWidget(self.lbl_clock)

        root.addLayout(edit_bar)

        # 3. Ruler Row aligned cleanly over 268px control strips + waveform lanes
        ruler_row = QHBoxLayout()
        ruler_row.setContentsMargins(6, 0, 6, 0)
        ruler_row.setSpacing(4)

        ruler_spacer = QLabel("4-TRACK RACK  (Shift+Drag Clip)")
        ruler_spacer.setObjectName("RulerHeader")
        ruler_spacer.setFixedSize(268, 28)
        ruler_spacer.setAlignment(Qt.AlignmentFlag.AlignCenter)
        ruler_row.addWidget(ruler_spacer)

        self.ruler = TimelineRuler(self)
        ruler_row.addWidget(self.ruler, 1)
        root.addLayout(ruler_row)

        # 4. Scrollable 4-Track Container
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        tracks_container = QWidget()
        tracks_container.setObjectName("TracksContainer")
        tracks_lay = QVBoxLayout(tracks_container)
        tracks_lay.setContentsMargins(6, 6, 6, 6)
        tracks_lay.setSpacing(6)

        self.track_rows: List[TrackRow] = []
        for i in range(NUM_TRACKS):
            row = TrackRow(i, self)
            self.track_rows.append(row)
            tracks_lay.addWidget(row, 1)

        scroll.setWidget(tracks_container)
        root.addWidget(scroll, 1)

        # 5. Status Bar
        status_row = QHBoxLayout()
        status_row.setContentsMargins(12, 4, 12, 6)
        self.lbl_status = QLabel("Ready | Track 1 armed for microphone recording | 48000 Hz Stereo")
        self.lbl_status.setObjectName("StatusLabel")
        status_row.addWidget(self.lbl_status, 1)
        root.addLayout(status_row)

    def _make_icon_btn(self, tooltip: str, cb, checkable: bool = False) -> QPushButton:
        btn = QPushButton()
        btn.setFixedSize(32, 31)
        btn.setIconSize(QSize(15, 15))
        btn.setCheckable(checkable)
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.setToolTip(tooltip)
        if cb is not None:
            btn.clicked.connect(lambda _=False, fn=cb: fn())
        return btn

    def _build_options_menu(self) -> QMenu:
        menu = QMenu(self)
        menu.addAction("Reload Audio Devices", lambda: self.reload_audio_devices(rescan=True))
        menu.addAction("Import Audio to Armed Track...", self.prompt_import_to_armed)
        menu.addAction("Export Mixed Audio...", self.on_export_mix)
        menu.addAction("Clear All Tracks", self.clear_all_tracks)
        menu.addSeparator()

        self.chk_dark_mode = QAction("Dark Mode (Ctrl+Shift+D)", self)
        self.chk_dark_mode.setCheckable(True)
        self.chk_dark_mode.setChecked(True)
        self.chk_dark_mode.toggled.connect(self._on_dark_toggled)
        menu.addAction(self.chk_dark_mode)

        menu.addAction("About VoicePanel", self.on_about)
        return menu

    def _setup_shortcuts(self) -> None:
        bindings = [
            ("Ctrl+R", self.toggle_record),
            ("Ctrl+N", self.on_new_project),
            ("Ctrl+O", self.on_open_or_import),
            ("Ctrl+S", self.on_save_project),
            ("Ctrl+E", self.on_export_mix),
            ("Ctrl+Z", self.on_undo),
            ("Ctrl+Y", self.on_redo),
            ("Ctrl+C", lambda: self.run_edit("copy")),
            ("Ctrl+V", lambda: self.run_edit("paste")),
            ("Ctrl+Shift+D", self.toggle_dark_mode),
            ("Ctrl++", lambda: self.zoom_timeline(0.7)),
            ("Ctrl+=", lambda: self.zoom_timeline(0.7)),
            ("Ctrl+-", lambda: self.zoom_timeline(1.4)),
        ]
        self._shortcuts: List[QShortcut] = []
        for seq, cb in bindings:
            sc = QShortcut(QKeySequence(seq), self)
            sc.activated.connect(cb)
            self._shortcuts.append(sc)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        focused = QApplication.focusWidget()
        key = event.key()
        if isinstance(focused, QLineEdit):
            if key == Qt.Key.Key_Escape:
                focused.clearFocus()
                event.accept()
                return
            super().keyPressEvent(event)
            return

        shift = bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier)
        if key == Qt.Key.Key_Space:
            self.toggle_play()
            event.accept()
            return
        if key == Qt.Key.Key_Escape:
            self.stop_all()
            event.accept()
            return
        if key in (Qt.Key.Key_Home, Qt.Key.Key_Less) or (shift and key == Qt.Key.Key_Comma):
            self.on_rewind()
            event.accept()
            return
        if key in (Qt.Key.Key_End, Qt.Key.Key_Greater) or (shift and key == Qt.Key.Key_Period):
            self.on_jump_to_end()
            event.accept()
            return
        if key == Qt.Key.Key_Delete:
            self.run_edit("cut")
            event.accept()
            return
        super().keyPressEvent(event)

    # Global drag-and-drop onto window
    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if event.mimeData().hasUrls():
            for url in event.mimeData().urls():
                if url.isLocalFile() and os.path.isfile(url.toLocalFile()):
                    event.acceptProposedAction()
                    return

    def dropEvent(self, event: QDropEvent) -> None:
        paths = [
            url.toLocalFile()
            for url in event.mimeData().urls()
            if url.isLocalFile() and os.path.isfile(url.toLocalFile())
        ]
        if paths:
            self._open_initial_files(paths)
            event.acceptProposedAction()

    # ------------------------------------------------------------------
    # Viewport / Coordinate Helpers
    # ------------------------------------------------------------------
    def get_view_range(self) -> Tuple[int, int]:
        sr = self.session.sample_rate
        s0 = max(0, int(round(self.view_start_sec * sr)))
        s1 = max(s0 + sr // 10, int(round((self.view_start_sec + self.view_span_sec) * sr)))
        return s0, s1

    def sample_to_x(self, sample: int, width: int) -> float:
        s0, s1 = self.get_view_range()
        return ((sample - s0) / float(max(1, s1 - s0))) * float(max(1, width))

    def x_to_sample(self, x: float, width: int) -> int:
        s0, s1 = self.get_view_range()
        frac = max(0.0, min(1.0, float(x) / float(max(1, width))))
        return int(round(s0 + frac * (s1 - s0)))

    def zoom_timeline(self, factor: float = 1.0) -> None:
        self.view_span_sec = max(0.5, min(600.0, self.view_span_sec * factor))
        play_sec = self.session.playhead_sample / float(self.session.sample_rate)
        if play_sec < self.view_start_sec or play_sec > self.view_start_sec + self.view_span_sec:
            self.view_start_sec = max(0.0, play_sec - self.view_span_sec * 0.25)
        self.queue_all_redraws()

    def zoom_fit(self) -> None:
        total_sec = max(4.0, self.session.total_seconds() * 1.08)
        self.view_start_sec = 0.0
        self.view_span_sec = total_sec
        self.queue_all_redraws()

    def _ensure_sample_visible(self, sample: int) -> None:
        sec = sample / float(self.session.sample_rate)
        if sec > self.view_start_sec + self.view_span_sec * 0.94:
            self.view_start_sec = max(0.0, sec - self.view_span_sec * 0.5)
        elif sec < self.view_start_sec:
            self.view_start_sec = max(0.0, sec - self.view_span_sec * 0.1)

    def queue_all_redraws(self) -> None:
        self.ruler.update()
        for row in self.track_rows:
            row.canvas.update()

    def update_time_readout(self) -> None:
        cur_sec = self.session.playhead_sample / float(self.session.sample_rate)
        tot_sec = self.session.total_seconds()
        txt = f"{format_time(cur_sec)} / {format_time(tot_sec)}"
        if self.session.selection is not None:
            s0, s1 = sorted(self.session.selection)
            sel_sec = (s1 - s0) / float(self.session.sample_rate)
            txt += f"  [Sel: {sel_sec:.2f}s]"
        self.lbl_clock.setText(txt)

    def update_undo_redo_ui(self) -> None:
        self.btn_undo.setEnabled(self.session.can_undo())
        self.btn_redo.setEnabled(self.session.can_redo())

    # ------------------------------------------------------------------
    # Audio Devices & Dark Mode
    # ------------------------------------------------------------------
    def reload_audio_devices(self, rescan: bool = True) -> None:
        if rescan and not self.recorder.is_recording() and not self.player.is_playing():
            AudioDeviceManager.refresh_backend()
        sources = AudioDeviceManager.list_input_sources()
        self._mic_ids = [dev for dev, _ in sources]
        self.combo_mic.blockSignals(True)
        self.combo_mic.clear()
        for _, label in sources:
            self.combo_mic.addItem(label[:44])
        if self._mic_ids:
            self.combo_mic.setCurrentIndex(0)
            self.recorder.device_name = self._mic_ids[0]
        self.combo_mic.blockSignals(False)
        self.set_status(f"Audio devices reloaded ({len(sources)} source(s) detected) | 48000 Hz Stereo")

    def _on_mic_changed(self, idx: int) -> None:
        if 0 <= idx < len(self._mic_ids):
            self.recorder.device_name = self._mic_ids[idx]

    def set_dark_mode(self, enabled: bool) -> None:
        enabled = bool(enabled)
        self._updating_dark_toggle = True
        try:
            self.btn_dark_mode.setChecked(enabled)
            self.chk_dark_mode.setChecked(enabled)
        finally:
            self._updating_dark_toggle = False
        self._apply_theme(enabled)

    def _on_dark_toggled(self, checked: bool) -> None:
        if self._updating_dark_toggle:
            return
        self.set_dark_mode(checked)

    def toggle_dark_mode(self) -> None:
        self.set_dark_mode(not self.dark_mode)

    def set_status(self, msg: str) -> None:
        self.lbl_status.setText(msg)

    # ------------------------------------------------------------------
    # Track Selection, Arming, Recording & Playback
    # ------------------------------------------------------------------
    def select_active_track(self, index: int) -> None:
        self.session.active_track_index = max(0, min(index, NUM_TRACKS - 1))
        self.queue_all_redraws()

    def arm_track(self, index: int) -> None:
        self.session.arm_track(index, exclusive=True)
        for row in self.track_rows:
            row.sync_from_model()
        self.set_status(f"Track {index + 1} armed for microphone recording.")
        self.queue_all_redraws()

    def set_playhead(self, sample: int) -> None:
        was_playing = self.player.is_playing()
        self.session.playhead_sample = max(0, int(sample))
        if was_playing and not self.recorder.is_recording():
            self.player.start(
                self.session,
                start_sample=self.session.playhead_sample,
                loop=self.loop_enabled,
                on_finished=self.playback_finished_signal.emit,
            )
        self.update_time_readout()
        self.queue_all_redraws()

    def on_rewind(self) -> None:
        track = self.session.get_active_track()
        if track.duration_samples > 0 and track.offset_samples > 0 and self.session.playhead_sample > track.offset_samples:
            target = track.offset_samples
        else:
            target = 0
        self.set_playhead(target)
        if target == 0:
            self.view_start_sec = 0.0
        else:
            self._ensure_sample_visible(target)
        self.queue_all_redraws()

    def on_jump_to_end(self) -> None:
        track = self.session.get_active_track()
        total = self.session.total_samples()
        if track.duration_samples > 0 and self.session.playhead_sample < track.end_samples:
            target = track.end_samples
        else:
            target = total
        self.set_playhead(target)
        self._ensure_sample_visible(target)
        self.queue_all_redraws()

    def toggle_play(self) -> None:
        self.btn_play.setChecked(not self.btn_play.isChecked())

    def _on_play_toggled(self, checked: bool) -> None:
        if self._updating_transport:
            return
        if checked:
            self.start_playback()
        else:
            self.stop_all()

    def start_playback(self) -> None:
        if self.recorder.is_recording():
            return
        if self.session.total_samples() <= 0:
            self._updating_transport = True
            self.btn_play.setChecked(False)
            self._updating_transport = False
            self.set_status("Nothing to play yet — record mic input or import an audio file first.")
            return

        if self.session.playhead_sample >= self.session.total_samples():
            self.session.playhead_sample = 0

        ok = self.player.start(
            self.session,
            start_sample=self.session.playhead_sample,
            loop=self.loop_enabled,
            on_finished=self.playback_finished_signal.emit,
        )
        if not ok:
            self._updating_transport = True
            self.btn_play.setChecked(False)
            self._updating_transport = False
            self.set_status(self.player.last_error or "Audio playback backend unavailable.")
            return
        if not self._ui_timer.isActive():
            self._ui_timer.start()
        self.set_status("Playing 4-track mix...")

    def _on_playback_finished(self) -> None:
        if self.recorder.is_recording():
            return
        self._updating_transport = True
        self.btn_play.setChecked(False)
        self._updating_transport = False
        self._ui_timer.stop()
        for row in self.track_rows:
            row.meter.set_level(0.0)
        self.queue_all_redraws()
        self.set_status("Playback finished.")

    def toggle_record(self) -> None:
        self.btn_record.setChecked(not self.btn_record.isChecked())

    def _on_record_toggled(self, checked: bool) -> None:
        if self._updating_transport:
            return
        if checked:
            self.start_recording()
        else:
            self.stop_recording()

    def start_recording(self) -> None:
        if self.player.is_playing():
            self.player.stop()
        armed = self.session.get_armed_tracks()
        target = armed[0] if armed else self.session.get_active_track()
        target.armed = True
        self.session.active_track_index = target.index
        self.record_start_sample = self.session.playhead_sample

        if not self.recorder.start():
            self._updating_transport = True
            self.btn_record.setChecked(False)
            self._updating_transport = False
            self.set_status(f"Recording failed: {self.recorder.last_error or 'microphone error'}")
            return

        if self.overdub_enabled and self.session.total_samples() > 0:
            self.player.start(
                self.session,
                start_sample=self.record_start_sample,
                loop=False,
                exclude_track=target.index,
            )

        if not self._ui_timer.isActive():
            self._ui_timer.start()
        self.set_status(f"Recording microphone into Track {target.index + 1} ({target.name})...")

    def stop_recording(self) -> None:
        if not self.recorder.is_recording():
            return
        self.player.stop()
        recorded = self.recorder.stop()
        self._ui_timer.stop()

        armed = self.session.get_armed_tracks()
        target_idx = armed[0].index if armed else self.session.active_track_index

        if len(recorded) > 0:
            self.session.commit_recording(recorded, self.record_start_sample, track_index=target_idx)
            dur = len(recorded) / float(self.session.sample_rate)
            self.set_status(f"Recorded {dur:.2f}s into Track {target_idx + 1}.")
            if self.session.total_seconds() > self.view_span_sec:
                self.view_span_sec = max(self.view_span_sec, self.session.total_seconds() * 1.15)
        else:
            self.set_status("Recording stopped (no audio captured).")

        for row in self.track_rows:
            row.meter.set_level(0.0)
        self.update_undo_redo_ui()
        self.update_time_readout()
        self.queue_all_redraws()

    def stop_all(self) -> None:
        was_rec = self.recorder.is_recording()
        self._updating_transport = True
        try:
            self.btn_play.setChecked(False)
            self.btn_record.setChecked(False)
        finally:
            self._updating_transport = False

        if was_rec:
            self.stop_recording()
        else:
            self.player.stop()
            self._ui_timer.stop()
            for row in self.track_rows:
                row.meter.set_level(0.0)
            self.queue_all_redraws()
            self.set_status("Stopped.")

    def _on_ui_tick(self) -> None:
        if self.recorder.is_recording():
            rec_frames = self.recorder.get_recorded_frames_count()
            self.session.playhead_sample = self.record_start_sample + rec_frames
            self._ensure_sample_visible(self.session.playhead_sample)
            armed = self.session.get_armed_tracks()
            armed_idx = armed[0].index if armed else -1
            for row in self.track_rows:
                row.meter.set_level(self.recorder.live_peak if row.track_index == armed_idx else 0.0)
            self.update_time_readout()
            self.queue_all_redraws()
            return

        if self.player.is_playing():
            self.session.playhead_sample = self.player.current_sample
            self._ensure_sample_visible(self.session.playhead_sample)
            audible = {t.index for t in self.session.active_audible_tracks()}
            for row in self.track_rows:
                lvl = (
                    self.player.live_peak * self.session.tracks[row.track_index].volume
                    if row.track_index in audible
                    else 0.0
                )
                row.meter.set_level(lvl)
            self.update_time_readout()
            self.queue_all_redraws()
            return

        self._ui_timer.stop()

    # ------------------------------------------------------------------
    # Editing, File I/O & Dialogs
    # ------------------------------------------------------------------
    def run_edit(self, op: str) -> None:
        ok = False
        idx = self.session.active_track_index
        if op == "cut":
            ok = self.session.cut_selection(idx)
        elif op == "silence":
            ok = self.session.silence_selection(idx)
        elif op == "trim":
            ok = self.session.trim_to_selection(idx)
        elif op == "copy":
            ok = self.session.copy_selection(idx)
        elif op == "paste":
            ok = self.session.paste_at_playhead(idx)
        elif op == "fade_in":
            ok = self.session.fade_selection(True, idx)
        elif op == "fade_out":
            ok = self.session.fade_selection(False, idx)
        elif op == "normalize":
            ok = self.session.normalize_track(-1.0, idx)
        elif op == "reverse":
            ok = self.session.reverse_selection(idx)

        if ok:
            self.update_undo_redo_ui()
            self.update_time_readout()
            self.queue_all_redraws()
            self.set_status(f"Applied '{op}' to Track {idx + 1}.")
        else:
            self.set_status(f"Select a range or load audio on Track {idx + 1} for '{op}'.")

    def on_undo(self) -> None:
        if self.session.undo():
            for row in self.track_rows:
                row.sync_from_model()
            self.update_undo_redo_ui()
            self.update_time_readout()
            self.queue_all_redraws()
            self.set_status("Undone.")

    def on_redo(self) -> None:
        if self.session.redo():
            for row in self.track_rows:
                row.sync_from_model()
            self.update_undo_redo_ui()
            self.update_time_readout()
            self.queue_all_redraws()
            self.set_status("Redone.")

    def clear_track(self, track_index: int) -> None:
        self.session.clear_track(track_index)
        self.update_undo_redo_ui()
        self.update_time_readout()
        self.queue_all_redraws()
        self.set_status(f"Cleared Track {track_index + 1}.")

    def clear_all_tracks(self) -> None:
        self.stop_all()
        self.session.push_undo()
        for t in self.session.tracks:
            t.samples = np.zeros((0, 2), dtype=np.float32)
            t.offset_samples = 0
        self.session.playhead_sample = 0
        self.session.selection = None
        for row in self.track_rows:
            row.sync_from_model()
        self.update_undo_redo_ui()
        self.update_time_readout()
        self.queue_all_redraws()
        self.set_status("All 4 tracks cleared.")

    def on_new_project(self) -> None:
        self.stop_all()
        self.session = MultiTrackSession(sample_rate=DEFAULT_SAMPLE_RATE)
        self.view_start_sec = 0.0
        self.view_span_sec = 16.0
        for row in self.track_rows:
            row.sync_from_model()
        self.update_undo_redo_ui()
        self.update_time_readout()
        self.queue_all_redraws()
        self.set_status("New 4-track VoicePanel project ready.")

    def open_project_file(self, path: str) -> None:
        try:
            self.stop_all()
            self.session.load_project(path)
            for row in self.track_rows:
                row.sync_from_model()
            self.zoom_fit()
            self.update_undo_redo_ui()
            self.update_time_readout()
            self.set_status(f"Opened project: {os.path.basename(path)}")
        except Exception as e:
            self._show_error(str(e))

    def import_file_to_track(self, path: str, track_index: int) -> None:
        try:
            dur = self.session.load_file_to_track(path, track_index)
            self.track_rows[track_index].sync_from_model()
            self.zoom_fit()
            self.update_undo_redo_ui()
            self.update_time_readout()
            self.set_status(f"Loaded {os.path.basename(path)} ({dur:.2f}s) into Track {track_index + 1}.")
        except Exception as e:
            self._show_error(str(e))

    def _open_initial_files(self, paths: List[str]) -> None:
        track_slot = 0
        for p in paths:
            if not os.path.isfile(p):
                continue
            if p.lower().endswith(".vpanel"):
                self.open_project_file(p)
                return
            elif track_slot < NUM_TRACKS:
                self.import_file_to_track(p, track_slot)
                track_slot += 1

    def prompt_import_to_armed(self) -> None:
        armed = self.session.get_armed_tracks()
        idx = armed[0].index if armed else self.session.active_track_index
        self.prompt_import_to_track(idx)

    def prompt_import_to_track(self, track_index: int) -> None:
        patterns = " ".join(f"*{ext}" for ext in SUPPORTED_AUDIO_EXTS)
        path, _ = QFileDialog.getOpenFileName(
            self,
            f"Import Audio to Track {track_index + 1}",
            "",
            f"Audio Files ({patterns});;All Files (*.*)",
        )
        if path:
            self.import_file_to_track(path, track_index)

    def on_open_or_import(self) -> None:
        patterns = " ".join(f"*{ext}" for ext in SUPPORTED_AUDIO_EXTS)
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Open Project (.vpanel) or Import Audio",
            "",
            f"VoicePanel Projects & Audio (*.vpanel {patterns});;VoicePanel Projects (*.vpanel);;Audio Files ({patterns});;All Files (*.*)",
        )
        if path:
            if path.lower().endswith(".vpanel"):
                self.open_project_file(path)
            else:
                self.import_file_to_track(path, self.session.active_track_index)

    def on_save_project(self) -> None:
        if self.session.project_path:
            out_path = self.session.project_path
        else:
            out_path, _ = QFileDialog.getSaveFileName(
                self,
                "Save VoicePanel Project",
                "session.vpanel",
                "VoicePanel Project (*.vpanel);;All Files (*.*)",
            )
            if not out_path:
                return
            if not out_path.lower().endswith(".vpanel"):
                out_path += ".vpanel"
        try:
            self.session.save_project(out_path)
            self.set_status(f"Saved project: {os.path.basename(out_path)}")
        except Exception as e:
            self._show_error(str(e))

    def on_export_mix(self) -> None:
        out_path, _ = QFileDialog.getSaveFileName(
            self,
            "Export 4-Track Mixdown",
            "voicepanel_mix.wav",
            "WAV Audio (*.wav);;MP3 Audio (*.mp3);;FLAC Audio (*.flac);;OGG Vorbis (*.ogg);;M4A Audio (*.m4a)",
        )
        if out_path:
            try:
                self.session.export_mix(out_path)
                self.set_status(f"Exported mixdown: {os.path.basename(out_path)}")
            except Exception as e:
                self._show_error(str(e))

    def on_about(self) -> None:
        dlg = QDialog(self)
        dlg.setWindowTitle(f"About {self.APP_NAME}")
        dlg.setFixedSize(410, 260)
        dlg.setStyleSheet(self._build_qss(self.dark_mode))
        lay = QVBoxLayout(dlg)
        lay.setContentsMargins(20, 18, 20, 18)
        lay.setSpacing(10)

        logo = QLabel()
        logo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        pm = self.get_watermark_pixmap(96)
        if pm:
            logo.setPixmap(pm)
        lay.addWidget(logo)

        name = QLabel(f"{self.APP_NAME}  v{self.APP_VERSION}")
        name.setAlignment(Qt.AlignmentFlag.AlignCenter)
        name.setObjectName("AppTitle")
        lay.addWidget(name)

        desc = QLabel(
            "4-Track Audio Editor & Microphone Studio on the PythonPanel Neon Pad.\n"
            "Windows 11 Edition (PySide6 + PortAudio WASAPI + FFmpeg)"
        )
        desc.setWordWrap(True)
        desc.setAlignment(Qt.AlignmentFlag.AlignCenter)
        desc.setObjectName("StatusLabel")
        lay.addWidget(desc)

        ok = QPushButton("Close")
        ok.setFixedWidth(96)
        ok.clicked.connect(dlg.accept)
        btn_row = QHBoxLayout()
        btn_row.addStretch()
        btn_row.addWidget(ok)
        btn_row.addStretch()
        lay.addLayout(btn_row)

        apply_win11_dwm_frame(dlg, self.dark_mode)
        dlg.exec()

    def _show_error(self, msg: str) -> None:
        QMessageBox.critical(self, f"{self.APP_NAME} — Error", msg)

    def closeEvent(self, event: QCloseEvent) -> None:
        self.stop_all()
        event.accept()


def main() -> int:
    if sys.platform == "win32":
        try:
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
                f"KyleDeanML.VoicePanel.{VoicePanelWindow.APP_VERSION}"
            )
        except Exception:
            pass

    QApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )
    app = QApplication(sys.argv)
    app.setApplicationName(VoicePanelWindow.APP_NAME)
    app.setApplicationVersion(VoicePanelWindow.APP_VERSION)
    app.setStyle("Fusion")
    app.setWindowIcon(create_voicepanel_icon())

    initial_files = [
        os.path.abspath(p)
        for p in sys.argv[1:]
        if p and not p.startswith("-") and os.path.isfile(p)
    ]
    win = VoicePanelWindow(initial_files=initial_files)
    win.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
