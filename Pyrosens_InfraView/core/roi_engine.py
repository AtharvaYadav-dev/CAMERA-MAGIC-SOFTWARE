"""Vectorized NumPy ROI computation engine for Point, Line, Ellipse, Rectangle, and Polygon ROIs."""

from typing import Any, Dict, List, Optional, Tuple
import cv2
import numpy as np

from .constants import RoiType, c_to_unit


def parse_polygon_vertices(poly_str: str) -> List[Tuple[int, int]]:
    pts: List[Tuple[int, int]] = []
    if not poly_str:
        return pts
    for token in str(poly_str).split(";"):
        token = token.strip()
        if "," in token:
            parts = token.split(",")
            try:
                pts.append((int(float(parts[0])), int(float(parts[1]))))
            except ValueError:
                pass
        elif " " in token:
            parts = token.split()
            if len(parts) >= 2:
                try:
                    pts.append((int(float(parts[0])), int(float(parts[1]))))
                except ValueError:
                    pass
    return pts


class RoiEngine:
    """Computes live Min/Max/Avg/Point temperatures and hot/cold coordinates for all ROIs."""

    def compute_all(
        self,
        temp_c: np.ndarray,
        rois: List[Dict[str, Any]],
        temp_unit: int,
        cam_emissivity: float = 1.0,
        include_pixels: bool = True,
    ) -> List[Dict[str, Any]]:
        if temp_c is None or temp_c.ndim != 2 or temp_c.shape[0] <= 0 or temp_c.shape[1] <= 0:
            return []
        h, w = temp_c.shape
        results: List[Dict[str, Any]] = []

        for roi in rois:
            rtype = int(roi.get("roiType", RoiType.POINT_ROI))
            sx = int(np.clip(roi.get("startX", 0), 0, w - 1))
            sy = int(np.clip(roi.get("startY", 0), 0, h - 1))
            ex = int(np.clip(roi.get("endX", sx), 0, w - 1))
            ey = int(np.clip(roi.get("endY", sy), 0, h - 1))

            vals: Optional[np.ndarray] = None
            xs: Optional[np.ndarray] = None
            ys: Optional[np.ndarray] = None

            if rtype == RoiType.POINT_ROI:
                val = float(temp_c[sy, sx])
                vals = np.array([val], dtype=np.float32)
                min_x, min_y = sx, sy
                max_x, max_y = sx, sy
            elif rtype == RoiType.LINE_ROI:
                n = max(int(np.hypot(ex - sx, ey - sy)) + 1, 2)
                lx = np.round(np.linspace(sx, ex, n)).astype(np.int32)
                ly = np.round(np.linspace(sy, ey, n)).astype(np.int32)
                lx = np.clip(lx, 0, w - 1)
                ly = np.clip(ly, 0, h - 1)
                vals = temp_c[ly, lx]
                min_i = int(np.argmin(vals))
                max_i = int(np.argmax(vals))
                min_x, min_y = int(lx[min_i]), int(ly[min_i])
                max_x, max_y = int(lx[max_i]), int(ly[max_i])
            elif rtype == RoiType.RECT_ROI:
                x0, x1 = min(sx, ex), max(sx, ex)
                y0, y1 = min(sy, ey), max(sy, ey)
                if x1 <= x0:
                    x1 = min(w - 1, x0 + 1)
                if y1 <= y0:
                    y1 = min(h - 1, y0 + 1)
                sub = temp_c[y0 : y1 + 1, x0 : x1 + 1]
                vals = sub.ravel().copy() if include_pixels else sub
                min_i = int(np.argmin(sub))
                max_i = int(np.argmax(sub))
                sw = sub.shape[1]
                min_x, min_y = x0 + (min_i % sw), y0 + (min_i // sw)
                max_x, max_y = x0 + (max_i % sw), y0 + (max_i // sw)
            elif rtype == RoiType.ELP_ROI:
                x0, x1 = min(sx, ex), max(sx, ex)
                y0, y1 = min(sy, ey), max(sy, ey)
                if x1 <= x0:
                    x1 = min(w - 1, x0 + 2)
                if y1 <= y0:
                    y1 = min(h - 1, y0 + 2)
                sub = temp_c[y0 : y1 + 1, x0 : x1 + 1]
                sh, sw = sub.shape
                cy, cx = (sh - 1) / 2.0, (sw - 1) / 2.0
                rx, ry = max(sw / 2.0, 1.0), max(sh / 2.0, 1.0)
                yy, xx = np.ogrid[:sh, :sw]
                mask = ((xx - cx) / rx) ** 2 + ((yy - cy) / ry) ** 2 <= 1.0
                if not np.any(mask):
                    mask[0, 0] = True
                ys_m, xs_m = np.where(mask)
                vals = sub[ys_m, xs_m]
                min_i = int(np.argmin(vals))
                max_i = int(np.argmax(vals))
                min_x, min_y = x0 + int(xs_m[min_i]), y0 + int(ys_m[min_i])
                max_x, max_y = x0 + int(xs_m[max_i]), y0 + int(ys_m[max_i])
            elif rtype == RoiType.POLY_ROI:
                pts = parse_polygon_vertices(roi.get("polyVertices", ""))
                if len(pts) >= 3:
                    pts_arr = np.array(pts, dtype=np.int32)
                    pts_arr[:, 0] = np.clip(pts_arr[:, 0], 0, w - 1)
                    pts_arr[:, 1] = np.clip(pts_arr[:, 1], 0, h - 1)
                    x0 = int(np.min(pts_arr[:, 0]))
                    y0 = int(np.min(pts_arr[:, 1]))
                    x1 = min(w - 1, max(x0 + 1, int(np.max(pts_arr[:, 0]))))
                    y1 = min(h - 1, max(y0 + 1, int(np.max(pts_arr[:, 1]))))
                    mask = np.zeros((y1 - y0 + 1, x1 - x0 + 1), dtype=np.uint8)
                    shifted = pts_arr - np.array([[x0, y0]], dtype=np.int32)
                    cv2.fillPoly(mask, [shifted], 1)
                    ys_m, xs_m = np.where(mask > 0)
                    if len(ys_m) > 0:
                        sub = temp_c[y0 : y1 + 1, x0 : x1 + 1]
                        vals = sub[ys_m, xs_m]
                        min_i = int(np.argmin(vals))
                        max_i = int(np.argmax(vals))
                        min_x, min_y = x0 + int(xs_m[min_i]), y0 + int(ys_m[min_i])
                        max_x, max_y = x0 + int(xs_m[max_i]), y0 + int(ys_m[max_i])
                if vals is None:
                    vals = np.array([float(temp_c[sy, sx])], dtype=np.float32)
                    min_x, min_y = sx, sy
                    max_x, max_y = sx, sy
            else:
                vals = np.array([float(temp_c[sy, sx])], dtype=np.float32)
                min_x, min_y = sx, sy
                max_x, max_y = sx, sy

            # Per-ROI emissivity & atmospheric distance compensation relative to camera
            em_raw = roi.get("emissivity")
            roi_eps = max(0.05, min(1.0, float(cam_emissivity if em_raw is None else em_raw)))
            cam_eps = max(0.05, min(1.0, float(cam_emissivity if cam_emissivity is not None else 1.0)))
            dist_raw = roi.get("distance")
            roi_dist = max(0.1, float(1.0 if dist_raw is None else dist_raw))
            dist_factor = 1.0 / (1.0 + 0.002 * max(0.0, roi_dist - 1.0))
            if abs(roi_eps - cam_eps) > 1e-3 or abs(dist_factor - 1.0) > 1e-4:
                scale = (cam_eps / roi_eps) / dist_factor
                vals = 24.0 + (vals - 24.0) * scale

            min_c = float(np.min(vals))
            max_c = float(np.max(vals))
            avg_c = float(np.mean(vals))

            results.append(
                {
                    "roiID": int(roi["roiID"]),
                    "cameraID": int(roi["cameraID"]),
                    "roiType": rtype,
                    "roiName": roi.get("defineName") or roi.get("roiName") or f"ROI{roi['roiID']}",
                    "min_c": min_c,
                    "max_c": max_c,
                    "avg_c": avg_c,
                    "min_disp": round(c_to_unit(min_c, temp_unit), 2),
                    "max_disp": round(c_to_unit(max_c, temp_unit), 2),
                    "avg_disp": round(c_to_unit(avg_c, temp_unit), 2),
                    "min_x": min_x,
                    "min_y": min_y,
                    "max_x": max_x,
                    "max_y": max_y,
                    "pixels_c": vals.ravel() if include_pixels else None,
                }
            )
        return results
