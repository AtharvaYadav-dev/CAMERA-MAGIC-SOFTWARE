import os
import sys
import math
import time
from typing import List, Dict, Any, Tuple
from urllib.parse import unquote

from PySide6.QtCore import QObject, Signal, Slot, Property, QTimer, QUrl
from PySide6.QtWidgets import QApplication

# Ensure project directory is in sys.path
_app_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _app_dir not in sys.path:
    sys.path.insert(0, _app_dir)

# Import main window without modifying it - proven, tested hardware logic
import main
from core.coordinate_mapper import galvo_to_mm
from core.connection.hardware import HardwareConnection
from core.connection.mock import MockConnection


class GalvoBridge(QObject):
    """
    QML Bridge connecting the declarative Qt Quick interface with the working,
    tested Galvo CNC system in main.py.
    100% of hardware controls, laser power, frequency, speeds, file parsing,
    and stepper motion delegate directly into self.mw (main.MainWindow).
    """

    # Signals
    connectionChanged = Signal(bool, bool, str)
    laserChanged = Signal()
    axisChanged = Signal()
    focusChanged = Signal()
    fileLoaded = Signal()
    previewReady = Signal()
    executionStateChanged = Signal()
    progressUpdated = Signal(float)
    statusMessageChanged = Signal(str)
    laserCursorMoved = Signal(float, float)
    parametersChanged = Signal()
    laserStateChanged = Signal(bool)
    redPointerChanged = Signal(bool)
    cardDetected = Signal(int, str)
    autoConnectDismissed = Signal()
    hardwareAlert = Signal(str, str)

    def __init__(self, parent=None):
        super().__init__(parent)

        # Instantiate working MainWindow (headless in memory, zero functions modified)
        self.mw = main.MainWindow()
        self.controller = self.mw.galvo_controller

        # State cache
        self._galvo_connected = bool(self.mw.galvo_controller.is_connected)
        self._laser_on = False
        self._laser_power = 20
        self._laser_freq = 50
        self._mark_speed = 1000.0
        self._jump_speed = 2000.0

        self._z_travel_step = 1.0
        self._obj_height = 0.0
        self._sample_height = 0.0
        self._base_focus_z = 20.0
        self._calculated_focus = 20.0

        self._file_path = ""
        self._file_name = "No file selected"
        self._design_width = 0.0
        self._design_height = 0.0
        self._stroke_count = 0
        self._preview_strokes: List[Dict[str, Any]] = []
        self._preview_bounds: Dict[str, float] = {
            "minX": -50.0, "maxX": 50.0, "minY": -50.0, "maxY": 50.0,
            "width": 100.0, "height": 100.0
        }

        self._is_red_light = False
        self._is_printing = False
        self._print_progress = 0.0
        self._status_message = "Ready"
        self._cursor_x = 0.0
        self._cursor_y = 0.0

        # Sync initial config & focus
        self._init_state_from_mw()
        self._hook_mw_callbacks()

        # Periodic timer for status & DRO updates
        self._poll_timer = QTimer(self)
        self._poll_timer.setInterval(200)
        self._poll_timer.timeout.connect(self._poll_hardware_state)
        self._poll_timer.start()

    def _init_state_from_mw(self):
        try:
            # Laser power & freq
            p = 20
            if hasattr(self.mw.ui, 'galvolaserpowerHorizontalSlider_2'):
                val = int(self.mw.ui.galvolaserpowerHorizontalSlider_2.value())
                if val > 0:
                    p = val
                else:
                    self.mw.ui.galvolaserpowerHorizontalSlider_2.setValue(20)
            self._laser_power = p

            if hasattr(self.mw, 'galvo_controller') and self.mw.galvo_controller:
                self.mw.galvo_controller.live_power = float(self._laser_power)
                if hasattr(self.mw.galvo_controller, 'connection') and self.mw.galvo_controller.connection:
                    self.mw.galvo_controller.connection.active_power = float(self._laser_power)

            if hasattr(self.mw.ui, 'galvolaserfreqHorizontalSlider'):
                self._laser_freq = int(self.mw.ui.galvolaserfreqHorizontalSlider.value())

            # Focus parameters from INI
            focus_str = self.mw.ch.getValues("focus", "galvo_z_focus")
            if focus_str:
                self._base_focus_z = float(focus_str)

            try:
                self._obj_height = float(self.mw.ui.galvoobjheightLineEdit.text() or 0.0)
            except Exception:
                self._obj_height = 0.0

            try:
                self._sample_height = float(self.mw.ui.pgmheightgalvoLineEdit.text() or 0.0)
            except Exception:
                self._sample_height = 0.0

            self._update_focus_calculation()

        except Exception as e:
            print(f"[GalvoBridge] Init state notice: {e}")

    def _hook_mw_callbacks(self):
        """Safely intercepts progress & finish notifications from MainWindow"""
        orig_progress = getattr(self.mw, 'on_galvo_execution_progress', None)

        def wrapped_progress(idx, total, x, y, ctype):
            if callable(orig_progress):
                orig_progress(idx, total, x, y, ctype)
            if total > 0:
                pct = ((idx + 1) / total) * 100.0
                self._print_progress = min(100.0, round(pct, 1))
                self.progressUpdated.emit(self._print_progress)

            # Update laser cursor coordinates for live QML canvas tracking
            field_size = getattr(self.mw.galvo_config, 'field_size', 100.0)
            if hasattr(self.mw.galvo_config, 'reverse_transform'):
                cx, cy = self.mw.galvo_config.reverse_transform(x, y)
            else:
                cx = galvo_to_mm(x, field_size)
                cy = -galvo_to_mm(y, field_size)
            self._cursor_x = float(cx)
            self._cursor_y = float(cy)
            self.laserCursorMoved.emit(self._cursor_x, self._cursor_y)

        self.mw.on_galvo_execution_progress = wrapped_progress

        orig_finished = getattr(self.mw, 'on_galvo_execution_finished', None)

        def wrapped_finished(success):
            if callable(orig_finished):
                orig_finished(success)
            self._is_printing = False
            self._status_message = "Marking Finished Successfully" if success else "Marking Stopped"
            self.executionStateChanged.emit()
            self.statusMessageChanged.emit(self._status_message)

        self.mw.on_galvo_execution_finished = wrapped_finished

    def _emit_connection_changed(self):
        self.connectionChanged.emit(self.isConnected, self.isDemo, self.cardStatus)

    def _poll_hardware_state(self):
        conn = bool(self.mw.galvo_controller.is_connected)
        if conn != self._galvo_connected:
            self._galvo_connected = conn
            self._emit_connection_changed()

        # Check red light framing preview state if active (never overwrite manual pointer)
        if getattr(self.mw, 'galvo_preview_active', False):
            if not self._is_red_light:
                self._is_red_light = True
                self.redPointerChanged.emit(True)
                self.executionStateChanged.emit()
                self.parametersChanged.emit()

        # Axis DRO position check
        self.axisChanged.emit()

    def _update_focus_calculation(self):
        self._calculated_focus = round(self._base_focus_z - self._obj_height + self._sample_height, 2)
        self.focusChanged.emit()

    # =========================================================================
    # Properties: Hardware Connection
    # =========================================================================
    @Property(bool, notify=connectionChanged)
    def galvoConnected(self) -> bool:
        return self._galvo_connected

    @Property(bool, notify=connectionChanged)
    def isConnected(self) -> bool:
        return self._galvo_connected

    @Property(bool, notify=connectionChanged)
    def isDemo(self) -> bool:
        ctrl = getattr(self.mw, 'galvo_controller', None)
        if not ctrl or not self._galvo_connected:
            return True
        return bool(getattr(ctrl, 'is_demo', False) or isinstance(getattr(ctrl, 'connection', None), MockConnection))

    @Property(str, notify=connectionChanged)
    def cardStatus(self) -> str:
        if not self._galvo_connected:
            return "Offline (Connect Galvo Card)"
        if self.isDemo:
            return "Simulation Mode (Mock Driver Active)"
        return "Connected (GT5Motion Hardware Active)"

    # =========================================================================
    # Properties: Laser Controls
    # =========================================================================
    @Property(bool, notify=laserChanged)
    def laserOn(self) -> bool:
        return self._laser_on

    @Property(bool, notify=laserStateChanged)
    def isLaserFiring(self) -> bool:
        return self._laser_on

    @Property(int, notify=laserChanged)
    def laserPower(self) -> int:
        return self._laser_power

    @Property(float, notify=parametersChanged)
    def power(self) -> float:
        return float(self._laser_power)

    @Property(int, notify=laserChanged)
    def laserFreq(self) -> int:
        return self._laser_freq

    @Property(float, notify=parametersChanged)
    def frequency(self) -> float:
        return float(self._laser_freq)

    @Property(float, notify=laserChanged)
    def markSpeed(self) -> float:
        return self._mark_speed

    @Property(float, notify=parametersChanged)
    def speed(self) -> float:
        return self._mark_speed

    @Property(float, notify=parametersChanged)
    def jumpSpeed(self) -> float:
        return self._jump_speed

    @Property(bool, notify=redPointerChanged)
    def redPointerOn(self) -> bool:
        return self._is_red_light

    # =========================================================================
    # Properties: Focus & Z Axis
    # =========================================================================
    @Property(float, notify=axisChanged)
    def zPos(self) -> float:
        try:
            return round(float(self.mw.stepper_controller.z_position), 2)
        except Exception:
            return 0.0

    @Property(float, notify=axisChanged)
    def zTravelStep(self) -> float:
        return self._z_travel_step

    @Property(float, notify=focusChanged)
    def baseFocusZ(self) -> float:
        return self._base_focus_z

    @Property(float, notify=focusChanged)
    def objHeight(self) -> float:
        return self._obj_height

    @Property(float, notify=focusChanged)
    def sampleHeight(self) -> float:
        return self._sample_height

    @Property(float, notify=focusChanged)
    def calculatedFocus(self) -> float:
        return self._calculated_focus

    # =========================================================================
    # Properties: File & Vector Preview
    # =========================================================================
    @Property(str, notify=fileLoaded)
    def filePath(self) -> str:
        return self._file_path

    @Property(str, notify=fileLoaded)
    def fileName(self) -> str:
        return self._file_name

    @Property(float, notify=previewReady)
    def designWidth(self) -> float:
        return self._design_width

    @Property(float, notify=previewReady)
    def designHeight(self) -> float:
        return self._design_height

    @Property(int, notify=previewReady)
    def strokeCount(self) -> int:
        return self._stroke_count

    @Property("QVariantList", notify=previewReady)
    def previewStrokes(self) -> list:
        return self._preview_strokes

    @Property("QVariantMap", notify=previewReady)
    def previewBounds(self) -> dict:
        return self._preview_bounds

    # =========================================================================
    # Properties: Execution & Progress
    # =========================================================================
    @Property(bool, notify=executionStateChanged)
    def isRedLightActive(self) -> bool:
        return self._is_red_light

    @Property(bool, notify=executionStateChanged)
    def isPrinting(self) -> bool:
        return self._is_printing

    @Property(float, notify=progressUpdated)
    def printProgress(self) -> float:
        return self._print_progress

    @Property(str, notify=statusMessageChanged)
    def statusMessage(self) -> str:
        return self._status_message

    @Property(float, notify=laserCursorMoved)
    def laserCursorX(self) -> float:
        return self._cursor_x

    @Property(float, notify=laserCursorMoved)
    def laserCursorY(self) -> float:
        return self._cursor_y

    # =========================================================================
    # Slots: Connection & Machine Controls
    # =========================================================================
    @Slot()
    def connectGalvo(self):
        self.connectHardware()

    @Slot()
    def connectHardware(self):
        try:
            self._status_message = "Connecting to Galvo hardware..."
            self.statusMessageChanged.emit(self._status_message)
            ok = self.mw.galvo_controller.connect()
            self._galvo_connected = bool(self.mw.galvo_controller.is_connected)
            if ok and not self.isDemo:
                self.mw.galvo_controller.galvo_home()
                self._status_message = "Physical hardware connected successfully."
            else:
                self._status_message = "Simulation Mode Active (Mock Galvo Engine)."
            self._emit_connection_changed()
            self.statusMessageChanged.emit(self._status_message)
        except Exception as e:
            self._status_message = f"Connect error: {e}"
            self.statusMessageChanged.emit(self._status_message)

    @Slot()
    def disconnectHardware(self):
        try:
            self.mw.galvo_controller.disconnect()
            self._galvo_connected = False
            self._emit_connection_changed()
            self._status_message = "Hardware disconnected."
            self.statusMessageChanged.emit(self._status_message)
        except Exception as e:
            self._status_message = f"Disconnect error: {e}"
            self.statusMessageChanged.emit(self._status_message)

    @Slot()
    def emergencyStop(self):
        self.turnLaserOff()
        self.turnRedPointerOff()
        self.abortPrint()

    @Slot()
    def startCardDetection(self):
        # If card is already connected to real hardware, do not prompt the user
        if self.isConnected and not self.isDemo:
            return

        # Background probe only when offline / demo mode
        try:
            hw = HardwareConnection()
            res, cards = hw.initialize()
            if hw.is_initialized and cards > 0:
                hw.close()
                self.cardDetected.emit(int(cards), "GoogolTech Galvo Controller (GT5Motion Active)")
        except Exception:
            pass

    @Slot()
    def rejectAutoConnect(self):
        self.autoConnectDismissed.emit()

    @Slot()
    def acceptAutoConnect(self):
        self.connectHardware()

    @Slot()
    def homeGalvo(self):
        try:
            self._status_message = "Homing Galvo mirrors..."
            self.statusMessageChanged.emit(self._status_message)
            ok = self.mw.galvo_controller.galvo_home()
            self._status_message = "Galvo Homed" if ok else "Galvo Homing Failed"
            self.statusMessageChanged.emit(self._status_message)
        except Exception as e:
            self._status_message = f"Homing error: {e}"
            self.statusMessageChanged.emit(self._status_message)

    # =========================================================================
    # Slots: Laser Control (Delegating directly into main.py & Hardware)
    # =========================================================================
    @Slot()
    def turnRedPointerOn(self):
        """Turns Guide Red Pointer ON (DO2 & DO3 to HIGH), ensuring Main CO2 Laser is quenched."""
        if not self.mw.galvo_controller.is_connected:
            self._status_message = "Hardware disconnected. Connect card first."
            self.statusMessageChanged.emit(self._status_message)
            return

        try:
            # If main laser is firing, turn it OFF first
            if self._laser_on:
                self.turnLaserOff()

            if hasattr(self.mw.galvo_controller, 'connection') and self.mw.galvo_controller.connection:
                conn = self.mw.galvo_controller.connection
                if hasattr(conn, 'reddot_on'):
                    conn.reddot_on()
                else:
                    if hasattr(conn, 'quench_laser_for_framing'):
                        conn.quench_laser_for_framing()
                    conn.set_io(1, 1)
                    conn.set_io(2, 1)
                    if hasattr(conn, 'send_buffer'):
                        conn.send_buffer()

            self._is_red_light = True
            self._status_message = "Red dot guide pointer turned ON"
            self.redPointerChanged.emit(True)
            self.parametersChanged.emit()
            self.executionStateChanged.emit()
            self.statusMessageChanged.emit(self._status_message)
        except Exception as e:
            self._status_message = f"Red pointer error: {e}"
            self.statusMessageChanged.emit(self._status_message)

    @Slot()
    def turnRedPointerOff(self):
        """Turns Guide Red Pointer OFF (DO2 & DO3 to LOW)."""
        try:
            if hasattr(self.mw.galvo_controller, 'connection') and self.mw.galvo_controller.connection:
                conn = self.mw.galvo_controller.connection
                if hasattr(conn, 'reddot_off'):
                    conn.reddot_off()
                else:
                    conn.set_io(1, 0)
                    conn.set_io(2, 0)
                    if hasattr(conn, 'send_buffer'):
                        conn.send_buffer()

            self._is_red_light = False
            self._status_message = "Red dot guide pointer turned OFF"
            self.redPointerChanged.emit(False)
            self.parametersChanged.emit()
            self.executionStateChanged.emit()
            self.statusMessageChanged.emit(self._status_message)
        except Exception as e:
            self._status_message = f"Red pointer error: {e}"
            self.statusMessageChanged.emit(self._status_message)

    @Slot()
    def turnLaserOn(self):
        """
        Turns Main CO2 Laser Emission ON for testing/diagnostics:
        - Shuts down red dot pointer (DO2/DO3 = 0).
        - Sets Pin 33 (PWM @ 20kHz) & Pin 35 (0-10V Analog) to steady set power.
        - Opens DO1 (Pin 19 / Bit 0 = 1).
        """
        if not self.mw.galvo_controller.is_connected:
            self._status_message = "Hardware disconnected. Connect card first."
            self.statusMessageChanged.emit(self._status_message)
            return

        try:
            if self._laser_power < 15:
                self.setLaserPower(20)

            # SAFETY INTERLOCK: Red dot diode (DO2/DO3) is explicitly turned OFF before main laser ignites
            self.turnRedPointerOff()

            # Set hardware PWM and Analog power
            conn = self.mw.galvo_controller.connection
            if conn:
                conn.active_power = float(self._laser_power)
                if hasattr(conn, 'set_laser_power'):
                    conn.set_laser_power(self._laser_power)
                elif hasattr(conn, 'set_analog_do_bit'):
                    conn.set_analog_do_bit(100.0, float(self._laser_power), 20000.0, 0)
                    conn.set_analog_do_bit(255.0, (float(self._laser_power) / 100.0) * 255.0, 50.0, 2)

                # Ignite DO1 (Main CO2 Laser Gate Bit 0)
                if hasattr(conn, 'laser_on'):
                    conn.laser_on()
                else:
                    conn.set_io(0, 1)
                    if hasattr(conn, 'send_buffer'):
                        conn.send_buffer()

            self._laser_on = True
            self._status_message = f"Main Laser Emission ON ({self._laser_power}% power)"
            self.laserChanged.emit()
            self.laserStateChanged.emit(True)
            self.parametersChanged.emit()
            self.statusMessageChanged.emit(self._status_message)
        except Exception as e:
            self._status_message = f"Laser ON error: {e}"
            self.statusMessageChanged.emit(self._status_message)

    @Slot()
    def turnLaserOff(self):
        """
        Turns Main CO2 Laser Emission OFF:
        - Closes DO1 (Pin 19 / Bit 0 = 0).
        - Quenches Pin 33 (PWM) & Pin 35 (Analog) to 0.0V.
        """
        try:
            conn = getattr(self.mw.galvo_controller, 'connection', None)
            if conn:
                if hasattr(conn, 'laser_off'):
                    conn.laser_off()
                else:
                    conn.set_io(0, 0)
                    if hasattr(conn, 'send_buffer'):
                        conn.send_buffer()

                if hasattr(conn, 'quench_laser_for_framing'):
                    conn.quench_laser_for_framing()
                elif hasattr(conn, 'set_analog_do_bit'):
                    conn.set_analog_do_bit(100.0, 0.0, 20000.0, 0)
                    conn.set_analog_do_bit(255.0, 0.0, 50.0, 2)

            self._laser_on = False
            self._status_message = "Main Laser Emission OFF"
            self.laserChanged.emit()
            self.laserStateChanged.emit(False)
            self.parametersChanged.emit()
            self.statusMessageChanged.emit(self._status_message)
        except Exception as e:
            self._status_message = f"Laser OFF error: {e}"
            self.statusMessageChanged.emit(self._status_message)

    @Slot()
    def toggleLaser(self):
        """Toggles Laser test fire ON/OFF"""
        if self._laser_on:
            self.turnLaserOff()
        else:
            self.turnLaserOn()

    @Slot()
    def toggleRedPointer(self):
        if self._is_red_light:
            self.turnRedPointerOff()
        else:
            self.turnRedPointerOn()

    @Slot(int)
    def setLaserPower(self, val: int):
        val = max(1, min(100, int(val)))
        if val != self._laser_power:
            self._laser_power = val
            if hasattr(self.mw.ui, 'galvolaserpowerHorizontalSlider_2'):
                slider = self.mw.ui.galvolaserpowerHorizontalSlider_2
                was_blocked = slider.blockSignals(True)
                try:
                    slider.setValue(val)
                finally:
                    slider.blockSignals(was_blocked)
            if hasattr(self.mw.ui, 'laserpowerLineEdit'):
                self.mw.ui.laserpowerLineEdit.setText(str(val))
            if hasattr(self.mw, 'galvo_controller') and self.mw.galvo_controller:
                self.mw.galvo_controller.live_power = float(val)
                if hasattr(self.mw.galvo_controller, 'connection') and self.mw.galvo_controller.connection:
                    self.mw.galvo_controller.connection.active_power = float(val)
            self.applyLaserSettings()
            self.laserChanged.emit()
            self.parametersChanged.emit()

    @Slot(float)
    def setPower(self, val: float):
        self.setLaserPower(int(round(val)))

    @Slot(int)
    def setLaserFreq(self, val: int):
        val = max(20, min(80, int(val)))
        if val != self._laser_freq:
            self._laser_freq = val
            if hasattr(self.mw.ui, 'galvolaserfreqHorizontalSlider'):
                slider = self.mw.ui.galvolaserfreqHorizontalSlider
                was_blocked = slider.blockSignals(True)
                try:
                    slider.setValue(val)
                finally:
                    slider.blockSignals(was_blocked)
            self.applyLaserSettings()
            self.laserChanged.emit()
            self.parametersChanged.emit()

    @Slot(float)
    def setFrequency(self, val: float):
        self.setLaserFreq(int(round(val)))

    @Slot()
    def applyLaserSettings(self):
        try:
            self.mw._apply_galvo_laser_settings()
        except Exception as e:
            print(f"[GalvoBridge] applyLaserSettings notice: {e}")

    @Slot(float)
    def setMarkSpeed(self, val: float):
        self._mark_speed = max(10.0, float(val))
        try:
            self.mw.wh.invokeMethod(self.mw.programgalvo_widgets.pgmmarkspeedgalvo, "set", str(int(round(self._mark_speed))))
        except Exception:
            pass
        self.laserChanged.emit()
        self.parametersChanged.emit()

    @Slot(float)
    def setSpeed(self, val: float):
        self.setMarkSpeed(val)

    @Slot(float)
    def setJumpSpeed(self, val: float):
        self._jump_speed = max(50.0, float(val))
        try:
            self.mw.wh.invokeMethod(self.mw.programgalvo_widgets.pgmjumpspeed, "set", str(int(round(self._jump_speed))))
        except Exception:
            pass
        self.laserChanged.emit()
        self.parametersChanged.emit()

    # =========================================================================
    # Slots: Axis & Focus Controls (Delegating directly into main.py stepper)
    # =========================================================================
    @Slot(float)
    def setZTravelStep(self, step: float):
        self._z_travel_step = float(step)
        self.axisChanged.emit()

    @Slot()
    def jogZPlus(self):
        try:
            cur = float(self.mw.stepper_controller.z_position)
            step = float(self._z_travel_step)
            if cur + step > 120.0:
                step = 120.0 - cur
                if step <= 0.0:
                    self._status_message = "Z-Axis max limit (120 mm) reached."
                    self.statusMessageChanged.emit(self._status_message)
                    return
            self.mw.stepper_controller.move_z_relative(step)
            self.axisChanged.emit()
            self._status_message = f"Jogged Z +{step:.2f}mm"
            self.statusMessageChanged.emit(self._status_message)
        except Exception as e:
            self._status_message = f"Z Jog error: {e}"
            self.statusMessageChanged.emit(self._status_message)

    @Slot()
    def jogZMinus(self):
        try:
            cur = float(self.mw.stepper_controller.z_position)
            step = float(self._z_travel_step)
            if cur - step < 0.0:
                step = cur
                if step <= 0.0:
                    self._status_message = "Z-Axis min limit (0 mm) reached."
                    self.statusMessageChanged.emit(self._status_message)
                    return
            self.mw.stepper_controller.move_z_relative(-step)
            self.axisChanged.emit()
            self._status_message = f"Jogged Z -{step:.2f}mm"
            self.statusMessageChanged.emit(self._status_message)
        except Exception as e:
            self._status_message = f"Z Jog error: {e}"
            self.statusMessageChanged.emit(self._status_message)

    @Slot()
    def homeZ(self):
        try:
            self._status_message = "Homing Z-Axis..."
            self.statusMessageChanged.emit(self._status_message)
            ok = self.mw.stepper_controller.home_z(app_instance=QApplication.instance())
            self._status_message = "Z-Axis Homed Successfully" if ok else "Z-Axis Homing Failed"
            self.axisChanged.emit()
            self.statusMessageChanged.emit(self._status_message)
        except Exception as e:
            self._status_message = f"Z Homing error: {e}"
            self.statusMessageChanged.emit(self._status_message)

    @Slot(float)
    def setObjHeight(self, val: float):
        self._obj_height = float(val)
        if hasattr(self.mw.ui, 'galvoobjheightLineEdit'):
            self.mw.ui.galvoobjheightLineEdit.setText(f"{self._obj_height:.2f}")
        self._update_focus_calculation()

    @Slot(float)
    def setSampleHeight(self, val: float):
        self._sample_height = float(val)
        if hasattr(self.mw.ui, 'pgmheightgalvoLineEdit'):
            self.mw.ui.pgmheightgalvoLineEdit.setText(f"{self._sample_height:.2f}")
        self._update_focus_calculation()

    @Slot()
    def saveCurrentZAsFocus(self):
        try:
            cur = float(self.mw.stepper_controller.z_position)
            self._base_focus_z = cur
            self.mw.ch.addParameter("focus", "galvo_z_focus", str(cur))
            if hasattr(self.mw, 'config_file_path'):
                self.mw.ch.updateFile(self.mw.config_file_path)
            self._update_focus_calculation()
            self._status_message = f"Base focus calibrated at Z = {cur:.2f} mm"
            self.statusMessageChanged.emit(self._status_message)
        except Exception as e:
            self._status_message = f"Focus save error: {e}"
            self.statusMessageChanged.emit(self._status_message)

    @Slot()
    def moveToFocus(self):
        try:
            target = float(self._calculated_focus)
            self._status_message = f"Moving Z to focus position ({target:.2f} mm)..."
            self.statusMessageChanged.emit(self._status_message)
            self.mw.stepper_controller.move_z_absolute(target)
            self.axisChanged.emit()
            self._status_message = f"Z reached focus ({target:.2f} mm)"
            self.statusMessageChanged.emit(self._status_message)
        except Exception as e:
            self._status_message = f"Move focus error: {e}"
            self.statusMessageChanged.emit(self._status_message)

    # =========================================================================
    # Slots: File Loading & Vector Toolpath Preview (Delegating directly to main.py)
    # =========================================================================
    @Slot(str)
    def loadFile(self, path: str):
        if not path:
            return

        u = QUrl(path)
        if u.isLocalFile():
            clean_path = u.toLocalFile()
        else:
            clean_path = path
            if clean_path.startswith("file:///"):
                clean_path = clean_path[8:]
            clean_path = unquote(clean_path)

        clean_path = os.path.normpath(clean_path)
        if not os.path.exists(clean_path):
            self._status_message = f"File does not exist: {clean_path}"
            self.statusMessageChanged.emit(self._status_message)
            return

        self._file_path = os.path.abspath(clean_path)
        self._file_name = os.path.basename(self._file_path)
        self._status_message = f"Loading {self._file_name}..."
        self.statusMessageChanged.emit(self._status_message)

        # Call tested, proven processing function in main.py
        self.mw.updatePreviewGalvo(self._file_path)
        self._extract_preview_strokes()

        self.fileLoaded.emit()
        self.previewReady.emit()
        self._status_message = f"Loaded {self._file_name} ({self._stroke_count} strokes, {self._design_width:.1f}x{self._design_height:.1f} mm)"
        self.statusMessageChanged.emit(self._status_message)

    @Slot()
    def refreshPreview(self):
        if self._file_path and os.path.exists(self._file_path):
            self.loadFile(self._file_path)

    def _extract_preview_strokes(self):
        """Converts motion planner send_queue into structured vector strokes for QML Canvas"""
        queue = getattr(self.mw.planner, 'send_queue', [])
        if not queue:
            queue = getattr(self.mw.planner, 'preview_queue', [])

        strokes: List[Dict[str, Any]] = []
        field_size = getattr(self.mw.galvo_config, 'field_size', 100.0)

        cur_pts = []
        cur_type = "mark"
        min_x, max_x = float('inf'), float('-inf')
        min_y, max_y = float('inf'), float('-inf')

        for cmd in queue:
            ctype = cmd.get('type')
            if ctype in ('jump', 'mark') and 'x' in cmd and 'y' in cmd:
                gx, gy = cmd['x'], cmd['y']
                if hasattr(self.mw.galvo_config, 'reverse_transform'):
                    px, py = self.mw.galvo_config.reverse_transform(gx, gy)
                else:
                    px = galvo_to_mm(gx, field_size)
                    py = -galvo_to_mm(gy, field_size)

                min_x = min(min_x, px); max_x = max(max_x, px)
                min_y = min(min_y, py); max_y = max(max_y, py)

                if ctype != cur_type:
                    if len(cur_pts) >= 2:
                        strokes.append({"type": cur_type, "points": cur_pts})
                    cur_pts = []
                    cur_type = ctype

                cur_pts.append({"x": float(round(px, 3)), "y": float(round(py, 3))})

        if len(cur_pts) >= 2:
            strokes.append({"type": cur_type, "points": cur_pts})

        self._preview_strokes = strokes
        self._stroke_count = len(strokes)

        if min_x != float('inf'):
            self._design_width = round(max_x - min_x, 2)
            self._design_height = round(max_y - min_y, 2)
            self._preview_bounds = {
                "minX": float(round(min_x, 2)),
                "maxX": float(round(max_x, 2)),
                "minY": float(round(min_y, 2)),
                "maxY": float(round(max_y, 2)),
                "width": float(self._design_width),
                "height": float(self._design_height)
            }
        else:
            self._design_width = 0.0
            self._design_height = 0.0
            self._preview_bounds = {
                "minX": -50.0, "maxX": 50.0, "minY": -50.0, "maxY": 50.0,
                "width": 100.0, "height": 100.0
            }

    # =========================================================================
    # Slots: Execution (Red Light, Print, Pause, Abort - Delegating directly to main.py)
    # =========================================================================
    @Slot()
    def toggleRedLight(self):
        """Toggles Red light boundary framing preview"""
        try:
            self.mw.printGalvoAction(self.mw.printgalvo_widgets.redlightpre)
            self._is_red_light = bool(getattr(self.mw, 'galvo_preview_active', False))
            self._status_message = "Red light framing ACTIVE" if self._is_red_light else "Red light framing stopped"
            self.executionStateChanged.emit()
            self.parametersChanged.emit()
            self.statusMessageChanged.emit(self._status_message)
        except Exception as e:
            self._status_message = f"Red light error: {e}"
            self.statusMessageChanged.emit(self._status_message)

    @Slot()
    def startPrint(self):
        """Starts Galvo laser marking job"""
        if not self._file_path or not self.mw.planner.send_queue:
            self._status_message = "Cannot print: Load a valid pattern file first."
            self.statusMessageChanged.emit(self._status_message)
            return

        if not self.mw.galvo_controller.is_connected:
            self._status_message = "Hardware disconnected. Connect card before printing."
            self.statusMessageChanged.emit(self._status_message)
            return

        try:
            # Sync laser power to main window and controller before printing
            pwr = self._laser_power if self._laser_power > 0 else 20
            self._laser_power = pwr
            if hasattr(self.mw.ui, 'galvolaserpowerHorizontalSlider_2'):
                self.mw.ui.galvolaserpowerHorizontalSlider_2.setValue(int(pwr))
            if hasattr(self.mw, 'galvo_controller') and self.mw.galvo_controller:
                self.mw.galvo_controller.live_power = float(pwr)
            self.applyLaserSettings()

            self._is_printing = True
            self._print_progress = 0.0
            self.executionStateChanged.emit()
            self.progressUpdated.emit(0.0)

            # Trigger standard proven print routine in main.py
            self.mw.printGalvoAction(self.mw.printgalvo_widgets.printrungalvo)
            self._status_message = "Laser marking in progress..."
            self.statusMessageChanged.emit(self._status_message)
        except Exception as e:
            self._is_printing = False
            self.executionStateChanged.emit()
            self._status_message = f"Print startup error: {e}"
            self.statusMessageChanged.emit(self._status_message)

    @Slot()
    def pausePrint(self):
        try:
            self.mw.printGalvoAction(self.mw.printgalvo_widgets.printpausegalvo)
            is_p = getattr(self.mw.galvo_controller, 'is_paused', False)
            self._status_message = "Job PAUSED" if is_p else "Job RESUMED"
            self.statusMessageChanged.emit(self._status_message)
        except Exception as e:
            print(f"[GalvoBridge] Pause error: {e}")

    @Slot()
    def abortPrint(self):
        """Immediately halts laser marking, stops mirrors, turns laser OFF"""
        try:
            self.mw.printGalvoAction(self.mw.printgalvo_widgets.printabortgalvo)
            self._is_printing = False
            self._is_red_light = False
            self._laser_on = False
            self._status_message = "EMERGENCY ABORT: Laser marking stopped."
            self.executionStateChanged.emit()
            self.laserChanged.emit()
            self.laserStateChanged.emit(False)
            self.parametersChanged.emit()
            self.statusMessageChanged.emit(self._status_message)
        except Exception as e:
            self._status_message = f"Abort error: {e}"
            self.statusMessageChanged.emit(self._status_message)
