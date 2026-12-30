"""Radiometric Snapshot, Video Recording (MP4 + Radiometric RAW), Playback, and CSV/Excel Export."""

import base64
import csv
from datetime import datetime
import html
import json
import os
import struct
import time
from typing import Any, Dict, List, Optional, Tuple

import cv2
import numpy as np

from .constants import RoiType, TEMP_UNIT_SYMBOL, c_to_unit
from .roi_engine import parse_polygon_vertices


RAW_MAGIC = b"AORAW001"


def _draw_label(img: np.ndarray, text: str, x: int, y: int, fg: Tuple[int, int, int] = (255, 255, 255)) -> None:
    """Draws crisp text with a dark translucent-style pill background on a BGR image."""
    h, w = img.shape[:2]
    font = cv2.FONT_HERSHEY_SIMPLEX
    scale = 0.42
    thickness = 1
    (tw, th), baseline = cv2.getTextSize(text, font, scale, thickness)
    pad_x, pad_y = 4, 3
    tx = int(np.clip(x, 2, max(2, w - tw - pad_x * 2 - 2)))
    ty = int(np.clip(y, th + pad_y * 2 + 2, max(th + pad_y * 2 + 2, h - 2)))
    x0, y0 = tx, ty - th - pad_y * 2
    x1, y1 = min(w - 1, tx + tw + pad_x * 2), min(h - 1, ty + baseline)
    cv2.rectangle(img, (x0, y0), (x1, y1), (18, 18, 22), -1)
    cv2.rectangle(img, (x0, y0), (x1, y1), (0, 210, 255), 1)
    cv2.putText(img, text, (tx + pad_x, ty - pad_y), font, scale, fg, thickness, cv2.LINE_AA)


def render_rois_on_rgb(
    rgb: np.ndarray,
    rois: List[Dict[str, Any]],
    roi_stats: Dict[int, Dict[str, Any]],
    temp_unit: int,
) -> np.ndarray:
    """Returns a copy of rgb with all active ROIs, hot/cold markers, and temperature labels drawn."""
    bgr = cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)
    if not rois:
        return cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
    h, w = bgr.shape[:2]
    unit_sym = TEMP_UNIT_SYMBOL.get(int(temp_unit), "C").replace("°", "")
    line_color = (255, 215, 0)  # Cyan-ish in BGR
    hot_color = (60, 70, 255)   # Red-orange in BGR
    cold_color = (255, 190, 40) # Cool blue in BGR

    for roi in rois:
        rid = int(roi.get("roiID", -1))
        rtype = int(roi.get("roiType", RoiType.POINT_ROI))
        sx = int(np.clip(roi.get("startX", 0), 0, w - 1))
        sy = int(np.clip(roi.get("startY", 0), 0, h - 1))
        ex = int(np.clip(roi.get("endX", sx), 0, w - 1))
        ey = int(np.clip(roi.get("endY", sy), 0, h - 1))
        stat = roi_stats.get(rid) or {}
        name = roi.get("defineName") or roi.get("roiName") or stat.get("roiName") or f"ROI{rid}"

        if rtype == RoiType.POINT_ROI:
            cv2.drawMarker(bgr, (sx, sy), line_color, cv2.MARKER_CROSS, 14, 1, cv2.LINE_AA)
            cv2.circle(bgr, (sx, sy), 3, line_color, -1, cv2.LINE_AA)
            if "avg_disp" in stat:
                label = f"{name}: {stat['avg_disp']:.1f} {unit_sym}"
            else:
                label = str(name)
            _draw_label(bgr, label, sx + 8, sy - 6)
        elif rtype == RoiType.LINE_ROI:
            cv2.line(bgr, (sx, sy), (ex, ey), line_color, 2, cv2.LINE_AA)
            lx, ly = min(sx, ex), min(sy, ey) - 6
            if "max_disp" in stat:
                label = f"{name} Max:{stat['max_disp']:.1f} Min:{stat['min_disp']:.1f} {unit_sym}"
                cv2.circle(bgr, (int(stat.get("max_x", ex)), int(stat.get("max_y", ey))), 3, hot_color, -1, cv2.LINE_AA)
                cv2.circle(bgr, (int(stat.get("min_x", sx)), int(stat.get("min_y", sy))), 3, cold_color, -1, cv2.LINE_AA)
            else:
                label = str(name)
            _draw_label(bgr, label, lx, ly)
        elif rtype == RoiType.RECT_ROI:
            x0, x1 = min(sx, ex), max(sx, ex)
            y0, y1 = min(sy, ey), max(sy, ey)
            cv2.rectangle(bgr, (x0, y0), (x1, y1), line_color, 2, cv2.LINE_AA)
            if "max_disp" in stat:
                label = f"{name} Max:{stat['max_disp']:.1f} Min:{stat['min_disp']:.1f} Avg:{stat['avg_disp']:.1f} {unit_sym}"
                cv2.circle(bgr, (int(stat.get("max_x", x1)), int(stat.get("max_y", y0))), 3, hot_color, -1, cv2.LINE_AA)
                cv2.circle(bgr, (int(stat.get("min_x", x0)), int(stat.get("min_y", y1))), 3, cold_color, -1, cv2.LINE_AA)
            else:
                label = str(name)
            _draw_label(bgr, label, x0, y0 - 6)
        elif rtype == RoiType.ELP_ROI:
            x0, x1 = min(sx, ex), max(sx, ex)
            y0, y1 = min(sy, ey), max(sy, ey)
            cx, cy = (x0 + x1) // 2, (y0 + y1) // 2
            rx, ry = max(1, (x1 - x0) // 2), max(1, (y1 - y0) // 2)
            cv2.ellipse(bgr, (cx, cy), (rx, ry), 0, 0, 360, line_color, 2, cv2.LINE_AA)
            if "max_disp" in stat:
                label = f"{name} Max:{stat['max_disp']:.1f} Min:{stat['min_disp']:.1f} Avg:{stat['avg_disp']:.1f} {unit_sym}"
                cv2.circle(bgr, (int(stat.get("max_x", cx)), int(stat.get("max_y", cy))), 3, hot_color, -1, cv2.LINE_AA)
                cv2.circle(bgr, (int(stat.get("min_x", cx)), int(stat.get("min_y", cy))), 3, cold_color, -1, cv2.LINE_AA)
            else:
                label = str(name)
            _draw_label(bgr, label, x0, y0 - 6)
        elif rtype == RoiType.POLY_ROI:
            pts = parse_polygon_vertices(roi.get("polyVertices", ""))
            if len(pts) >= 2:
                pts_arr = np.array(pts, dtype=np.int32)
                pts_arr[:, 0] = np.clip(pts_arr[:, 0], 0, w - 1)
                pts_arr[:, 1] = np.clip(pts_arr[:, 1], 0, h - 1)
                cv2.polylines(bgr, [pts_arr], len(pts) >= 3, line_color, 2, cv2.LINE_AA)
                lx, ly = int(np.min(pts_arr[:, 0])), int(np.min(pts_arr[:, 1])) - 6
            else:
                lx, ly = sx, sy - 6
            if "max_disp" in stat:
                label = f"{name} Max:{stat['max_disp']:.1f} Min:{stat['min_disp']:.1f} Avg:{stat['avg_disp']:.1f} {unit_sym}"
                cv2.circle(bgr, (int(stat.get("max_x", sx)), int(stat.get("max_y", sy))), 3, hot_color, -1, cv2.LINE_AA)
                cv2.circle(bgr, (int(stat.get("min_x", sx)), int(stat.get("min_y", sy))), 3, cold_color, -1, cv2.LINE_AA)
            else:
                label = str(name)
            _draw_label(bgr, label, lx, ly)

    return cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)


class RadiometricRecorder:
    """Writes simultaneous clean MP4, ROI-annotated MP4, and radiometric float32 RAW frame archive."""

    def __init__(self, out_dir: str, cam_name: str, width: int, height: int, fps: int = 20):
        self.out_dir = out_dir
        os.makedirs(out_dir, exist_ok=True)
        ts = datetime.now().strftime("%Y%m%d_%H%M%S_%f")[:-3]
        safe_name = "".join(c if c.isalnum() or c in "_-" else "_" for c in cam_name)
        self.mp4_path = os.path.join(out_dir, f"{safe_name}_{ts}.mp4")
        self.roi_mp4_path = os.path.join(out_dir, f"{safe_name}_{ts}_roi.mp4")
        self.raw_path = os.path.join(out_dir, f"{safe_name}_{ts}.aoraw")
        self.width = max(1, int(width))
        self.height = max(1, int(height))
        self.fps = max(1, int(fps))
        self.frame_count = 0
        self.start_time = time.time()

        fourcc = cv2.VideoWriter_fourcc(*"mp4v")
        self._vw = cv2.VideoWriter(self.mp4_path, fourcc, float(self.fps), (self.width, self.height))
        if not self._vw.isOpened():
            self._vw.release()
            self._vw = None
        self._roi_vw = cv2.VideoWriter(self.roi_mp4_path, fourcc, float(self.fps), (self.width, self.height))
        if not self._roi_vw.isOpened():
            self._roi_vw.release()
            self._roi_vw = None
        self._raw_f = open(self.raw_path, "wb")
        # Header: magic(8s), width(I), height(I), fps(I)
        self._raw_f.write(struct.pack("<8sIII", RAW_MAGIC, self.width, self.height, self.fps))

    def write_frame(self, temp_c: np.ndarray, rgb: np.ndarray, roi_rgb: Optional[np.ndarray] = None) -> None:
        if self._vw is not None and self._vw.isOpened():
            bgr = cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)
            if bgr.shape[1] != self.width or bgr.shape[0] != self.height:
                bgr = cv2.resize(bgr, (self.width, self.height))
            self._vw.write(bgr)
        if self._roi_vw is not None and self._roi_vw.isOpened():
            src = roi_rgb if roi_rgb is not None else rgb
            rbgr = cv2.cvtColor(src, cv2.COLOR_RGB2BGR)
            if rbgr.shape[1] != self.width or rbgr.shape[0] != self.height:
                rbgr = cv2.resize(rbgr, (self.width, self.height))
            self._roi_vw.write(rbgr)
        if self._raw_f is not None:
            t_rel = time.time() - self.start_time
            f32 = np.ascontiguousarray(temp_c, dtype=np.float32)
            if f32.shape[1] != self.width or f32.shape[0] != self.height:
                f32 = cv2.resize(f32, (self.width, self.height), interpolation=cv2.INTER_LINEAR)
                f32 = np.ascontiguousarray(f32, dtype=np.float32)
            self._raw_f.write(struct.pack("<d", t_rel))
            self._raw_f.write(f32.tobytes())
        self.frame_count += 1

    def close(self) -> Tuple[str, str, str]:
        if self._vw is not None:
            self._vw.release()
            self._vw = None
        if self._roi_vw is not None:
            self._roi_vw.release()
            self._roi_vw = None
        if self._raw_f is not None:
            self._raw_f.flush()
            self._raw_f.close()
            self._raw_f = None
        return self.mp4_path, self.raw_path, self.roi_mp4_path


class RadiometricPlayer:
    """Random-access radiometric .aoraw (and fallback .mp4/.avi) playback engine."""

    def __init__(self):
        self.filepath = ""
        self.is_radiometric = False
        self.width = 0
        self.height = 0
        self.fps = 20
        self.total_frames = 0
        self.current_index = 0
        self._raw_offsets: List[int] = []
        self._timestamps: List[float] = []
        self._raw_f = None
        self._cap = None

    def open(self, path: str) -> Tuple[bool, str]:
        self.close()
        if not path or not os.path.exists(path):
            return False, "File does not exist."
        ext = os.path.splitext(path)[1].lower()
        if ext == ".aoraw":
            f = None
            try:
                f = open(path, "rb")
                hdr = f.read(20)
                if len(hdr) < 20:
                    f.close()
                    return False, "Corrupt AORAW header."
                magic, w, h, fps = struct.unpack("<8sIII", hdr)
                if magic != RAW_MAGIC or w <= 0 or h <= 0:
                    f.close()
                    return False, "Invalid AORAW header or dimensions."
                frame_bytes = w * h * 4
                record_bytes = 8 + frame_bytes
                f.seek(0, os.SEEK_END)
                size = f.tell()
                count = max(0, (size - 20) // record_bytes)
                if count == 0:
                    f.close()
                    return False, "No frames in AORAW recording."
                self._raw_offsets = [20 + i * record_bytes for i in range(count)]
                self._raw_f = f
                self.filepath = path
                self.is_radiometric = True
                self.width = w
                self.height = h
                self.fps = max(1, fps)
                self.total_frames = count
                self.current_index = 0
                return True, f"Loaded {count} radiometric frames ({w}x{h})"
            except Exception as exc:
                if f is not None:
                    try:
                        f.close()
                    except Exception:
                        pass
                return False, f"Failed to open AORAW: {exc}"
        else:
            cap = cv2.VideoCapture(path)
            if not cap.isOpened():
                return False, "Failed to open video file."
            raw_count = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
            if raw_count <= 0:
                cap.release()
                return False, "Video contains 0 readable frames."
            self._cap = cap
            self.filepath = path
            self.is_radiometric = False
            self.width = max(1, int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)))
            self.height = max(1, int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT)))
            self.fps = max(1, int(cap.get(cv2.CAP_PROP_FPS) or 20))
            self.total_frames = raw_count
            self.current_index = 0
            self._last_cap_idx = -2
            return True, f"Loaded video ({self.total_frames} frames)"

    def read_frame(self, index: int) -> Optional[Tuple[Optional[np.ndarray], Optional[np.ndarray], float]]:
        """Returns (temp_c_or_None, rgb_or_None, timestamp_sec)."""
        if self.total_frames <= 0:
            return None
        idx = int(np.clip(index, 0, self.total_frames - 1))
        self.current_index = idx
        if self.is_radiometric and self._raw_f is not None:
            off = self._raw_offsets[idx]
            self._raw_f.seek(off)
            ts = struct.unpack("<d", self._raw_f.read(8))[0]
            expected = self.width * self.height * 4
            buf = self._raw_f.read(expected)
            if len(buf) != expected:
                return None
            temp_c = np.frombuffer(buf, dtype=np.float32).reshape((self.height, self.width)).copy()
            return temp_c, None, ts
        elif self._cap is not None:
            if idx != getattr(self, "_last_cap_idx", -2) + 1:
                self._cap.set(cv2.CAP_PROP_POS_FRAMES, idx)
            ok, bgr = self._cap.read()
            if not ok or bgr is None:
                return None
            self._last_cap_idx = idx
            rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
            return None, rgb, idx / float(self.fps)
        return None

    def close(self) -> None:
        if self._raw_f is not None:
            self._raw_f.close()
            self._raw_f = None
        if self._cap is not None:
            self._cap.release()
            self._cap = None
        self.total_frames = 0
        self.current_index = 0


def save_radiometric_snapshot(
    out_dir: str,
    cam_name: str,
    temp_c: np.ndarray,
    rgb: np.ndarray,
    metadata: Dict[str, Any],
    roi_rgb: Optional[np.ndarray] = None,
) -> Tuple[str, str, Optional[str]]:
    """Saves clean visual .jpg, optional ROI-annotated _roi.jpg, and radiometric .aot (.npz) snapshot."""
    os.makedirs(out_dir, exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S_%f")[:-3]
    safe = "".join(c if c.isalnum() or c in "_-" else "_" for c in cam_name)
    jpg_path = os.path.join(out_dir, f"{safe}_{ts}.jpg")
    roi_jpg_path: Optional[str] = None
    aot_path = os.path.join(out_dir, f"{safe}_{ts}.aot")

    bgr = cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)
    cv2.imwrite(jpg_path, bgr, [int(cv2.IMWRITE_JPEG_QUALITY), 95])

    if roi_rgb is not None:
        roi_jpg_path = os.path.join(out_dir, f"{safe}_{ts}_roi.jpg")
        rbgr = cv2.cvtColor(roi_rgb, cv2.COLOR_RGB2BGR)
        cv2.imwrite(roi_jpg_path, rbgr, [int(cv2.IMWRITE_JPEG_QUALITY), 95])

    with open(aot_path, "wb") as f:
        np.savez_compressed(
            f,
            temp_c=temp_c.astype(np.float32),
            rgb=rgb.astype(np.uint8),
            meta=np.array([json.dumps(metadata)], dtype=object),
        )
    return jpg_path, aot_path, roi_jpg_path


def load_radiometric_snapshot(path: str) -> Tuple[bool, Dict[str, Any]]:
    """Loads .aot radiometric snapshot (or .jpg/.png fallback)."""
    if not path or not os.path.exists(path):
        return False, {"error": "File not found"}
    ext = os.path.splitext(path)[1].lower()
    if ext in (".aot", ".npz"):
        try:
            with np.load(path, allow_pickle=True) as data:
                temp_c = data["temp_c"].astype(np.float32)
                rgb = data["rgb"].astype(np.uint8) if "rgb" in data else None
                meta = {}
                if "meta" in data:
                    meta = json.loads(str(data["meta"][0]))
            return True, {"temp_c": temp_c, "rgb": rgb, "meta": meta, "is_radiometric": True}
        except Exception as exc:
            return False, {"error": str(exc)}
    else:
        bgr = cv2.imread(path)
        if bgr is None:
            return False, {"error": "Unable to read image"}
        rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
        return True, {"temp_c": None, "rgb": rgb, "meta": {"filename": os.path.basename(path)}, "is_radiometric": False}


class CsvExporter:
    """Streams real-time Frame & ROI temperature telemetry to CSV."""

    def __init__(self, out_dir: str, cam_name: str, rois: List[Dict[str, Any]], unit: int):
        os.makedirs(out_dir, exist_ok=True)
        ts = datetime.now().strftime("%Y%m%d_%H%M%S_%f")[:-3]
        safe = "".join(c if c.isalnum() or c in "_-" else "_" for c in cam_name)
        self.filepath = os.path.join(out_dir, f"{safe}_Report_{ts}.csv")
        self.unit = unit
        self._sym = TEMP_UNIT_SYMBOL.get(unit, "°C")
        self._roi_ids = [int(r["roiID"]) for r in rois]
        self._f = open(self.filepath, "w", newline="", encoding="utf-8")
        self._writer = csv.writer(self._f)
        header = [
            "Timestamp",
            f"Frame_Min({self._sym})",
            f"Frame_Max({self._sym})",
            f"Camera_VTemp({self._sym})",
        ]
        for r in rois:
            rname = r.get("defineName") or r.get("roiName") or f"ROI{r['roiID']}"
            header.extend([
                f"{rname}_Min({self._sym})",
                f"{rname}_Avg({self._sym})",
                f"{rname}_Max({self._sym})",
            ])
        self._writer.writerow(header)

    def write_row(
        self,
        frame_min_c: float,
        frame_max_c: float,
        vtemp_c: float,
        roi_stats_map: Dict[int, Dict[str, Any]],
    ) -> None:
        if self._f is None or self._writer is None:
            return
        row = [
            datetime.now().strftime("%Y-%m-%d %H:%M:%S.%f")[:-3],
            f"{c_to_unit(frame_min_c, self.unit):.2f}",
            f"{c_to_unit(frame_max_c, self.unit):.2f}",
            f"{c_to_unit(vtemp_c, self.unit):.2f}",
        ]
        for rid in self._roi_ids:
            rs = roi_stats_map.get(rid)
            if rs:
                row.extend([
                    f"{c_to_unit(rs['min_c'], self.unit):.2f}",
                    f"{c_to_unit(rs['avg_c'], self.unit):.2f}",
                    f"{c_to_unit(rs['max_c'], self.unit):.2f}",
                ])
            else:
                row.extend(["", "", ""])
        self._writer.writerow(row)
        self._f.flush()

    def close(self) -> str:
        if self._f:
            self._f.close()
            self._f = None
            self._writer = None
        return self.filepath


def generate_html_report(
    out_dir: str,
    cam_name: str,
    model: str,
    ip: str,
    emissivity: float,
    unit_sym: str,
    frame_min_disp: float,
    frame_max_disp: float,
    vtemp_disp: float,
    rgb: np.ndarray,
    roi_rows: List[Dict[str, Any]],
) -> str:
    """Generates a standalone styled thermal inspection HTML report with embedded snapshot & ROI table."""
    os.makedirs(out_dir, exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S_%f")[:-3]
    safe = "".join(c if c.isalnum() or c in "_-" else "_" for c in cam_name)
    out_path = os.path.join(out_dir, f"{safe}_Inspection_{ts}.html")

    bgr = cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)
    ok, buf = cv2.imencode(".png", bgr)
    b64 = base64.b64encode(buf.tobytes()).decode("ascii") if ok else ""

    rows_html = ""
    for r in roi_rows:
        sev = html.escape(str(r.get("alarmSeverity") or "Normal"))
        badge = "#EF4444" if sev in ("Warning", "Critical") else "#10B981"
        rows_html += (
            f"<tr><td>{html.escape(str(r.get('roiName','')))}</td>"
            f"<td>{html.escape(str(r.get('roiType','')))}</td>"
            f"<td>{html.escape(str(r.get('minTemp','')))}</td>"
            f"<td>{html.escape(str(r.get('avgTemp','')))}</td>"
            f"<td><b>{html.escape(str(r.get('maxTemp','')))}</b></td>"
            f"<td>{html.escape(str(r.get('deltaTemp','--')))}</td>"
            f"<td><span style='color:{badge};font-weight:bold'>{sev}</span></td></tr>"
        )
    if not rows_html:
        rows_html = "<tr><td colspan='7' style='text-align:center;color:#94A3B8'>No active ROIs on camera</td></tr>"

    doc = f"""<!DOCTYPE html>
<html><head><meta charset='utf-8'><title>Thermal Inspection Report — {html.escape(cam_name)}</title>
<style>
body {{ font-family: 'Segoe UI', sans-serif; background:#0A0F1D; color:#F8FAFC; margin:28px; }}
.card {{ background:#10192D; border:1px solid #1E2C4A; border-radius:10px; padding:20px; margin-bottom:18px; }}
h1 {{ margin:0 0 4px 0; color:#00E5FF; font-size:20px; }}
.meta {{ color:#94A3B8; font-size:13px; }}
.kpis {{ display:flex; gap:16px; margin-top:14px; }}
.kpi {{ flex:1; background:#0F172A; border:1px solid #1E2C4A; border-radius:8px; padding:12px; }}
.kpi .lbl {{ color:#94A3B8; font-size:11px; text-transform:uppercase; }}
.kpi .val {{ font-size:22px; font-weight:700; margin-top:4px; font-family:Consolas, monospace; }}
img {{ max-width:100%; border-radius:8px; border:1px solid #1E2C4A; display:block; margin:0 auto; }}
table {{ width:100%; border-collapse:collapse; margin-top:10px; font-size:13px; }}
th, td {{ padding:10px 12px; border-bottom:1px solid #1E2C4A; text-align:left; }}
th {{ color:#00E5FF; background:#0F172A; }}
</style></head><body>
<div class='card'>
  <h1>THERMCAM STUDIO — THERMAL INSPECTION REPORT</h1>
  <div class='meta'>Camera: <b>{html.escape(cam_name)}</b> ({html.escape(model)} • {html.escape(ip)}) &nbsp;|&nbsp; Emissivity: {emissivity:.2f} &nbsp;|&nbsp; Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}</div>
  <div class='kpis'>
    <div class='kpi'><div class='lbl'>Frame Max</div><div class='val' style='color:#EF4444'>{frame_max_disp:.1f} {html.escape(unit_sym)}</div></div>
    <div class='kpi'><div class='lbl'>Frame Min</div><div class='val' style='color:#00E5FF'>{frame_min_disp:.1f} {html.escape(unit_sym)}</div></div>
    <div class='kpi'><div class='lbl'>Camera VTemp</div><div class='val' style='color:#10B981'>{vtemp_disp:.1f} {html.escape(unit_sym)}</div></div>
    <div class='kpi'><div class='lbl'>Span ΔT</div><div class='val' style='color:#F59E0B'>{(frame_max_disp - frame_min_disp):.1f} {html.escape(unit_sym)}</div></div>
  </div>
</div>
<div class='card'><img src='data:image/png;base64,{b64}' alt='Thermal Frame'/></div>
<div class='card'>
  <h2 style='margin:0 0 8px 0;font-size:15px;color:#00E5FF'>ROI MEASUREMENT SUMMARY</h2>
  <table><thead><tr><th>ROI</th><th>Type</th><th>Min</th><th>Avg</th><th>Max</th><th>ΔT vs Avg</th><th>Status</th></tr></thead>
  <tbody>{rows_html}</tbody></table>
</div></body></html>"""
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(doc)
    return out_path
