"""Color palette LUT loader and zero-allocation OpenCV SIMD thermal colorizer."""

import os
import threading
from typing import Dict, List, Optional, Tuple
import cv2
import numpy as np
from PySide6.QtGui import QImage

from .constants import PALETTE_LIST


class PaletteManager:
    """Loads AccuOpt 4400x30 palette strips into SIMD-accelerated 256x1x3 OpenCV LUTs."""

    def __init__(self, palette_dir: str):
        self.palette_dir = palette_dir
        self._luts_rgb: Dict[int, np.ndarray] = {}
        self._luts_inv_rgb: Dict[int, np.ndarray] = {}
        self._cv_luts: Dict[int, np.ndarray] = {}
        self._cv_luts_inv: Dict[int, np.ndarray] = {}
        self._clahe = cv2.createCLAHE(clipLimit=2.2, tileGridSize=(8, 8))
        self._scratch: Dict[Tuple[int, int], Tuple[np.ndarray, np.ndarray]] = {}
        self._lock = threading.RLock()
        self._load_all()

    def _load_all(self) -> None:
        for idx, _name, filename in PALETTE_LIST:
            path = os.path.join(self.palette_dir, filename)
            lut = None
            if os.path.exists(path):
                img = cv2.imread(path, cv2.IMREAD_COLOR)
                if img is not None and img.shape[0] >= 256:
                    mid_col = img.shape[1] // 2
                    strip_bgr = img[:, mid_col, :]
                    sample_rows = np.linspace(img.shape[0] - 1, 0, 256).astype(np.int32)
                    sampled_bgr = strip_bgr[sample_rows]
                    lut = sampled_bgr[:, ::-1].copy()
            if lut is None:
                ramp = np.arange(256, dtype=np.uint8).reshape(256, 1)
                colored = cv2.applyColorMap(ramp, cv2.COLORMAP_INFERNO).reshape(256, 3)
                lut = colored[:, ::-1].copy()
            lut_u8 = np.ascontiguousarray(lut, dtype=np.uint8)
            lut_inv = np.ascontiguousarray(lut_u8[::-1])
            self._luts_rgb[idx] = lut_u8
            self._luts_inv_rgb[idx] = lut_inv
            self._cv_luts[idx] = lut_u8.reshape(256, 1, 3)
            self._cv_luts_inv[idx] = lut_inv.reshape(256, 1, 3)

    def get_lut_rgb(self, palette_id: int, invert: bool = False) -> np.ndarray:
        if invert:
            return self._luts_inv_rgb.get(palette_id, self._luts_inv_rgb[0])
        return self._luts_rgb.get(palette_id, self._luts_rgb[0])

    def _get_scratch(self, shape: Tuple[int, int]) -> Tuple[np.ndarray, np.ndarray]:
        bufs = self._scratch.get(shape)
        if bufs is None:
            if len(self._scratch) >= 8:
                self._scratch.clear()
            h, w = shape
            bufs = (np.empty((h, w), dtype=np.float32), np.empty((h, w), dtype=np.uint8))
            self._scratch[shape] = bufs
        return bufs

    def colorize(
        self,
        temp_c: np.ndarray,
        span_min_c: float,
        span_max_c: float,
        palette_id: int = 0,
        invert: bool = False,
        isotherms: Optional[List[dict]] = None,
        contrast_boost: bool = False,
        sharpen: bool = False,
    ) -> np.ndarray:
        """Zero-alloc SIMD float32 Celsius (H, W) -> uint8 RGB (H, W, 3)."""
        if temp_c is None or temp_c.ndim != 2 or temp_c.shape[0] <= 0 or temp_c.shape[1] <= 0:
            return np.zeros((1, 1, 3), dtype=np.uint8)
        span = max(float(span_max_c - span_min_c), 0.1)
        inv_span = np.float32(255.0 / span)
        lo = np.float32(span_min_c)

        with self._lock:
            fbuf, ibuf = self._get_scratch((temp_c.shape[0], temp_c.shape[1]))
            np.subtract(temp_c, lo, out=fbuf)
            np.multiply(fbuf, inv_span, out=fbuf)
            np.nan_to_num(fbuf, nan=0.0, posinf=255.0, neginf=0.0, copy=False)
            np.clip(fbuf, 0.0, 255.0, out=fbuf)
            np.copyto(ibuf, fbuf, casting="unsafe")

            if contrast_boost:
                indices = self._clahe.apply(ibuf)
            else:
                indices = ibuf

            cv_lut = (self._cv_luts_inv if invert else self._cv_luts).get(
                palette_id, self._cv_luts_inv[0] if invert else self._cv_luts[0]
            )
            rgb = cv2.applyColorMap(indices, cv_lut)

        if sharpen:
            blur = cv2.GaussianBlur(rgb, (0, 0), 1.2)
            rgb = cv2.addWeighted(rgb, 1.45, blur, -0.45, 0)

        if isotherms:
            for iso in isotherms:
                if not iso.get("enabled", True):
                    continue
                cond = int(iso.get("condition", 0))
                t1 = float(iso.get("temp1_c", 0.0))
                t2 = float(iso.get("temp2_c", 100.0))
                color = iso.get("rgb", (0, 229, 255))
                if cond == 0:
                    lo_t, hi_t = min(t1, t2), max(t1, t2)
                    mask = (temp_c >= lo_t) & (temp_c <= hi_t)
                elif cond == 1:
                    mask = temp_c >= t1
                else:
                    mask = temp_c <= t1
                rgb[mask] = color
        return rgb if rgb.flags["C_CONTIGUOUS"] else np.ascontiguousarray(rgb)

    def make_scale_qimage(
        self,
        palette_id: int,
        invert: bool = False,
        width: int = 24,
        height: int = 256,
    ) -> QImage:
        lut = self.get_lut_rgb(palette_id, invert=invert)
        rows = np.linspace(255, 0, height).astype(np.int32)
        col = lut[rows]
        bar = np.repeat(col[:, np.newaxis, :], width, axis=1).copy()
        qimg = QImage(bar.data, width, height, width * 3, QImage.Format.Format_RGB888)
        return qimg.copy()

    @staticmethod
    def list_palettes() -> List[Tuple[int, str]]:
        return [(idx, name) for idx, name, _ in PALETTE_LIST]
