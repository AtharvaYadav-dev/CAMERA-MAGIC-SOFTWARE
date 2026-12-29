"""Alarm evaluation engine supporting Above, Below, Delta, and Rate-of-Change with deferment and audio."""

from collections import deque
from datetime import datetime
import os
import time
from typing import Any, Callable, Deque, Dict, List, Optional, Tuple


class AlarmEngine:
    """Evaluates configured alarm rules against live Frame & ROI temperatures."""

    def __init__(self, db, audio_dir: str):
        self.db = db
        self.audio_dir = audio_dir
        self._trigger_since: Dict[int, float] = {}
        self._active_rules: Dict[int, str] = {}  # rule_id -> "Warning"|"Critical"
        self._active_rois: Dict[Tuple[int, int], str] = {}  # (cam_id, roi_id) -> severity
        self._roc_history: Dict[Tuple[int, int, int, str], Deque[Tuple[float, float]]] = {}
        self._last_log_time: Dict[int, float] = {}
        self._muted = False
        self._audio_active = False
        self._playing_loop_wav = ""
        self._last_beep = 0.0
        self._custom_warn_wav = ""
        self._custom_crit_wav = ""

    def set_audio_paths(self, warn_path: str = "", crit_path: str = "") -> None:
        self._custom_warn_wav = (warn_path or "").strip()
        self._custom_crit_wav = (crit_path or "").strip()

    def set_muted(self, muted: bool) -> None:
        self._muted = bool(muted)
        if self._muted:
            self._stop_audio()

    def _resolve_wav(self, severity: str) -> str:
        if severity == "Critical":
            if self._custom_crit_wav and os.path.exists(self._custom_crit_wav):
                return self._custom_crit_wav
            return os.path.join(self.audio_dir, "audio2.wav")
        if self._custom_warn_wav and os.path.exists(self._custom_warn_wav):
            return self._custom_warn_wav
        return os.path.join(self.audio_dir, "audio1.wav")

    def _play_audio(self, severity: str, continuous: bool) -> None:
        if self._muted:
            return
        wav_path = self._resolve_wav(severity)
        if not os.path.exists(wav_path):
            return
        now = time.time()
        try:
            import winsound
            if continuous:
                if self._audio_active and self._playing_loop_wav == wav_path:
                    return
                winsound.PlaySound(wav_path, winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_LOOP)
                self._audio_active = True
                self._playing_loop_wav = wav_path
            else:
                if (now - self._last_beep) < 2.0:
                    return
                self._last_beep = now
                self._audio_active = False
                self._playing_loop_wav = ""
                winsound.PlaySound(wav_path, winsound.SND_FILENAME | winsound.SND_ASYNC)
        except Exception:
            pass

    def _stop_audio(self) -> None:
        if not self._audio_active and not self._muted:
            return
        self._audio_active = False
        self._playing_loop_wav = ""
        try:
            import winsound
            winsound.PlaySound(None, winsound.SND_PURGE)
        except Exception:
            pass

    @staticmethod
    def _extract_value_c(
        cam_id: int,
        roi_id: int,
        source: str,
        frame_stats: Dict[int, Dict[str, float]],
        roi_stats: Dict[Tuple[int, int], Dict[str, Any]],
    ) -> Optional[float]:
        if roi_id == 0:
            fs = frame_stats.get(cam_id)
            if not fs:
                return None
            s = source.lower()
            if "min" in s:
                return fs.get("min_c")
            if "vtemp" in s:
                return fs.get("vtemp_c")
            if "avg" in s:
                return (fs.get("min_c", 0.0) + fs.get("max_c", 0.0)) * 0.5
            return fs.get("max_c")
        rs = roi_stats.get((cam_id, roi_id))
        if not rs:
            return None
        s = source.lower()
        if "min" in s:
            return rs.get("min_c")
        if "avg" in s:
            return rs.get("avg_c")
        return rs.get("max_c")

    def evaluate(
        self,
        rules: List[Dict[str, Any]],
        frame_stats: Dict[int, Dict[str, float]],
        roi_stats: Dict[Tuple[int, int], Dict[str, Any]],
        cam_names: Dict[int, str],
        on_alarm_triggered: Optional[Callable[[Dict[str, Any]], None]] = None,
    ) -> Tuple[Dict[Tuple[int, int], str], List[Dict[str, Any]]]:
        now = time.time()
        active_rule_ids = {int(r["ID"]) for r in rules}
        for stale_id in list(self._trigger_since.keys()):
            if stale_id not in active_rule_ids:
                self._trigger_since.pop(stale_id, None)
                self._active_rules.pop(stale_id, None)
                self._last_log_time.pop(stale_id, None)
        for k in list(self._roc_history.keys()):
            if k[0] not in active_rule_ids:
                self._roc_history.pop(k, None)

        new_active_rois: Dict[Tuple[int, int], str] = {}
        active_alerts: List[Dict[str, Any]] = []
        any_continuous_audio = False
        max_cont_sev = "Warning"

        for rule in rules:
            rid = int(rule["ID"])
            cam_id = int(rule["CameraID"])
            roi_id = int(rule["ROIID"])
            kind = str(rule["RuleKind"])
            src = str(rule["TempSource"])
            thresh = float(rule["Threshold"])
            crit = float(rule["CriticalThreshold"])
            defer = float(rule.get("DefermentSec", 0) or 0)

            val_c = self._extract_value_c(cam_id, roi_id, src, frame_stats, roi_stats)
            if val_c is None:
                continue

            measured_metric = val_c
            breached_sev: Optional[str] = None

            if kind == "Above":
                if val_c >= crit:
                    breached_sev = "Critical"
                elif val_c >= thresh:
                    breached_sev = "Warning"
            elif kind == "Below":
                if crit <= thresh:
                    if val_c <= crit:
                        breached_sev = "Critical"
                    elif val_c <= thresh:
                        breached_sev = "Warning"
                elif val_c <= thresh:
                    breached_sev = "Warning"
            elif kind == "Delta":
                raw_ref_cam = rule.get("RefCameraID")
                ref_cam_id = cam_id if (raw_ref_cam is None or int(raw_ref_cam) <= 0) else int(raw_ref_cam)
                ref_c = self._extract_value_c(
                    ref_cam_id,
                    int(rule.get("RefROIID") or 0),
                    src,
                    frame_stats,
                    roi_stats,
                )
                if ref_c is not None:
                    measured_metric = abs(val_c - ref_c)
                    if measured_metric >= crit:
                        breached_sev = "Critical"
                    elif measured_metric >= thresh:
                        breached_sev = "Warning"
            elif kind == "RateOfChange":
                interval = max(1, int(rule.get("IntervalSec", 60) or 60))
                key = (rid, cam_id, roi_id, src)
                hist = self._roc_history.setdefault(key, deque(maxlen=3600))
                hist.append((now, val_c))
                while len(hist) > 2 and (now - hist[1][0]) >= interval:
                    hist.popleft()
                if len(hist) >= 2 and (now - hist[0][0]) >= min(float(interval), max(1.0, interval * 0.5)):
                    measured_metric = abs(val_c - hist[0][1])
                    if measured_metric >= crit:
                        breached_sev = "Critical"
                    elif measured_metric >= thresh:
                        breached_sev = "Warning"

            if breached_sev is None:
                self._trigger_since.pop(rid, None)
                self._active_rules.pop(rid, None)
                continue

            since = self._trigger_since.setdefault(rid, now)
            if (now - since) < defer:
                continue

            prev_sev = self._active_rules.get(rid)
            self._active_rules[rid] = breached_sev
            roi_key = (cam_id, roi_id)
            if new_active_rois.get(roi_key) != "Critical":
                new_active_rois[roi_key] = breached_sev

            audio_mode = str(rule.get("AudioMode", "Once"))
            if audio_mode == "Continuous":
                any_continuous_audio = True
                if breached_sev == "Critical":
                    max_cont_sev = "Critical"
                self._play_audio(max_cont_sev, continuous=True)
            elif audio_mode == "Once" and prev_sev != breached_sev:
                self._play_audio(breached_sev, continuous=False)

            event = {
                "ruleId": rid,
                "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "cameraId": cam_id,
                "cameraName": cam_names.get(cam_id, f"Camera{cam_id}"),
                "roiId": roi_id,
                "roiName": str(rule.get("ROIName", "Frame")),
                "ruleType": kind,
                "condition": f"{src} {kind} {thresh:.1f} (Crit {crit:.1f})",
                "measuredTemp": round(measured_metric, 2),
                "thresholdTemp": crit if breached_sev == "Critical" else thresh,
                "severity": breached_sev,
                "captureSnapshot": bool(rule.get("CaptureSnapshot", 0)),
                "recordVideo": bool(rule.get("RecordVideo", 0)),
                "visualAlert": bool(rule.get("VisualAlert", 1)),
                "emailAlert": bool(rule.get("EmailAlert", 0)),
                "smsAlert": bool(rule.get("SmsAlert", 0)),
                "transitioned": prev_sev != breached_sev,
            }
            active_alerts.append(event)

            # Log to DB on state transition or every 30s while active
            last_log = self._last_log_time.get(rid, 0.0)
            if prev_sev != breached_sev or (now - last_log) >= 30.0:
                self._last_log_time[rid] = now
                self.db.log_alarm_event(event)
                if on_alarm_triggered:
                    on_alarm_triggered(event)

        if not any_continuous_audio and self._audio_active:
            self._stop_audio()
        self._active_rois = new_active_rois
        return new_active_rois, active_alerts
