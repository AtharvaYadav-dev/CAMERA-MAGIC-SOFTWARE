"""Optimized ThermCam Studio QML Bridge with background QThread acquisition & vectorized analytics."""

from collections import deque
from datetime import datetime
import os
import threading
import time
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
from PySide6.QtCore import QObject, QThread, QTimer, Qt, Property, Signal, Slot

from core.alarm_engine import AlarmEngine
from core.constants import (
    CAM_MODEL_RESOLUTIONS,
    DEFAULT_TEMP_RANGES,
    EMISSIVITY_PRESETS,
    PALETTE_LIST,
    ROI_TYPE_LABEL,
    ROI_TYPE_PREFIX,
    RoiType,
    TEMP_UNIT_SYMBOL,
    TempUnit,
    c_to_unit,
    unit_to_c,
)
from core.database import DatabaseManager
from core.palette_manager import PaletteManager
from core.recording_engine import (
    CsvExporter,
    RadiometricRecorder,
    generate_html_report,
    render_rois_on_rgb,
    save_radiometric_snapshot,
)
from core.roi_engine import RoiEngine
from core.sdk_bridge import CameraEngine, CameraRuntimeState, get_local_ipv4_addresses


class AcquisitionWorker(QThread):
    """Background worker acquiring thermal frames & computing ROIs off the Qt UI thread with frame coalescing."""

    flushRequested = Signal()

    def __init__(self, bridge: "CameraBridge", parent=None):
        super().__init__(parent)
        self.bridge = bridge
        self._running = True

    def stop(self) -> None:
        self._running = False
        self.wait(1500)

    def run(self) -> None:
        fps_counters: Dict[int, Tuple[int, float]] = {}
        last_roi_calc: Dict[int, float] = {}
        while self._running:
            t_loop_start = time.perf_counter()
            frames_payload: Dict[int, Tuple[np.ndarray, np.ndarray]] = {}
            roi_stats_batch: Dict[Tuple[int, int], Dict[str, Any]] = {}

            cam_ids = self.bridge.engine.list_camera_ids()
            for cam_id in cam_ids:
                if not self._running:
                    break
                res = self.bridge.engine.acquire_frame(cam_id)
                if res is None:
                    continue
                temp_c, rgb = res
                st = self.bridge.engine.cameras.get(cam_id)
                if not st or not st.is_streaming:
                    continue
                frames_payload[cam_id] = (temp_c, rgb)

                now = time.perf_counter()
                cnt, t0 = fps_counters.get(cam_id, (0, now))
                cnt += 1
                if (now - t0) >= 1.0:
                    st.actual_fps = round(cnt / (now - t0), 1)
                    fps_counters[cam_id] = (0, now)
                else:
                    fps_counters[cam_id] = (cnt, t0)

                # Compute ROIs off UI thread at ~10 Hz (avoids redundant 30 Hz CPU/GC churn)
                rois = self.bridge.get_rois_snapshot(cam_id)
                if rois and (now - last_roi_calc.get(cam_id, 0.0)) >= 0.095:
                    last_roi_calc[cam_id] = now
                    need_px = self.bridge.needs_roi_pixels()
                    computed = self.bridge.roi_engine.compute_all(
                        temp_c, rois, st.temp_unit, st.emissivity, include_pixels=need_px
                    )
                    for item in computed:
                        roi_stats_batch[(cam_id, item["roiID"])] = item

                # Write recorder off UI thread (clean MP4 + ROI-annotated MP4 + radiometric RAW)
                with self.bridge._rec_lock:
                    rec = self.bridge._recorders.get(cam_id)
                    if rec is not None:
                        roi_rgb = None
                        if rois:
                            cur_stats = {
                                rid: val
                                for (cid, rid), val in roi_stats_batch.items()
                                if cid == cam_id
                            }
                            if not cur_stats:
                                for item in self.bridge.roi_engine.compute_all(
                                    temp_c, rois, st.temp_unit, st.emissivity, include_pixels=False
                                ):
                                    cur_stats[item["roiID"]] = item
                            roi_rgb = render_rois_on_rgb(rgb, rois, cur_stats, st.temp_unit)
                        rec.write_frame(temp_c, rgb, roi_rgb=roi_rgb)

            if frames_payload and self._running:
                if self.bridge._stage_worker_payload(frames_payload, roi_stats_batch):
                    self.flushRequested.emit()

            elapsed = time.perf_counter() - t_loop_start
            sleep_ms = max(2, int((0.032 - elapsed) * 1000))
            self.msleep(sleep_ms)


class CameraBridge(QObject):
    camerasChanged = Signal()
    cameraPropsChanged = Signal()
    discoveredChanged = Signal()
    activeCameraChanged = Signal()
    roisChanged = Signal()
    roiSummaryChanged = Signal()
    telemetryChanged = Signal()
    selectedRoiChanged = Signal()
    clipboardChanged = Signal()
    toolModeChanged = Signal()
    layoutChanged = Signal()
    alarmsChanged = Signal()
    alarmLogsChanged = Signal()
    recordingChanged = Signal()
    csvExportChanged = Signal()
    chartConfigChanged = Signal()
    histogramConfigChanged = Signal()
    highlightConfigChanged = Signal()
    isothermsChanged = Signal()

    def __init__(
        self,
        proj_dir: str,
        sdk_dir: str,
        db: DatabaseManager,
        notifications,
        parent=None,
    ):
        super().__init__(parent)
        self.proj_dir = proj_dir
        self.sdk_dir = sdk_dir
        self.db = db
        self.notifications = notifications

        self.palette_mgr = PaletteManager(os.path.join(proj_dir, "colorpalette"))
        self.engine = CameraEngine(sdk_dir, self.palette_mgr)
        self.roi_engine = RoiEngine()
        self.alarm_engine = AlarmEngine(db, os.path.join(proj_dir, "Audio"))

        self._video_items: Dict[int, Any] = {}
        self._scale_items: Dict[int, Any] = {}
        self._chart_item = None
        self._hist_item = None
        self._profile_item = None
        self._surface3d_item = None

        self._last_frames_c: Dict[int, np.ndarray] = {}
        self._last_frames_rgb: Dict[int, np.ndarray] = {}
        self._rois_lock = threading.RLock()
        self._rois_by_cam: Dict[int, List[Dict[str, Any]]] = {}
        self._roi_stats: Dict[Tuple[int, int], Dict[str, Any]] = {}
        self._active_alarm_rois: Dict[Tuple[int, int], str] = {}
        self._active_alerts: List[Dict[str, Any]] = []
        self._alert_sig: List[Tuple[Any, ...]] = []
        self._alarm_muted: bool = False

        self._active_cam_id: int = 1
        self._selected_roi_id: int = -1
        self._clipboard_roi: Optional[Dict[str, Any]] = None
        self._active_tool: str = "cursor"
        self._show_hot_cold: bool = True
        self._hide_all_rois: bool = False
        self._layout_mode: str = "1x1"

        self._discovered_cameras: List[Dict[str, Any]] = []
        self._local_ips: List[str] = get_local_ipv4_addresses()

        self._rec_lock = threading.RLock()
        self._recorders: Dict[int, RadiometricRecorder] = {}
        self._csv_exporters: Dict[int, CsvExporter] = {}
        self._last_csv_write: float = 0.0

        self._chart_enabled_rois: Dict[Tuple[int, int], bool] = {}
        self._chart_series: Dict[Tuple[int, int], Dict[str, Any]] = {}
        self._chart_interval_sec: float = 1.0
        self._last_chart_sample: float = 0.0
        self._chart_paused: bool = False

        self._hist_cam_id: int = 1
        self._hist_roi_id: int = 0
        self._hist_color: str = "#00E5FF"
        self._hist_bins: int = 32

        self._hl_cam_id: int = 1
        self._hl_roi_id: int = 0
        self._hl_metric: str = "Max"
        self._hl_custom_title: str = ""
        self._hl_title: str = "Frame Max Temperature"
        self._hl_value_str: str = "-- °C"
        self._roi_font_size: int = 11

        self._hover_info: Dict[int, Dict[str, Any]] = {}
        self._pending_lock = threading.Lock()
        self._pending_payload: Optional[Tuple[Dict[int, Tuple[np.ndarray, np.ndarray]], Dict[Tuple[int, int], Dict[str, Any]]]] = None
        self._flush_queued: bool = False
        self._cached_alarm_rules: List[Dict[str, Any]] = self.db.get_alarm_rules()
        self._cached_global_cfg: Dict[str, Any] = self.db.get_global_config()

        self._init_default_demo()

        # Background acquisition thread (coalesced queued delivery prevents UI backlog)
        self._worker = AcquisitionWorker(self)
        self._worker.flushRequested.connect(self._flush_worker_payload, Qt.ConnectionType.QueuedConnection)
        self._worker.start()

        # 4 Hz UI telemetry / Chart / Histogram / Alarm timer
        self._ui_timer = QTimer(self)
        self._ui_timer.setInterval(250)
        self._ui_timer.timeout.connect(self._on_ui_tick)
        self._ui_timer.start()

    def needs_roi_pixels(self) -> bool:
        hv = getattr(self._hist_item, "isVisible", lambda: False)() if self._hist_item is not None else False
        pv = getattr(self._profile_item, "isVisible", lambda: False)() if self._profile_item is not None else False
        return bool(hv or pv)

    def invalidate_caches(self) -> None:
        self._cached_global_cfg = self.db.get_global_config()
        self._cached_alarm_rules = self.db.get_alarm_rules()

    def _stage_worker_payload(self, frames_map, roi_stats_batch) -> bool:
        with self._pending_lock:
            self._pending_payload = (frames_map, roi_stats_batch)
            if self._flush_queued:
                return False
            self._flush_queued = True
            return True

    @Slot()
    def _flush_worker_payload(self) -> None:
        with self._pending_lock:
            payload = self._pending_payload
            self._pending_payload = None
            self._flush_queued = False
        if payload is not None:
            self._on_frames_ready(payload)

    def shutdown(self) -> None:
        self._ui_timer.stop()
        if self._worker.isRunning():
            self._worker.stop()
        for cid in list(self._recorders.keys()):
            self.stopRecording(cid)
        for cid in list(self._csv_exporters.keys()):
            self.stopCsvExport(cid)

    def _init_default_demo(self) -> None:
        g_cam = self.db.get_global_camera_settings()
        self._roi_font_size = max(8, min(28, int(g_cam.get("ROIFontSize", 11))))
        cfg_cams = self.db.get_configured_cameras()
        if cfg_cams:
            c0 = cfg_cams[0]
            cid = int(c0["ID"])
            cset = self.db.get_camera_settings(cid)
            _, w, h = CAM_MODEL_RESOLUTIONS.get(int(c0.get("CameraType", 8)), ("THERMCAM 640", 640, 480))
            self.engine.connect_demo_camera(
                cam_id=cid,
                name=cset.get("CameraName", c0.get("CameraModel", "THERMCAM 640")),
                model=c0.get("CameraModel", "THERMCAM 640"),
                ip=c0.get("CameraIP", "192.168.1.115"),
                serial=c0.get("CameraSerialNumber", "2026-01-03-04-1115"),
                width=w,
                height=h,
                scene=0,
                settings=cset,
            )
            self._active_cam_id = cid
            self._hist_cam_id = cid
            self._hl_cam_id = cid
        else:
            self.engine.connect_demo_camera(cam_id=1)
            self._active_cam_id = 1
        self._reload_rois_from_db()
        self._load_isotherms(self._active_cam_id)

    def get_rois_snapshot(self, cam_id: int) -> List[Dict[str, Any]]:
        with self._rois_lock:
            return list(self._rois_by_cam.get(cam_id, []))

    def _load_isotherms(self, cam_id: int) -> None:
        st = self.engine.cameras.get(cam_id)
        if not st:
            return
        rows = self.db.get_isotherms(cam_id)
        isos = []
        for r in rows:
            hx = str(r.get("ColorHex", "#00E5FF")).lstrip("#")
            rgb = (int(hx[0:2], 16), int(hx[2:4], 16), int(hx[4:6], 16)) if len(hx) >= 6 else (0, 229, 255)
            isos.append({
                "id": r["ID"],
                "condition": int(r["Condition"]),
                "temp1_c": float(r["Temp1"]),
                "temp2_c": float(r["Temp2"]),
                "colorHex": "#" + hx,
                "rgb": rgb,
                "enabled": bool(r["IsEnabled"]),
            })
        st.isotherms = isos

    def _reload_rois_from_db(self) -> None:
        new_map: Dict[int, List[Dict[str, Any]]] = {}
        for r in self.db.get_rois():
            cid = int(r["cameraID"])
            new_map.setdefault(cid, []).append(r)
            key = (cid, int(r["roiID"]))
            if key not in self._chart_enabled_rois:
                self._chart_enabled_rois[key] = True
        with self._rois_lock:
            self._rois_by_cam = new_map
        self.roisChanged.emit()
        self.roiSummaryChanged.emit()

    # ---------- QML Item Registrations ----------
    @Slot(int, QObject)
    def registerVideoItem(self, cam_id: int, item: Any) -> None:
        self._video_items[cam_id] = item
        st = self.engine.cameras.get(cam_id)
        if st and item is not None:
            try:
                item.zoomFactor = st.digital_zoom
                rgb = self._last_frames_rgb.get(cam_id)
                if rgb is not None:
                    item.update_rgb(rgb)
            except RuntimeError:
                pass
        self._push_scale(cam_id)

    @Slot(int, QObject)
    def registerScaleItem(self, cam_id: int, item: Any) -> None:
        self._scale_items[cam_id] = item
        self._push_scale(cam_id)

    @Slot(QObject)
    def registerChartItem(self, item: Any) -> None:
        self._chart_item = item

    @Slot(QObject)
    def registerHistogramItem(self, item: Any) -> None:
        self._hist_item = item

    @Slot(QObject)
    def registerProfileItem(self, item: Any) -> None:
        self._profile_item = item

    @Slot(QObject)
    def register3DItem(self, item: Any) -> None:
        self._surface3d_item = item

    def _push_scale(self, cam_id: int) -> None:
        st = self.engine.cameras.get(cam_id)
        item = self._scale_items.get(cam_id)
        if st and item is not None:
            try:
                qimg = self.palette_mgr.make_scale_qimage(st.palette_id, st.invert_palette, 24, 256)
                item.update_scale_image(qimg)
            except RuntimeError:
                self._scale_items.pop(cam_id, None)

    # ---------- Worker Signal Handler (Main UI Thread) ----------
    @Slot(object)
    def _on_frames_ready(self, payload: Tuple[Dict[int, Tuple[np.ndarray, np.ndarray]], Dict[Tuple[int, int], Dict[str, Any]]]) -> None:
        frames_map, roi_stats_batch = payload
        for cid, (temp_c, rgb) in frames_map.items():
            if cid not in self.engine.cameras:
                continue
            self._last_frames_c[cid] = temp_c
            self._last_frames_rgb[cid] = rgb
            v_item = self._video_items.get(cid)
            if v_item is not None:
                try:
                    v_item.update_rgb(rgb)
                except RuntimeError:
                    self._video_items.pop(cid, None)
        if roi_stats_batch:
            self._roi_stats.update(roi_stats_batch)

    def _on_frame_tick(self) -> None:
        """Direct step helper for synchronous tests."""
        for cam_id in self.engine.list_camera_ids():
            res = self.engine.acquire_frame(cam_id)
            if res is None:
                continue
            temp_c, rgb = res
            self._last_frames_c[cam_id] = temp_c
            self._last_frames_rgb[cam_id] = rgb
            v_item = self._video_items.get(cam_id)
            if v_item is not None:
                try:
                    v_item.update_rgb(rgb)
                except RuntimeError:
                    self._video_items.pop(cam_id, None)

    def _on_ui_tick(self) -> None:
        frame_stats: Dict[int, Dict[str, float]] = {}
        cam_names: Dict[int, str] = {}
        now = time.time()

        # Check Recording max duration, Auto-NUC timer & Hardware failure status (cached config -> 0 SQL reads)
        gcfg = self._cached_global_cfg
        try:
            max_rec_min = max(0, int(gcfg.get("recordingDurationMin", 10)))
        except (TypeError, ValueError):
            max_rec_min = 10

        for cam_id, st in list(self.engine.cameras.items()):
            cam_names[cam_id] = st.name
            if st.auto_nuc and st.nuc_interval_min > 0:
                if (now - st.last_nuc_time) >= (st.nuc_interval_min * 60.0):
                    self.engine.trigger_nuc(cam_id)
            if st.disconnected_unexpectedly:
                st.disconnected_unexpectedly = False
                self.notifications.push("Camera Stream Stalled", f"{st.name} stopped sending frames.", "warning")
            with self._rec_lock:
                rec = self._recorders.get(cam_id)
                rec_expired = rec is not None and max_rec_min > 0 and (now - rec.start_time) >= (max_rec_min * 60.0)
            if rec_expired:
                self.stopRecording(cam_id)
                self.notifications.push("Recording Limit", f"Stopped recording on {st.name} ({max_rec_min} min limit).", "info")

            temp_c = self._last_frames_c.get(cam_id)
            if temp_c is None:
                continue
            frame_stats[cam_id] = {
                "min_c": st.frame_min_c,
                "max_c": st.frame_max_c,
                "vtemp_c": st.vtemp_c,
            }
            rois = self.get_rois_snapshot(cam_id)
            if rois and not any(k[0] == cam_id for k in self._roi_stats):
                for item in self.roi_engine.compute_all(temp_c, rois, st.temp_unit, st.emissivity):
                    self._roi_stats[(cam_id, item["roiID"])] = item

        # Prune deleted ROIs and disconnected cameras from _roi_stats
        with self._rois_lock:
            valid_keys = {
                (cid, int(r["roiID"]))
                for cid, rs in self._rois_by_cam.items()
                if cid in self.engine.cameras
                for r in rs
            }
        for k in list(self._roi_stats.keys()):
            if k not in valid_keys:
                self._roi_stats.pop(k, None)

        rules = self._cached_alarm_rules
        active_rois, active_alerts = self.alarm_engine.evaluate(
            rules,
            frame_stats,
            self._roi_stats,
            cam_names,
            on_alarm_triggered=self._handle_alarm_triggered,
        )
        self._active_alarm_rois = active_rois
        new_sig = [(a["cameraId"], a["roiId"], a["ruleType"], a["severity"]) for a in active_alerts]
        self._active_alerts = active_alerts
        if new_sig != self._alert_sig:
            self._alert_sig = new_sig
            self.alarmsChanged.emit()

        if not self._chart_paused and (now - self._last_chart_sample) >= self._chart_interval_sec:
            self._last_chart_sample = now
            ts_str = datetime.now().strftime("%H:%M:%S")

            for (cid, rid), stats in list(self._roi_stats.items()):
                if not self._chart_enabled_rois.get((cid, rid), False):
                    continue
                rois_cam = self.get_rois_snapshot(cid)
                roi_obj = next((r for r in rois_cam if int(r["roiID"]) == rid), None)
                src = str(roi_obj.get("chartSource", "2")) if roi_obj else "2"
                col = str(roi_obj.get("chartColor", "#00E5FF")) if roi_obj else "#00E5FF"
                val_c = float(stats["min_c"] if src == "0" else (stats["avg_c"] if src == "1" else stats["max_c"]))
                ser = self._chart_series.setdefault(
                    (cid, rid),
                    {
                        "name": f"C{cid}:{stats['roiName']}",
                        "color": col,
                        "values_c": deque(maxlen=5000),
                        "times": deque(maxlen=5000),
                        "epochs": deque(maxlen=5000),
                    },
                )
                ser["color"] = col
                ser["name"] = f"C{cid}:{stats['roiName']}"
                ser["values_c"].append(val_c)
                ser["times"].append(ts_str)
                ser["epochs"].append(now)

            if self._chart_item is not None and getattr(self._chart_item, "isVisible", lambda: True)():
                self._push_chart_data()

        if self._hist_item is not None and getattr(self._hist_item, "isVisible", lambda: True)():
            self._update_histogram()
        if self._profile_item is not None and getattr(self._profile_item, "isVisible", lambda: True)():
            self._update_line_profile()
        self._update_surface_3d()
        self._update_highlight()

        if self._csv_exporters and (now - self._last_csv_write) >= 1.0:
            self._last_csv_write = now
            for cid, exporter in list(self._csv_exporters.items()):
                st = self.engine.cameras.get(cid)
                if st:
                    rmap = {rid: s for (c, rid), s in self._roi_stats.items() if c == cid}
                    exporter.write_row(st.frame_min_c, st.frame_max_c, st.vtemp_c, rmap)

        self.telemetryChanged.emit()

    def _push_chart_data(self) -> None:
        if self._chart_item is None:
            return
        active_cam = self.engine.cameras.get(self._active_cam_id)
        unit = active_cam.temp_unit if active_cam else TempUnit.CELSIUS
        series_payload = [
            {
                "name": s["name"],
                "color": s["color"],
                "values": [round(c_to_unit(vc, unit), 2) for vc in s["values_c"]],
                "times": list(s["times"]),
                "epochs": list(s["epochs"]),
            }
            for key, s in self._chart_series.items()
            if self._chart_enabled_rois.get(key, False)
        ]
        self._chart_item.set_data(series_payload, TEMP_UNIT_SYMBOL.get(unit, "°C"))

    def _handle_alarm_triggered(self, event: Dict[str, Any]) -> None:
        self.alarmLogsChanged.emit()
        if not event.get("transitioned", True):
            return
        sev = "error" if event["severity"] == "Critical" else "warning"
        if event.get("visualAlert", True):
            self.notifications.push(
                f"Thermal Alarm ({event['severity']})",
                f"{event['cameraName']} • {event['roiName']}: {event['measuredTemp']:.1f}° ({event['condition']})",
                sev,
            )
        cid = int(event["cameraId"])
        if event.get("captureSnapshot"):
            self.captureSnapshot(cid)
        if event.get("recordVideo") and cid not in self._recorders:
            self.startRecording(cid)

    def _update_histogram(self) -> None:
        if self._hist_item is None:
            return
        st = self.engine.cameras.get(self._hist_cam_id) or self.engine.cameras.get(self._active_cam_id)
        if not st:
            return
        temp_c = self._last_frames_c.get(st.cam_id)
        if temp_c is None:
            return
        pixels_c = None
        title = f"{st.name} — Frame"
        if self._hist_roi_id > 0:
            rs = self._roi_stats.get((st.cam_id, self._hist_roi_id))
            if rs is not None and rs.get("pixels_c") is not None:
                pixels_c = rs["pixels_c"]
                title = f"{st.name} — {rs['roiName']}"
            elif rs is None and not self._find_roi(self._hist_roi_id):
                self._hist_roi_id = 0
                self._hist_color = "#00E5FF"
                self.histogramConfigChanged.emit()
        if pixels_c is None:
            pixels_c = temp_c.ravel()

        sub = pixels_c[::4]
        if sub.size == 0:
            return
        if st.temp_unit == TempUnit.FAHRENHEIT:
            disp = sub * np.float32(1.8) + np.float32(32.0)
        elif st.temp_unit == TempUnit.KELVIN:
            disp = sub + np.float32(273.15)
        else:
            disp = sub

        counts, edges = np.histogram(disp, bins=self._hist_bins)
        self._hist_item.set_histogram(
            counts.tolist(),
            [round(float(e), 2) for e in edges],
            self._hist_color,
            TEMP_UNIT_SYMBOL.get(st.temp_unit, "°C"),
            title,
        )

    def _update_line_profile(self) -> None:
        if self._profile_item is None:
            return
        st = self.engine.cameras.get(self._active_cam_id)
        if not st:
            return
        temp_c = self._last_frames_c.get(st.cam_id)
        if temp_c is None:
            return
        sym = TEMP_UNIT_SYMBOL.get(st.temp_unit, "°C")
        cam_rois = self.get_rois_snapshot(st.cam_id)
        line_roi = next(
            (r for r in cam_rois if int(r["roiID"]) == self._selected_roi_id and int(r["roiType"]) == RoiType.LINE_ROI),
            None,
        )
        if line_roi is None:
            line_roi = next(
                (r for r in cam_rois if int(r["roiType"]) == RoiType.LINE_ROI),
                None,
            )
        if line_roi:
            rs = self._roi_stats.get((st.cam_id, int(line_roi["roiID"])))
            if rs is not None and rs.get("pixels_c") is not None and len(rs["pixels_c"]) >= 2:
                vals_c = rs["pixels_c"]
                lbl = f"Line ROI: {rs['roiName']}"
            else:
                vals_c = temp_c[st.height // 2, :]
                lbl = f"Center Scan Row Y={st.height // 2}"
        else:
            vals_c = temp_c[st.height // 2, :]
            lbl = f"Center Scan Row Y={st.height // 2}"

        true_len = int(len(vals_c))
        if true_len > 160:
            idx = np.linspace(0, true_len - 1, 160).astype(np.int32)
            vals_c = vals_c[idx]
        if st.temp_unit == TempUnit.FAHRENHEIT:
            vals = (vals_c * 1.8 + 32.0).tolist()
        elif st.temp_unit == TempUnit.KELVIN:
            vals = (vals_c + 273.15).tolist()
        else:
            vals = vals_c.tolist()
        self._profile_item.set_profile([round(float(v), 2) for v in vals], lbl, sym, true_len)

    def _update_surface_3d(self) -> None:
        if self._surface3d_item is None or not getattr(self._surface3d_item, "isVisible", lambda: True)():
            return
        st = self.engine.cameras.get(self._active_cam_id)
        temp_c = self._last_frames_c.get(self._active_cam_id)
        rgb = self._last_frames_rgb.get(self._active_cam_id)
        if not st or temp_c is None or rgb is None:
            return
        h, w = temp_c.shape
        rs = np.linspace(0, h - 1, 26).astype(np.int32)
        cs = np.linspace(0, w - 1, 26).astype(np.int32)
        t_grid = temp_c[np.ix_(rs, cs)]
        c_grid = rgb[np.ix_(rs, cs)]
        if st.temp_unit == TempUnit.FAHRENHEIT:
            t_disp = t_grid * np.float32(1.8) + np.float32(32.0)
        elif st.temp_unit == TempUnit.KELVIN:
            t_disp = t_grid + np.float32(273.15)
        else:
            t_disp = t_grid
        sym = TEMP_UNIT_SYMBOL.get(st.temp_unit, "°C")
        self._surface3d_item.set_surface(
            t_disp,
            c_grid,
            c_to_unit(st.span_min_c, st.temp_unit),
            c_to_unit(st.span_max_c, st.temp_unit),
            sym,
        )

    def _update_highlight(self) -> None:
        st = self.engine.cameras.get(self._hl_cam_id) or self.engine.cameras.get(self._active_cam_id)
        if not st:
            if self._hl_value_str != "--":
                self._hl_value_str = "--"
                self.highlightConfigChanged.emit()
            return
        sym = TEMP_UNIT_SYMBOL.get(st.temp_unit, "°C")
        prev_title = self._hl_title
        prev_val = self._hl_value_str

        if self._hl_roi_id > 0 and not self._find_roi(self._hl_roi_id):
            self._hl_roi_id = 0

        val_c = st.frame_max_c
        m = self._hl_metric.lower()
        if self._hl_roi_id == 0:
            if m == "min":
                val_c = st.frame_min_c
                new_title = f"{st.name} • Frame Min"
            elif m == "avg":
                val_c = (st.frame_min_c + st.frame_max_c) * 0.5
                new_title = f"{st.name} • Frame Avg"
            elif m == "vtemp":
                val_c = st.vtemp_c
                new_title = f"{st.name} • Camera VTemp"
            else:
                val_c = st.frame_max_c
                new_title = f"{st.name} • Frame Max"
        else:
            rs = self._roi_stats.get((st.cam_id, self._hl_roi_id))
            if rs:
                if m == "vtemp":
                    val_c = st.vtemp_c
                    new_title = f"{st.name} • Camera VTemp"
                elif m == "min":
                    val_c = rs["min_c"]
                    new_title = f"{st.name} • {rs['roiName']} (Min)"
                elif m == "avg":
                    val_c = rs["avg_c"]
                    new_title = f"{st.name} • {rs['roiName']} (Avg)"
                else:
                    val_c = rs["max_c"]
                    new_title = f"{st.name} • {rs['roiName']} (Max)"
            else:
                new_title = prev_title
        if self._hl_custom_title:
            new_title = self._hl_custom_title
        new_val = f"{c_to_unit(val_c, st.temp_unit):.1f} {sym}"
        if new_title != prev_title or new_val != prev_val:
            self._hl_title = new_title
            self._hl_value_str = new_val
            self.highlightConfigChanged.emit()

    # ---------- Properties Exposed to QML ----------
    def _build_cam_dict(self, cid: int, st: CameraRuntimeState) -> Dict[str, Any]:
        sym = TEMP_UNIT_SYMBOL.get(st.temp_unit, "°C")
        with self._rec_lock:
            rec = self._recorders.get(cid)
            rec_sec = int(time.time() - rec.start_time) if rec else 0
        return {
            "camId": cid,
            "name": st.name,
            "model": st.model,
            "ip": st.ip,
            "serial": st.serial,
            "isDemo": st.is_demo,
            "width": st.width,
            "height": st.height,
            "paletteId": st.palette_id,
            "invertPalette": st.invert_palette,
            "autoSpan": st.auto_span,
            "spanMinDisp": round(c_to_unit(st.span_min_c, st.temp_unit), 1),
            "spanMaxDisp": round(c_to_unit(st.span_max_c, st.temp_unit), 1),
            "tempUnit": st.temp_unit,
            "unitSymbol": sym,
            "emissivity": st.emissivity,
            "tempRangeIdx": st.temp_range_idx,
            "autoNuc": st.auto_nuc,
            "nucInterval": st.nuc_interval_min,
            "mirror": st.mirror,
            "flip": st.flip,
            "zoom": st.digital_zoom,
            "focusPos": st.focus_pos,
            "lineScan": st.line_scan,
            "demoScene": st.demo_scene,
            "contrastBoost": st.contrast_boost,
            "sharpenImage": st.sharpen_image,
            "denoiseImage": st.denoise_image,
            "isRecording": rec is not None,
            "recDuration": f"{rec_sec // 60:02d}:{rec_sec % 60:02d}" if rec else "",
            "isCsvExporting": cid in self._csv_exporters,
            "showStatus": st.show_status,
            "showMinTemp": st.show_min_temp,
            "showMaxTemp": st.show_max_temp,
            "showVTemp": st.show_vtemp,
            "showFps": st.show_fps,
            "showOpticalFocus": st.show_optical_focus,
            "showDigitalZoom": st.show_digital_zoom,
            "showFitDisplay": st.show_fit_display,
            "showMirror": st.show_mirror,
            "showFlip": st.show_flip,
            "showInvertPalette": st.show_invert_palette,
            "showIsotherm": st.show_isotherm,
            "showColorPalette": st.show_color_palette,
            "showTempUnit": st.show_temp_unit,
            "showThermalScale": st.show_thermal_scale,
        }

    @Property("QVariantList", notify=camerasChanged)
    def connectedCameras(self) -> List[Dict[str, Any]]:
        """List of connected cameras (ONLY updates when cameras connect or disconnect so viewports stay intact)."""
        return [self._build_cam_dict(cid, st) for cid, st in self.engine.cameras.items()]

    @Property("QVariantMap", notify=cameraPropsChanged)
    def cameraStates(self) -> Dict[str, Any]:
        """Reactive per-camera state map updated on control/setting changes without recreating viewports."""
        return {str(cid): self._build_cam_dict(cid, st) for cid, st in self.engine.cameras.items()}

    @Property("QVariantMap", notify=cameraPropsChanged)
    def globalCameraConfig(self) -> Dict[str, Any]:
        g_cam = self.db.get_global_camera_settings()
        return {
            "roiFontSize": self._roi_font_size,
            "paletteId": max(0, int(g_cam.get("SelectedPalette", 0))),
            "invertPalette": bool(g_cam.get("InvertPalette", 0)),
            "tempUnit": int(g_cam.get("TemperatureUnit", 1)),
            "emissivity": float(g_cam.get("Emissivity", 1.0)),
            "showThermalScale": bool(g_cam.get("DisplayThermalScale", 1)),
            "nucInterval": max(1, int(g_cam.get("NUCInterval", 10))),
        }

    @Property("QVariantMap", notify=telemetryChanged)
    def liveTelemetry(self) -> Dict[str, Any]:
        data = {}
        for cid, st in self.engine.cameras.items():
            sym = TEMP_UNIT_SYMBOL.get(st.temp_unit, "°C")
            with self._rec_lock:
                rec = self._recorders.get(cid)
                rec_sec = int(time.time() - rec.start_time) if rec else 0
            data[str(cid)] = {
                "minTemp": f"{c_to_unit(st.frame_min_c, st.temp_unit):.1f} {sym}",
                "maxTemp": f"{c_to_unit(st.frame_max_c, st.temp_unit):.1f} {sym}",
                "vTemp": f"{c_to_unit(st.vtemp_c, st.temp_unit):.1f} {sym}",
                "spanMin": f"{c_to_unit(st.span_min_c, st.temp_unit):.1f}",
                "spanMax": f"{c_to_unit(st.span_max_c, st.temp_unit):.1f}",
                "spanMid": f"{c_to_unit((st.span_min_c + st.span_max_c) * 0.5, st.temp_unit):.1f}",
                "fps": st.actual_fps,
                "acquireMs": st.acquire_ms,
                "hotX": st.frame_max_pos[0],
                "hotY": st.frame_max_pos[1],
                "coldX": st.frame_min_pos[0],
                "coldY": st.frame_min_pos[1],
                "hover": self._hover_info.get(cid, {}),
                "unitSymbol": sym,
                "recDuration": f"{rec_sec // 60:02d}:{rec_sec % 60:02d}" if rec else "",
            }
        return data

    @Property(int, notify=activeCameraChanged)
    def activeCamId(self) -> int:
        return self._active_cam_id

    @Slot(int)
    def setActiveCamId(self, cam_id: int) -> None:
        if cam_id in self.engine.cameras:
            self._active_cam_id = cam_id
            self.activeCameraChanged.emit()
            self.isothermsChanged.emit()

    @Property(int, notify=selectedRoiChanged)
    def selectedRoiId(self) -> int:
        return self._selected_roi_id

    @Property(bool, notify=clipboardChanged)
    def hasClipboardRoi(self) -> bool:
        return self._clipboard_roi is not None

    @Slot(int)
    def selectRoi(self, roi_id: int) -> None:
        rid = int(roi_id)
        if rid <= 0:
            if self._selected_roi_id != -1:
                self._selected_roi_id = -1
                self.selectedRoiChanged.emit()
            return
        found = self._find_roi(rid)
        if not found:
            return
        cam_id, _ = found
        changed = (self._selected_roi_id != rid)
        self._selected_roi_id = rid
        if cam_id != self._active_cam_id and cam_id in self.engine.cameras:
            self._active_cam_id = cam_id
            self.activeCameraChanged.emit()
            self.isothermsChanged.emit()
        if changed:
            self.selectedRoiChanged.emit()

    @Property(str, notify=toolModeChanged)
    def activeTool(self) -> str:
        return self._active_tool

    @Slot(str)
    def setActiveTool(self, tool: str) -> None:
        self._active_tool = tool
        self.toolModeChanged.emit()

    @Property(bool, notify=toolModeChanged)
    def showHotCold(self) -> bool:
        return self._show_hot_cold

    @Slot()
    def toggleHotCold(self) -> None:
        self._show_hot_cold = not self._show_hot_cold
        self.toolModeChanged.emit()

    @Property(bool, notify=toolModeChanged)
    def hideAllRois(self) -> bool:
        return self._hide_all_rois

    @Slot()
    def toggleHideAllRois(self) -> None:
        self._hide_all_rois = not self._hide_all_rois
        self.toolModeChanged.emit()

    @Property(str, notify=layoutChanged)
    def layoutMode(self) -> str:
        return self._layout_mode

    @Slot(str)
    def setLayoutMode(self, mode: str) -> None:
        self._layout_mode = mode
        self.layoutChanged.emit()

    @Property("QVariantList", notify=camerasChanged)
    def paletteOptions(self) -> List[Dict[str, Any]]:
        return [{"id": idx, "name": name} for idx, name, _ in PALETTE_LIST]

    @Property("QVariantList", notify=camerasChanged)
    def tempRangeOptions(self) -> List[Dict[str, Any]]:
        return [{"id": idx, "label": lbl, "lo": lo, "hi": hi} for idx, lbl, lo, hi in DEFAULT_TEMP_RANGES]

    @Property("QVariantList", notify=camerasChanged)
    def emissivityPresets(self) -> List[Dict[str, Any]]:
        return [{"label": lbl, "value": val} for lbl, val in EMISSIVITY_PRESETS]

    @Property("QVariantList", notify=discoveredChanged)
    def discoveredCameras(self) -> List[Dict[str, Any]]:
        return self._discovered_cameras

    @Property("QVariantList", notify=discoveredChanged)
    def localIpList(self) -> List[str]:
        return self._local_ips

    @Property("QVariantList", notify=camerasChanged)
    def configuredCamerasList(self) -> List[Dict[str, Any]]:
        return self.db.get_configured_cameras()

    @Property(bool, notify=camerasChanged)
    def anyHardwareOnline(self) -> bool:
        return any(not st.is_demo for st in self.engine.cameras.values())

    @Property(bool, notify=recordingChanged)
    def isActiveCamRecording(self) -> bool:
        return self._active_cam_id in self._recorders

    @Property(bool, notify=csvExportChanged)
    def isActiveCamCsvExporting(self) -> bool:
        return self._active_cam_id in self._csv_exporters

    # ---------- ROI List & Summary Properties ----------
    @Slot(int, result="QVariantList")
    def getRoisForCamera(self, cam_id: int) -> List[Dict[str, Any]]:
        if self._hide_all_rois:
            return []
        rois = self._rois_by_cam.get(cam_id, [])
        out = []
        for r in rois:
            if int(r.get("isHidden", 0)) == 1:
                continue
            rid = int(r["roiID"])
            st = self._roi_stats.get((cam_id, rid), {})
            alarm_sev = self._active_alarm_rois.get((cam_id, rid), "")
            item = dict(r)
            item["minDisp"] = st.get("min_disp", 0.0)
            item["maxDisp"] = st.get("max_disp", 0.0)
            item["avgDisp"] = st.get("avg_disp", 0.0)
            item["minX"] = st.get("min_x", r["startX"])
            item["minY"] = st.get("min_y", r["startY"])
            item["maxX"] = st.get("max_x", r["endX"])
            item["maxY"] = st.get("max_y", r["endY"])
            item["alarmSeverity"] = alarm_sev
            out.append(item)
        return out

    @Property("QVariantMap", notify=telemetryChanged)
    def liveRoiStats(self) -> Dict[str, Any]:
        stats_map: Dict[str, Any] = {}
        for cid, rois in self.engine.cameras.items():
            cam_st = rois
            sym = TEMP_UNIT_SYMBOL.get(cam_st.temp_unit, "°C")
            frame_mid_c = (cam_st.frame_min_c + cam_st.frame_max_c) * 0.5
            for r in self.get_rois_snapshot(cid):
                rid = int(r["roiID"])
                st = self._roi_stats.get((cid, rid), {})
                alarm_sev = self._active_alarm_rois.get((cid, rid), "")
                delta_c = st.get("max_c", frame_mid_c) - frame_mid_c
                delta_val = delta_c * 1.8 if cam_st.temp_unit == TempUnit.FAHRENHEIT else delta_c
                stats_map[str(rid)] = {
                    "minDisp": st.get("min_disp", 0.0),
                    "avgDisp": st.get("avg_disp", 0.0),
                    "maxDisp": st.get("max_disp", 0.0),
                    "minX": st.get("min_x", r["startX"]),
                    "minY": st.get("min_y", r["startY"]),
                    "maxX": st.get("max_x", r["endX"]),
                    "maxY": st.get("max_y", r["endY"]),
                    "minTemp": f"{st.get('min_disp', 0.0):.1f}{sym}",
                    "avgTemp": f"{st.get('avg_disp', 0.0):.1f}{sym}",
                    "maxTemp": f"{st.get('max_disp', 0.0):.1f}{sym}",
                    "deltaTemp": f"{delta_val:+.1f}{sym}",
                    "alarmSeverity": alarm_sev,
                }
        return stats_map

    @Property("QVariantList", notify=roiSummaryChanged)
    def roiSummaryList(self) -> List[Dict[str, Any]]:
        rows = []
        for cid, rois in self._rois_by_cam.items():
            cam_st = self.engine.cameras.get(cid)
            if not cam_st:
                continue
            sym = TEMP_UNIT_SYMBOL.get(cam_st.temp_unit, "°C")
            frame_mid_c = (cam_st.frame_min_c + cam_st.frame_max_c) * 0.5
            for r in rois:
                rid = int(r["roiID"])
                st = self._roi_stats.get((cid, rid), {})
                alarm_sev = self._active_alarm_rois.get((cid, rid), "")
                delta_c = st.get("max_c", frame_mid_c) - frame_mid_c
                delta_val = delta_c * 1.8 if cam_st.temp_unit == TempUnit.FAHRENHEIT else delta_c
                rows.append({
                    "roiID": rid,
                    "cameraID": cid,
                    "cameraName": cam_st.name,
                    "roiName": r.get("defineName") or r.get("roiName"),
                    "roiType": ROI_TYPE_LABEL.get(int(r["roiType"]), "ROI"),
                    "minTemp": f"{st.get('min_disp', 0.0):.1f}{sym}",
                    "avgTemp": f"{st.get('avg_disp', 0.0):.1f}{sym}",
                    "maxTemp": f"{st.get('max_disp', 0.0):.1f}{sym}",
                    "deltaTemp": f"{delta_val:+.1f}{sym}",
                    "chartEnabled": self._chart_enabled_rois.get((cid, rid), False),
                    "chartColor": r.get("chartColor", "#00E5FF"),
                    "alarmSeverity": alarm_sev,
                    "isHidden": int(r.get("isHidden", 0)) == 1,
                })
        return rows

    # ---------- Camera Discovery & Connection Slots ----------
    @Slot()
    def refreshLocalIps(self) -> None:
        self._local_ips = get_local_ipv4_addresses()
        self.discoveredChanged.emit()

    @Slot(str)
    def discoverCameras(self, system_ip: str) -> None:
        self._local_ips = get_local_ipv4_addresses()
        self._discovered_cameras = self.engine.discover_hardware_cameras(system_ip)
        self.discoveredChanged.emit()
        if self._discovered_cameras:
            self.notifications.push("Discovery Complete", f"Found {len(self._discovered_cameras)} ThermCam camera(s).", "success")
        else:
            self.notifications.push("No Physical Camera Found", "0 cameras detected on network/USB. You can add a Demo Camera to test all tools.", "info")

    @Slot(str, str, str, int, str)
    def connectHardwareCamera(self, cam_ip: str, system_ip: str, model: str, cam_type: int, serial: str) -> None:
        cid = self.db.upsert_configured_camera(cam_ip, serial, model, cam_type, system_ip=system_ip, status=0)
        if cid in self.engine.cameras:
            self.disconnectCamera(cid)
        cset = self.db.get_camera_settings(cid)
        ok, msg = self.engine.connect_hardware_camera(cid, cam_ip, system_ip, model, serial, cam_type, cset)
        if ok:
            self.db.set_camera_status(cid, 1)
            self._active_cam_id = cid
            self._reload_rois_from_db()
            self._load_isotherms(cid)
            self.camerasChanged.emit()
            self.cameraPropsChanged.emit()
            self.activeCameraChanged.emit()
            self.notifications.push("Camera Connected", msg, "success")
        else:
            self.notifications.push("Connection Failed", msg, "error")

    @Slot(str, int, int)
    def addDemoCamera(self, name: str, cam_type: int, scene: int) -> None:
        model, w, h = CAM_MODEL_RESOLUTIONS.get(cam_type, ("THERMCAM 640", 640, 480))
        new_id = max(list(self.engine.cameras.keys()) + [10]) + 1
        cset = self.db.get_camera_settings(new_id)
        cset["CameraName"] = name or f"{model} #{new_id}"
        self.engine.connect_demo_camera(
            cam_id=new_id,
            name=cset["CameraName"],
            model=model,
            ip=f"192.168.1.{110 + new_id}",
            serial=f"DEMO-{new_id:04d}",
            width=w,
            height=h,
            scene=scene,
            settings=cset,
        )
        self._active_cam_id = new_id
        self._reload_rois_from_db()
        self._load_isotherms(new_id)
        self.camerasChanged.emit()
        self.cameraPropsChanged.emit()
        self.activeCameraChanged.emit()
        self.notifications.push("Demo Camera Added", f"{cset['CameraName']} ({w}x{h}) streaming.", "success")

    @Slot(int)
    def disconnectCamera(self, cam_id: int) -> None:
        st_old = self.engine.cameras.get(cam_id)
        was_hw = st_old is not None and not st_old.is_demo
        self.stopRecording(cam_id)
        self.stopCsvExport(cam_id)
        self.engine.disconnect_camera(cam_id)
        self._video_items.pop(cam_id, None)
        self._scale_items.pop(cam_id, None)
        self._hover_info.pop(cam_id, None)
        self._last_frames_c.pop(cam_id, None)
        self._last_frames_rgb.pop(cam_id, None)
        for k in list(self._roi_stats.keys()):
            if k[0] == cam_id:
                self._roi_stats.pop(k, None)
        if was_hw:
            self.db.set_camera_status(cam_id, 0)
        if self.engine.cameras:
            if self._active_cam_id == cam_id or self._active_cam_id not in self.engine.cameras:
                self._active_cam_id = next(iter(self.engine.cameras.keys()))
        else:
            self._active_cam_id = -1
        self.camerasChanged.emit()
        self.cameraPropsChanged.emit()
        self.activeCameraChanged.emit()
        self.notifications.push("Camera Disconnected", f"Camera #{cam_id} disconnected.", "info")

    # ---------- Camera Controls ----------
    @Slot(int, int)
    def setPalette(self, cam_id: int, palette_id: int) -> None:
        if cam_id not in self.engine.cameras:
            return
        self.engine.set_palette(cam_id, palette_id)
        self._push_scale(cam_id)
        self._persist_cam_settings(self.engine.cameras[cam_id])
        self.cameraPropsChanged.emit()

    @Slot(int)
    def toggleInvertPalette(self, cam_id: int) -> None:
        st = self.engine.cameras.get(cam_id)
        if not st:
            return
        self.engine.set_invert_palette(cam_id, not st.invert_palette)
        self._push_scale(cam_id)
        self._persist_cam_settings(st)
        self.cameraPropsChanged.emit()

    @Slot(int)
    def toggleMirror(self, cam_id: int) -> None:
        st = self.engine.cameras.get(cam_id)
        if not st:
            return
        self.engine.set_mirror(cam_id, not st.mirror)
        self._persist_cam_settings(st)
        self.cameraPropsChanged.emit()

    @Slot(int)
    def toggleFlip(self, cam_id: int) -> None:
        st = self.engine.cameras.get(cam_id)
        if not st:
            return
        self.engine.set_flip(cam_id, not st.flip)
        self._persist_cam_settings(st)
        self.cameraPropsChanged.emit()

    @Slot(int, int)
    def setTempUnit(self, cam_id: int, unit: int) -> None:
        st = self.engine.cameras.get(cam_id)
        if not st:
            return
        self.engine.set_temp_unit(cam_id, unit)
        self._persist_cam_settings(st)
        self._push_chart_data()
        self.cameraPropsChanged.emit()

    @Slot(int, bool, float, float)
    def setSpanSettings(self, cam_id: int, auto_span: bool, span_min_disp: float, span_max_disp: float) -> None:
        st = self.engine.cameras.get(cam_id)
        if not st:
            return
        if auto_span:
            self.engine.set_span(cam_id, True, st.span_min_c, st.span_max_c)
        else:
            lo_c = unit_to_c(span_min_disp, st.temp_unit)
            hi_c = unit_to_c(span_max_disp, st.temp_unit)
            self.engine.set_span(cam_id, False, lo_c, hi_c)
        self._persist_cam_settings(st)
        self.cameraPropsChanged.emit()

    @Slot(int, float)
    def adjustSpanEdge(self, cam_id: int, delta_top_or_bot: float) -> None:
        st = self.engine.cameras.get(cam_id)
        if not st:
            return
        lo_c = max(-40.0, st.span_min_c - delta_top_or_bot)
        hi_c = min(2000.0, max(lo_c + 2.0, st.span_max_c + delta_top_or_bot))
        self.engine.set_span(cam_id, False, lo_c, hi_c)
        self._persist_cam_settings(st)
        self.cameraPropsChanged.emit()

    @Slot(int, bool, bool, bool)
    def setEnhancements(self, cam_id: int, contrast_boost: bool, sharpen: bool, denoise: bool) -> None:
        if cam_id not in self.engine.cameras:
            return
        self.engine.set_enhancements(cam_id, contrast_boost, sharpen, denoise)
        self.cameraPropsChanged.emit()

    @Slot(int)
    def triggerNuc(self, cam_id: int) -> None:
        self.engine.trigger_nuc(cam_id)
        self.notifications.push("Shutter / NUC", f"Non-uniformity correction executed on Camera #{cam_id}.", "info")

    @Slot(int)
    def focusIn(self, cam_id: int) -> None:
        self.engine.focus_in(cam_id)
        self.cameraPropsChanged.emit()

    @Slot(int)
    def focusOut(self, cam_id: int) -> None:
        self.engine.focus_out(cam_id)
        self.cameraPropsChanged.emit()

    @Slot(int, float)
    def setZoom(self, cam_id: int, zoom: float) -> None:
        st = self.engine.cameras.get(cam_id)
        if not st:
            return
        st.digital_zoom = max(1.0, min(8.0, float(zoom)))
        v = self._video_items.get(cam_id)
        if v:
            v.zoomFactor = st.digital_zoom
        self.cameraPropsChanged.emit()

    @Slot(int)
    def fitToDisplay(self, cam_id: int) -> None:
        st = self.engine.cameras.get(cam_id)
        if st:
            st.digital_zoom = 1.0
        v = self._video_items.get(cam_id)
        if v:
            v.resetView()
        self.cameraPropsChanged.emit()

    @Slot(int, int)
    def setDemoScene(self, cam_id: int, scene_idx: int) -> None:
        st = self.engine.cameras.get(cam_id)
        if st and st.is_demo:
            st.demo_scene = int(scene_idx)
            self.cameraPropsChanged.emit()

    @Slot(int, bool, int, str, int)
    @Slot(int, bool, int)
    def setLineScan(self, cam_id: int, enabled: bool, row_y: int, direction: str = "Top", col_x: int = -1) -> None:
        if cam_id not in self.engine.cameras:
            return
        self.engine.set_line_scan(cam_id, enabled, row_y, direction, col_x)
        self.cameraPropsChanged.emit()

    @Slot(int, "QVariantMap")
    def saveCameraSettings(self, cam_id: int, cfg: Dict[str, Any]) -> None:
        st = self.engine.cameras.get(cam_id)
        if not st:
            return
        st.name = str(cfg.get("name", st.name))
        st.temp_range_idx = max(0, int(cfg.get("tempRangeIdx", st.temp_range_idx)))
        st.emissivity = max(0.05, min(1.0, float(cfg.get("emissivity", st.emissivity))))
        st.temp_unit = int(cfg.get("tempUnit", st.temp_unit))
        st.auto_nuc = bool(cfg.get("autoNuc", st.auto_nuc))
        st.nuc_interval_min = max(1, int(cfg.get("nucInterval", st.nuc_interval_min)))
        st.palette_id = max(0, int(cfg.get("paletteId", st.palette_id)))
        st.invert_palette = bool(cfg.get("invertPalette", st.invert_palette))
        st.auto_span = bool(cfg.get("autoSpan", st.auto_span))
        if not st.auto_span:
            lo_c = unit_to_c(float(cfg.get("spanMinDisp", 20.0)), st.temp_unit)
            hi_c = unit_to_c(float(cfg.get("spanMaxDisp", 120.0)), st.temp_unit)
            st.span_min_c = min(lo_c, hi_c)
            st.span_max_c = max(st.span_min_c + 1.0, max(lo_c, hi_c))
        st.flip = bool(cfg.get("flip", st.flip))
        st.mirror = bool(cfg.get("mirror", st.mirror))
        st.fps = max(1, min(120, int(cfg.get("fps", st.fps))))
        for k, attr in [
            ("showStatus", "show_status"), ("showMinTemp", "show_min_temp"),
            ("showMaxTemp", "show_max_temp"), ("showVTemp", "show_vtemp"),
            ("showFps", "show_fps"), ("showOpticalFocus", "show_optical_focus"),
            ("showDigitalZoom", "show_digital_zoom"), ("showFitDisplay", "show_fit_display"),
            ("showMirror", "show_mirror"), ("showFlip", "show_flip"),
            ("showInvertPalette", "show_invert_palette"), ("showIsotherm", "show_isotherm"),
            ("showColorPalette", "show_color_palette"), ("showTempUnit", "show_temp_unit"),
            ("showThermalScale", "show_thermal_scale"),
        ]:
            if k in cfg:
                setattr(st, attr, bool(cfg[k]))

        self.engine.apply_all_hardware_settings(st)
        self._push_scale(cam_id)
        self._persist_cam_settings(st)
        self.cameraPropsChanged.emit()
        self.notifications.push("Settings Saved", f"Updated settings for {st.name}.", "success")

    @Slot("QVariantMap")
    def applyGlobalCameraSettings(self, cfg: Dict[str, Any]) -> None:
        """InfraView Global Camera Settings: apply palette, unit, emissivity, NUC, scale & ROI font size to all cameras."""
        if "roiFontSize" in cfg:
            self._roi_font_size = max(8, min(28, int(cfg["roiFontSize"])))
        self.db.save_global_camera_settings({
            "ROIFontSize": self._roi_font_size,
            "SelectedPalette": int(cfg.get("paletteId", 0)),
            "InvertPalette": int(bool(cfg.get("invertPalette", False))),
            "TemperatureUnit": int(cfg.get("tempUnit", 1)),
            "Emissivity": float(cfg.get("emissivity", 1.0)),
            "DisplayThermalScale": int(bool(cfg.get("showThermalScale", True))),
            "NUCInterval": int(cfg.get("nucInterval", 10)),
        })
        for cid, st in list(self.engine.cameras.items()):
            st.palette_id = max(0, int(cfg.get("paletteId", st.palette_id)))
            st.invert_palette = bool(cfg.get("invertPalette", st.invert_palette))
            st.temp_unit = int(cfg.get("tempUnit", st.temp_unit))
            st.emissivity = max(0.05, min(1.0, float(cfg.get("emissivity", st.emissivity))))
            st.nuc_interval_min = max(1, int(cfg.get("nucInterval", st.nuc_interval_min)))
            st.show_thermal_scale = bool(cfg.get("showThermalScale", st.show_thermal_scale))
            self.engine.apply_all_hardware_settings(st)
            self._push_scale(cid)
            self._persist_cam_settings(st)
        self._push_chart_data()
        self.cameraPropsChanged.emit()
        self.roisChanged.emit()
        self.notifications.push("Global Camera Settings", "Applied & saved global camera settings.", "success")

    @Property(int, notify=roisChanged)
    def roiFontSize(self) -> int:
        return self._roi_font_size

    def _persist_cam_settings(self, st: CameraRuntimeState) -> None:
        self.db.save_camera_settings(st.cam_id, {
            "CameraName": st.name,
            "SelectedTempRange": st.temp_range_idx,
            "Emissivity": st.emissivity,
            "SelectedTempUnit": st.temp_unit,
            "NUCEnabled": int(st.auto_nuc),
            "NUCInterval": st.nuc_interval_min,
            "SelectedPalette": st.palette_id,
            "InvertPallete": int(st.invert_palette),
            "AutoAdjust": int(st.auto_span),
            "SpanMin": st.span_min_c,
            "SpanMax": st.span_max_c,
            "ImageFlip": int(st.flip),
            "ImageMirror": str(int(st.mirror)),
            "CameraFPS": st.fps,
            "ShowStatus": int(st.show_status),
            "ShowMinTemp": int(st.show_min_temp),
            "ShowMaxTemp": int(st.show_max_temp),
            "ShowVTemp": int(st.show_vtemp),
            "ShowFPS": int(st.show_fps),
            "ShowOpticalFocus": int(st.show_optical_focus),
            "ShowDigitalZoom": int(st.show_digital_zoom),
            "ShowFitToDisplay": int(st.show_fit_display),
            "ShowMirror": int(st.show_mirror),
            "ShowFlip": int(st.show_flip),
            "ShowInvertPalette": int(st.show_invert_palette),
            "ShowIsotherm": int(st.show_isotherm),
            "ShowColorPalette": int(st.show_color_palette),
            "ShowTempUnit": int(st.show_temp_unit),
            "ShowThermalScale": int(st.show_thermal_scale),
        })

    # ---------- Isotherms ----------
    @Slot(int, result="QVariantList")
    def getIsotherms(self, cam_id: int) -> List[Dict[str, Any]]:
        st = self.engine.cameras.get(cam_id)
        if not st:
            return []
        return [
            {
                "condition": iso["condition"],
                "temp1": round(c_to_unit(iso["temp1_c"], st.temp_unit), 1),
                "temp2": round(c_to_unit(iso["temp2_c"], st.temp_unit), 1),
                "colorHex": iso["colorHex"],
                "enabled": iso["enabled"],
            }
            for iso in st.isotherms
        ]

    @Slot(int, int, float, float, str)
    def addIsotherm(self, cam_id: int, condition: int, t1_disp: float, t2_disp: float, color_hex: str) -> None:
        st = self.engine.cameras.get(cam_id)
        if not st:
            return
        hx = color_hex.lstrip("#")
        rgb = (int(hx[0:2], 16), int(hx[2:4], 16), int(hx[4:6], 16)) if len(hx) >= 6 else (0, 229, 255)
        st.isotherms.append({
            "condition": int(condition),
            "temp1_c": unit_to_c(t1_disp, st.temp_unit),
            "temp2_c": unit_to_c(t2_disp, st.temp_unit),
            "colorHex": "#" + hx,
            "rgb": rgb,
            "enabled": True,
        })
        self.db.save_isotherms(cam_id, st.isotherms)
        self.engine.sync_isotherms(cam_id)
        self.isothermsChanged.emit()

    @Slot(int, int)
    def removeIsotherm(self, cam_id: int, index: int) -> None:
        st = self.engine.cameras.get(cam_id)
        if st and 0 <= index < len(st.isotherms):
            st.isotherms.pop(index)
            self.db.save_isotherms(cam_id, st.isotherms)
            self.engine.sync_isotherms(cam_id)
            self.isothermsChanged.emit()

    # ---------- Hover & ROI CRUD ----------
    @Slot(int, int, int, result=str)
    def queryHoverTemp(self, cam_id: int, px: int, py: int) -> str:
        st = self.engine.cameras.get(cam_id)
        temp_c = self._last_frames_c.get(cam_id)
        if not st or temp_c is None or px < 0 or py < 0 or px >= st.width or py >= st.height:
            return ""
        tc = float(temp_c[py, px])
        sym = TEMP_UNIT_SYMBOL.get(st.temp_unit, "°C")
        return f"({px},{py}) {c_to_unit(tc, st.temp_unit):.1f} {sym}"

    @Slot(int, int, int)
    def updateHoverPixel(self, cam_id: int, px: int, py: int) -> None:
        st = self.engine.cameras.get(cam_id)
        temp_c = self._last_frames_c.get(cam_id)
        if not st or temp_c is None or px < 0 or py < 0 or px >= st.width or py >= st.height:
            self._hover_info.pop(cam_id, None)
            return
        tc = float(temp_c[py, px])
        sym = TEMP_UNIT_SYMBOL.get(st.temp_unit, "°C")
        self._hover_info[cam_id] = {
            "x": px,
            "y": py,
            "tempStr": f"{c_to_unit(tc, st.temp_unit):.1f} {sym}",
        }

    def _find_roi(self, roi_id: int) -> Optional[Tuple[int, Dict[str, Any]]]:
        for cid, rois in self._rois_by_cam.items():
            for r in rois:
                if int(r["roiID"]) == int(roi_id):
                    return cid, r
        return None

    def _clamp_and_shift_roi(
        self, cam_id: int, sx: int, sy: int, ex: int, ey: int, poly_verts: str, dx: int, dy: int
    ) -> Tuple[int, int, int, int, str]:
        st = self.engine.cameras.get(cam_id)
        w = st.width if st else 640
        h = st.height if st else 512

        xs = [sx, ex]
        ys = [sy, ey]
        pts: List[Tuple[int, int]] = []
        if poly_verts and poly_verts != "0;0":
            for tok in str(poly_verts).split(";"):
                xy = tok.split(",")
                if len(xy) >= 2:
                    try:
                        px, py = int(round(float(xy[0]))), int(round(float(xy[1])))
                        pts.append((px, py))
                        xs.append(px)
                        ys.append(py)
                    except ValueError:
                        pass

        min_x, max_x = min(xs), max(xs)
        min_y, max_y = min(ys), max(ys)
        if dx < 0:
            dx = max(dx, -min_x)
        elif dx > 0:
            dx = min(dx, (w - 1) - max_x)
        if dy < 0:
            dy = max(dy, -min_y)
        elif dy > 0:
            dy = min(dy, (h - 1) - max_y)

        nsx = max(0, min(w - 1, sx + dx))
        nsy = max(0, min(h - 1, sy + dy))
        nex = max(0, min(w - 1, ex + dx))
        ney = max(0, min(h - 1, ey + dy))
        new_poly = poly_verts
        if pts:
            new_poly = ";".join(
                f"{max(0, min(w - 1, px + dx))},{max(0, min(h - 1, py + dy))}" for px, py in pts
            )
        return nsx, nsy, nex, ney, new_poly

    @Slot(int, int, int, int, int, int, str, result=int)
    def createRoi(self, cam_id: int, roi_type: int, sx: int, sy: int, ex: int, ey: int, poly_verts: str = "") -> int:
        existing = self.get_rois_snapshot(cam_id)
        if len(existing) >= 200:
            self.notifications.push("ROI Limit Reached", "Maximum 200 ROIs per camera allowed.", "warning")
            return -1
        prefix = ROI_TYPE_PREFIX.get(roi_type, "ROI")
        max_num = 0
        for r in existing:
            nm = str(r.get("roiName") or "")
            if nm.startswith(prefix) and nm[len(prefix):].isdigit():
                max_num = max(max_num, int(nm[len(prefix):]))
        idx_num = max(len(existing), max_num) + 1
        name = f"{prefix}{idx_num}"
        palette_colors = ["#00E5FF", "#10B981", "#F59E0B", "#A855F7", "#3B82F6", "#EC4899"]
        col = palette_colors[idx_num % len(palette_colors)]
        roi_id = self.db.create_roi(cam_id, roi_type, name, sx, sy, ex, ey, poly_verts or "0;0", col, col)
        self._chart_enabled_rois[(cam_id, roi_id)] = True
        self._selected_roi_id = roi_id
        self._reload_rois_from_db()
        self.selectedRoiChanged.emit()
        return roi_id

    @Slot(int, int, int, int, int, str)
    def moveRoi(self, roi_id: int, sx: int, sy: int, ex: int, ey: int, poly_verts: str = "") -> None:
        self.db.update_roi_coords(roi_id, sx, sy, ex, ey, poly_verts if poly_verts else None)
        self._reload_rois_from_db()

    @Slot(int)
    def deleteRoi(self, roi_id: int) -> None:
        rid = int(roi_id)
        self.db.delete_roi(rid)
        for k in list(self._chart_series.keys()):
            if k[1] == rid:
                self._chart_series.pop(k, None)
        for k in list(self._chart_enabled_rois.keys()):
            if k[1] == rid:
                self._chart_enabled_rois.pop(k, None)
        was_selected = (self._selected_roi_id == rid)
        if was_selected:
            self._selected_roi_id = -1
        self._reload_rois_from_db()
        if was_selected:
            self.selectedRoiChanged.emit()

    @Slot()
    def deleteSelectedRoi(self) -> None:
        if self._selected_roi_id > 0:
            self.deleteRoi(self._selected_roi_id)

    @Slot(int, result=bool)
    def copyRoi(self, roi_id: int) -> bool:
        found = self._find_roi(int(roi_id))
        if not found:
            return False
        _, r = found
        self._clipboard_roi = dict(r)
        self._clipboard_roi["_paste_count"] = 0
        self.clipboardChanged.emit()
        self.notifications.push("ROI Copied", f"Copied {r.get('defineName') or r.get('roiName')} to clipboard.", "info")
        return True

    @Slot(result=bool)
    def copySelectedRoi(self) -> bool:
        if self._selected_roi_id <= 0:
            return False
        return self.copyRoi(self._selected_roi_id)

    @Slot(result=bool)
    def cutSelectedRoi(self) -> bool:
        if self._selected_roi_id <= 0:
            return False
        rid = self._selected_roi_id
        if self.copyRoi(rid):
            self.deleteRoi(rid)
            return True
        return False

    @Slot(int, result=int)
    def pasteRoi(self, target_cam_id: int = -1) -> int:
        if not self._clipboard_roi:
            return -1
        cam_id = int(target_cam_id) if int(target_cam_id) > 0 else self._active_cam_id
        if cam_id not in self.engine.cameras:
            return -1
        existing = self._rois_by_cam.get(cam_id, [])
        if len(existing) >= 200:
            self.notifications.push("ROI Limit Reached", "Maximum 200 ROIs per camera allowed.", "warning")
            return -1

        src = self._clipboard_roi
        cnt = int(src.get("_paste_count", 0))
        offset = ((cnt * 18) % 90) + 18
        src["_paste_count"] = cnt + 1

        rtype = int(src.get("roiType", 4))
        nsx, nsy, nex, ney, npoly = self._clamp_and_shift_roi(
            cam_id,
            int(src.get("startX", 0)),
            int(src.get("startY", 0)),
            int(src.get("endX", 0)),
            int(src.get("endY", 0)),
            str(src.get("polyVertices") or "0;0"),
            offset,
            offset,
        )

        prefix = ROI_TYPE_PREFIX.get(rtype, "ROI")
        name = f"{prefix}{len(existing) + 1}"
        bcol = str(src.get("boundaryColor") or "#00E5FF")
        ccol = str(src.get("chartColor") or bcol)
        new_id = self.db.create_roi(cam_id, rtype, name, nsx, nsy, nex, ney, npoly or "0;0", bcol, ccol)
        props = {
            "defineName": name,
            "emissivity": float(src.get("emissivity", 1.0)),
            "distance": float(src.get("distance", 1.0)),
            "displayMin": int(src.get("displayMin", 1)),
            "displayAvg": int(src.get("displayAvg", 1)),
            "displayMax": int(src.get("displayMax", 1)),
            "displayHotCold": int(src.get("displayHotCold", 1)),
            "isHidden": int(src.get("isHidden", 0)),
            "hideName": int(src.get("hideName", 0)),
            "boundaryColor": bcol,
            "labelColor": str(src.get("labelColor") or "#FFFFFF"),
            "alarmColor": str(src.get("alarmColor") or "#EF4444"),
            "chartColor": ccol,
            "chartSource": str(src.get("chartSource") or "2"),
        }
        self.db.update_roi_properties(new_id, props)
        self._chart_enabled_rois[(cam_id, new_id)] = True
        self._selected_roi_id = new_id
        self._reload_rois_from_db()
        self.selectedRoiChanged.emit()
        return new_id

    @Slot(int, result=int)
    def duplicateRoi(self, roi_id: int) -> int:
        found = self._find_roi(int(roi_id))
        if not found:
            return -1
        cam_id, _ = found
        if self.copyRoi(int(roi_id)):
            return self.pasteRoi(cam_id)
        return -1

    @Slot(result=int)
    def duplicateSelectedRoi(self) -> int:
        if self._selected_roi_id <= 0:
            return -1
        return self.duplicateRoi(self._selected_roi_id)

    @Slot(int, int)
    def nudgeSelectedRoi(self, dx: int, dy: int) -> None:
        if self._selected_roi_id <= 0:
            return
        found = self._find_roi(self._selected_roi_id)
        if not found:
            return
        cam_id, r = found
        nsx, nsy, nex, ney, npoly = self._clamp_and_shift_roi(
            cam_id,
            int(r.get("startX", 0)),
            int(r.get("startY", 0)),
            int(r.get("endX", 0)),
            int(r.get("endY", 0)),
            str(r.get("polyVertices") or "0;0"),
            int(dx),
            int(dy),
        )
        self.moveRoi(self._selected_roi_id, nsx, nsy, nex, ney, npoly if int(r.get("roiType", 0)) == 5 else "")

    @Slot(int)
    def clearCameraRois(self, cam_id: int = -1) -> None:
        cid = int(cam_id) if int(cam_id) > 0 else self._active_cam_id
        rois = list(self._rois_by_cam.get(cid, []))
        if not rois:
            return
        sel_cleared = False
        for r in rois:
            rid = int(r["roiID"])
            if rid == self._selected_roi_id:
                self._selected_roi_id = -1
                sel_cleared = True
            self.db.delete_roi(rid)
            for k in list(self._chart_series.keys()):
                if k[1] == rid:
                    self._chart_series.pop(k, None)
            for k in list(self._chart_enabled_rois.keys()):
                if k[1] == rid:
                    self._chart_enabled_rois.pop(k, None)
        self._reload_rois_from_db()
        if sel_cleared:
            self.selectedRoiChanged.emit()
        self.notifications.push("ROIs Cleared", f"Removed {len(rois)} ROIs from Cam {cid}.", "info")

    @Slot(int, result="QVariantMap")
    def getRoiProperties(self, roi_id: int) -> Dict[str, Any]:
        for rois in self._rois_by_cam.values():
            for r in rois:
                if int(r["roiID"]) == roi_id:
                    return dict(r)
        return {}

    @Slot(int, "QVariantMap")
    def saveRoiProperties(self, roi_id: int, props: Dict[str, Any]) -> None:
        self.db.update_roi_properties(roi_id, props)
        self._reload_rois_from_db()
        self.notifications.push("ROI Updated", f"Saved properties for ROI #{roi_id}.", "success")

    # ---------- Chart / Histogram / Highlight Controls ----------
    @Slot(int, int, bool)
    def setRoiChartEnabled(self, cam_id: int, roi_id: int, enabled: bool) -> None:
        self._chart_enabled_rois[(cam_id, roi_id)] = bool(enabled)
        self.roiSummaryChanged.emit()

    @Slot(int)
    def onRightTabChanged(self, idx: int) -> None:
        cam_id = self._active_cam_id
        st = self.engine.cameras.get(cam_id)
        temp_c = self._last_frames_c.get(cam_id)
        if idx in (1, 2) and st and temp_c is not None:
            rois = self.get_rois_snapshot(cam_id)
            if rois:
                for item in self.roi_engine.compute_all(temp_c, rois, st.temp_unit, st.emissivity, include_pixels=True):
                    self._roi_stats[(cam_id, item["roiID"])] = item
        if idx == 1:
            self._update_histogram()
        elif idx == 2:
            self._update_line_profile()
        elif idx == 3:
            self._update_surface_3d()

    @Slot(float)
    def setChartWindow(self, sec: float) -> None:
        if self._chart_item is not None:
            self._chart_item.set_window_sec(float(sec))

    @Slot(float)
    def setChartInterval(self, sec: float) -> None:
        self._chart_interval_sec = max(0.2, min(600.0, float(sec)))
        self.chartConfigChanged.emit()

    @Slot(bool)
    def setChartPaused(self, paused: bool) -> None:
        self._chart_paused = bool(paused)
        self.chartConfigChanged.emit()

    @Slot()
    def clearChart(self) -> None:
        self._chart_series.clear()
        st = self.engine.cameras.get(self._active_cam_id)
        sym = TEMP_UNIT_SYMBOL.get(st.temp_unit if st else TempUnit.CELSIUS, "°C")
        if self._chart_item:
            self._chart_item.set_data([], sym)

    @Property(bool, notify=chartConfigChanged)
    def chartPaused(self) -> bool:
        return self._chart_paused

    @Property(float, notify=chartConfigChanged)
    def chartInterval(self) -> float:
        return self._chart_interval_sec

    @Slot(int, int, str, int)
    def setHistogramSource(self, cam_id: int, roi_id: int, color_hex: str, bins: int = 32) -> None:
        self._hist_cam_id = int(cam_id)
        self._hist_roi_id = int(roi_id)
        if color_hex:
            self._hist_color = str(color_hex)
        elif roi_id == 0:
            self._hist_color = "#00E5FF"
        self._hist_bins = max(8, min(128, int(bins)))
        self.histogramConfigChanged.emit()
        self._update_histogram()

    @Slot(str)
    def setHighlightMetric(self, metric: str) -> None:
        self._hl_metric = str(metric or "Max")
        self._hl_custom_title = ""
        self._update_highlight()
        self.highlightConfigChanged.emit()

    @Slot(int, int, str)
    def setHighlightSource(self, cam_id: int, roi_id: int, metric: str) -> None:
        self._hl_cam_id = int(cam_id)
        self._hl_roi_id = int(roi_id)
        self._hl_metric = str(metric or "Max")
        self._hl_custom_title = ""
        self._update_highlight()
        self.highlightConfigChanged.emit()

    @Slot(int, int, str, str)
    def setHighlightConfig(self, cam_id: int, roi_id: int, metric: str, custom_title: str) -> None:
        self._hl_cam_id = int(cam_id)
        self._hl_roi_id = int(roi_id)
        self._hl_metric = str(metric or "Max")
        self._hl_custom_title = str(custom_title or "").strip()
        self._update_highlight()
        self.highlightConfigChanged.emit()

    @Property(str, notify=highlightConfigChanged)
    def highlightMetric(self) -> str:
        return self._hl_metric

    @Property(str, notify=highlightConfigChanged)
    def highlightTitle(self) -> str:
        return self._hl_title

    @Property(str, notify=highlightConfigChanged)
    def highlightValue(self) -> str:
        return self._hl_value_str

    # ---------- Alarms ----------
    @Property("QVariantList", notify=alarmsChanged)
    def alarmRules(self) -> List[Dict[str, Any]]:
        return self._cached_alarm_rules

    @Property("QVariantList", notify=alarmsChanged)
    def activeAlerts(self) -> List[Dict[str, Any]]:
        return self._active_alerts

    @Property(bool, notify=alarmsChanged)
    def alarmMuted(self) -> bool:
        return self._alarm_muted

    @Property("QVariantList", notify=alarmLogsChanged)
    def alarmLogs(self) -> List[Dict[str, Any]]:
        return self.db.get_alarm_logs(200)

    @Slot("QVariantMap")
    def addAlarmRule(self, rule: Dict[str, Any]) -> None:
        self.db.add_alarm_rule(rule)
        self._cached_alarm_rules = self.db.get_alarm_rules()
        self.alarmsChanged.emit()
        self.notifications.push("Alarm Rule Added", f"{rule.get('ruleKind', 'Above')} alarm created on {rule.get('roiName', 'Frame')}.", "success")

    @Slot(int)
    def deleteAlarmRule(self, rule_id: int) -> None:
        self.db.delete_alarm_rule(rule_id)
        self._cached_alarm_rules = self.db.get_alarm_rules()
        self.alarmsChanged.emit()

    @Slot(int)
    def acknowledgeAlarmLogs(self, log_id: int = -1) -> None:
        self.db.acknowledge_alarm_logs(log_id)
        self.alarmLogsChanged.emit()
        self.notifications.push("Alarms Acknowledged", "Marked alarm log entries as acknowledged.", "info")

    @Slot()
    def clearAlarmLogs(self) -> None:
        self.db.clear_alarm_logs()
        self.alarmLogsChanged.emit()

    @Slot(bool)
    def setAlarmMuted(self, muted: bool) -> None:
        self._alarm_muted = bool(muted)
        self.alarm_engine.set_muted(self._alarm_muted)
        self.alarmsChanged.emit()
        self.notifications.push("Alarm Audio", "Alarms snoozed/muted." if self._alarm_muted else "Alarm audio active.", "info")

    # ---------- Snapshots, Video Recording & CSV Export ----------
    @Slot(int)
    def captureSnapshot(self, cam_id: int) -> None:
        st = self.engine.cameras.get(cam_id)
        temp_c = self._last_frames_c.get(cam_id)
        rgb = self._last_frames_rgb.get(cam_id)
        if not st or temp_c is None or rgb is None:
            self.notifications.push("Snapshot Failed", "No frame available to capture.", "warning")
            return
        gcfg = self.db.get_global_config()
        snap_dir = gcfg.get("storagePath") or os.path.join(self.proj_dir, "snapshots")
        meta = {
            "cameraName": st.name,
            "model": st.model,
            "ip": st.ip,
            "serial": st.serial,
            "emissivity": st.emissivity,
            "paletteId": st.palette_id,
            "invertPalette": st.invert_palette,
            "autoSpan": st.auto_span,
            "tempUnit": st.temp_unit,
            "spanMinC": st.span_min_c,
            "spanMaxC": st.span_max_c,
            "capturedAt": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        }
        rois = self.get_rois_snapshot(cam_id)
        roi_stats_map = {}
        if rois:
            for item in self.roi_engine.compute_all(temp_c, rois, st.temp_unit, st.emissivity, include_pixels=False):
                roi_stats_map[item["roiID"]] = item
        roi_rgb = render_rois_on_rgb(rgb, rois, roi_stats_map, st.temp_unit)
        jpg_path, aot_path, roi_jpg_path = save_radiometric_snapshot(snap_dir, st.name, temp_c, rgb, meta, roi_rgb=roi_rgb)
        if roi_jpg_path:
            self.notifications.push(
                "Snapshot Saved",
                f"Saved {os.path.basename(jpg_path)}, {os.path.basename(roi_jpg_path)} & {os.path.basename(aot_path)}",
                "success",
            )
        else:
            self.notifications.push("Snapshot Saved", f"Saved {os.path.basename(jpg_path)} & radiometric {os.path.basename(aot_path)}", "success")

    @Slot(int)
    def toggleRecording(self, cam_id: int) -> None:
        if cam_id in self._recorders:
            self.stopRecording(cam_id)
        else:
            self.startRecording(cam_id)

    @Slot(int)
    def startRecording(self, cam_id: int) -> None:
        st = self.engine.cameras.get(cam_id)
        if not st or cam_id in self._recorders:
            return
        gcfg = self.db.get_global_config()
        rec_dir = gcfg.get("recordingPath") or os.path.join(self.proj_dir, "recordings")
        with self._rec_lock:
            self._recorders[cam_id] = RadiometricRecorder(rec_dir, st.name, st.width, st.height, fps=max(1, min(60, int(st.fps))))
        self.recordingChanged.emit()
        self.cameraPropsChanged.emit()
        self.notifications.push("Recording Started", f"Recording MP4 + Radiometric RAW for {st.name}.", "info")

    @Slot(int)
    def stopRecording(self, cam_id: int) -> None:
        with self._rec_lock:
            rec = self._recorders.pop(cam_id, None)
        if rec:
            mp4, raw, roi_mp4 = rec.close()
            self.recordingChanged.emit()
            self.cameraPropsChanged.emit()
            self.notifications.push(
                "Recording Saved",
                f"Saved {os.path.basename(mp4)}, {os.path.basename(roi_mp4)} & {os.path.basename(raw)}",
                "success",
            )

    @Slot(int)
    def toggleCsvExport(self, cam_id: int) -> None:
        if cam_id in self._csv_exporters:
            self.stopCsvExport(cam_id)
        else:
            self.startCsvExport(cam_id)

    @Slot(int)
    def startCsvExport(self, cam_id: int) -> None:
        st = self.engine.cameras.get(cam_id)
        if not st or cam_id in self._csv_exporters:
            return
        exp_dir = os.path.join(self.proj_dir, "exports")
        rois = self.get_rois_snapshot(cam_id)
        self._csv_exporters[cam_id] = CsvExporter(exp_dir, st.name, rois, st.temp_unit)
        self.csvExportChanged.emit()
        self.cameraPropsChanged.emit()
        self.notifications.push("CSV Logging Started", f"Streaming telemetry for {st.name} to CSV.", "info")

    @Slot(int)
    def stopCsvExport(self, cam_id: int) -> None:
        exp = self._csv_exporters.pop(cam_id, None)
        if exp:
            path = exp.close()
            self.csvExportChanged.emit()
            self.cameraPropsChanged.emit()
            self.notifications.push("CSV Report Saved", f"Exported to {os.path.basename(path)}", "success")

    @Slot(int)
    def exportSnapshotCsv(self, cam_id: int) -> None:
        st = self.engine.cameras.get(cam_id)
        temp_c = self._last_frames_c.get(cam_id)
        if not st or temp_c is None:
            return
        exp_dir = os.path.join(self.proj_dir, "exports")
        os.makedirs(exp_dir, exist_ok=True)
        ts = datetime.now().strftime("%Y%m%d_%H%M%S_%f")[:-3]
        safe = "".join(c if c.isalnum() or c in "_-" else "_" for c in st.name)
        out_path = os.path.join(exp_dir, f"{safe}_Matrix_{ts}.csv")
        arr = c_to_unit(temp_c, st.temp_unit) if st.temp_unit != TempUnit.CELSIUS else temp_c
        np.savetxt(out_path, arr, delimiter=",", fmt="%.2f")
        self.notifications.push("Matrix Exported", f"Saved {os.path.basename(out_path)}", "success")

    @Slot(int)
    def exportInspectionReport(self, cam_id: int) -> None:
        st = self.engine.cameras.get(cam_id)
        rgb = self._last_frames_rgb.get(cam_id)
        if not st or rgb is None:
            return
        exp_dir = os.path.join(self.proj_dir, "exports")
        sym = TEMP_UNIT_SYMBOL.get(st.temp_unit, "°C")
        roi_rows = [r for r in self.roiSummaryList if int(r["cameraID"]) == cam_id]
        out_path = generate_html_report(
            exp_dir,
            st.name,
            st.model,
            st.ip,
            st.emissivity,
            sym,
            c_to_unit(st.frame_min_c, st.temp_unit),
            c_to_unit(st.frame_max_c, st.temp_unit),
            c_to_unit(st.vtemp_c, st.temp_unit),
            rgb,
            roi_rows,
        )
        self.notifications.push("Inspection Report Ready", f"Saved {os.path.basename(out_path)}", "success")
        try:
            os.startfile(out_path)
        except Exception:
            pass
