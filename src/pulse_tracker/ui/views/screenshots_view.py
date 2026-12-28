"""Random encrypted screenshot gallery view with lightbox modal preview."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from pulse_tracker.config import PALETTE
from pulse_tracker.core.database import DatabaseManager
from pulse_tracker.core.models import DashboardSnapshot, ScreenshotRecord, Timeframe
from pulse_tracker.tracking.monitor_service import ActivityMonitorService
from pulse_tracker.tracking.screenshot import ScreenshotVault
from pulse_tracker.ui.brand import get_vector_icon
from pulse_tracker.ui.widgets.cards import TimeframeSelector


class ScreenshotPreviewDialog(QDialog):
    """Full-resolution encrypted screenshot viewer dialog."""

    def __init__(
        self,
        record: ScreenshotRecord,
        pixmap: QPixmap,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(f"Screenshot — {record.captured_at.strftime('%Y-%m-%d %H:%M:%S')}")
        self.resize(980, 640)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(18, 16, 18, 16)
        lay.setSpacing(12)

        meta = QLabel(
            f"<b>Captured:</b> {record.captured_at.strftime('%Y-%m-%d %H:%M:%S')}  •  "
            f"<b>App:</b> {record.app_name}  •  "
            f"<b>Window:</b> {record.window_title[:70]}  •  "
            f"<b>Security:</b> {'AES Encrypted Vault' if record.is_encrypted else 'Local JPEG'}"
        )
        meta.setWordWrap(True)
        lay.addWidget(meta)

        img_lbl = QLabel()
        img_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        img_lbl.setStyleSheet("background-color: #111B21; border-radius: 10px; padding: 8px;")
        img_lbl.setPixmap(
            pixmap.scaled(
                920, 520,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
        )
        lay.addWidget(img_lbl, 1)

        btn_row = QHBoxLayout()
        btn_row.addStretch(1)
        close_btn = QPushButton("Close")
        close_btn.setObjectName("PrimaryBtn")
        close_btn.clicked.connect(self.accept)
        btn_row.addWidget(close_btn)
        lay.addLayout(btn_row)


class ScreenshotsView(QWidget):
    """Gallery displaying randomly captured encrypted screenshots."""

    timeframe_changed = Signal(object)
    screenshots_modified = Signal()

    def __init__(
        self,
        db: DatabaseManager,
        vault: ScreenshotVault,
        monitor: ActivityMonitorService,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.db = db
        self.vault = vault
        self.monitor = monitor
        self._vault_key: bytes | None = None
        self._user_id: int | None = None
        self._snapshot: DashboardSnapshot | None = None
        self._build_ui()

    def set_context(self, user_id: int | None, vault_key: bytes | None) -> None:
        self._user_id = user_id
        self._vault_key = vault_key

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 24)
        root.setSpacing(14)

        header = QHBoxLayout()
        title_col = QVBoxLayout()
        title = QLabel("Random Screenshot Vault")
        title.setObjectName("PageTitle")
        title_col.addWidget(title)
        sub = QLabel("Encrypted local audit vault • Screenshots are protected and non-deletable")
        sub.setObjectName("MutedLabel")
        title_col.addWidget(sub)
        header.addLayout(title_col, 1)

        self.chk_privacy_blur = QCheckBox("Privacy Mask")
        self.chk_privacy_blur.toggled.connect(lambda: self.render_snapshot(self._snapshot) if self._snapshot else None)
        header.addWidget(self.chk_privacy_blur)

        btn_snap = QPushButton("Capture Now")
        btn_snap.setObjectName("PrimaryBtn")
        btn_snap.setIcon(get_vector_icon("camera", "#FFFFFF", 16))
        btn_snap.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_snap.clicked.connect(self.monitor.capture_manual_screenshot)
        header.addWidget(btn_snap)

        self.timeframe_bar = TimeframeSelector(Timeframe.DAILY)
        self.timeframe_bar.timeframe_changed.connect(self.timeframe_changed.emit)
        header.addWidget(self.timeframe_bar)
        root.addLayout(header)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        root.addWidget(scroll, 1)

        self.grid_host = QWidget()
        self.grid = QGridLayout(self.grid_host)
        self.grid.setContentsMargins(0, 0, 4, 0)
        self.grid.setSpacing(14)
        scroll.setWidget(self.grid_host)

    def open_preview(self, record: ScreenshotRecord) -> None:
        raw = self.vault.load_image_bytes(record, self._vault_key)
        if not raw:
            QMessageBox.warning(self, "Unavailable", "Unable to decrypt or locate this screenshot file.")
            return
        pm = QPixmap()
        pm.loadFromData(raw)
        dlg = ScreenshotPreviewDialog(record, pm, self)
        dlg.exec()

    def _delete_record(self, record: ScreenshotRecord) -> None:
        if self._user_id is None:
            return
        reply = QMessageBox.question(
            self,
            "Delete Screenshot",
            f"Permanently delete screenshot from {record.captured_at.strftime('%Y-%m-%d %H:%M:%S')}?",
        )
        if reply != QMessageBox.StandardButton.Yes:
            return
        path = self.db.delete_screenshot(self._user_id, record.id)
        if path:
            self.vault.delete_file(path)
        self.screenshots_modified.emit()

    def render_snapshot(self, snapshot: DashboardSnapshot) -> None:
        self._snapshot = snapshot
        self.timeframe_bar.set_timeframe(snapshot.timeframe, emit=False)

        while self.grid.count():
            item = self.grid.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        shots = snapshot.recent_screenshots
        if not shots:
            empty_card = QFrame()
            empty_card.setObjectName("Card")
            el = QVBoxLayout(empty_card)
            el.setContentsMargins(32, 48, 32, 48)
            lbl = QLabel(
                "No screenshots captured for this timeframe.\n"
                "Check In to enable random background captures, or press 'Capture Now' above."
            )
            lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            lbl.setObjectName("MutedLabel")
            el.addWidget(lbl)
            self.grid.addWidget(empty_card, 0, 0)
            return

        masked = self.chk_privacy_blur.isChecked()
        cols = 3
        for idx, rec in enumerate(shots):
            card = QFrame()
            card.setObjectName("Card")
            cl = QVBoxLayout(card)
            cl.setContentsMargins(12, 12, 12, 12)
            cl.setSpacing(8)

            thumb = QLabel()
            thumb.setFixedHeight(165)
            thumb.setAlignment(Qt.AlignmentFlag.AlignCenter)
            thumb.setStyleSheet("background-color: #E2E8EE; border-radius: 8px;")

            if masked:
                thumb.setText("Privacy Mask Enabled\nClick Preview to inspect")
                thumb.setStyleSheet(
                    f"background-color: {PALETTE['mint_soft']}; color: {PALETTE['teal_dark']}; "
                    "border-radius: 8px; font-weight: 600;"
                )
            else:
                raw = self.vault.load_image_bytes(rec, self._vault_key)
                if raw:
                    pm = QPixmap()
                    pm.loadFromData(raw)
                    thumb.setPixmap(
                        pm.scaled(
                            320, 165,
                            Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                            Qt.TransformationMode.SmoothTransformation,
                        )
                    )
                else:
                    thumb.setText("File missing or locked")
            cl.addWidget(thumb)

            top_meta = QHBoxLayout()
            app_lbl = QLabel(rec.app_name)
            app_lbl.setStyleSheet("font-weight: 700; font-size: 13px;")
            top_meta.addWidget(app_lbl, 1)

            sec_badge = QLabel("AES" if rec.is_encrypted else "JPG")
            sec_badge.setObjectName("MintPill")
            top_meta.addWidget(sec_badge)
            cl.addLayout(top_meta)

            ts_lbl = QLabel(
                f"{rec.captured_at.strftime('%b %d, %H:%M:%S')}  •  {rec.width}×{rec.height}"
            )
            ts_lbl.setObjectName("MutedLabel")
            cl.addWidget(ts_lbl)

            actions = QHBoxLayout()
            btn_view = QPushButton("Preview")
            btn_view.setCursor(Qt.CursorShape.PointingHandCursor)
            btn_view.clicked.connect(lambda _=False, r=rec: self.open_preview(r))

            protected_lbl = QLabel("Protected")
            protected_lbl.setObjectName("MintPill")
            protected_lbl.setToolTip("Audit screenshots cannot be deleted.")

            actions.addWidget(btn_view, 1)
            actions.addWidget(protected_lbl)
            cl.addLayout(actions)

            self.grid.addWidget(card, idx // cols, idx % cols)
