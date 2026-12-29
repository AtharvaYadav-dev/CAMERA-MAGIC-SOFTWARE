"""Bridges for Radiometric Playback/Snapshot Analysis, Visual RTSP Cameras, I/O, OPC, Line Scan, Retraction/PCB, Workspaces & Users."""

import json
import os
import threading
from typing import Any, Dict, List, Optional

import cv2
import numpy as np
from PySide6.QtCore import QObject, QRectF, Qt, QTimer, QUrl, Property, Signal, Slot
from PySide6.QtGui import QColor, QDesktopServices, QFont, QPainter, QPdfWriter

from core.constants import TEMP_UNIT_SYMBOL, c_to_unit, unit_to_c
from core.recording_engine import RadiometricPlayer, load_radiometric_snapshot


def _resolve_local_path(file_url_or_path: str) -> str:
    s = (file_url_or_path or "").strip()
    if s.startswith("file:"):
        local = QUrl(s).toLocalFile()
        if local:
            return os.path.normpath(local)
    return os.path.normpath(s) if s else ""


class PlaybackBridge(QObject):
    """Handles Radiometric Video Playback (.aoraw / .mp4) & Radiometric Snapshot Inspection (.aot / .jpg)."""

    mediaLoadedChanged = Signal()
    playbackStateChanged = Signal()
    frameInfoChanged = Signal()

    def __init__(self, palette_mgr, notifications, parent=None):
        super().__init__(parent)
        self.palette_mgr = palette_mgr
        self.notifications = notifications
        self.player = RadiometricPlayer()

        self._video_item = None
        self._scale_item = None
        self._is_playing = False
        self._speed = 1.0
        self._palette_id = 0
        self._invert = False
        self._auto_span = True
        self._span_min_c = 20.0
        self._span_max_c = 120.0
        self._temp_unit = 1
        self._is_snapshot_mode = False
        self._snap_temp_c: Optional[np.ndarray] = None
        self._snap_rgb: Optional[np.ndarray] = None
        self._current_temp_c: Optional[np.ndarray] = None
        self._info_text = "No radiometric file loaded"
        self._hover_text = ""

        self._timer = QTimer(self)
        self._timer.setInterval(50)
        self._timer.timeout.connect(self._on_tick)

    @Slot(QObject)
    def registerVideoItem(self, item: Any) -> None:
        self._video_item = item

    @Slot(QObject)
    def registerScaleItem(self, item: Any) -> None:
        self._scale_item = item
        self._push_scale()

    def _push_scale(self) -> None:
        if self._scale_item:
            self._scale_item.update_scale_image(
                self.palette_mgr.make_scale_qimage(self._palette_id, self._invert, 24, 256)
            )

    def _sync_timer_interval(self) -> None:
        fps = max(1, int(getattr(self.player, "fps", 20) or 20))
        spd = max(0.5, abs(float(self._speed)))
        interval_ms = max(16, min(250, int(round(1000.0 / (fps * spd)))))
        self._timer.setInterval(interval_ms)

    @Property(bool, notify=mediaLoadedChanged)
    def hasMedia(self) -> bool:
        return self._is_snapshot_mode or self.player.total_frames > 0

    @Property(bool, notify=mediaLoadedChanged)
    def isRadiometric(self) -> bool:
        return (self._snap_temp_c is not None) if self._is_snapshot_mode else self.player.is_radiometric

    @Property(bool, notify=mediaLoadedChanged)
    def isSnapshotMode(self) -> bool:
        return self._is_snapshot_mode

    @Property(int, notify=frameInfoChanged)
    def totalFrames(self) -> int:
        return 1 if self._is_snapshot_mode else self.player.total_frames

    @Property(int, notify=frameInfoChanged)
    def currentFrame(self) -> int:
        return 0 if self._is_snapshot_mode else self.player.current_index

    @Property(bool, notify=playbackStateChanged)
    def isPlaying(self) -> bool:
        return self._is_playing

    @Property(str, notify=frameInfoChanged)
    def infoText(self) -> str:
        return self._info_text

    @Property(str, notify=frameInfoChanged)
    def hoverText(self) -> str:
        return self._hover_text

    @Property(int, notify=playbackStateChanged)
    def paletteId(self) -> int:
        return self._palette_id

    @Property(bool, notify=playbackStateChanged)
    def invertPalette(self) -> bool:
        return self._invert

    @Property(bool, notify=playbackStateChanged)
    def autoSpan(self) -> bool:
        return self._auto_span

    @Property(float, notify=playbackStateChanged)
    def spanMinDisp(self) -> float:
        return round(c_to_unit(self._span_min_c, self._temp_unit), 1)

    @Property(float, notify=playbackStateChanged)
    def spanMaxDisp(self) -> float:
        return round(c_to_unit(self._span_max_c, self._temp_unit), 1)

    @Property(int, notify=playbackStateChanged)
    def tempUnit(self) -> int:
        return self._temp_unit

    @Property(str, notify=playbackStateChanged)
    def playbackSpeedLabel(self) -> str:
        return f"{self._speed:+.0f}x" if self._speed < 0 else f"{self._speed:.0f}x"

    @Slot(str)
    def openVideo(self, file_url_or_path: str) -> None:
        path = _resolve_local_path(file_url_or_path)
        self._timer.stop()
        self._is_playing = False
        self._hover_text = ""
        ok, msg = self.player.open(path)
        if not ok:
            self.playbackStateChanged.emit()
            self.notifications.push("Playback Error", f"{msg} ({os.path.basename(path)})", "error")
            return
        self._is_snapshot_mode = False
        self._snap_temp_c = None
        self._snap_rgb = None
        self._speed = 1.0
        self._sync_timer_interval()
        self.mediaLoadedChanged.emit()
        self.playbackStateChanged.emit()
        self.seekFrame(0)
        self.notifications.push("Video Loaded", msg, "success")

    @Slot(str)
    def openSnapshot(self, file_url_or_path: str) -> None:
        path = _resolve_local_path(file_url_or_path)
        self.player.close()
        self._timer.stop()
        self._is_playing = False
        self._hover_text = ""
        ok, res = load_radiometric_snapshot(path)
        if not ok:
            self.playbackStateChanged.emit()
            self.notifications.push("Snapshot Error", res.get("error", "Load failed"), "error")
            return
        self._is_snapshot_mode = True
        self._snap_temp_c = res.get("temp_c")
        self._snap_rgb = res.get("rgb")
        meta = res.get("meta", {})
        if "paletteId" in meta:
            self._palette_id = max(0, int(meta["paletteId"]))
        if "tempUnit" in meta:
            self._temp_unit = int(meta["tempUnit"])
        if "invertPalette" in meta:
            self._invert = bool(meta["invertPalette"])
        if "autoSpan" in meta:
            self._auto_span = bool(meta["autoSpan"])
        if "spanMinC" in meta and "spanMaxC" in meta:
            self._span_min_c = float(meta["spanMinC"])
            self._span_max_c = max(self._span_min_c + 1.0, float(meta["spanMaxC"]))
        self._push_scale()
        self._render_current()
        self.mediaLoadedChanged.emit()
        self.playbackStateChanged.emit()
        self.notifications.push("Snapshot Loaded", f"Opened {os.path.basename(path)}", "success")

    @Slot()
    def playPause(self) -> None:
        if self._is_snapshot_mode or self.player.total_frames <= 0:
            return
        self._is_playing = not self._is_playing
        if self._is_playing:
            if self._speed == 0:
                self._speed = 1.0
            self._sync_timer_interval()
            self._timer.start()
        else:
            self._timer.stop()
        self.playbackStateChanged.emit()

    @Slot()
    def pausePlayback(self) -> None:
        if self._is_playing:
            self._is_playing = False
            self._timer.stop()
            self.playbackStateChanged.emit()

    @Slot()
    def stopPlayback(self) -> None:
        self._is_playing = False
        self._speed = 1.0
        self._timer.stop()
        if not self._is_snapshot_mode and self.player.total_frames > 0:
            self.seekFrame(0)
        self.playbackStateChanged.emit()

    @Slot()
    def fastForward(self) -> None:
        if self._is_snapshot_mode or self.player.total_frames <= 0:
            return
        self._speed = 2.0 if self._speed <= 0 else min(8.0, self._speed * 2.0)
        self._sync_timer_interval()
        if not self._is_playing:
            self._is_playing = True
            self._timer.start()
        self.playbackStateChanged.emit()

    @Slot()
    def fastBackward(self) -> None:
        if self._is_snapshot_mode or self.player.total_frames <= 0:
            return
        self._speed = -2.0 if self._speed >= 0 else -min(8.0, abs(self._speed) * 2.0)
        self._sync_timer_interval()
        if not self._is_playing:
            self._is_playing = True
            self._timer.start()
        self.playbackStateChanged.emit()

    @Slot(int)
    def seekFrame(self, idx: int) -> None:
        if self._is_snapshot_mode or self.player.total_frames <= 0:
            return
        res = self.player.read_frame(idx)
        if res is None:
            return
        temp_c, rgb, ts = res
        self._current_temp_c = temp_c
        self._render_frame(temp_c, rgb, ts)

    @Slot(int)
    def setPalette(self, pid: int) -> None:
        self._palette_id = max(0, int(pid))
        self._push_scale()
        self._render_current()
        self.playbackStateChanged.emit()

    @Slot(int)
    def setTempUnit(self, unit: int) -> None:
        self._temp_unit = int(unit)
        self._render_current()
        self.playbackStateChanged.emit()

    @Slot()
    def toggleInvert(self) -> None:
        self._invert = not self._invert
        self._push_scale()
        self._render_current()
        self.playbackStateChanged.emit()

    @Slot(bool, float, float)
    def setSpan(self, auto: bool, lo: float, hi: float) -> None:
        self._auto_span = bool(auto)
        if not auto:
            lo_c = unit_to_c(lo, self._temp_unit)
            hi_c = unit_to_c(hi, self._temp_unit)
            self._span_min_c = min(lo_c, hi_c)
            self._span_max_c = max(self._span_min_c + 1.0, max(lo_c, hi_c))
        self._render_current()
        self.playbackStateChanged.emit()

    @Slot(int, int)
    def updateHover(self, px: int, py: int) -> None:
        if self._current_temp_c is None:
            if self._hover_text:
                self._hover_text = ""
                self.frameInfoChanged.emit()
            return
        h, w = self._current_temp_c.shape
        if 0 <= px < w and 0 <= py < h:
            tc = float(self._current_temp_c[py, px])
            sym = TEMP_UNIT_SYMBOL.get(self._temp_unit, "°C")
            self._hover_text = f"({px},{py}) = {c_to_unit(tc, self._temp_unit):.1f} {sym}"
            self.frameInfoChanged.emit()
        elif self._hover_text:
            self._hover_text = ""
            self.frameInfoChanged.emit()

    @Slot()
    def clearHover(self) -> None:
        if self._hover_text:
            self._hover_text = ""
            self.frameInfoChanged.emit()

    def _on_tick(self) -> None:
        if not self._is_playing or self.player.total_frames <= 0:
            return
        step = -1 if self._speed < 0 else 1
        nxt = self.player.current_index + step
        if nxt >= self.player.total_frames:
            nxt = 0
        elif nxt < 0:
            nxt = self.player.total_frames - 1
        self.seekFrame(nxt)

    def _render_current(self) -> None:
        if self._is_snapshot_mode:
            self._current_temp_c = self._snap_temp_c
            self._render_frame(self._snap_temp_c, self._snap_rgb, 0.0)
        elif self.player.total_frames > 0:
            self.seekFrame(self.player.current_index)

    def _render_frame(self, temp_c: Optional[np.ndarray], rgb: Optional[np.ndarray], ts: float) -> None:
        sym = TEMP_UNIT_SYMBOL.get(self._temp_unit, "°C")
        if temp_c is not None:
            self._current_temp_c = temp_c
            fmin = float(np.min(temp_c))
            fmax = float(np.max(temp_c))
            favg = float(np.mean(temp_c))
            if self._auto_span:
                self._span_min_c, self._span_max_c = fmin, max(fmax, fmin + 1.0)
            out_rgb = self.palette_mgr.colorize(
                temp_c, self._span_min_c, self._span_max_c, self._palette_id, self._invert
            )
            if self._video_item:
                self._video_item.update_rgb(out_rgb)
            self._info_text = (
                f"Frame {self.player.current_index + 1}/{max(1, self.player.total_frames)} | "
                f"t={ts:.2f}s | Min {c_to_unit(fmin, self._temp_unit):.1f}{sym} | "
                f"Avg {c_to_unit(favg, self._temp_unit):.1f}{sym} | "
                f"Max {c_to_unit(fmax, self._temp_unit):.1f}{sym}"
            )
        elif rgb is not None:
            if self._video_item:
                self._video_item.update_rgb(rgb)
            self._info_text = f"Frame {self.player.current_index + 1}/{max(1, self.player.total_frames)} | Non-radiometric stream"
        self.frameInfoChanged.emit()


class DeviceBridge(QObject):
    """Handles Visual RTSP Cameras, I/O (AO/DO/DI), OPC Server, Line Scan, Retraction/PCB, Global Settings, Workspaces & Users."""

    visualCamsChanged = Signal()
    ioModulesChanged = Signal()
    opcChanged = Signal()
    retractionChanged = Signal()
    lineScanChanged = Signal()
    globalSettingsChanged = Signal()
    authChanged = Signal()
    _visFrameReady = Signal(object)
    _visStreamStatus = Signal(bool, str)

    def __init__(self, proj_dir: str, db, cam_bridge, notifications, parent=None):
        super().__init__(parent)
        self.proj_dir = proj_dir
        self.db = db
        self.cam_bridge = cam_bridge
        self.notifications = notifications

        self._visual_video_item = None
        self._vis_thread: Optional[threading.Thread] = None
        self._vis_stop_event = threading.Event()
        self._vis_streaming = False
        self._visFrameReady.connect(self._on_vis_frame, Qt.ConnectionType.QueuedConnection)
        self._visStreamStatus.connect(self._on_vis_status, Qt.ConnectionType.QueuedConnection)

        self._io_modules: List[Dict[str, Any]] = [
            {
                "id": 1,
                "name": "AO-IO-Module-01 (Demo)",
                "ip": "192.168.1.210",
                "port": 502,
                "serial": "AOIO-2026-01",
                "status": "Online (Simulated)",
                "ao1Source": "Frame Max",
                "ao1Min": 0.0,
                "ao1Max": 500.0,
                "ao1Ma": 12.4,
                "do1State": False,
                "do1Cond": "Above",
                "do1Thresh": 150.0,
                "do2State": False,
                "di1State": False,
                "di1TriggerSnap": True,
                "di1TriggerRec": False,
                "di1TriggerCsv": False,
                "di2State": False,
            }
        ]

        # OPC Server state
        self._opc_enabled = False
        self._opc_endpoint = "opc.tcp://localhost:4840/InfraView/Server"
        self._opc_prefix = "Pyrosens.Cam1"

        # Retraction & PCB Controller state
        self._retract_state = "Extended (Monitoring)"
        self._retract_auto = True
        self._retract_thresh_c = 250.0
        self._pcb_port = "COM3"
        self._pcb_baud = 115200
        self._pcb_connected = False

        # Line Scan Configuration (configLS.xml parity)
        self._ls_cfg: Dict[str, Any] = {
            "enabled": False,
            "direction": "Left",
            "indexX": 0,
            "indexY": 240,
            "lineLength": 640,
            "objectSpeed": 0.25,
            "fps": 30,
            "triggerMode": "Continuous",
            "numLines": 2,
            "frameSize": 480,
            "continuous": True,
        }

        self._load_persisted_device_configs()
        self._apply_audio_settings()
        self._current_user = {"name": "Admin", "role": "Admin", "roleId": 1, "isLoggedIn": True}

        self._device_tick = QTimer(self)
        self._device_tick.setInterval(500)
        self._device_tick.timeout.connect(self._on_device_tick)
        self._device_tick.start()

    def _load_persisted_device_configs(self) -> None:
        cfg = self.db.get_global_config()
        try:
            if "io_modules_json" in cfg:
                parsed = json.loads(cfg["io_modules_json"])
                if isinstance(parsed, list) and parsed:
                    self._io_modules = parsed
        except Exception:
            pass
        self._opc_enabled = str(cfg.get("opc_enabled", "0")) in ("1", "true", "True")
        self._opc_endpoint = cfg.get("opc_endpoint", self._opc_endpoint)
        self._opc_prefix = cfg.get("opc_prefix", self._opc_prefix)

        self._retract_auto = str(cfg.get("retract_auto", "1")) in ("1", "true", "True")
        try:
            self._retract_thresh_c = float(cfg.get("retract_thresh_c", 250.0))
        except (TypeError, ValueError):
            self._retract_thresh_c = 250.0
        self._pcb_port = cfg.get("pcb_port", self._pcb_port)
        try:
            self._pcb_baud = int(cfg.get("pcb_baud", 115200))
        except (TypeError, ValueError):
            self._pcb_baud = 115200
        self._pcb_connected = str(cfg.get("pcb_connected", "0")) in ("1", "true", "True")

        try:
            if "line_scan_json" in cfg:
                ls = json.loads(cfg["line_scan_json"])
                if isinstance(ls, dict):
                    self._ls_cfg.update(ls)
        except Exception:
            pass

    def _apply_audio_settings(self) -> None:
        gs = self.globalSettings
        self.cam_bridge.alarm_engine.set_audio_paths(
            gs.get("thresholdAudio", ""), gs.get("criticalAudio", "")
        )

    def _on_device_tick(self) -> None:
        cid = self.cam_bridge.activeCamId
        st = self.cam_bridge.engine.cameras.get(cid)
        if not st:
            return

        # Live I/O (AO 4-20mA + DO Relay evaluation)
        io_changed = False
        for m in self._io_modules:
            src = str(m.get("ao1Source", "Frame Max"))
            val = st.frame_max_c
            if "Min" in src:
                val = st.frame_min_c
            elif "VTemp" in src:
                val = st.vtemp_c
            span = max(1.0, float(m.get("ao1Max", 500.0)) - float(m.get("ao1Min", 0.0)))
            frac = max(0.0, min(1.0, (val - float(m.get("ao1Min", 0.0))) / span))
            new_ma = round(4.0 + frac * 16.0, 2)
            if abs(new_ma - float(m.get("ao1Ma", 0.0))) >= 0.02:
                m["ao1Ma"] = new_ma
                io_changed = True
            cond = str(m.get("do1Cond", "Above"))
            thresh = float(m.get("do1Thresh", 150.0))
            new_do = (st.frame_max_c >= thresh) if cond == "Above" else (st.frame_max_c <= thresh)
            if bool(m.get("do1State", False)) != new_do:
                m["do1State"] = new_do
                io_changed = True
        if io_changed:
            self.ioModulesChanged.emit()

        # Auto-Retract Shroud Protection Check
        if self._retract_auto and self._retract_state != "Retracted (Protected)":
            if st.frame_max_c >= self._retract_thresh_c:
                self._retract_state = "Retracted (Protected)"
                self.retractionChanged.emit()
                self.notifications.push(
                    "Auto-Retract Triggered",
                    f"Frame max {st.frame_max_c:.1f}°C exceeded {self._retract_thresh_c:.1f}°C limit!",
                    "warning",
                )

        if self._opc_enabled:
            self.opcChanged.emit()

    def shutdown(self) -> None:
        self._device_tick.stop()
        self.stopVisualStream()

    # ---------- Visual Camera (RTSP / Webcam Background Thread) ----------
    @Slot(QObject)
    def registerVisualItem(self, item: Any) -> None:
        self._visual_video_item = item

    @Property("QVariantList", notify=visualCamsChanged)
    def visualCameras(self) -> List[Dict[str, Any]]:
        return self.db.get_visual_cameras()

    @Property(bool, notify=visualCamsChanged)
    def isVisualStreaming(self) -> bool:
        return self._vis_streaming

    @Slot(str, str, str, str, int, int)
    def addVisualCamera(self, ip: str, url: str, user: str, pwd: str, w: int, h: int) -> None:
        cid = max(1, self.cam_bridge.activeCamId)
        self.db.add_visual_camera(ip.strip() or "RTSP", url.strip(), user.strip() or "admin", pwd, max(160, int(w)), max(120, int(h)), cid)
        self.visualCamsChanged.emit()
        self.notifications.push("Visual Camera Added", f"Configured {ip or 'RTSP'}: {url}", "success")

    @Slot(int)
    def deleteVisualCamera(self, vc_id: int) -> None:
        self.db.delete_visual_camera(vc_id)
        self.visualCamsChanged.emit()
        self.notifications.push("Visual Camera Removed", f"Removed camera #{vc_id}.", "info")

    @Slot(str)
    def startVisualStream(self, rtsp_or_idx: str) -> None:
        self.stopVisualStream()
        target = rtsp_or_idx.strip()
        src: Any = int(target) if target.isdigit() else target
        if src == "":
            self.notifications.push("Visual Camera Error", "Provide a webcam index (e.g. 0) or RTSP URL.", "warning")
            return
        self._vis_stop_event.clear()

        def _worker():
            cap = cv2.VideoCapture(src)
            if not cap.isOpened():
                self._visStreamStatus.emit(False, f"Unable to open visual stream: {rtsp_or_idx}")
                return
            self._visStreamStatus.emit(True, f"Streaming {rtsp_or_idx}")
            try:
                while not self._vis_stop_event.is_set():
                    ok, bgr = cap.read()
                    if not ok or bgr is None:
                        if self._vis_stop_event.wait(0.25):
                            break
                        continue
                    rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
                    self._visFrameReady.emit(rgb)
                    self._vis_stop_event.wait(0.03)
            finally:
                cap.release()
                if not self._vis_stop_event.is_set():
                    self._visStreamStatus.emit(False, "Visual stream ended")

        self._vis_thread = threading.Thread(target=_worker, daemon=True)
        self._vis_thread.start()

    @Slot(object)
    def _on_vis_frame(self, rgb: np.ndarray) -> None:
        if self._vis_streaming and self._visual_video_item is not None:
            try:
                self._visual_video_item.update_rgb(rgb)
            except RuntimeError:
                self._visual_video_item = None

    @Slot(bool, str)
    def _on_vis_status(self, active: bool, msg: str) -> None:
        self._vis_streaming = active
        self.visualCamsChanged.emit()
        if msg:
            self.notifications.push(
                "Visual Stream Active" if active else "Visual Camera",
                msg,
                "success" if active else "warning",
            )

    @Slot()
    def stopVisualStream(self) -> None:
        self._vis_stop_event.set()
        if self._vis_thread and self._vis_thread.is_alive():
            self._vis_thread.join(timeout=1.0)
        self._vis_thread = None
        if self._vis_streaming:
            self._vis_streaming = False
            self.visualCamsChanged.emit()

    # ---------- I/O Modules (AO / DO / DI) ----------
    @Property("QVariantList", notify=ioModulesChanged)
    def ioModules(self) -> List[Dict[str, Any]]:
        return self._io_modules

    @Slot(str)
    def discoverIoModules(self, sys_ip: str) -> None:
        sdk = self.cam_bridge.engine.sdk
        found = 0
        if sdk.ensure_loaded():
            try:
                sdk.io_wrapper.discoverIOModules(sys_ip)
                found = int(sdk.io_wrapper.getDiscoveredIOCount())
            except Exception:
                pass
        self.notifications.push("I/O Discovery", f"Found {found} physical I/O module(s) on {sys_ip}. Simulated IO-01 ready.", "info")

    @Slot(int, "QVariantMap")
    def saveIoFullConfig(self, io_id: int, cfg: Dict[str, Any]) -> None:
        for m in self._io_modules:
            if m["id"] == io_id:
                m["ao1Source"] = str(cfg.get("ao1Source", m["ao1Source"]))
                m["ao1Min"] = float(cfg.get("ao1Min", m["ao1Min"]))
                m["ao1Max"] = float(cfg.get("ao1Max", m["ao1Max"]))
                m["do1State"] = bool(cfg.get("do1State", m["do1State"]))
                m["do1Cond"] = str(cfg.get("do1Cond", m["do1Cond"]))
                m["do1Thresh"] = float(cfg.get("do1Thresh", m["do1Thresh"]))
                m["do2State"] = bool(cfg.get("do2State", m["do2State"]))
                m["di1TriggerSnap"] = bool(cfg.get("di1TriggerSnap", m["di1TriggerSnap"]))
                m["di1TriggerRec"] = bool(cfg.get("di1TriggerRec", m["di1TriggerRec"]))
                m["di1TriggerCsv"] = bool(cfg.get("di1TriggerCsv", m["di1TriggerCsv"]))
                st = self.cam_bridge.engine.cameras.get(self.cam_bridge.activeCamId)
                if st:
                    frac = max(0.0, min(1.0, (st.frame_max_c - m["ao1Min"]) / max(1.0, m["ao1Max"] - m["ao1Min"])))
                    m["ao1Ma"] = round(4.0 + frac * 16.0, 2)
        self.db.set_global_config({"io_modules_json": self._io_modules})
        self.ioModulesChanged.emit()
        self.notifications.push("I/O Config Applied", f"Saved AO (4-20mA), DO Relay, and DI Triggers on Module #{io_id}.", "success")

    # ---------- OPC Server & Live Tags ----------
    @Property("QVariantMap", notify=opcChanged)
    def opcStatus(self) -> Dict[str, Any]:
        cid = self.cam_bridge.activeCamId
        st = self.cam_bridge.engine.cameras.get(cid)
        tags = [
            {"tag": f"{self._opc_prefix}.CameraStatus", "value": "ONLINE" if st else "OFFLINE"},
            {"tag": f"{self._opc_prefix}.FrameMaxTemp", "value": f"{st.frame_max_c:.2f}" if st else "0.0"},
            {"tag": f"{self._opc_prefix}.FrameMinTemp", "value": f"{st.frame_min_c:.2f}" if st else "0.0"},
            {"tag": f"{self._opc_prefix}.CameraVTemp", "value": f"{st.vtemp_c:.2f}" if st else "0.0"},
        ]
        for r in self.cam_bridge.roiSummaryList[:6]:
            tags.append({"tag": f"{self._opc_prefix}.{r['roiName']}.Max", "value": r["maxTemp"]})
        return {
            "enabled": self._opc_enabled,
            "endpoint": self._opc_endpoint,
            "prefix": self._opc_prefix,
            "tags": tags,
        }

    @Slot(bool, str, str)
    def saveOpcConfig(self, enabled: bool, endpoint: str, prefix: str) -> None:
        self._opc_enabled = bool(enabled)
        self._opc_endpoint = endpoint.strip() or self._opc_endpoint
        self._opc_prefix = prefix.strip() or self._opc_prefix
        self.db.set_global_config({
            "opc_enabled": int(self._opc_enabled),
            "opc_endpoint": self._opc_endpoint,
            "opc_prefix": self._opc_prefix,
        })
        self.opcChanged.emit()
        self.notifications.push("OPC Server", f"OPC {'Active' if enabled else 'Stopped'} at {self._opc_endpoint}", "success")

    # ---------- Retraction & PCB Controller ----------
    @Property("QVariantMap", notify=retractionChanged)
    def retractionStatus(self) -> Dict[str, Any]:
        return {
            "state": self._retract_state,
            "autoRetract": self._retract_auto,
            "thresholdC": self._retract_thresh_c,
            "pcbPort": self._pcb_port,
            "pcbBaud": self._pcb_baud,
            "pcbConnected": self._pcb_connected,
        }

    @Slot(str)
    def commandRetract(self, action: str) -> None:
        if action == "retract":
            self._retract_state = "Retracted (Protected)"
        else:
            self._retract_state = "Extended (Monitoring)"
        self.retractionChanged.emit()
        self.notifications.push("Retraction System", f"Camera shroud {self._retract_state}.", "info")

    @Slot(bool, float, str, int)
    def saveRetractionPcbConfig(self, auto_ret: bool, thresh_c: float, port: str, baud: int) -> None:
        self._retract_auto = bool(auto_ret)
        self._retract_thresh_c = float(thresh_c)
        self._pcb_port = port.strip() or "COM3"
        self._pcb_baud = int(baud)
        self._pcb_connected = True
        self.db.set_global_config({
            "retract_auto": int(self._retract_auto),
            "retract_thresh_c": self._retract_thresh_c,
            "pcb_port": self._pcb_port,
            "pcb_baud": self._pcb_baud,
            "pcb_connected": 1,
        })
        self.retractionChanged.emit()
        self.notifications.push("PCB & Retraction", f"Configured {self._pcb_port} @ {self._pcb_baud} baud.", "success")

    # ---------- Line Scan Configuration ----------
    @Property("QVariantMap", notify=lineScanChanged)
    def lineScanConfig(self) -> Dict[str, Any]:
        return dict(self._ls_cfg)

    @Slot("QVariantMap")
    def saveLineScanConfig(self, cfg: Dict[str, Any]) -> None:
        self._ls_cfg.update(cfg)
        self.db.set_global_config({"line_scan_json": self._ls_cfg})
        cid = self.cam_bridge.activeCamId
        enabled = bool(cfg.get("enabled", self._ls_cfg.get("enabled", True)))
        row_y = int(cfg.get("indexY", self._ls_cfg.get("indexY", 240)))
        col_x = int(cfg.get("indexX", self._ls_cfg.get("indexX", 0)))
        direction = str(cfg.get("direction", self._ls_cfg.get("direction", "Top")))
        self.cam_bridge.setLineScan(cid, enabled, row_y, direction, col_x)
        self.lineScanChanged.emit()
        self.notifications.push("Line Scan Updated", f"LineScan {'Enabled' if enabled else 'Disabled'} (Row {row_y}, Dir {direction}).", "success")

    # ---------- Global Settings ----------
    @Property("QVariantMap", notify=globalSettingsChanged)
    def globalSettings(self) -> Dict[str, Any]:
        cfg = self.db.get_global_config()
        return {
            "storagePath": cfg.get("storagePath", os.path.join(self.proj_dir, "snapshots")),
            "recordingPath": cfg.get("recordingPath", os.path.join(self.proj_dir, "recordings")),
            "recordingType": cfg.get("recordingType", "MP4 + AORAW"),
            "recordingDurationMin": int(cfg.get("recordingDurationMin", 10)),
            "alarmAlertTimeSec": int(cfg.get("alarmAlertTimeSec", 30)),
            "thresholdAudio": cfg.get("thresholdAudio", os.path.join(self.proj_dir, "Audio", "audio1.wav")),
            "criticalAudio": cfg.get("criticalAudio", os.path.join(self.proj_dir, "Audio", "audio2.wav")),
            "smtpServer": cfg.get("smtpServer", ""),
            "smtpPort": cfg.get("smtpPort", "587"),
            "smtpUser": cfg.get("smtpUser", ""),
            "emailTo": cfg.get("emailTo", ""),
            "emailCc": cfg.get("emailCc", ""),
            "emailBcc": cfg.get("emailBcc", ""),
            "smsUrl": cfg.get("smsUrl", ""),
            "smsNumbers": cfg.get("smsNumbers", ""),
        }

    @Slot("QVariantMap")
    def saveGlobalSettings(self, cfg: Dict[str, Any]) -> None:
        self.db.set_global_config(cfg)
        self._apply_audio_settings()
        if hasattr(self.cam_bridge, "invalidate_caches"):
            self.cam_bridge.invalidate_caches()
        self.globalSettingsChanged.emit()
        self.notifications.push("Global Settings Saved", "Storage, audio, recording, Email & SMS settings updated.", "success")

    # ---------- Workspaces ----------
    @Slot(result="QVariantList")
    def listWorkspaces(self) -> List[str]:
        ws_dir = os.path.join(self.proj_dir, "workspaces")
        os.makedirs(ws_dir, exist_ok=True)
        return sorted([f[:-5] for f in os.listdir(ws_dir) if f.endswith(".json")])

    @Slot(str)
    def saveWorkspace(self, name: str) -> None:
        ws_dir = os.path.join(self.proj_dir, "workspaces")
        os.makedirs(ws_dir, exist_ok=True)
        safe = "".join(c if c.isalnum() or c in "_-" else "_" for c in (name.strip() or "workspace1"))
        payload = {
            "name": safe,
            "layoutMode": self.cam_bridge.layoutMode,
            "activeCamId": self.cam_bridge.activeCamId,
            "cameras": self.cam_bridge.connectedCameras,
            "rois": self.db.get_rois(),
            "alarms": self.db.get_alarm_rules(),
        }
        path = os.path.join(ws_dir, f"{safe}.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(payload, f, indent=2)
        self.notifications.push("Workspace Saved", f"Saved workspace '{safe}'.", "success")

    @Slot(str)
    def loadWorkspace(self, name: str) -> None:
        path = os.path.join(self.proj_dir, "workspaces", f"{name}.json")
        if not os.path.exists(path):
            self.notifications.push("Workspace Missing", f"Workspace '{name}' not found.", "warning")
            return
        try:
            with open(path, "r", encoding="utf-8") as f:
                payload = json.load(f)
        except Exception as exc:
            self.notifications.push("Workspace Error", f"Corrupt workspace JSON: {exc}", "error")
            return
        self.cam_bridge.setLayoutMode(payload.get("layoutMode", "1x1"))
        for c in payload.get("cameras", []):
            cid = int(c.get("camId", -1))
            if cid in self.cam_bridge.engine.cameras:
                self.cam_bridge.saveCameraSettings(cid, {
                    "CameraName": c.get("name", f"Camera{cid}"),
                    "SelectedTempRange": c.get("tempRangeIdx", 0),
                    "Emissivity": c.get("emissivity", 1.0),
                    "SelectedTempUnit": c.get("tempUnit", 1),
                    "SelectedPalette": c.get("paletteId", 0),
                    "InvertPallete": int(bool(c.get("invertPalette", False))),
                    "AutoAdjust": int(bool(c.get("autoSpan", True))),
                })
        act = int(payload.get("activeCamId", -1))
        if act in self.cam_bridge.engine.cameras:
            self.cam_bridge.setActiveCamId(act)
        self.notifications.push("Workspace Loaded", f"Restored workspace '{name}'.", "success")

    # ---------- User Auth, Roles & Manual ----------
    @Property("QVariantMap", notify=authChanged)
    def currentUser(self) -> Dict[str, Any]:
        return self._current_user

    @Property("QVariantList", notify=authChanged)
    def usersList(self) -> List[Dict[str, Any]]:
        return self.db.get_users()

    @Property("QVariantList", notify=authChanged)
    def featurePermissions(self) -> List[Dict[str, Any]]:
        return self.db.get_software_features()

    @Slot(str, str, result=bool)
    def login(self, username: str, password: str) -> bool:
        user = self.db.authenticate_user(username.strip(), password)
        if user:
            self._current_user = {
                "name": user["NAME"],
                "role": user.get("RoleName") or "User",
                "roleId": int(user.get("USER_TYPE", 2)),
                "isLoggedIn": True,
            }
            self.authChanged.emit()
            self.notifications.push("Signed In", f"Logged in as {self._current_user['name']} ({self._current_user['role']}).", "success")
            return True
        self.notifications.push("Login Failed", "Invalid username or password.", "error")
        return False

    @Slot()
    def logout(self) -> None:
        self._current_user = {"name": "Guest", "role": "Viewer", "roleId": 3, "isLoggedIn": False}
        self.authChanged.emit()
        self.notifications.push("Signed Out", "Switched to Guest (Viewer) session.", "info")

    @Slot(str, str, int, str, result=bool)
    def createUser(self, name: str, password: str, role_id: int, email: str) -> bool:
        if int(self._current_user.get("roleId", 3)) != 1:
            self.notifications.push("Permission Denied", "Only Admin users can create accounts.", "warning")
            return False
        if not name.strip() or not password.strip():
            self.notifications.push("Validation", "Username and password are required.", "warning")
            return False
        uid = self.db.add_user(name.strip(), password.strip(), role_id, email.strip())
        if uid <= 0:
            self.notifications.push("Duplicate User", f"Username '{name.strip()}' already exists.", "warning")
            return False
        self.authChanged.emit()
        self.notifications.push("User Created", f"Added user '{name.strip()}' to AO_User_Data.", "success")
        return True

    def _ensure_builtin_manual_pdf(self, pdf_path: str) -> bool:
        try:
            os.makedirs(os.path.dirname(pdf_path), exist_ok=True)
            writer = QPdfWriter(pdf_path)
            writer.setTitle("Pyrosens InfraView Studio — Quick Reference Manual")
            writer.setResolution(96)
            painter = QPainter(writer)
            painter.setPen(QColor("#0F172A"))
            painter.setFont(QFont("Segoe UI", 18, QFont.Bold))
            painter.drawText(QRectF(40, 40, 700, 36), Qt.AlignLeft, "Pyrosens InfraView Studio — User Guide")
            painter.setFont(QFont("Segoe UI", 10))
            lines = [
                "1. Cameras & Discovery: Click Connect/Discover in top bar to attach GigE hardware or Demo scenes.",
                "2. ROIs & Shortcuts: Tools 1-7 (Select, Spot, Line, Ellipse, Rect, Polygon, Drag).",
                "   Select any ROI on canvas or list: Del/Backspace=Delete, Ctrl+C=Copy, Ctrl+X=Cut,",
                "   Ctrl+V=Paste, Ctrl+D=Duplicate, Arrows=Nudge (+/-2px), Shift+Arrows (+/-10px).",
                "3. Capture & Reports: Space=NUC, S/Ctrl+S=Radiometric Snapshot (.aot/.jpg),",
                "   R=Record (.mp4/.aoraw), CSV Export, HTML Inspection Report.",
                "4. Analytics: Live Trend Chart, Pixel Histogram, Spatial Line Profile, 3D Thermal Surface.",
                "5. Alarms & Automation: Above/Below/Delta/RateOfChange rules, Audio/Snapshot/Record actions,",
                "   4-20mA AO & DO Relay outputs, OPC server tags, Auto-Retract shroud protection.",
            ]
            y = 100
            for ln in lines:
                painter.drawText(QRectF(40, y, 700, 24), Qt.AlignLeft, ln)
                y += 26
            painter.end()
            return os.path.exists(pdf_path)
        except Exception:
            return False

    @Slot()
    def openUserManual(self) -> None:
        sdk_pdf = os.path.join(self.cam_bridge.sdk_dir, "documentation", "usermanual.pdf")
        local_pdf = os.path.join(self.proj_dir, "assets", "Pyrosens_InfraView_Manual.pdf")
        target = sdk_pdf if os.path.exists(sdk_pdf) else local_pdf
        if not os.path.exists(target):
            self._ensure_builtin_manual_pdf(local_pdf)
            target = local_pdf
        if os.path.exists(target) and QDesktopServices.openUrl(QUrl.fromLocalFile(target)):
            self.notifications.push("User Manual", f"Opening {os.path.basename(target)}.", "info")
        else:
            self.notifications.push("Manual Error", f"Unable to open: {target}", "warning")
