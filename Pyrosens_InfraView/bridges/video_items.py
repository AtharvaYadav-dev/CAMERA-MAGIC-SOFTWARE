"""GPU Direct-Texture QQuickItem & Analytics Plot Surfaces for Pyrosens InfraView Studio."""

import math
from typing import Any, Dict, List, Optional, Tuple
import cv2
import numpy as np
from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Property, Signal, Slot
from PySide6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QImage,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPolygonF,
)
from PySide6.QtQuick import QQuickPaintedItem


class ThermalVideoItem(QQuickPaintedItem):
    """GIL-safe high-speed QQuickPaintedItem thermal video surface (RenderTarget.Image)."""

    camIdChanged = Signal()
    zoomChanged = Signal()
    imageRectChanged = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setRenderTarget(QQuickPaintedItem.RenderTarget.Image)
        self.setOpaquePainting(True)
        self.setMipmap(False)
        self.setAntialiasing(False)
        self.setSmooth(True)
        self._cam_id = 0
        self._zoom = 1.0
        self._pan_x = 0.0
        self._pan_y = 0.0
        self._rgb_ref: Optional[np.ndarray] = None
        self._image: Optional[QImage] = None
        self._img_w = 640
        self._img_h = 480
        self._draw_rect = QRectF(0, 0, 640, 480)
        self._tex_w = -1
        self._tex_h = -1

    def _sync_texture_size(self) -> None:
        bw = float(self.width())
        bh = float(self.height())
        if self._zoom <= 1.05 and self._img_w > 0 and self._img_h > 0 and bw > 10 and bh > 10:
            dw = max(1.0, float(self._draw_rect.width()))
            dh = max(1.0, float(self._draw_rect.height()))
            tw = max(self._img_w, int(round(self._img_w * bw / dw)))
            th = max(self._img_h, int(round(self._img_h * bh / dh)))
        else:
            tw, th = -1, -1
        if tw != self._tex_w or th != self._tex_h:
            self._tex_w, self._tex_h = tw, th
            self.setTextureSize(QSize(tw, th))
            self.setSmooth(self._zoom < 2.5)

    @Property(int, notify=camIdChanged)
    def camId(self) -> int:
        return self._cam_id

    @camId.setter
    def camId(self, val: int) -> None:
        if self._cam_id != val:
            self._cam_id = val
            self._image = None
            self._rgb_ref = None
            self.camIdChanged.emit()
            self.update()

    def _clamp_pan(self) -> None:
        if self._zoom <= 1.01:
            self._pan_x = 0.0
            self._pan_y = 0.0
            return
        bw = max(1.0, float(self.width()))
        bh = max(1.0, float(self.height()))
        iw = max(1.0, float(self._img_w))
        ih = max(1.0, float(self._img_h))
        scale = min(bw / iw, bh / ih) * self._zoom
        dw = iw * scale
        dh = ih * scale
        max_px = max(0.0, (dw - bw) * 0.5 + 32.0)
        max_py = max(0.0, (dh - bh) * 0.5 + 32.0)
        self._pan_x = max(-max_px, min(max_px, self._pan_x))
        self._pan_y = max(-max_py, min(max_py, self._pan_y))

    def _recompute_draw_rect(self) -> None:
        self._clamp_pan()
        bw = max(1.0, float(self.width()))
        bh = max(1.0, float(self.height()))
        iw = max(1.0, float(self._img_w))
        ih = max(1.0, float(self._img_h))
        scale = min(bw / iw, bh / ih) * self._zoom
        dw = iw * scale
        dh = ih * scale
        dx = (bw - dw) * 0.5 + self._pan_x
        dy = (bh - dh) * 0.5 + self._pan_y
        new_rect = QRectF(dx, dy, dw, dh)
        if new_rect != self._draw_rect:
            self._draw_rect = new_rect
            self.imageRectChanged.emit()

    @Property(float, notify=zoomChanged)
    def zoomFactor(self) -> float:
        return self._zoom

    @zoomFactor.setter
    def zoomFactor(self, val: float) -> None:
        val = max(1.0, min(8.0, float(val)))
        if abs(self._zoom - val) > 1e-3:
            self._zoom = val
            if self._zoom <= 1.01:
                self._pan_x = 0.0
                self._pan_y = 0.0
            self._recompute_draw_rect()
            self._sync_texture_size()
            self.zoomChanged.emit()
            self.update()

    @Property(float, notify=imageRectChanged)
    def imgW(self) -> float:
        return float(self._img_w)

    @Property(float, notify=imageRectChanged)
    def imgH(self) -> float:
        return float(self._img_h)

    @Property(float, notify=imageRectChanged)
    def drawX(self) -> float:
        return float(self._draw_rect.x())

    @Property(float, notify=imageRectChanged)
    def drawY(self) -> float:
        return float(self._draw_rect.y())

    @Property(float, notify=imageRectChanged)
    def drawW(self) -> float:
        return float(self._draw_rect.width())

    @Property(float, notify=imageRectChanged)
    def drawH(self) -> float:
        return float(self._draw_rect.height())

    @Slot(float, float)
    def panBy(self, dx: float, dy: float) -> None:
        if self._zoom <= 1.01:
            return
        self._pan_x += dx
        self._pan_y += dy
        self._recompute_draw_rect()
        self.update()

    @Slot(float, float)
    def setPan(self, px: float, py: float) -> None:
        self._pan_x = px
        self._pan_y = py
        self._recompute_draw_rect()
        self.update()

    @Slot()
    def resetView(self) -> None:
        self._zoom = 1.0
        self._pan_x = 0.0
        self._pan_y = 0.0
        self._recompute_draw_rect()
        self._sync_texture_size()
        self.zoomChanged.emit()
        self.update()

    def update_rgb(self, rgb: np.ndarray) -> None:
        if rgb is None or not isinstance(rgb, np.ndarray) or rgb.ndim != 3 or rgb.shape[2] != 3:
            return
        if rgb.dtype != np.uint8:
            rgb = np.clip(rgb, 0, 255).astype(np.uint8)
        h, w, _ = rgb.shape
        if h <= 0 or w <= 0:
            return
        self._rgb_ref = rgb if rgb.flags["C_CONTIGUOUS"] else np.ascontiguousarray(rgb)
        self._image = QImage(self._rgb_ref.data, w, h, w * 3, QImage.Format.Format_RGB888)
        if w != self._img_w or h != self._img_h:
            self._img_w = w
            self._img_h = h
            self._recompute_draw_rect()
            self._sync_texture_size()
            self.imageRectChanged.emit()
        elif self._tex_w == -1 and self._zoom <= 1.05:
            self._sync_texture_size()
        self.update()

    def geometryChange(self, newGeometry: QRectF, oldGeometry: QRectF) -> None:
        super().geometryChange(newGeometry, oldGeometry)
        self._recompute_draw_rect()
        self.update()

    def paint(self, painter: QPainter) -> None:
        br = self.boundingRect()
        painter.fillRect(br, QColor("#060A14"))
        if self._image is None or self._image.isNull():
            painter.setPen(QColor("#64748B"))
            painter.setFont(QFont("Segoe UI", 11, QFont.DemiBold))
            painter.drawText(br, Qt.AlignCenter, "NO THERMAL STREAM — CONNECT CAMERA OR START DEMO")
            return
        painter.setRenderHint(QPainter.SmoothPixmapTransform, self._zoom > 1.05 and self._zoom < 2.5)
        painter.drawImage(self._draw_rect, self._image)


class ThermalScaleBarItem(QQuickPaintedItem):
    """Renders vertical color gradient scale strip matching the active palette."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._img: Optional[QImage] = None

    def update_scale_image(self, qimg: QImage) -> None:
        self._img = qimg
        self.update()

    def paint(self, painter: QPainter) -> None:
        br = self.boundingRect()
        if self._img and not self._img.isNull():
            painter.drawImage(br, self._img)
        else:
            painter.fillRect(br, QColor("#1E293B"))


class ChartPlotItem(QQuickPaintedItem):
    """Multi-series real-time Temperature vs Time chart with area fill, legend badges & hover readout."""

    darkChanged = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAcceptHoverEvents(True)
        self._series: List[Dict[str, Any]] = []
        self._unit_sym = "°C"
        self._is_dark = True
        self._hover_x = -1.0
        self._window_sec = 60.0  # 0 = show all history

    def set_window_sec(self, sec: float) -> None:
        self._window_sec = max(0.0, float(sec))
        self.update()

    @Property(bool, notify=darkChanged)
    def isDark(self) -> bool:
        return self._is_dark

    @isDark.setter
    def isDark(self, val: bool) -> None:
        self._is_dark = bool(val)
        self.darkChanged.emit()
        self.update()

    def hoverMoveEvent(self, event) -> None:
        self._hover_x = float(event.position().x())
        self.update()

    def hoverLeaveEvent(self, event) -> None:
        self._hover_x = -1.0
        self.update()

    def set_data(self, series_list: List[Dict[str, Any]], unit_sym: str) -> None:
        self._series = series_list
        self._unit_sym = unit_sym
        self.update()

    def paint(self, painter: QPainter) -> None:
        br = self.boundingRect()
        painter.setRenderHint(QPainter.Antialiasing, True)
        bg = QColor("#070B14") if self._is_dark else QColor("#F8FAFC")
        grid_col = QColor("#18243C") if self._is_dark else QColor("#DDE5EF")
        text_col = QColor("#94A3B8") if self._is_dark else QColor("#475569")
        painter.fillRect(br, bg)

        ml, mr, mt, mb = 60, 18, 28, 24
        pw = max(10.0, br.width() - ml - mr)
        ph = max(10.0, br.height() - mt - mb)
        plot_rect = QRectF(ml, mt, pw, ph)

        plotted_series = [s for s in self._series if len(s.get("values", [])) >= 2]
        if not plotted_series:
            painter.setPen(text_col)
            painter.setFont(QFont("Segoe UI", 10))
            painter.drawText(br, Qt.AlignCenter, "Select or draw ROIs to stream real-time temperature trends")
            return

        # Apply rolling time window (default 60s) so curves stay smooth & readable
        all_raw_epochs = [ep for s in plotted_series for ep in s.get("epochs", [])]
        raw_use_epochs = len(all_raw_epochs) >= 2 and all(len(s.get("epochs", [])) == len(s.get("values", [])) for s in plotted_series)
        windowed_series: List[Dict[str, Any]] = []
        if raw_use_epochs and self._window_sec > 0:
            latest_ep = max(all_raw_epochs)
            cutoff = latest_ep - self._window_sec
            for s in plotted_series:
                eps = s["epochs"]
                vals = s["values"]
                tms = s.get("times", [])
                start_i = 0
                for k, ep in enumerate(eps):
                    if ep >= cutoff:
                        start_i = k
                        break
                else:
                    start_i = len(eps)
                if len(eps) - start_i >= 2:
                    windowed_series.append({
                        "name": s.get("name", "ROI"),
                        "color": s.get("color", "#00E5FF"),
                        "values": vals[start_i:],
                        "times": tms[start_i:] if tms else [],
                        "epochs": eps[start_i:],
                    })
                elif len(vals) >= 2:
                    windowed_series.append({
                        "name": s.get("name", "ROI"),
                        "color": s.get("color", "#00E5FF"),
                        "values": vals[-2:],
                        "times": tms[-2:] if tms else [],
                        "epochs": eps[-2:],
                    })
        else:
            windowed_series = plotted_series

        y_vals = [v for s in windowed_series for v in s.get("values", [])]
        if not y_vals:
            painter.setPen(text_col)
            painter.setFont(QFont("Segoe UI", 10))
            painter.drawText(br, Qt.AlignCenter, "Select or draw ROIs to stream real-time temperature trends")
            return

        ymin = min(y_vals)
        ymax = max(y_vals)
        if abs(ymax - ymin) < 1.0:
            ymin -= 2.0
            ymax += 2.0
        else:
            pad = (ymax - ymin) * 0.14
            ymin -= pad
            ymax += pad

        all_epochs = [ep for s in windowed_series for ep in s.get("epochs", [])]
        use_epochs = len(all_epochs) >= 2 and all(len(s.get("epochs", [])) == len(s.get("values", [])) for s in windowed_series)
        if use_epochs:
            t_min = min(all_epochs)
            t_max = max(max(all_epochs), t_min + 0.1)

        painter.setFont(QFont("Consolas", 9))
        for i in range(5):
            frac = i / 4.0
            gy = mt + ph - frac * ph
            painter.setPen(QPen(grid_col, 1, Qt.DashLine))
            painter.drawLine(QPointF(ml, gy), QPointF(ml + pw, gy))
            val = ymin + frac * (ymax - ymin)
            painter.setPen(text_col)
            painter.drawText(QRectF(2, gy - 9, ml - 8, 18), Qt.AlignRight | Qt.AlignVCenter, f"{val:.1f}{self._unit_sym}")

        painter.setBrush(Qt.NoBrush)
        painter.setPen(QPen(grid_col, 1))
        painter.drawRect(plot_rect)

        legend_x = ml + 6
        legend_y = 14.0
        for s in windowed_series:
            vals = s.get("values", [])
            epochs = s.get("epochs", [])
            col = QColor(s.get("color", "#00E5FF"))

            path = QPainterPath()
            fill_path = QPainterPath()
            n = len(vals)
            first_x = ml
            last_x = ml + pw
            for idx, v in enumerate(vals):
                if use_epochs:
                    fx = (epochs[idx] - t_min) / (t_max - t_min)
                else:
                    fx = idx / max(1, n - 1)
                px = ml + fx * pw
                py = mt + ph - ((v - ymin) / max(1e-6, ymax - ymin)) * ph
                last_x = px
                if idx == 0:
                    first_x = px
                    path.moveTo(px, py)
                    fill_path.moveTo(first_x, mt + ph)
                    fill_path.lineTo(px, py)
                else:
                    path.lineTo(px, py)
                    fill_path.lineTo(px, py)
            fill_path.lineTo(last_x, mt + ph)
            fill_path.closeSubpath()

            painter.save()
            painter.setClipRect(plot_rect)
            grad = QLinearGradient(0, mt, 0, mt + ph)
            c_top = QColor(col); c_top.setAlpha(30)
            c_bot = QColor(col); c_bot.setAlpha(2)
            grad.setColorAt(0.0, c_top)
            grad.setColorAt(1.0, c_bot)
            painter.fillPath(fill_path, QBrush(grad))

            painter.setBrush(Qt.NoBrush)
            painter.setPen(QPen(col, 2.0, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            painter.drawPath(path)

            last_y = mt + ph - ((vals[-1] - ymin) / max(1e-6, ymax - ymin)) * ph
            painter.setPen(Qt.NoPen)
            painter.setBrush(QBrush(col))
            painter.drawEllipse(QPointF(last_x, last_y), 3.5, 3.5)
            painter.restore()

            chip_txt = f"{s.get('name', 'ROI')}: {vals[-1]:.1f}{self._unit_sym}"
            chip_w = min(155.0, len(chip_txt) * 6.5 + 14.0)
            if legend_x + chip_w > ml + pw:
                legend_x = ml + 6
                legend_y = mt - 3.0
            if legend_y <= mt:
                painter.setFont(QFont("Segoe UI", 8, QFont.Bold))
                painter.setPen(col)
                painter.drawText(QPointF(legend_x, legend_y), chip_txt)
            legend_x += chip_w

        if ml <= self._hover_x <= ml + pw and windowed_series:
            painter.setPen(QPen(QColor("#00E5FF"), 1, Qt.DotLine))
            painter.drawLine(QPointF(self._hover_x, mt), QPointF(self._hover_x, mt + ph))
            frac_x = (self._hover_x - ml) / pw
            y_off = mt + 14
            for s in windowed_series[:4]:
                vals = s.get("values", [])
                times = s.get("times", [])
                epochs = s.get("epochs", [])
                if use_epochs and epochs:
                    target_ep = t_min + frac_x * (t_max - t_min)
                    idx = min(range(len(epochs)), key=lambda i: abs(epochs[i] - target_ep))
                else:
                    idx = min(len(vals) - 1, max(0, int(round(frac_x * (len(vals) - 1)))))
                t_lbl = times[idx] if idx < len(times) else ""
                painter.setPen(QColor(s.get("color", "#00E5FF")))
                painter.setFont(QFont("Consolas", 8, QFont.Bold))
                txt = f"{s.get('name','ROI')} {vals[idx]:.1f}{self._unit_sym}" + (f" @{t_lbl}" if s is windowed_series[0] and t_lbl else "")
                painter.drawText(QPointF(min(ml + pw - 165, self._hover_x + 6), y_off), txt)
                y_off += 13

        ref_s = max(windowed_series, key=lambda s: len(s.get("times", [])))
        ref_times = ref_s.get("times", [])
        if ref_times:
            painter.setPen(text_col)
            painter.setFont(QFont("Consolas", 8))
            painter.drawText(QRectF(ml, mt + ph + 3, 80, 18), Qt.AlignLeft | Qt.AlignVCenter, ref_times[0])
            if len(ref_times) > 2:
                painter.drawText(QRectF(ml + pw * 0.5 - 40, mt + ph + 3, 80, 18), Qt.AlignCenter, ref_times[len(ref_times) // 2])
            painter.drawText(QRectF(ml + pw - 80, mt + ph + 3, 80, 18), Qt.AlignRight | Qt.AlignVCenter, ref_times[-1])


class HistogramPlotItem(QQuickPaintedItem):
    """Real-time pixel temperature distribution histogram."""

    darkChanged = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._counts: List[int] = []
        self._edges: List[float] = []
        self._color = "#00E5FF"
        self._unit_sym = "°C"
        self._title = "Frame Temperature"
        self._is_dark = True

    @Property(bool, notify=darkChanged)
    def isDark(self) -> bool:
        return self._is_dark

    @isDark.setter
    def isDark(self, val: bool) -> None:
        self._is_dark = bool(val)
        self.darkChanged.emit()
        self.update()

    def set_histogram(self, counts: List[int], edges: List[float], color: str, unit_sym: str, title: str) -> None:
        self._counts = counts
        self._edges = edges
        self._color = color
        self._unit_sym = unit_sym
        self._title = title
        self.update()

    def paint(self, painter: QPainter) -> None:
        br = self.boundingRect()
        painter.setRenderHint(QPainter.Antialiasing, True)
        bg = QColor("#070B14") if self._is_dark else QColor("#F8FAFC")
        grid_col = QColor("#18243C") if self._is_dark else QColor("#DDE5EF")
        text_col = QColor("#94A3B8") if self._is_dark else QColor("#475569")
        painter.fillRect(br, bg)

        if not self._counts:
            painter.setPen(text_col)
            painter.drawText(br, Qt.AlignCenter, "Waiting for thermal frames...")
            return

        ml, mr, mt, mb = 62, 16, 22, 26
        pw = max(10.0, br.width() - ml - mr)
        ph = max(10.0, br.height() - mt - mb)
        max_c = max(max(self._counts), 1)

        painter.setPen(text_col)
        painter.setFont(QFont("Segoe UI", 9, QFont.DemiBold))
        painter.drawText(QRectF(ml, 2, pw, 18), Qt.AlignLeft | Qt.AlignVCenter, f"Source: {self._title}")

        for i in range(4):
            frac = i / 3.0
            gy = mt + ph - frac * ph
            painter.setPen(QPen(grid_col, 1, Qt.DashLine))
            painter.drawLine(QPointF(ml, gy), QPointF(ml + pw, gy))
            painter.setPen(text_col)
            painter.setFont(QFont("Consolas", 8))
            painter.drawText(QRectF(2, gy - 8, ml - 6, 16), Qt.AlignRight | Qt.AlignVCenter, str(int(frac * max_c)))

        bar_col = QColor(self._color)
        fill_col = QColor(bar_col)
        fill_col.setAlpha(185)
        n = len(self._counts)
        bw = pw / max(1, n)
        for i, c in enumerate(self._counts):
            bh = (c / max_c) * ph
            bx = ml + i * bw + 1
            by = mt + ph - bh
            painter.fillRect(QRectF(bx, by, max(1.0, bw - 2), bh), fill_col)
            painter.setPen(QPen(bar_col, 1))
            painter.drawRect(QRectF(bx, by, max(1.0, bw - 2), bh))

        if len(self._edges) >= 2:
            painter.setPen(text_col)
            painter.setFont(QFont("Consolas", 8))
            painter.drawText(QRectF(ml, mt + ph + 4, 80, 18), Qt.AlignLeft | Qt.AlignVCenter, f"{self._edges[0]:.1f}{self._unit_sym}")
            mid = self._edges[len(self._edges) // 2]
            painter.drawText(QRectF(ml + pw * 0.5 - 40, mt + ph + 4, 80, 18), Qt.AlignCenter, f"{mid:.1f}{self._unit_sym}")
            painter.drawText(QRectF(ml + pw - 80, mt + ph + 4, 80, 18), Qt.AlignRight | Qt.AlignVCenter, f"{self._edges[-1]:.1f}{self._unit_sym}")


class LineProfilePlotItem(QQuickPaintedItem):
    """Spatial cross-section temperature profile across a Line ROI or center scan line."""

    darkChanged = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._values: List[float] = []
        self._label = "Center Scan Profile"
        self._unit_sym = "°C"
        self._true_len_px = 0
        self._is_dark = True

    @Property(bool, notify=darkChanged)
    def isDark(self) -> bool:
        return self._is_dark

    @isDark.setter
    def isDark(self, val: bool) -> None:
        self._is_dark = bool(val)
        self.darkChanged.emit()
        self.update()

    def set_profile(self, values: List[float], label: str, unit_sym: str, true_len_px: int = 0) -> None:
        self._values = values
        self._label = label
        self._unit_sym = unit_sym
        self._true_len_px = int(true_len_px) if true_len_px > 0 else len(values)
        self.update()

    def paint(self, painter: QPainter) -> None:
        br = self.boundingRect()
        painter.setRenderHint(QPainter.Antialiasing, True)
        bg = QColor("#070B14") if self._is_dark else QColor("#F8FAFC")
        grid_col = QColor("#18243C") if self._is_dark else QColor("#DDE5EF")
        text_col = QColor("#94A3B8") if self._is_dark else QColor("#475569")
        painter.fillRect(br, bg)

        if len(self._values) < 2:
            painter.setPen(text_col)
            painter.setFont(QFont("Segoe UI", 9))
            painter.drawText(br, Qt.AlignCenter, "Draw a Line ROI for spatial profile (using center row)")
            return

        ml, mr, mt, mb = 50, 14, 22, 22
        pw = max(10.0, br.width() - ml - mr)
        ph = max(10.0, br.height() - mt - mb)
        ymin = min(self._values)
        ymax = max(self._values)
        if abs(ymax - ymin) < 1.0:
            ymin -= 2.0
            ymax += 2.0
        else:
            pad = (ymax - ymin) * 0.12
            ymin -= pad
            ymax += pad

        painter.setPen(text_col)
        painter.setFont(QFont("Segoe UI", 9, QFont.DemiBold))
        painter.drawText(QRectF(ml, 2, pw, 18), Qt.AlignLeft | Qt.AlignVCenter, f"{self._label}  (Peak {max(self._values):.1f}{self._unit_sym})")

        for i in range(4):
            frac = i / 3.0
            gy = mt + ph - frac * ph
            painter.setPen(QPen(grid_col, 1, Qt.DashLine))
            painter.drawLine(QPointF(ml, gy), QPointF(ml + pw, gy))
            val = ymin + frac * (ymax - ymin)
            painter.setPen(text_col)
            painter.setFont(QFont("Consolas", 8))
            painter.drawText(QRectF(2, gy - 8, ml - 6, 16), Qt.AlignRight | Qt.AlignVCenter, f"{val:.0f}{self._unit_sym}")

        path = QPainterPath()
        fill_path = QPainterPath()
        n = len(self._values)
        for i, v in enumerate(self._values):
            px = ml + (i / max(1, n - 1)) * pw
            py = mt + ph - ((v - ymin) / max(1e-6, ymax - ymin)) * ph
            if i == 0:
                path.moveTo(px, py)
                fill_path.moveTo(px, mt + ph)
                fill_path.lineTo(px, py)
            else:
                path.lineTo(px, py)
                fill_path.lineTo(px, py)
        fill_path.lineTo(ml + pw, mt + ph)
        fill_path.closeSubpath()

        grad = QLinearGradient(0, mt, 0, mt + ph)
        grad.setColorAt(0.0, QColor(0, 229, 255, 65))
        grad.setColorAt(1.0, QColor(0, 229, 255, 4))
        painter.fillPath(fill_path, QBrush(grad))
        painter.setPen(QPen(QColor("#00E5FF"), 2.0))
        painter.drawPath(path)

        painter.setPen(text_col)
        painter.setFont(QFont("Consolas", 8))
        span_px = self._true_len_px if self._true_len_px > 0 else n
        painter.drawText(QRectF(ml, mt + ph + 2, pw, 16), Qt.AlignCenter, f"0 px  ────────────────  {span_px} px")


class Thermal3DPlotItem(QQuickPaintedItem):
    """Interactive rotatable 3D isometric thermal elevation terrain mesh."""

    darkChanged = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAcceptedMouseButtons(Qt.LeftButton)
        self._grid: Optional[np.ndarray] = None  # downsampled (R, C)
        self._colors: Optional[np.ndarray] = None  # downsampled (R, C, 3)
        self._zmin = 20.0
        self._zmax = 150.0
        self._unit_sym = "°C"
        self._is_dark = True
        self._yaw = 0.65
        self._pitch = 0.55
        self._last_pos: Optional[QPointF] = None

    @Property(bool, notify=darkChanged)
    def isDark(self) -> bool:
        return self._is_dark

    @isDark.setter
    def isDark(self, val: bool) -> None:
        self._is_dark = bool(val)
        self.darkChanged.emit()
        self.update()

    def mousePressEvent(self, event) -> None:
        self._last_pos = event.position()

    def mouseMoveEvent(self, event) -> None:
        if self._last_pos is not None:
            dx = event.position().x() - self._last_pos.x()
            dy = event.position().y() - self._last_pos.y()
            self._yaw += dx * 0.01
            self._pitch = max(0.15, min(1.35, self._pitch + dy * 0.01))
            self._last_pos = event.position()
            self.update()

    def mouseReleaseEvent(self, event) -> None:
        self._last_pos = None

    def set_surface(self, temp_grid: np.ndarray, rgb_grid: np.ndarray, zmin: float, zmax: float, unit_sym: str) -> None:
        self._grid = temp_grid
        self._colors = rgb_grid
        self._zmin = zmin
        self._zmax = max(zmin + 1.0, zmax)
        self._unit_sym = unit_sym
        self.update()

    def paint(self, painter: QPainter) -> None:
        br = self.boundingRect()
        painter.setRenderHint(QPainter.Antialiasing, True)
        bg = QColor("#070B14") if self._is_dark else QColor("#F8FAFC")
        text_col = QColor("#94A3B8") if self._is_dark else QColor("#475569")
        painter.fillRect(br, bg)

        if (
            self._grid is None
            or self._colors is None
            or self._grid.ndim != 2
            or self._colors.ndim != 3
        ):
            painter.setPen(text_col)
            painter.drawText(br, Qt.AlignCenter, "Waiting for thermal surface...")
            return

        rows, cols = self._grid.shape
        if rows < 2 or cols < 2 or self._colors.shape[:2] != (rows, cols):
            painter.setPen(text_col)
            painter.drawText(br, Qt.AlignCenter, "Waiting for thermal surface...")
            return

        w_px = max(80, int(br.width()))
        h_px = max(80, int(br.height()))
        cx, cy = w_px * 0.5, h_px * 0.58
        scale = min(w_px, h_px) * 0.46
        cy_sin, cy_cos = math.sin(self._yaw), math.cos(self._yaw)
        cp_sin, cp_cos = math.sin(self._pitch), math.cos(self._pitch)

        u = np.linspace(-1.0, 1.0, cols, dtype=np.float32)[np.newaxis, :]
        v = np.linspace(-1.0, 1.0, rows, dtype=np.float32)[:, np.newaxis]
        safe_grid = np.nan_to_num(self._grid, nan=self._zmin, posinf=self._zmax, neginf=self._zmin)
        z = np.clip((safe_grid - self._zmin) / (self._zmax - self._zmin), 0.0, 1.0) * 1.15 - 0.35

        xr = u * cy_cos - v * cy_sin
        yr = u * cy_sin + v * cy_cos
        sx = (cx + xr * scale).astype(np.int32)
        sy = (cy + (yr * cp_cos - z * cp_sin) * scale).astype(np.int32)

        # Render onto fast OpenCV RGB buffer (15x faster than Python QPolygonF loop)
        bg_rgb = (7, 11, 20) if self._is_dark else (248, 250, 252)
        canvas = np.empty((h_px, w_px, 3), dtype=np.uint8)
        canvas[:, :] = bg_rgb

        depth = yr[:-1, :-1] + yr[1:, 1:]
        order = np.argsort(depth.ravel())
        c_minus = cols - 1
        pts = np.empty((4, 2), dtype=np.int32)
        for flat_i in order:
            r = int(flat_i // c_minus)
            c = int(flat_i % c_minus)
            pts[0, 0], pts[0, 1] = sx[r, c], sy[r, c]
            pts[1, 0], pts[1, 1] = sx[r, c + 1], sy[r, c + 1]
            pts[2, 0], pts[2, 1] = sx[r + 1, c + 1], sy[r + 1, c + 1]
            pts[3, 0], pts[3, 1] = sx[r + 1, c], sy[r + 1, c]
            col_rgb = self._colors[r, c]
            rgb_t = (int(col_rgb[0]), int(col_rgb[1]), int(col_rgb[2]))
            edge_t = (max(0, rgb_t[0] - 35), max(0, rgb_t[1] - 35), max(0, rgb_t[2] - 35))
            cv2.fillConvexPoly(canvas, pts, rgb_t, lineType=cv2.LINE_8)
            cv2.polylines(canvas, [pts], True, edge_t, 1, lineType=cv2.LINE_8)

        qimg = QImage(canvas.data, w_px, h_px, w_px * 3, QImage.Format.Format_RGB888)
        painter.drawImage(QRectF(0, 0, br.width(), br.height()), qimg)

        painter.setPen(text_col)
        painter.setFont(QFont("Segoe UI", 9, QFont.DemiBold))
        painter.drawText(QRectF(10, 6, br.width() - 20, 18), Qt.AlignLeft, f"3D Thermal Surface ({self._zmin:.1f}..{self._zmax:.1f}{self._unit_sym}) • Drag to Orbit")


class VisualVideoItem(QQuickPaintedItem):
    """GIL-safe visual camera surface (RenderTarget.Image)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setRenderTarget(QQuickPaintedItem.RenderTarget.Image)
        self.setOpaquePainting(True)
        self.setAntialiasing(False)
        self._rgb_ref: Optional[np.ndarray] = None
        self._image: Optional[QImage] = None

    def update_rgb(self, rgb: np.ndarray) -> None:
        if rgb is None or not isinstance(rgb, np.ndarray) or rgb.ndim != 3 or rgb.shape[2] != 3:
            return
        if rgb.dtype != np.uint8:
            rgb = np.clip(rgb, 0, 255).astype(np.uint8)
        h, w, _ = rgb.shape
        if h <= 0 or w <= 0:
            return
        self._rgb_ref = rgb if rgb.flags["C_CONTIGUOUS"] else np.ascontiguousarray(rgb)
        self._image = QImage(self._rgb_ref.data, w, h, w * 3, QImage.Format.Format_RGB888)
        self.update()

    def paint(self, painter: QPainter) -> None:
        br = self.boundingRect()
        painter.fillRect(br, QColor("#060A14"))
        if self._image is None or self._image.isNull():
            painter.setPen(QColor("#64748B"))
            painter.setFont(QFont("Segoe UI", 10))
            painter.drawText(br, Qt.AlignCenter, "VISUAL CAMERA STANDBY")
            return
        iw, ih = float(self._image.width()), float(self._image.height())
        scale = min(br.width() / max(1.0, iw), br.height() / max(1.0, ih))
        dw, dh = iw * scale, ih * scale
        painter.drawImage(QRectF((br.width() - dw) * 0.5, (br.height() - dh) * 0.5, dw, dh), self._image)
