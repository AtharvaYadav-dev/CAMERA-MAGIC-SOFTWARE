"""Native AccuOpt / ThermCam Camera SDK Bridge + High-Fidelity Thermal Physics Simulator."""

from contextlib import contextmanager
from dataclasses import dataclass, field
import importlib
import math
import os
import socket
import threading
import time
from typing import Any, Dict, List, Optional, Tuple

import cv2
import numpy as np

from .constants import (
    CAM_MODEL_RESOLUTIONS,
    CameraParams,
    DEFAULT_TEMP_RANGES,
    TempUnit,
    c_to_unit,
)
from .palette_manager import PaletteManager


def get_local_ipv4_addresses() -> List[str]:
    """Enumerate local IPv4 addresses for GigE camera discovery."""
    ips: List[str] = []
    try:
        hostname = socket.gethostname()
        for info in socket.getaddrinfo(hostname, None, socket.AF_INET):
            ip = info[4][0]
            if ip not in ips and not ip.startswith("127."):
                ips.append(ip)
    except Exception:
        pass
    if "192.168.1.15" not in ips:
        ips.append("192.168.1.15")
    if "127.0.0.1" not in ips:
        ips.append("127.0.0.1")
    return ips


@dataclass
class CameraRuntimeState:
    cam_id: int
    sdk_handle: int = -1
    is_demo: bool = True
    name: str = "THERMCAM 640"
    model: str = "THERMCAM 640"
    ip: str = "192.168.1.115"
    serial: str = "2026-01-03-04-1115"
    system_ip: str = "192.168.1.15"
    cam_type: int = 8
    width: int = 640
    height: int = 480
    fps: int = 30
    palette_id: int = 0
    invert_palette: bool = False
    auto_span: bool = True
    span_min_c: float = 20.0
    span_max_c: float = 120.0
    temp_range_idx: int = 0
    temp_unit: int = TempUnit.CELSIUS
    emissivity: float = 1.0
    auto_nuc: bool = True
    nuc_interval_min: int = 10
    mirror: bool = False
    flip: bool = False
    digital_zoom: float = 1.0
    pan_x: float = 0.0
    pan_y: float = 0.0
    focus_pos: int = 50
    line_scan: bool = False
    line_scan_y: int = 240
    line_scan_x: int = 320
    line_scan_dir: str = "Top"
    demo_scene: int = 0  # 0=Steel Mill (Live), 1=PCB Hotspots, 2=Furnace/Ladle, 3=Rotary Kiln
    contrast_boost: bool = False
    sharpen_image: bool = False
    denoise_image: bool = False
    is_streaming: bool = False
    isotherms: List[dict] = field(default_factory=list)
    consecutive_failures: int = 0
    disconnected_unexpectedly: bool = False
    last_nuc_time: float = field(default_factory=time.time)

    # HUD toggles
    show_status: bool = True
    show_min_temp: bool = True
    show_max_temp: bool = True
    show_vtemp: bool = True
    show_fps: bool = True
    show_optical_focus: bool = True
    show_digital_zoom: bool = True
    show_fit_display: bool = True
    show_mirror: bool = True
    show_flip: bool = True
    show_invert_palette: bool = True
    show_isotherm: bool = True
    show_color_palette: bool = True
    show_temp_unit: bool = True
    show_thermal_scale: bool = True

    # Live computed values
    frame_min_c: float = 25.0
    frame_max_c: float = 110.0
    frame_min_pos: Tuple[int, int] = (0, 0)
    frame_max_pos: Tuple[int, int] = (320, 240)
    vtemp_c: float = 34.2
    actual_fps: float = 0.0
    acquire_ms: float = 0.0
    nuc_flash_until: float = 0.0


class NativeSDKLoader:
    """Safely loads AccuOpt .NET C++/CLI wrappers via pythonnet if available."""

    def __init__(self, sdk_dir: str):
        self.sdk_dir = sdk_dir
        self.available = False
        self.error = ""
        self.cam_wrapper: Any = None
        self.radio_wrapper: Any = None
        self.hist_wrapper: Any = None
        self.io_wrapper: Any = None
        self.visual_wrapper: Any = None
        self.AOThermalData: Any = None
        self._System: Any = None
        self._Marshal: Any = None
        self._lock = threading.RLock()
        self._dll_dir_handle: Any = None

    @contextmanager
    def sdk_cwd(self):
        """Temporarily switch CWD to sdk_dir under lock so native DLLs resolve relative paths."""
        with self._lock:
            prev_cwd = os.getcwd()
            changed = False
            try:
                if os.path.isdir(self.sdk_dir) and prev_cwd != self.sdk_dir:
                    os.chdir(self.sdk_dir)
                    changed = True
                yield
            finally:
                if changed:
                    try:
                        os.chdir(prev_cwd)
                    except Exception:
                        pass

    def ensure_loaded(self) -> bool:
        with self._lock:
            if self.available:
                return True
            if not os.path.isdir(self.sdk_dir):
                self.error = f"SDK directory not found: {self.sdk_dir}"
                return False
            try:
                with self.sdk_cwd():
                    if hasattr(os, "add_dll_directory") and self._dll_dir_handle is None:
                        self._dll_dir_handle = os.add_dll_directory(self.sdk_dir)
                    if self.sdk_dir not in os.environ.get("PATH", ""):
                        os.environ["PATH"] = self.sdk_dir + os.pathsep + os.environ.get("PATH", "")

                    import clr

                    clr.AddReference(os.path.join(self.sdk_dir, "AOThermalData.dll"))
                    clr.AddReference(os.path.join(self.sdk_dir, "AOCameraSDKWrapper.dll"))
                    clr.AddReference(os.path.join(self.sdk_dir, "AORadiometricSDKWrapper.dll"))
                    clr.AddReference(os.path.join(self.sdk_dir, "AOHistorySDKWrapper.dll"))
                    clr.AddReference(os.path.join(self.sdk_dir, "AOIOCommunicationSDKWrapper.dll"))
                    clr.AddReference(os.path.join(self.sdk_dir, "AOVisualCAMSDKWrapper.dll"))

                    # Load dynamic .NET namespaces via importlib (injected at runtime by pythonnet)
                    System = importlib.import_module("System")
                    interop = importlib.import_module("System.Runtime.InteropServices")
                    AOThermalData = importlib.import_module("AOThermalData")
                    AOCameraSDKWrapper = importlib.import_module("AOCameraSDKWrapper")
                    AORadiometricSDKWrapper = importlib.import_module("AORadiometricSDKWrapper")
                    AOHistorySDKWrapper = importlib.import_module("AOHistorySDKWrapper")
                    AOIOCommunicationSDKWrapper = importlib.import_module("AOIOCommunicationSDKWrapper")
                    AOVisualCAMSDKWrapper = importlib.import_module("AOVisualCAMSDKWrapper")

                    self._System = System
                    self._Marshal = interop.Marshal
                    self.AOThermalData = AOThermalData
                    self.cam_wrapper = AOCameraSDKWrapper.CACCUOPTCamWrapper()
                    self.radio_wrapper = AORadiometricSDKWrapper.CAORadiometricSDKWrapper()
                    self.hist_wrapper = AOHistorySDKWrapper.AOHistorySDKWrapper()
                    self.io_wrapper = AOIOCommunicationSDKWrapper.AOIOCommunicationSDK()
                    self.visual_wrapper = AOVisualCAMSDKWrapper.CAOVisualCAMSDKWrapper()
                    self.available = True
                    return True
            except Exception as exc:
                self.error = str(exc)
                self.available = False
                return False


class ThermalSimulator:
    """Zero-allocation separable-Gaussian radiometric float32 scene generator."""

    def __init__(self):
        self._axes: Dict[Tuple[int, int], Tuple[np.ndarray, np.ndarray]] = {}
        self._noise_pool: Dict[Tuple[int, int], List[np.ndarray]] = {}
        self._bufs: Dict[Tuple[int, int], Tuple[np.ndarray, np.ndarray]] = {}
        self._steel_cache: Dict[Tuple[int, int], Optional[Dict[str, np.ndarray]]] = {}
        self._pcb_cache: Dict[Tuple[int, int], Optional[Dict[str, np.ndarray]]] = {}
        self._noise_idx = 0
        self._t0 = time.perf_counter()

    def _get_steel_scene(self, w: int, h: int) -> Optional[Dict[str, np.ndarray]]:
        key = (w, h)
        if key in self._steel_cache:
            return self._steel_cache[key]

        img_path = os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
            "assets",
            "demo_steel_mill.jpg",
        )
        if not os.path.isfile(img_path):
            self._steel_cache[key] = None
            return None

        img = cv2.imread(img_path)
        if img is None:
            self._steel_cache[key] = None
            return None

        img = cv2.resize(img, (w, h), interpolation=cv2.INTER_AREA)
        b, g, r = cv2.split(img.astype(np.float32) / np.float32(255.0))
        lum = np.float32(0.114) * b + np.float32(0.587) * g + np.float32(0.299) * r

        # Detect glowing hot steel (red/orange/yellow) and white-hot molten pour
        warm = np.clip((r - b) * np.float32(1.45), 0.0, 1.0) * np.clip((r - np.float32(0.32)) / np.float32(0.68), 0.0, 1.0)
        white_hot = np.clip((np.minimum(r, g) - np.float32(0.70)) / np.float32(0.30), 0.0, 1.0) * np.clip((b - np.float32(0.32)) / np.float32(0.68), 0.0, 1.0)

        # Suppress bright cool skylights/windows so only molten metal & hot steel glow hot
        yy = np.arange(h, dtype=np.float32)[:, np.newaxis] / np.float32(max(h, 1))
        xx = np.arange(w, dtype=np.float32)[np.newaxis, :] / np.float32(max(w, 1))
        cool_sky = (yy < np.float32(0.38)) & ((r - b) < np.float32(0.18))
        side_windows = (xx < np.float32(0.20)) & (yy > np.float32(0.42)) & (yy < np.float32(0.62)) & ((r - b) < np.float32(0.35))
        white_hot[cool_sky | side_windows] = 0.0
        warm[side_windows] *= np.float32(0.25)

        heat = np.clip(np.maximum(warm * np.float32(0.95), white_hot * np.float32(1.25)), 0.0, 1.0)
        # Soft radiant heat halo around hot steel products
        halo = cv2.GaussianBlur(heat, (0, 0), sigmaX=max(2.0, w * 0.012), sigmaY=max(2.0, h * 0.012))

        # Preserve clear factory structure in cooler regions while letting glowing steel dominate
        base_norm = np.clip(
            np.float32(0.14) * lum + np.float32(0.20) * halo + np.float32(0.88) * (heat ** np.float32(0.82)),
            0.0,
            1.0,
        ).astype(np.float32)

        slab_mask = np.clip((heat - np.float32(0.18)) / np.float32(0.55), 0.0, 1.0).astype(np.float32)
        pour_mask = np.clip((heat - np.float32(0.68)) / np.float32(0.32), 0.0, 1.0).astype(np.float32)

        scene = {
            "base_norm": base_norm,
            "slab_mask": slab_mask,
            "pour_mask": pour_mask,
        }
        self._steel_cache[key] = scene
        return scene

    def _get_pcb_scene(self, w: int, h: int) -> Optional[Dict[str, np.ndarray]]:
        key = (w, h)
        if key in self._pcb_cache:
            return self._pcb_cache[key]

        img_path = os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
            "assets",
            "demo_pcb.jpg",
        )
        if not os.path.isfile(img_path):
            self._pcb_cache[key] = None
            return None

        src = cv2.imread(img_path)
        if src is None:
            self._pcb_cache[key] = None
            return None

        # Fit PCB image centered with aspect ratio preserved so components are never squashed
        sh, sw = src.shape[:2]
        scale = min(w / float(sw), h / float(sh))
        rw = max(1, int(round(sw * scale)))
        rh = max(1, int(round(sh * scale)))
        x0 = (w - rw) // 2
        y0 = (h - rh) // 2

        resized = cv2.resize(src, (rw, rh), interpolation=cv2.INTER_AREA)
        gray_r = cv2.cvtColor(resized, cv2.COLOR_BGR2GRAY).astype(np.float32) / np.float32(255.0)
        b_r, g_r, r_r = cv2.split(resized.astype(np.float32) / np.float32(255.0))

        # Subtle structural silhouette map (board, holes, traces, silkscreen, parts)
        detail = np.zeros((h, w), dtype=np.float32)
        edges = cv2.Laplacian(gray_r, cv2.CV_32F, ksize=3)
        edges = np.clip(np.abs(edges) * np.float32(1.4), 0.0, 1.0)
        detail[y0 : y0 + rh, x0 : x0 + rw] = np.clip(
            np.float32(0.55) * (np.float32(1.0) - gray_r) + np.float32(0.45) * edges,
            0.0,
            1.0,
        )

        # Board mask (exclude outer background fingers/fabric outside the green PCB)
        board_mask = np.zeros((h, w), dtype=np.float32)
        bx0, bx1 = int(x0 + rw * 0.03), int(x0 + rw * 0.96)
        by0, by1 = int(y0 + rh * 0.24), int(y0 + rh * 0.98)
        board_mask[by0:by1, bx0:bx1] = 1.0
        # Include the potentiometer body protruding above the board
        px0, px1 = int(x0 + rw * 0.38), int(x0 + rw * 0.64)
        py0, py1 = int(y0 + rh * 0.01), int(y0 + rh * 0.29)
        board_mask[py0:py1, px0:px1] = 1.0
        board_mask = cv2.GaussianBlur(board_mask, (0, 0), sigmaX=max(2.0, rw * 0.015), sigmaY=max(2.0, rh * 0.012))

        # Base ambient temperature map (°C): cool background (24.5), slightly warmed board (~29.5)
        base_temp = np.full((h, w), np.float32(24.5), dtype=np.float32)
        base_temp += board_mask * np.float32(4.2)
        # Fine visual texture from PCB photo so every hole, resistor & connector is recognizable
        base_temp += detail * board_mask * np.float32(3.6)

        # Detect blue resistors & dark components inside the board for subtle localized warmth
        blue_res = np.clip((b_r - r_r) * np.float32(2.2), 0.0, 1.0) * np.clip((b_r - np.float32(0.28)) / np.float32(0.5), 0.0, 1.0)
        res_map = np.zeros((h, w), dtype=np.float32)
        res_map[y0 : y0 + rh, x0 : x0 + rw] = cv2.GaussianBlur(blue_res, (0, 0), sigmaX=max(2.0, rw * 0.018), sigmaY=max(2.0, rh * 0.012))
        base_temp += res_map * board_mask * np.float32(7.5)

        xx = np.arange(w, dtype=np.float32)[np.newaxis, :]
        yy = np.arange(h, dtype=np.float32)[:, np.newaxis]

        def add_spot(dst: np.ndarray, nx: float, ny: float, sxf: float, syf: float, delta_c: float) -> None:
            cx = np.float32(x0 + nx * rw)
            cy = np.float32(y0 + ny * rh)
            sx = np.float32(max(2.5, sxf * rw))
            sy = np.float32(max(2.5, syf * rh))
            dst += np.float32(delta_c) * np.exp(
                -((xx - cx) ** 2) / (np.float32(2.0) * sx * sx)
                - ((yy - cy) ** 2) / (np.float32(2.0) * sy * sy)
            )

        # --- COLD REGIONS (connectors, potentiometer shaft/housing, green film caps) ---
        add_spot(base_temp, 0.51, 0.14, 0.07, 0.09, -4.5)   # Potentiometer metal shaft
        add_spot(base_temp, 0.51, 0.25, 0.10, 0.04, -3.5)   # Potentiometer metal body
        add_spot(base_temp, 0.11, 0.62, 0.07, 0.06, -4.0)   # Upper-left green screw terminal
        add_spot(base_temp, 0.10, 0.88, 0.07, 0.06, -4.2)   # Lower-left green screw terminal
        add_spot(base_temp, 0.27, 0.94, 0.07, 0.04, -3.8)   # White JST connector 1
        add_spot(base_temp, 0.44, 0.94, 0.07, 0.04, -3.8)   # White JST connector 2
        add_spot(base_temp, 0.61, 0.94, 0.07, 0.04, -4.0)   # Bottom green screw terminal 1
        add_spot(base_temp, 0.78, 0.94, 0.07, 0.04, -4.0)   # Bottom green screw terminal 2
        add_spot(base_temp, 0.68, 0.50, 0.06, 0.03, -1.8)   # Green film capacitor (mid-right)
        add_spot(base_temp, 0.81, 0.31, 0.04, 0.03, -1.5)   # Green film capacitor (top-right)

        # --- HOT / WARM COMPONENT MASKS (for realistic live pulsing) ---
        ic_mask = np.zeros((h, w), dtype=np.float32)
        add_spot(ic_mask, 0.78, 0.42, 0.062, 0.038, 1.0)    # 8-pin DIP IC (primary hotspot)
        add_spot(ic_mask, 0.78, 0.42, 0.13, 0.08, 0.28)     # Heat spreading into surrounding copper/FR4

        cap_mask = np.zeros((h, w), dtype=np.float32)
        add_spot(cap_mask, 0.91, 0.42, 0.055, 0.038, 1.0)   # Orange electrolytic capacitor

        tr_masks = []
        transistors = [
            (0.38, 0.49, 0.035, 0.025, 22.0),  # Upper-mid left TO-92
            (0.59, 0.63, 0.036, 0.026, 25.0),  # Mid-right TO-92
            (0.33, 0.70, 0.035, 0.024, 17.5),  # Lower-left TO-92
            (0.38, 0.75, 0.035, 0.024, 20.5),  # Lower-mid TO-92
            (0.68, 0.74, 0.035, 0.024, 19.0),  # Lower-right TO-92
        ]
        for tx, ty, sx, sy, base_dc in transistors:
            m = np.zeros((h, w), dtype=np.float32)
            add_spot(m, tx, ty, sx, sy, 1.0)
            add_spot(base_temp, tx, ty, sx * 2.2, sy * 2.2, base_dc * 0.28)
            tr_masks.append((m, np.float32(base_dc)))

        # Warm glass diodes
        add_spot(base_temp, 0.44, 0.58, 0.028, 0.015, 9.5)
        add_spot(base_temp, 0.44, 0.84, 0.028, 0.015, 8.0)

        # Static warm base contribution of IC & electrolytic cap
        base_temp += ic_mask * np.float32(34.0)
        base_temp += cap_mask * np.float32(14.5)

        scene = {
            "base_temp": base_temp,
            "ic_mask": ic_mask,
            "cap_mask": cap_mask,
            "tr_masks": tr_masks,
        }
        self._pcb_cache[key] = scene
        return scene

    def _get_axes(self, w: int, h: int) -> Tuple[np.ndarray, np.ndarray]:
        key = (w, h)
        if key not in self._axes:
            x1 = np.arange(w, dtype=np.float32)[np.newaxis, :]
            y1 = np.arange(h, dtype=np.float32)[:, np.newaxis]
            grad = np.float32(2.5) * (y1 / np.float32(max(h, 1)))
            rng = np.random.default_rng(42)
            self._noise_pool[key] = [
                (grad + rng.normal(0.0, 0.22, (h, w)).astype(np.float32)) for _ in range(16)
            ]
            self._bufs[key] = (np.empty((h, w), dtype=np.float32), np.empty((h, w), dtype=np.float32))
            self._axes[key] = (x1, y1)
        return self._axes[key]

    def _next_base_noise(self, w: int, h: int) -> np.ndarray:
        pool = self._noise_pool[(w, h)]
        self._noise_idx = (self._noise_idx + 1) % len(pool)
        return pool[self._noise_idx]

    @staticmethod
    def _add_gauss(dst: np.ndarray, work: np.ndarray, x1: np.ndarray, y1: np.ndarray, amp: float, cx: float, cy: float, sx: float, sy: float) -> None:
        gx = np.exp(-((x1 - np.float32(cx)) ** 2) / np.float32(2.0 * sx * sx))
        gy = np.exp(-((y1 - np.float32(cy)) ** 2) / np.float32(2.0 * sy * sy))
        np.multiply(gy, gx, out=work)
        work *= np.float32(amp)
        dst += work

    def generate_frame(self, state: CameraRuntimeState) -> np.ndarray:
        w, h = state.width, state.height
        x1, y1 = self._get_axes(w, h)
        field, work = self._bufs[(w, h)]
        t = time.perf_counter() - self._t0

        rng_info = DEFAULT_TEMP_RANGES[state.temp_range_idx % len(DEFAULT_TEMP_RANGES)]
        _, _, lo_c, hi_c = rng_info
        ambient = np.float32(max(22.0, lo_c + 45.0) if lo_c >= 0 else 26.5)
        base = self._next_base_noise(w, h)

        if state.demo_scene == 0:
            scene = self._get_steel_scene(w, h)
            if scene is not None:
                # Scale glowing steel temperatures cleanly to the active range
                peak_span = float(max(85.0, min(hi_c - float(ambient) - 6.0, max(165.0, (hi_c - lo_c) * 0.82))))
                np.multiply(scene["base_norm"], np.float32(peak_span), out=field)
                field += np.float32(ambient)
                field += base * np.float32(0.45)

                # 1. Flowing heat wave strictly along the glowing steel slabs
                wave_phase = np.float32(t * 2.6) - x1 * np.float32(0.035) + y1 * np.float32(0.020)
                slab_wave = np.sin(wave_phase) * np.float32(0.5) + np.float32(0.5)
                slab_pulse = np.float32(0.075 * peak_span) * (
                    slab_wave + np.float32(0.28 * math.sin(t * 1.9))
                )
                np.multiply(slab_pulse, scene["slab_mask"], out=work)
                field += work

                # 2. Subtle downward molten metal flow shimmer strictly inside the pouring core
                pour_flow = np.sin(y1 * np.float32(0.14) - np.float32(t * 7.0)) * np.float32(0.5) + np.float32(0.5)
                np.multiply(
                    pour_flow * np.float32(0.10 * peak_span) + np.float32(0.04 * peak_span * math.sin(t * 3.8)),
                    scene["pour_mask"],
                    out=work,
                )
                field += work
            else:
                np.add(base, ambient, out=field)
                cx = w * 0.5 + math.sin(t * 1.1) * (w * 0.16)
                cy = h * 0.5 + math.cos(t * 0.85) * (h * 0.14)
                peak = min(hi_c - 10.0, float(ambient) + 145.0 + 18.0 * math.sin(t * 3.1))
                self._add_gauss(field, work, x1, y1, peak - float(ambient), cx, cy, w * 0.045, w * 0.045)
                self._add_gauss(field, work, x1, y1, 38.0, cx, cy, w * 0.14, w * 0.14)
                tx = w * 0.5 + math.sin(t * 1.1 - 0.55) * (w * 0.16)
                ty = h * 0.5 + math.cos(t * 0.85 - 0.55) * (h * 0.14)
                self._add_gauss(field, work, x1, y1, 42.0, tx, ty, w * 0.07, w * 0.07)
        elif state.demo_scene == 1:
            pcb = self._get_pcb_scene(w, h)
            if pcb is not None:
                np.add(pcb["base_temp"], base * np.float32(0.35), out=field)
                # Primary hotspot: 8-pin DIP IC (~64–70°C) with gentle load breathing
                ic_pulse = np.float32(3.2 * math.sin(t * 1.4) + 1.1 * math.sin(t * 3.7))
                np.multiply(pcb["ic_mask"], ic_pulse, out=work)
                field += work
                # Mildly warm electrolytic capacitor near the IC
                cap_pulse = np.float32(1.4 * math.sin(t * 0.9 - 0.8))
                np.multiply(pcb["cap_mask"], cap_pulse, out=work)
                field += work
                # Switching TO-92 transistors pulsing gently out of phase
                for idx, (tm, base_dc) in enumerate(pcb["tr_masks"]):
                    amp = base_dc + np.float32(2.6 * math.sin(t * (1.6 + idx * 0.35) + idx * 1.2))
                    np.multiply(tm, amp, out=work)
                    field += work
            else:
                np.add(base, np.float32(28.0), out=field)
                field[int(h * 0.12):int(h * 0.88), int(w * 0.12):int(w * 0.88)] += np.float32(8.5)
                self._add_gauss(field, work, x1, y1, 48.0, w * 0.45, h * 0.48, w * 0.055, w * 0.055)
                self._add_gauss(field, work, x1, y1, 65.0 + 6.0 * math.sin(t * 2.0), w * 0.25, h * 0.30, w * 0.028, w * 0.028)
                self._add_gauss(field, work, x1, y1, 62.0 + 5.0 * math.cos(t * 2.3), w * 0.25, h * 0.44, w * 0.028, w * 0.028)
                trace_y = np.exp(-((y1 - np.float32(h * 0.68)) ** 2) / np.float32(2.0 * (h * 0.02) ** 2))
                trace_x = ((x1 > w * 0.22) & (x1 < w * 0.78)).astype(np.float32)
                np.multiply(trace_y, trace_x, out=work)
                work *= np.float32(22.0)
                field += work
        elif state.demo_scene == 2:
            r2 = ((x1 - np.float32(w * 0.5)) / np.float32(w * 0.28)) ** 2 + ((y1 - np.float32(h * 0.52)) / np.float32(h * 0.34)) ** 2
            np.copyto(field, np.where(r2 < 1.0, np.float32(260.0) * (np.float32(1.0) - np.float32(0.35) * r2), np.float32(34.0)))
            field += base
            self._add_gauss(field, work, x1, y1, 180.0 + 25.0 * math.sin(t * 1.4), w * 0.58, h * 0.46, w * 0.06, w * 0.06)
        else:
            bx = np.exp(-((x1 - np.float32(w * 0.5)) ** 2) / np.float32(2.0 * (w * 0.22) ** 2))
            ry1 = np.exp(-((y1 - np.float32(h * (0.3 + 0.1 * math.sin(t)))) ** 2) / np.float32(2.0 * (h * 0.05) ** 2))
            ry2 = np.exp(-((y1 - np.float32(h * 0.72)) ** 2) / np.float32(2.0 * (h * 0.04) ** 2))
            np.add(base, ambient, out=field)
            np.multiply(np.float32(85.0) + np.float32(95.0 + 15.0 * math.sin(t * 1.7)) * ry1 + np.float32(60.0) * ry2, bx, out=work)
            field += work

        eps = max(0.05, min(1.0, state.emissivity))
        if eps < 0.999:
            field -= np.float32(24.0)
            field /= np.float32(0.35 + 0.65 * eps)
            field += np.float32(24.0)

        defocus = abs(state.focus_pos - 50)
        if defocus >= 4:
            k = int(min(15, (defocus // 4) * 2 + 1))
            cv2.GaussianBlur(field, (k, k), 0, dst=field)

        if time.time() < state.nuc_flash_until:
            field.fill(float(np.median(field)))
            field += base * np.float32(0.1)

        if state.mirror:
            field = np.ascontiguousarray(np.fliplr(field))
        if state.flip:
            field = np.ascontiguousarray(np.flipud(field))

        return field.copy()


class CameraEngine:
    """Unified camera manager supporting both real AccuOpt SDK hardware and demo simulator."""

    def __init__(self, sdk_dir: str, palette_mgr: PaletteManager):
        self.sdk_dir = sdk_dir
        self.sdk = NativeSDKLoader(sdk_dir)
        self.palette_mgr = palette_mgr
        self.simulator = ThermalSimulator()
        self.cameras: Dict[int, CameraRuntimeState] = {}
        self._ls_buffers: Dict[int, np.ndarray] = {}
        self._hw_buffers: Dict[int, Tuple[int, int, Any, Any, np.ndarray, np.ndarray]] = {}
        self._last_heartbeat: Dict[int, float] = {}
        self._sdk_lock = self.sdk._lock
        self._state_lock = threading.RLock()

    def list_camera_ids(self) -> List[int]:
        with self._state_lock:
            return list(self.cameras.keys())

    def discover_hardware_cameras(self, system_ip: str) -> List[dict]:
        """Call AOCameraSDKWrapper.discoverCameras(system_ip)."""
        results: List[dict] = []
        if not self.sdk.ensure_loaded():
            return results
        try:
            with self.sdk.sdk_cwd():
                self.sdk.cam_wrapper.discoverCameras(system_ip)
                count = int(self.sdk.cam_wrapper.getDiscoveredCameraCount())
                if count > 0:
                    arr = self.sdk._System.Array.CreateInstance(
                        self.sdk.AOThermalData.AO_CAMERA_DETAILS, count
                    )
                    for i in range(count):
                        arr[i] = self.sdk.AOThermalData.AO_CAMERA_DETAILS()
                    self.sdk.cam_wrapper.getDiscoveredCameraList(arr)
                    for i in range(count):
                        d = arr[i]
                        results.append(
                            {
                                "ip": str(d.m_ipAddress or ""),
                                "serial": str(d.m_serialNumber or ""),
                                "model": str(d.m_cameraModel or "THERMCAM"),
                                "camType": int(d.m_cameraType),
                                "status": int(d.m_cameraStatus),
                                "systemIp": str(d.m_systemIP or system_ip),
                                "systemMac": str(d.m_systemMAC or ""),
                            }
                        )
        except Exception as exc:
            print(f"[SDK] discover_hardware_cameras notice: {exc}")
        return results

    def connect_hardware_camera(
        self,
        cam_id: int,
        cam_ip: str,
        system_ip: str,
        model: str = "THERMCAM 640",
        serial: str = "",
        cam_type: int = 8,
        settings: Optional[dict] = None,
    ) -> Tuple[bool, str]:
        if not self.sdk.ensure_loaded():
            return False, f"AccuOpt SDK unavailable: {self.sdk.error}"
        try:
            with self.sdk.sdk_cwd():
                # Signature: Int32 initializeCamera(String ipAddress, String serialNumber, Int32 cameraType)
                handle = int(self.sdk.cam_wrapper.initializeCamera(str(cam_ip), str(serial or ""), int(cam_type)))
                if handle < 0 or handle >= 20:
                    return False, f"initializeCamera failed for {cam_ip} SN={serial} (handle={handle})"
                if system_ip:
                    try:
                        self.sdk.cam_wrapper.setSystemIP(handle, str(system_ip))
                    except Exception:
                        pass
                started = bool(self.sdk.cam_wrapper.startCamera(handle))
                streaming = bool(self.sdk.cam_wrapper.startStreaming(handle)) if started else False
                if not started or not streaming:
                    try:
                        self.sdk.cam_wrapper.disconnectCamera(handle)
                    except Exception:
                        pass
                    return False, f"Camera {cam_ip} handle={handle} failed to start (start={started}, stream={streaming})"
                w = int(self.sdk.cam_wrapper.getCameraParameters(handle, int(CameraParams.IMAGE_WIDTH)))
                h = int(self.sdk.cam_wrapper.getCameraParameters(handle, int(CameraParams.IMAGE_HEIGHT)))
                if w <= 0 or h <= 0:
                    _, w, h = CAM_MODEL_RESOLUTIONS.get(cam_type, ("THERMCAM 640", 640, 480))

                state = CameraRuntimeState(
                    cam_id=cam_id,
                    sdk_handle=handle,
                    is_demo=False,
                    name=(settings or {}).get("CameraName", model),
                    model=model,
                    ip=cam_ip,
                    serial=serial,
                    system_ip=system_ip,
                    cam_type=cam_type,
                    width=w,
                    height=h,
                    is_streaming=True,
                )
                self._apply_settings_to_state(state, settings)
                self.apply_all_hardware_settings(state)
                with self._state_lock:
                    self.cameras[cam_id] = state
                return True, f"Connected to {model} ({cam_ip}) [{w}x{h}]"
        except Exception as exc:
            return False, f"Hardware connection error: {exc}"

    def connect_demo_camera(
        self,
        cam_id: int,
        name: str = "THERMCAM 640 (Demo)",
        model: str = "THERMCAM 640",
        ip: str = "192.168.1.115",
        serial: str = "2026-01-03-04-1115",
        width: int = 640,
        height: int = 480,
        scene: int = 0,
        settings: Optional[dict] = None,
    ) -> CameraRuntimeState:
        state = CameraRuntimeState(
            cam_id=cam_id,
            sdk_handle=-1,
            is_demo=True,
            name=(settings or {}).get("CameraName", name),
            model=model,
            ip=ip,
            serial=serial,
            width=width,
            height=height,
            line_scan_x=width // 2,
            line_scan_y=height // 2,
            demo_scene=scene,
            is_streaming=True,
        )
        self._apply_settings_to_state(state, settings)
        with self._state_lock:
            self.cameras[cam_id] = state
        return state

    def disconnect_camera(self, cam_id: int) -> None:
        with self._state_lock:
            state = self.cameras.pop(cam_id, None)
            self._ls_buffers.pop(cam_id, None)
            self._hw_buffers.pop(cam_id, None)
            self._last_heartbeat.pop(cam_id, None)
        if state and not state.is_demo and state.sdk_handle >= 0 and self.sdk.available:
            try:
                with self._sdk_lock:
                    self.sdk.cam_wrapper.stopStreaming(state.sdk_handle)
                    self.sdk.cam_wrapper.disconnectCamera(state.sdk_handle)
            except Exception:
                pass

    @staticmethod
    def _safe_int(val: Any, default: int) -> int:
        if val is None or val == "":
            return default
        if isinstance(val, str):
            s = val.strip().lower()
            if s in ("true", "yes"):
                return 1
            if s in ("false", "no"):
                return 0
        try:
            return int(float(val))
        except (TypeError, ValueError):
            return default

    @staticmethod
    def _safe_float(val: Any, default: float) -> float:
        if val is None or val == "":
            return default
        try:
            return float(val)
        except (TypeError, ValueError):
            return default

    @classmethod
    def _apply_settings_to_state(cls, state: CameraRuntimeState, settings: Optional[dict]) -> None:
        if not settings:
            return
        name = settings.get("CameraName")
        if name:
            state.name = str(name)
        state.temp_range_idx = max(0, cls._safe_int(settings.get("SelectedTempRange"), state.temp_range_idx))
        state.emissivity = max(0.05, min(1.0, cls._safe_float(settings.get("Emissivity"), state.emissivity)))
        state.temp_unit = cls._safe_int(settings.get("SelectedTempUnit"), state.temp_unit)
        state.auto_nuc = bool(cls._safe_int(settings.get("NUCEnabled"), 1))
        state.nuc_interval_min = max(1, cls._safe_int(settings.get("NUCInterval"), 10))
        state.palette_id = max(0, cls._safe_int(settings.get("SelectedPalette"), 0))
        state.invert_palette = bool(cls._safe_int(settings.get("InvertPallete"), 0))
        state.auto_span = bool(cls._safe_int(settings.get("AutoAdjust"), 1))
        state.span_min_c = cls._safe_float(settings.get("SpanMin"), 20.0)
        state.span_max_c = max(state.span_min_c + 1.0, cls._safe_float(settings.get("SpanMax"), 120.0))
        state.flip = bool(cls._safe_int(settings.get("ImageFlip"), 0))
        state.mirror = bool(cls._safe_int(settings.get("ImageMirror"), 0))
        state.fps = max(1, min(120, cls._safe_int(settings.get("CameraFPS"), 30)))
        state.show_status = bool(cls._safe_int(settings.get("ShowStatus"), 1))
        state.show_min_temp = bool(cls._safe_int(settings.get("ShowMinTemp"), 1))
        state.show_max_temp = bool(cls._safe_int(settings.get("ShowMaxTemp"), 1))
        state.show_vtemp = bool(cls._safe_int(settings.get("ShowVTemp"), 1))
        state.show_fps = bool(cls._safe_int(settings.get("ShowFPS"), 1))
        state.show_optical_focus = bool(cls._safe_int(settings.get("ShowOpticalFocus"), 1))
        state.show_digital_zoom = bool(cls._safe_int(settings.get("ShowDigitalZoom"), 1))
        state.show_fit_display = bool(cls._safe_int(settings.get("ShowFitToDisplay"), 1))
        state.show_mirror = bool(cls._safe_int(settings.get("ShowMirror"), 1))
        state.show_flip = bool(cls._safe_int(settings.get("ShowFlip"), 1))
        state.show_invert_palette = bool(cls._safe_int(settings.get("ShowInvertPalette"), 1))
        state.show_isotherm = bool(cls._safe_int(settings.get("ShowIsotherm"), 1))
        state.show_color_palette = bool(cls._safe_int(settings.get("ShowColorPalette"), 1))
        state.show_temp_unit = bool(cls._safe_int(settings.get("ShowTempUnit"), 1))
        state.show_thermal_scale = bool(cls._safe_int(settings.get("ShowThermalScale"), 1))

    def apply_all_hardware_settings(self, state: CameraRuntimeState) -> None:
        if state.is_demo or state.sdk_handle < 0 or not self.sdk.available:
            return
        h = state.sdk_handle
        try:
            with self._sdk_lock:
                self.sdk.cam_wrapper.setThermalPallete(h, int(state.palette_id))
                self.sdk.cam_wrapper.setPaletteInvert(h, int(state.palette_id), 1 if state.invert_palette else 0)
                self.sdk.cam_wrapper.setEmissivity(h, float(state.emissivity))
                self.sdk.cam_wrapper.setTemperatureRange(h, int(state.temp_range_idx))
                self.sdk.cam_wrapper.setTemperatureUnit(h, int(state.temp_unit))
                self.sdk.cam_wrapper.setMirrorImage(h, 1 if state.mirror else 0)
                self.sdk.cam_wrapper.setFlipImage(h, 1 if state.flip else 0)
                s_min = c_to_unit(state.span_min_c, state.temp_unit)
                s_max = c_to_unit(state.span_max_c, state.temp_unit)
                self.sdk.cam_wrapper.setAutoPaletting(
                    h,
                    bool(state.auto_span),
                    self.sdk._System.Single(s_min),
                    self.sdk._System.Single(s_max),
                )
                self._push_isotherms_locked(state)
        except Exception as exc:
            print(f"[SDK] apply_all_hardware_settings error: {exc}")

    def _push_isotherms_locked(self, state: CameraRuntimeState) -> None:
        if state.is_demo or state.sdk_handle < 0 or not self.sdk.available:
            return
        active_isos = [iso for iso in state.isotherms if iso.get("enabled", True)]
        if not active_isos:
            empty_arr = self.sdk._System.Array.CreateInstance(self.sdk.AOThermalData.AO_ISOTHERM_SETTINGS, 0)
            self.sdk.cam_wrapper.setIsotherms(state.sdk_handle, empty_arr, 0)
            return
        arr = self.sdk._System.Array.CreateInstance(
            self.sdk.AOThermalData.AO_ISOTHERM_SETTINGS, len(active_isos)
        )
        for i, iso in enumerate(active_isos):
            obj = self.sdk.AOThermalData.AO_ISOTHERM_SETTINGS()
            obj.condition = int(iso.get("condition", 0))
            obj.temperature1 = self.sdk._System.Single(c_to_unit(float(iso.get("temp1_c", 0.0)), state.temp_unit))
            obj.temperature2 = self.sdk._System.Single(c_to_unit(float(iso.get("temp2_c", 100.0)), state.temp_unit))
            r, g, b = iso.get("rgb", (0, 229, 255))
            obj.rColor = self.sdk._System.Byte(int(r))
            obj.gColor = self.sdk._System.Byte(int(g))
            obj.bColor = self.sdk._System.Byte(int(b))
            arr[i] = obj
        self.sdk.cam_wrapper.setIsotherms(state.sdk_handle, arr, len(active_isos))

    def set_palette(self, cam_id: int, palette_id: int) -> None:
        st = self.cameras.get(cam_id)
        if not st:
            return
        st.palette_id = max(0, int(palette_id))
        if not st.is_demo and self.sdk.available and st.sdk_handle >= 0:
            try:
                with self._sdk_lock:
                    self.sdk.cam_wrapper.setThermalPallete(st.sdk_handle, st.palette_id)
            except Exception as exc:
                print(f"[SDK] set_palette error: {exc}")

    def set_invert_palette(self, cam_id: int, invert: bool) -> None:
        st = self.cameras.get(cam_id)
        if not st:
            return
        st.invert_palette = bool(invert)
        if not st.is_demo and self.sdk.available and st.sdk_handle >= 0:
            try:
                with self._sdk_lock:
                    self.sdk.cam_wrapper.setPaletteInvert(st.sdk_handle, int(st.palette_id), 1 if st.invert_palette else 0)
            except Exception as exc:
                print(f"[SDK] set_invert_palette error: {exc}")

    def set_mirror(self, cam_id: int, mirror: bool) -> None:
        st = self.cameras.get(cam_id)
        if not st:
            return
        st.mirror = bool(mirror)
        if not st.is_demo and self.sdk.available and st.sdk_handle >= 0:
            try:
                with self._sdk_lock:
                    self.sdk.cam_wrapper.setMirrorImage(st.sdk_handle, 1 if st.mirror else 0)
            except Exception as exc:
                print(f"[SDK] set_mirror error: {exc}")

    def set_flip(self, cam_id: int, flip: bool) -> None:
        st = self.cameras.get(cam_id)
        if not st:
            return
        st.flip = bool(flip)
        if not st.is_demo and self.sdk.available and st.sdk_handle >= 0:
            try:
                with self._sdk_lock:
                    self.sdk.cam_wrapper.setFlipImage(st.sdk_handle, 1 if st.flip else 0)
            except Exception as exc:
                print(f"[SDK] set_flip error: {exc}")

    def set_emissivity(self, cam_id: int, emissivity: float) -> None:
        st = self.cameras.get(cam_id)
        if not st:
            return
        st.emissivity = max(0.05, min(1.0, float(emissivity)))
        if not st.is_demo and self.sdk.available and st.sdk_handle >= 0:
            try:
                with self._sdk_lock:
                    self.sdk.cam_wrapper.setEmissivity(st.sdk_handle, float(st.emissivity))
            except Exception as exc:
                print(f"[SDK] set_emissivity error: {exc}")

    def set_temp_range(self, cam_id: int, range_idx: int) -> None:
        st = self.cameras.get(cam_id)
        if not st:
            return
        st.temp_range_idx = max(0, int(range_idx))
        if not st.is_demo and self.sdk.available and st.sdk_handle >= 0:
            try:
                with self._sdk_lock:
                    self.sdk.cam_wrapper.setTemperatureRange(st.sdk_handle, int(st.temp_range_idx))
            except Exception as exc:
                print(f"[SDK] set_temp_range error: {exc}")

    def set_temp_unit(self, cam_id: int, unit: int) -> None:
        st = self.cameras.get(cam_id)
        if not st:
            return
        st.temp_unit = int(unit)
        if not st.is_demo and self.sdk.available and st.sdk_handle >= 0:
            try:
                with self._sdk_lock:
                    self.sdk.cam_wrapper.setTemperatureUnit(st.sdk_handle, st.temp_unit)
                    s_min = c_to_unit(st.span_min_c, st.temp_unit)
                    s_max = c_to_unit(st.span_max_c, st.temp_unit)
                    self.sdk.cam_wrapper.setAutoPaletting(
                        st.sdk_handle,
                        bool(st.auto_span),
                        self.sdk._System.Single(s_min),
                        self.sdk._System.Single(s_max),
                    )
                    self._push_isotherms_locked(st)
            except Exception as exc:
                print(f"[SDK] set_temp_unit error: {exc}")

    def set_span(self, cam_id: int, auto_span: bool, span_min_c: float, span_max_c: float) -> None:
        st = self.cameras.get(cam_id)
        if not st:
            return
        st.auto_span = bool(auto_span)
        st.span_min_c = float(span_min_c)
        st.span_max_c = max(float(span_min_c) + 1.0, float(span_max_c))
        if not st.is_demo and self.sdk.available and st.sdk_handle >= 0:
            s_min = c_to_unit(st.span_min_c, st.temp_unit)
            s_max = c_to_unit(st.span_max_c, st.temp_unit)
            try:
                with self._sdk_lock:
                    self.sdk.cam_wrapper.setAutoPaletting(
                        st.sdk_handle,
                        bool(st.auto_span),
                        self.sdk._System.Single(s_min),
                        self.sdk._System.Single(s_max),
                    )
            except Exception as exc:
                print(f"[SDK] set_span error: {exc}")

    def set_line_scan(
        self, cam_id: int, enabled: bool, row_y: int, direction: str = "Top", col_x: int = -1
    ) -> None:
        st = self.cameras.get(cam_id)
        if not st:
            return
        st.line_scan = bool(enabled)
        st.line_scan_y = int(max(0, min(st.height - 1, row_y)))
        if col_x >= 0:
            st.line_scan_x = int(max(0, min(st.width - 1, col_x)))
        if direction in ("Left", "Right", "Top", "Bottom"):
            st.line_scan_dir = direction
        if not enabled:
            self._ls_buffers.pop(cam_id, None)
        if not st.is_demo and self.sdk.available and st.sdk_handle >= 0:
            try:
                with self._sdk_lock:
                    if enabled:
                        self.sdk.cam_wrapper.enableLinescanning(st.sdk_handle)
                    else:
                        self.sdk.cam_wrapper.disableLinescanning(st.sdk_handle)
            except Exception as exc:
                print(f"[SDK] set_line_scan error: {exc}")

    def sync_isotherms(self, cam_id: int) -> None:
        st = self.cameras.get(cam_id)
        if st and not st.is_demo and self.sdk.available and st.sdk_handle >= 0:
            try:
                with self._sdk_lock:
                    self._push_isotherms_locked(st)
            except Exception as exc:
                print(f"[SDK] sync_isotherms error: {exc}")

    def set_enhancements(self, cam_id: int, contrast_boost: bool, sharpen: bool, denoise: bool) -> None:
        st = self.cameras.get(cam_id)
        if not st:
            return
        st.contrast_boost = bool(contrast_boost)
        st.sharpen_image = bool(sharpen)
        st.denoise_image = bool(denoise)

    def trigger_nuc(self, cam_id: int) -> None:
        state = self.cameras.get(cam_id)
        if not state:
            return
        state.last_nuc_time = time.time()
        if state.is_demo:
            state.nuc_flash_until = time.time() + 0.18
        elif self.sdk.available and state.sdk_handle >= 0:
            try:
                with self._sdk_lock:
                    self.sdk.cam_wrapper.operateShutter(state.sdk_handle)
            except Exception as exc:
                print(f"[SDK] trigger_nuc error: {exc}")

    def focus_in(self, cam_id: int) -> None:
        state = self.cameras.get(cam_id)
        if not state:
            return
        state.focus_pos = min(100, state.focus_pos + 3)
        if not state.is_demo and self.sdk.available and state.sdk_handle >= 0:
            try:
                with self._sdk_lock:
                    self.sdk.cam_wrapper.focusIN(state.sdk_handle)
            except Exception as exc:
                print(f"[SDK] focus_in error: {exc}")

    def focus_out(self, cam_id: int) -> None:
        state = self.cameras.get(cam_id)
        if not state:
            return
        state.focus_pos = max(0, state.focus_pos - 3)
        if not state.is_demo and self.sdk.available and state.sdk_handle >= 0:
            try:
                with self._sdk_lock:
                    self.sdk.cam_wrapper.focusOUT(state.sdk_handle)
            except Exception as exc:
                print(f"[SDK] focus_out error: {exc}")

    def _apply_line_scan(self, cam_id: int, state: CameraRuntimeState, temp_c: np.ndarray) -> np.ndarray:
        if not state.line_scan:
            return temp_c
        d = state.line_scan_dir
        strip = self._ls_buffers.get(cam_id)
        if d in ("Left", "Right"):
            col = int(np.clip(state.line_scan_x, 0, state.width - 1))
            if strip is None or strip.shape != temp_c.shape:
                strip = np.tile(temp_c[:, col : col + 1], (1, state.width))
            elif d == "Left":
                strip = np.roll(strip, -1, axis=1)
                strip[:, -1] = temp_c[:, col]
            else:
                strip = np.roll(strip, 1, axis=1)
                strip[:, 0] = temp_c[:, col]
        else:
            row = int(np.clip(state.line_scan_y, 0, state.height - 1))
            if strip is None or strip.shape != temp_c.shape:
                strip = np.tile(temp_c[row : row + 1, :], (state.height, 1))
            elif d == "Top":
                strip = np.roll(strip, -1, axis=0)
                strip[-1, :] = temp_c[row, :]
            else:
                strip = np.roll(strip, 1, axis=0)
                strip[0, :] = temp_c[row, :]
        self._ls_buffers[cam_id] = strip
        return strip.copy()

    def _get_hw_buffers(self, cam_id: int, w: int, h: int) -> Tuple[Any, Any, np.ndarray, np.ndarray]:
        cached = self._hw_buffers.get(cam_id)
        if cached is not None and cached[0] == w and cached[1] == h:
            return cached[2], cached[3], cached[4], cached[5]
        n_px = w * h
        t_arr = self.sdk._System.Array.CreateInstance(self.sdk._System.Single, n_px)
        c_arr = self.sdk._System.Array.CreateInstance(self.sdk._System.Byte, n_px * 3)
        temp_raw = np.empty(n_px, dtype=np.float32)
        color_bgr = np.empty(n_px * 3, dtype=np.uint8)
        self._hw_buffers[cam_id] = (w, h, t_arr, c_arr, temp_raw, color_bgr)
        return t_arr, c_arr, temp_raw, color_bgr

    def acquire_frame(self, cam_id: int) -> Optional[Tuple[np.ndarray, np.ndarray]]:
        """
        Returns (temp_c_float32[H, W], rgb_uint8[H, W, 3]) or None if unavailable.
        temp_c_float32 is always normalized to Celsius internally for consistent ROI/alarm math,
        while display converts to state.temp_unit.
        """
        with self._state_lock:
            state = self.cameras.get(cam_id)
        if not state or not state.is_streaming:
            return None

        t_acq0 = time.perf_counter()
        if state.is_demo:
            temp_c = self.simulator.generate_frame(state)
            if state.denoise_image:
                temp_c = cv2.GaussianBlur(temp_c, (3, 3), 0)
            display_temp = self._apply_line_scan(cam_id, state, temp_c)
            fmin = float(np.min(display_temp))
            fmax = float(np.max(display_temp))
            state.frame_min_c = fmin
            state.frame_max_c = fmax
            min_idx = int(np.argmin(display_temp))
            max_idx = int(np.argmax(display_temp))
            state.frame_min_pos = (min_idx % state.width, min_idx // state.width)
            state.frame_max_pos = (max_idx % state.width, max_idx // state.width)
            state.vtemp_c = 34.0 + 0.35 * math.sin(time.time() * 0.2)

            if state.auto_span:
                state.span_min_c = fmin
                state.span_max_c = max(fmax, fmin + 1.0)

            rgb = self.palette_mgr.colorize(
                display_temp,
                state.span_min_c,
                state.span_max_c,
                palette_id=state.palette_id,
                invert=state.invert_palette,
                isotherms=list(state.isotherms) if state.show_isotherm else None,
                contrast_boost=state.contrast_boost,
                sharpen=state.sharpen_image,
            )
            state.acquire_ms = round((time.perf_counter() - t_acq0) * 1000.0, 2)
            state.consecutive_failures = 0
            return display_temp, rgb

        # Real Hardware SDK Path
        if not self.sdk.available or state.sdk_handle < 0:
            return None
        try:
            w, h = state.width, state.height
            n_px = w * h
            t_arr, c_arr, temp_raw, color_bgr = self._get_hw_buffers(cam_id, w, h)
            now = time.time()
            with self._sdk_lock:
                with self._state_lock:
                    if cam_id not in self.cameras or state.sdk_handle < 0:
                        return None
                ok = bool(self.sdk.cam_wrapper.getCurrentFrame(state.sdk_handle, t_arr, c_arr))
                if not ok:
                    state.consecutive_failures += 1
                    if state.consecutive_failures >= 30:
                        state.disconnected_unexpectedly = True
                    return None
                state.consecutive_failures = 0
                state.disconnected_unexpectedly = False
                if (now - self._last_heartbeat.get(cam_id, 0.0)) >= 2.0:
                    self._last_heartbeat[cam_id] = now
                    state.vtemp_c = float(self.sdk.cam_wrapper.getCameraTemperature(state.sdk_handle))
                    self.sdk.cam_wrapper.sendHeartbeatCommand(state.sdk_handle)

                self.sdk._Marshal.Copy(t_arr, 0, self.sdk._System.IntPtr(int(temp_raw.ctypes.data)), n_px)
                self.sdk._Marshal.Copy(c_arr, 0, self.sdk._System.IntPtr(int(color_bgr.ctypes.data)), n_px * 3)

            temp_buf = temp_raw.reshape((h, w))
            if state.temp_unit == TempUnit.FAHRENHEIT:
                temp_c = ((temp_buf - 32.0) * (5.0 / 9.0)).astype(np.float32)
            elif state.temp_unit == TempUnit.KELVIN:
                temp_c = (temp_buf - 273.15).astype(np.float32)
            else:
                temp_c = temp_buf.copy()

            if state.denoise_image:
                temp_c = cv2.GaussianBlur(temp_c, (3, 3), 0)
            display_temp = self._apply_line_scan(cam_id, state, temp_c)
            fmin = float(np.min(display_temp))
            fmax = float(np.max(display_temp))
            state.frame_min_c = fmin
            state.frame_max_c = fmax
            min_idx = int(np.argmin(display_temp))
            max_idx = int(np.argmax(display_temp))
            state.frame_min_pos = (min_idx % w, min_idx // w)
            state.frame_max_pos = (max_idx % w, max_idx // w)
            if state.auto_span:
                state.span_min_c = fmin
                state.span_max_c = max(fmax, fmin + 1.0)

            active_isos = list(state.isotherms) if state.show_isotherm else None
            if state.line_scan or active_isos or state.contrast_boost or state.sharpen_image:
                rgb = self.palette_mgr.colorize(
                    display_temp,
                    state.span_min_c,
                    state.span_max_c,
                    palette_id=state.palette_id,
                    invert=state.invert_palette,
                    isotherms=active_isos,
                    contrast_boost=state.contrast_boost,
                    sharpen=state.sharpen_image,
                )
            else:
                rgb = np.ascontiguousarray(color_bgr.reshape((h, w, 3))[:, :, ::-1])
            state.acquire_ms = round((time.perf_counter() - t_acq0) * 1000.0, 2)
            return display_temp, rgb
        except Exception as exc:
            print(f"[SDK] acquire_frame error: {exc}")
            return None
