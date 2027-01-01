"""Reusable KPI cards, timeframe selectors, and ranked application rows."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from pulse_tracker.config import PALETTE
from pulse_tracker.core.analytics import format_duration
from pulse_tracker.core.models import AppUsageSummary, Timeframe
from pulse_tracker.ui.brand import get_vector_icon


class KpiCard(QFrame):
    """Elevated white metric card with WhatsApp-teal accent badge."""

    def __init__(
        self,
        title: str,
        value: str = "0s",
        subtitle: str = "",
        icon_name: str = "dashboard",
        accent_color: str = PALETTE["teal_primary"],
        accent_bg: str = PALETTE["mint_soft"],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("Card")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(6)

        top = QHBoxLayout()
        top.setSpacing(8)
        title_lbl = QLabel(title)
        title_lbl.setObjectName("MutedLabel")
        title_lbl.setStyleSheet(f"font-weight: 600; color: {PALETTE['text_secondary']};")
        top.addWidget(title_lbl, 1)

        badge = QLabel()
        badge.setFixedSize(30, 30)
        badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        badge.setStyleSheet(
            f"background-color: {accent_bg}; border-radius: 8px;"
        )
        badge.setPixmap(get_vector_icon(icon_name, accent_color, 17).pixmap(17, 17))
        top.addWidget(badge)
        layout.addLayout(top)

        self.value_lbl = QLabel(value)
        self.value_lbl.setObjectName("KpiValue")
        layout.addWidget(self.value_lbl)

        self.sub_lbl = QLabel(subtitle)
        self.sub_lbl.setObjectName("MutedLabel")
        layout.addWidget(self.sub_lbl)

    def set_data(self, value: str, subtitle: str | None = None) -> None:
        self.value_lbl.setText(value)
        if subtitle is not None:
            self.sub_lbl.setText(subtitle)


class TimeframeSelector(QWidget):
    """Segmented Daily / Weekly / Monthly / Yearly selector."""

    timeframe_changed = Signal(object)

    def __init__(self, initial: Timeframe = Timeframe.DAILY, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._current = initial
        self._buttons: dict[Timeframe, QPushButton] = {}

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)

        for tf in (Timeframe.DAILY, Timeframe.WEEKLY, Timeframe.MONTHLY, Timeframe.YEARLY):
            btn = QPushButton(tf.label)
            btn.setObjectName("SegmentBtn")
            btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setProperty("active", tf == initial)
            btn.clicked.connect(lambda _checked=False, t=tf: self.set_timeframe(t, emit=True))
            self._buttons[tf] = btn
            layout.addWidget(btn)

    @property
    def current_timeframe(self) -> Timeframe:
        return self._current

    def set_timeframe(self, tf: Timeframe, emit: bool = False) -> None:
        self._current = tf
        for k, btn in self._buttons.items():
            btn.setProperty("active", k == tf)
            btn.style().unpolish(btn)
            btn.style().polish(btn)
        if emit:
            self.timeframe_changed.emit(tf)


class RankedAppRow(QFrame):
    """Number-ranked application row (#1, #2, ...) with progress bar and active/idle split."""

    def __init__(self, app: AppUsageSummary, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setMinimumHeight(48)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 4, 0, 4)
        layout.setSpacing(5)

        top = QHBoxLayout()
        top.setSpacing(10)

        rank_lbl = QLabel(f"#{app.rank}")
        rank_lbl.setFixedWidth(30)
        rank_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        if app.rank <= 3:
            rank_lbl.setStyleSheet(
                f"background-color: {PALETTE['mint_soft']}; color: {PALETTE['teal_dark']}; "
                "border-radius: 6px; padding: 2px 4px; font-weight: 700; font-size: 11px;"
            )
        else:
            rank_lbl.setStyleSheet(
                f"background-color: {PALETTE['bg_subtle']}; color: {PALETTE['text_muted']}; "
                "border-radius: 6px; padding: 2px 4px; font-weight: 700; font-size: 11px;"
            )
        top.addWidget(rank_lbl)

        name_col = QVBoxLayout()
        name_col.setSpacing(1)
        name_lbl = QLabel(app.app_name)
        name_lbl.setStyleSheet("font-weight: 600; font-size: 13px;")
        name_col.addWidget(name_lbl)

        meta_text = f"{app.category}  •  Active {format_duration(app.active_seconds, False)}  |  Idle {format_duration(app.idle_seconds, False)}"
        meta_lbl = QLabel(meta_text)
        meta_lbl.setStyleSheet(f"color: {PALETTE['text_muted']}; font-size: 11px;")
        name_col.addWidget(meta_lbl)
        top.addLayout(name_col, 1)

        dur_lbl = QLabel(f"{format_duration(app.total_seconds)}  ({app.percentage:.1f}%)")
        dur_lbl.setStyleSheet(f"font-weight: 700; color: {PALETTE['teal_dark']}; font-size: 12.5px;")
        top.addWidget(dur_lbl)
        layout.addLayout(top)

        bar = QProgressBar()
        bar.setRange(0, 100)
        bar.setValue(max(2, min(100, int(round(app.percentage)))))
        bar.setTextVisible(False)
        bar.setFixedHeight(6)
        layout.addWidget(bar)
