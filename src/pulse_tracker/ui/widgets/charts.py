"""Interactive vector QPainter charts styled in the White & WhatsApp Green-Teal theme."""

from __future__ import annotations

import math
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QMouseEvent, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QToolTip, QWidget

from pulse_tracker.config import PALETTE
from pulse_tracker.core.analytics import format_duration
from pulse_tracker.core.models import ActivityBucket


class ActivityChartWidget(QWidget):
    """Stacked bar chart for Active, Idle, and Break time across Daily/Weekly/Monthly/Yearly."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._buckets: list[ActivityBucket] = []
        self._bar_rects: list[QRectF] = []
        self._hover_idx: int = -1
        self.setMouseTracking(True)
        self.setMinimumHeight(250)

    def set_buckets(self, buckets: list[ActivityBucket]) -> None:
        self._buckets = list(buckets)
        self._hover_idx = -1
        self.update()

    def leaveEvent(self, event) -> None:  # type: ignore[override]
        if self._hover_idx != -1:
            self._hover_idx = -1
            self.update()
        super().leaveEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # type: ignore[override]
        pos = event.position()
        new_idx = -1
        for idx, rect in enumerate(self._bar_rects):
            if rect.left() <= pos.x() <= rect.right():
                new_idx = idx
                break

        if new_idx != self._hover_idx:
            self._hover_idx = new_idx
            self.update()

        if 0 <= new_idx < len(self._buckets):
            b = self._buckets[new_idx]
            tip = (
                f"<b>{b.label}</b><br>"
                f"<span style='color:#00A884'>●</span> Active: <b>{format_duration(b.active_seconds)}</b><br>"
                f"<span style='color:#64748B'>●</span> Idle: <b>{format_duration(b.idle_seconds)}</b><br>"
                f"<span style='color:#D97706'>●</span> Break: <b>{format_duration(b.break_seconds)}</b><br>"
                f"Total: <b>{format_duration(b.total_seconds)}</b>"
            )
            QToolTip.showText(event.globalPosition().toPoint(), tip, self)
        else:
            QToolTip.hideText()
        super().mouseMoveEvent(event)

    def paintEvent(self, event) -> None:  # type: ignore[override]
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        w = float(self.width())
        h = float(self.height())
        left_pad = 54.0
        right_pad = 16.0
        top_pad = 28.0
        bottom_pad = 32.0

        plot_w = max(40.0, w - left_pad - right_pad)
        plot_h = max(40.0, h - top_pad - bottom_pad)

        # Top legend
        self._draw_legend(painter, left_pad, 6.0)

        self._bar_rects = []
        if not self._buckets:
            self._draw_empty(painter, left_pad, top_pad, plot_w, plot_h)
            painter.end()
            return

        max_sec = max((b.total_seconds for b in self._buckets), default=0.0)
        if max_sec <= 0.0:
            # Still draw baseline grid and empty notice
            self._draw_grid(painter, left_pad, top_pad, plot_w, plot_h, 3600.0)
            self._draw_x_labels(painter, left_pad, top_pad + plot_h, plot_w)
            self._draw_empty(painter, left_pad, top_pad, plot_w, plot_h)
            painter.end()
            return

        # Compute clean Y max
        nice_max = self._nice_max_seconds(max_sec)
        self._draw_grid(painter, left_pad, top_pad, plot_w, plot_h, nice_max)

        n = len(self._buckets)
        slot_w = plot_w / n
        bar_w = max(6.0, min(34.0, slot_w * 0.62))

        for idx, b in enumerate(self._buckets):
            cx = left_pad + slot_w * (idx + 0.5)
            bx = cx - bar_w / 2.0
            slot_rect = QRectF(left_pad + slot_w * idx, top_pad, slot_w, plot_h)
            self._bar_rects.append(slot_rect)

            if idx == self._hover_idx:
                painter.fillRect(
                    QRectF(bx - 4.0, top_pad, bar_w + 8.0, plot_h),
                    QColor(0, 168, 132, 22),
                )

            # Stack order bottom-up: Active (teal), Break (amber), Idle (slate)
            y_cursor = top_pad + plot_h
            segments = [
                (b.active_seconds, QColor(PALETTE["chart_active"])),
                (b.break_seconds, QColor(PALETTE["chart_break"])),
                (b.idle_seconds, QColor(PALETTE["chart_idle"])),
            ]
            non_zero = [(s, c) for s, c in segments if s > 0.5]
            for seg_i, (sec, col) in enumerate(non_zero):
                seg_h = max(2.0, (sec / nice_max) * plot_h)
                seg_top = max(top_pad, y_cursor - seg_h)
                rect = QRectF(bx, seg_top, bar_w, y_cursor - seg_top)
                if seg_i == len(non_zero) - 1:
                    # Round top corners of top-most segment
                    path = QPainterPath()
                    r = min(5.0, bar_w / 2.0, rect.height() / 2.0)
                    path.moveTo(rect.left(), rect.bottom())
                    path.lineTo(rect.left(), rect.top() + r)
                    path.quadTo(rect.left(), rect.top(), rect.left() + r, rect.top())
                    path.lineTo(rect.right() - r, rect.top())
                    path.quadTo(rect.right(), rect.top(), rect.right(), rect.top() + r)
                    path.lineTo(rect.right(), rect.bottom())
                    path.closeSubpath()
                    painter.fillPath(path, col)
                else:
                    painter.fillRect(rect, col)
                y_cursor = seg_top

        self._draw_x_labels(painter, left_pad, top_pad + plot_h, plot_w)
        painter.end()

    @staticmethod
    def _nice_max_seconds(max_sec: float) -> float:
        candidates = [300, 600, 900, 1800, 3600, 7200, 14400, 21600, 28800, 43200, 86400]
        for c in candidates:
            if max_sec <= c:
                return float(c)
        hours = math.ceil(max_sec / 3600.0)
        return float(hours * 3600)

    @staticmethod
    def _format_axis(seconds: float) -> str:
        if seconds <= 0:
            return "0"
        if seconds < 3600:
            return f"{int(round(seconds / 60))}m"
        hours = seconds / 3600.0
        if abs(hours - round(hours)) < 0.05:
            return f"{int(round(hours))}h"
        return f"{hours:.1f}h"

    def _draw_legend(self, painter: QPainter, x: float, y: float) -> None:
        items = [
            ("Active", PALETTE["chart_active"]),
            ("Idle", PALETTE["chart_idle"]),
            ("Break", PALETTE["chart_break"]),
        ]
        f = QFont(self.font())
        f.setPointSize(9)
        f.setWeight(QFont.Weight.DemiBold)
        painter.setFont(f)
        cx = x
        for label, color in items:
            painter.setBrush(QColor(color))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawEllipse(QPointF(cx + 5, y + 7), 4.5, 4.5)
            painter.setPen(QColor(PALETTE["text_secondary"]))
            painter.drawText(QRectF(cx + 14, y, 52, 16), Qt.AlignmentFlag.AlignVCenter, label)
            cx += 68

    def _draw_grid(
        self, painter: QPainter, x: float, y: float, w: float, h: float, max_sec: float
    ) -> None:
        f = QFont(self.font())
        f.setPointSize(8)
        painter.setFont(f)
        steps = 4
        for i in range(steps + 1):
            frac = i / steps
            gy = y + h - frac * h
            pen = QPen(QColor(PALETTE["chart_grid"]))
            pen.setStyle(Qt.PenStyle.DashLine if i > 0 else Qt.PenStyle.SolidLine)
            pen.setWidth(1)
            painter.setPen(pen)
            painter.drawLine(QPointF(x, gy), QPointF(x + w, gy))

            painter.setPen(QColor(PALETTE["text_muted"]))
            label = self._format_axis(max_sec * frac)
            painter.drawText(
                QRectF(0, gy - 8, x - 8, 16),
                Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                label,
            )

    def _draw_x_labels(self, painter: QPainter, x: float, base_y: float, w: float) -> None:
        n = len(self._buckets)
        if n == 0:
            return
        f = QFont(self.font())
        f.setPointSize(8)
        painter.setFont(f)
        painter.setPen(QColor(PALETTE["text_muted"]))
        slot_w = w / n
        step = 1
        if n > 20:
            step = 4
        elif n > 12:
            step = 2

        for idx, b in enumerate(self._buckets):
            if idx % step != 0 and idx != n - 1:
                continue
            cx = x + slot_w * (idx + 0.5)
            lbl = b.label.split(" ")[-1] if n > 20 and " " in b.label else b.label
            painter.drawText(
                QRectF(cx - 24, base_y + 6, 48, 18),
                Qt.AlignmentFlag.AlignCenter,
                lbl,
            )

    def _draw_empty(self, painter: QPainter, x: float, y: float, w: float, h: float) -> None:
        f = QFont(self.font())
        f.setPointSize(10)
        painter.setFont(f)
        painter.setPen(QColor(PALETTE["text_muted"]))
        painter.drawText(
            QRectF(x, y, w, h),
            Qt.AlignmentFlag.AlignCenter,
            "No activity recorded for this period yet — press Check In to begin tracking.",
        )


class DonutBreakdownWidget(QWidget):
    """Clean WhatsApp-teal donut ring showing Active vs Idle vs Break distribution."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._active = 0.0
        self._idle = 0.0
        self._break = 0.0
        self.setMinimumSize(180, 180)

    def set_values(self, active_sec: float, idle_sec: float, break_sec: float) -> None:
        self._active = max(0.0, active_sec)
        self._idle = max(0.0, idle_sec)
        self._break = max(0.0, break_sec)
        self.update()

    def paintEvent(self, event) -> None:  # type: ignore[override]
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        size = min(self.width(), self.height()) - 24
        size = max(80, size)
        x = (self.width() - size) / 2.0
        y = (self.height() - size) / 2.0
        rect = QRectF(x, y, size, size)
        ring_w = max(12.0, size * 0.14)
        draw_rect = rect.adjusted(ring_w / 2, ring_w / 2, -ring_w / 2, -ring_w / 2)

        total = self._active + self._idle + self._break
        if total <= 0:
            pen = QPen(QColor(PALETTE["border"]))
            pen.setWidthF(ring_w)
            painter.setPen(pen)
            painter.drawArc(draw_rect, 0, 360 * 16)
            focus_text = "0%"
        else:
            start_angle = 90 * 16
            slices = [
                (self._active, PALETTE["chart_active"]),
                (self._break, PALETTE["chart_break"]),
                (self._idle, PALETTE["chart_idle"]),
            ]
            for val, col in slices:
                if val <= 0:
                    continue
                span = int(round((val / total) * 360 * 16))
                pen = QPen(QColor(col))
                pen.setWidthF(ring_w)
                pen.setCapStyle(Qt.PenCapStyle.FlatCap)
                painter.setPen(pen)
                painter.drawArc(draw_rect, start_angle, -span)
                start_angle -= span
            focus_pct = (self._active / max(1.0, self._active + self._idle)) * 100.0
            focus_text = f"{focus_pct:.0f}%"

        # Center text
        f_big = QFont(self.font())
        f_big.setPointSize(16)
        f_big.setWeight(QFont.Weight.Bold)
        painter.setFont(f_big)
        painter.setPen(QColor(PALETTE["text_primary"]))
        painter.drawText(rect.adjusted(0, -8, 0, -8), Qt.AlignmentFlag.AlignCenter, focus_text)

        f_sub = QFont(self.font())
        f_sub.setPointSize(8)
        painter.setFont(f_sub)
        painter.setPen(QColor(PALETTE["text_muted"]))
        painter.drawText(rect.adjusted(0, 16, 0, 16), Qt.AlignmentFlag.AlignCenter, "Focus Rate")
        painter.end()
