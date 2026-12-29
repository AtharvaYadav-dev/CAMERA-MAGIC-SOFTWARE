import ctypes
from ctypes import c_int32, POINTER, byref, c_int, c_double, c_short, c_ushort, c_uint32
import os
import numpy as np
from .base import BaseConnection
from ..calibration import GalvoCalibration

DLL_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "gt5motion_GT.dll")

class HardwareConnection(BaseConnection):
    """
    Physical connection interface for Galvo_Studio.
    Uses ctypes to communicate directly with gt5motion_GT.dll.
    """
    def __init__(self):
        super().__init__()
        self.is_initialized = False
        self.dll = None
        # Load our Python calibration module (to bypass GoogolTech 2D comp limitations)
        self.calibration = GalvoCalibration(os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "calibration", "newest100mm.cor"))
        self.enable_calibration = False # Bypass calibration by default
        self.active_power = 20.0
        self.laser_pwm_freq = 20000.0  # PWM carrier frequency for Pin 33 (Hz)
        self.is_laser_firing = False
        self._last_pin33_duty = None
        self._last_pin35_dac = None
        self._tickle_power_pct = 1.5  # Sub-threshold RF pre-ionization tickle while DO1=0 during jumps
        self._buffer_ready_expected = 0  # Auto-detected at idle in ensure_galvo_ready()

    def initialize(self):
        try:
            self.dll = ctypes.WinDLL(DLL_PATH)
            self._setup_signatures()
            
            if hasattr(self.dll, 'GT_PROSYS_U3_SetPass'):
                self.dll.GT_PROSYS_U3_SetPass(12242)
                
            cards = c_int32(0)
            res = self.dll.GT_PROSYS_U3_Initialize(byref(cards))
            
            if cards.value == 0:
                print("Warning: Hardware mode is ON, but no Galvo cards were found. Initialization failed.")
                self.is_initialized = False
                return -1, 0
            else:
                if hasattr(self.dll, 'GT_PROSYS_U3_XY_Data') and hasattr(self.dll, 'GT_PROSYS_U3_Run_Galvo'):
                    import time
                    time.sleep(1.0)
                    self.dll.GT_PROSYS_U3_XY_Data(0, 0)
                    self.dll.GT_PROSYS_U3_XY_Data(1, 0)
                    self.dll.GT_PROSYS_U3_Run_Galvo(1)
                
                # Disable Z-axis hard limit (axis 2) as requested
                if hasattr(self.dll, 'GT_PROSYS_U3_disable_hard_limit'):
                    self.dll.GT_PROSYS_U3_disable_hard_limit(c_short(2))

                # Reset Axis to clear any alarms
                if hasattr(self.dll, 'GT_PROSYS_U3_ResetAxis'):
                    self.dll.GT_PROSYS_U3_ResetAxis(c_short(2))

                # Ensure Pulse Output Mode is correct (0 = Pulse/Dir)
                if hasattr(self.dll, 'GT_PROSYS_U3_set_pulse_out_mode'):
                    self.dll.GT_PROSYS_U3_set_pulse_out_mode(c_short(2), c_short(0))
                    
                self.is_initialized = True

                # Pre-arm Pin 35 Analog DAC at active_power (keeping the slow 50 Hz DAC warm
                # without repeating set_analog_do_bit mid-job), while holding Pin 33 RF PWM at 0%
                # excitation (100.0% duty) and Gate DO1 = 0 so no beam leaks while idle or jumping.
                self._last_pin33_duty = None
                self._last_pin35_dac = None
                self._set_pin33_pwm(0.0, force=True)
                self._set_pin35_analog(self.active_power, force=True)
                self.send_buffer()

                # Force laser gate (DO1) and red dot (DO2/DO3) strictly OFF — beam extinguished
                self.set_io(0, 0)
                self.reddot_off()

                return res, cards.value
                
        except Exception as e:
            print(f"Error loading DLL: {e}")
            self.is_initialized = False
            return -1, 0

    def _setup_signatures(self):
        if not self.dll: return
        
        # GT_PROSYS_U3_Initialize
        self.dll.GT_PROSYS_U3_Initialize.argtypes = [POINTER(c_int32)]
        self.dll.GT_PROSYS_U3_Initialize.restype = c_int32
        
        # Close
        if hasattr(self.dll, 'GT_PROSYS_U3_Close'):
            self.dll.GT_PROSYS_U3_Close.argtypes = []
            self.dll.GT_PROSYS_U3_Close.restype = c_int32

        # GT_PROSYS_U3_galvo_move_XY
        if hasattr(self.dll, 'GT_PROSYS_U3_galvo_move_XY'):
            self.dll.GT_PROSYS_U3_galvo_move_XY.argtypes = [c_int32, c_int32, c_int32, c_double, c_double, c_double]
            self.dll.GT_PROSYS_U3_galvo_move_XY.restype = None

        # GT_PROSYS_U3_axis_move (For Stepper/Z-Axis)
        if hasattr(self.dll, 'GT_PROSYS_U3_axis_move'):
            self.dll.GT_PROSYS_U3_axis_move.argtypes = [c_short, c_short, POINTER(c_short), POINTER(c_double), c_double, c_double, c_double]
            self.dll.GT_PROSYS_U3_axis_move.restype = c_short

        # GT_PROSYS_U3_send_buffer
        if hasattr(self.dll, 'GT_PROSYS_U3_send_buffer'):
            self.dll.GT_PROSYS_U3_send_buffer.argtypes = []
            self.dll.GT_PROSYS_U3_send_buffer.restype = None

        # GT_PROSYS_U3_set_do_bit
        if hasattr(self.dll, 'GT_PROSYS_U3_set_do_bit'):
            self.dll.GT_PROSYS_U3_set_do_bit.argtypes = [c_short, c_short]
            self.dll.GT_PROSYS_U3_set_do_bit.restype = None

        if hasattr(self.dll, 'GT_PROSYS_U3_get_di_bit'):
            self.dll.GT_PROSYS_U3_get_di_bit.argtypes = [c_short]
            self.dll.GT_PROSYS_U3_get_di_bit.restype = c_short

        if hasattr(self.dll, 'GT_PROSYS_U3_SetPass'):
            self.dll.GT_PROSYS_U3_SetPass.argtypes = [c_int32]
            self.dll.GT_PROSYS_U3_SetPass.restype = c_int32

        if hasattr(self.dll, 'GT_PROSYS_U3_XY_Data'):
            self.dll.GT_PROSYS_U3_XY_Data.argtypes = [c_short, c_uint32]
            self.dll.GT_PROSYS_U3_XY_Data.restype = c_short

        if hasattr(self.dll, 'GT_PROSYS_U3_Run_Galvo'):
            self.dll.GT_PROSYS_U3_Run_Galvo.argtypes = [c_short]
            self.dll.GT_PROSYS_U3_Run_Galvo.restype = c_short

        if hasattr(self.dll, 'GT_PROSYS_U3_galvo_run_status'):
            self.dll.GT_PROSYS_U3_galvo_run_status.argtypes = []
            self.dll.GT_PROSYS_U3_galvo_run_status.restype = c_short
            
        if hasattr(self.dll, 'GT_PROSYS_U3_set_continous_mode_on'):
            self.dll.GT_PROSYS_U3_set_continous_mode_on.argtypes = []
            self.dll.GT_PROSYS_U3_set_continous_mode_on.restype = None
            
        if hasattr(self.dll, 'GT_PROSYS_U3_set_continous_mode_off'):
            self.dll.GT_PROSYS_U3_set_continous_mode_off.argtypes = []
            self.dll.GT_PROSYS_U3_set_continous_mode_off.restype = None
            
        if hasattr(self.dll, 'GT_PROSYS_U3_buffer_ready'):
            self.dll.GT_PROSYS_U3_buffer_ready.argtypes = []
            self.dll.GT_PROSYS_U3_buffer_ready.restype = c_short

        if hasattr(self.dll, 'GT_PROSYS_U3_buf_abort'):
            self.dll.GT_PROSYS_U3_buf_abort.argtypes = []
            self.dll.GT_PROSYS_U3_buf_abort.restype = None

        if hasattr(self.dll, 'GT_PROSYS_U3_galvo_stop'):
            self.dll.GT_PROSYS_U3_galvo_stop.argtypes = []
            self.dll.GT_PROSYS_U3_galvo_stop.restype = None

        if hasattr(self.dll, 'GT_PROSYS_U3_get_home_status'):
            self.dll.GT_PROSYS_U3_get_home_status.argtypes = [c_int32]
            self.dll.GT_PROSYS_U3_get_home_status.restype = c_int32

        if hasattr(self.dll, 'GT_PROSYS_U3_disable_hard_limit'):
            self.dll.GT_PROSYS_U3_disable_hard_limit.argtypes = [c_short]
            self.dll.GT_PROSYS_U3_disable_hard_limit.restype = c_short

        if hasattr(self.dll, 'GT_PROSYS_U3_set_pulse_out_mode'):
            self.dll.GT_PROSYS_U3_set_pulse_out_mode.argtypes = [c_short, c_short]
            self.dll.GT_PROSYS_U3_set_pulse_out_mode.restype = c_short

        if hasattr(self.dll, 'GT_PROSYS_U3_ResetAxis'):
            self.dll.GT_PROSYS_U3_ResetAxis.argtypes = [c_short]
            self.dll.GT_PROSYS_U3_ResetAxis.restype = c_short

        if hasattr(self.dll, 'GT_PROSYS_U3_get_command'):
            self.dll.GT_PROSYS_U3_get_command.argtypes = [c_int32, POINTER(c_int32)]
            self.dll.GT_PROSYS_U3_get_command.restype = c_int32
            
        if hasattr(self.dll, 'GT_PROSYS_U3_set_command'):
            self.dll.GT_PROSYS_U3_set_command.argtypes = [c_int32, c_int32]
            self.dll.GT_PROSYS_U3_set_command.restype = c_int32
            
        if hasattr(self.dll, 'GT_PROSYS_U3_set_analog_do_bit'):
            self.dll.GT_PROSYS_U3_set_analog_do_bit.argtypes = [c_double, c_double, c_double, c_short]
            self.dll.GT_PROSYS_U3_set_analog_do_bit.restype = None

        if hasattr(self.dll, 'IsConnected'):
            self.dll.IsConnected.argtypes = []
            self.dll.IsConnected.restype = c_short

    def close(self):
        try:
            self.laser_off()
            self.reddot_off()
        except Exception:
            pass
        if self.dll and hasattr(self.dll, 'GT_PROSYS_U3_Close'):
            self.dll.GT_PROSYS_U3_Close()
        self.is_initialized = False

    def clamp_laser_freq(self, requested_freq):
        # Legacy stub - frequency parameter is removed for CO2 laser
        return 20.0

    def set_laser_power(self, power_percent: float):
        """
        Sets CO2 Laser Power (0-100%) on Pin 33 PWM and Pin 35 Analog DAC (cached so
        redundant calls don't reset hardware timers). Gate DO1 controls on/off firing.
        """
        clamped = max(0.0, min(100.0, float(power_percent)))
        self.active_power = clamped
        print(f"HARDWARE COMMAND: set_laser_power({clamped:.1f}%) -> active_power={clamped:.1f}%")
        if clamped <= 0.0:
            self._set_pin33_pwm(0.0)
            self._set_pin35_analog(0.0)
        else:
            # Keep Pin 33 PWM at 0% excitation whenever gate DO1 is closed so no idle/jump beam leaks;
            # keep Pin 35 slow Analog pre-armed so laser_on fires cleanly without cold-start lag.
            self._set_pin33_pwm(clamped if self.is_laser_firing else 0.0)
            self._set_pin35_analog(clamped)
        self.send_buffer()

    def quench_laser_for_framing(self):
        """
        While Red Framing is Active:
        - Main CO2 Laser Gate DO1 (Pin 19 / Bit 0) is locked LOW (0).
        - Pin 33 (PWM) and Pin 35 (Analog) are pulled strictly to 0.0V (quenched).
        """
        print("HARDWARE SAFETY: quench_laser_for_framing() -> Locking DO1 LOW, Pin 33 & Pin 35 to 0.0V")
        if self.dll and hasattr(self.dll, 'GT_PROSYS_U3_set_do_bit'):
            self.dll.GT_PROSYS_U3_set_do_bit(c_short(0), c_short(0)) # DO1 locked LOW
        if self.dll and hasattr(self.dll, 'GT_PROSYS_U3_set_analog_do_bit'):
            # Pin 33 (PWM bit 0) strictly 0.0V (0% duty)
            self.dll.GT_PROSYS_U3_set_analog_do_bit(c_double(100.0), c_double(0.0), c_double(20000.0), c_short(0))
            # Pin 35 (Analog bit 2) strictly 0.0V
            self.dll.GT_PROSYS_U3_set_analog_do_bit(c_double(255.0), c_double(0.0), c_double(50.0), c_short(2))
        self._last_pin33_duty = None
        self._last_pin35_dac = None
        self.send_buffer()

    def set_analog_do_bit(self, max_val, crt_val, freq_val, bit):
        print(f"HARDWARE COMMAND: set_analog_do_bit() called. max_val={max_val}, crt_val={crt_val}, freq_val={freq_val}, bit={bit}")
        if self.dll and hasattr(self.dll, 'GT_PROSYS_U3_set_analog_do_bit'):
            self.dll.GT_PROSYS_U3_set_analog_do_bit(c_double(max_val), c_double(crt_val), c_double(freq_val), c_short(bit))
            self.send_buffer()

    def galvo_move_xy(self, x, y, speed=None):
        speed_val = int(speed) if speed else 1000
        
        if self.enable_calibration:
            cx, cy = self.calibration.apply(float(x), float(y))
        else:
            cx, cy = float(x), float(y)
            
        if self.dll and hasattr(self.dll, 'GT_PROSYS_U3_galvo_move_XY'):
            self.dll.GT_PROSYS_U3_galvo_move_XY(int(cx), int(cy), speed_val, 0.0, 0.0, 0.0)

    def is_physically_connected(self):
        if self.dll and hasattr(self.dll, 'IsConnected'):
            return self.dll.IsConnected() != 0
        return True

    def wait_for_motion(self, timeout=60.0):
        if self.dll and hasattr(self.dll, 'GT_PROSYS_U3_galvo_run_status'):
            import time
            time.sleep(0.005)  # Essential 5ms USB register latch delay before checking status
            t_start = time.time()
            while self.dll.GT_PROSYS_U3_galvo_run_status() == 1:
                if hasattr(self.dll, 'IsConnected') and self.dll.IsConnected() == 0:
                    raise ConnectionError("Galvo hardware disconnected during motion")
                if (time.time() - t_start) > timeout:
                    print("[HardwareConnection] Warning: wait_for_motion timed out!")
                    break
                time.sleep(0.001)

    def axis_move(self, axis, position, speed, is_relative=False):
        if self.dll and hasattr(self.dll, 'GT_PROSYS_U3_axis_move'):
            axis_map = {'X': 0, 'Y': 1, 'Z': 2, 'U': 3, 'V': 4}
            axis_idx = axis_map.get(str(axis).upper(), 2)

            axis_array = (c_short * 1)(axis_idx)
            dist_array = (c_double * 1)(float(position))
            
            rel_abs = 0 if is_relative else 1
            no_axis = 1
            str_vel = float(speed) * 0.2
            max_vel = float(speed)
            tacc = 0.1
            
            try:
                self.dll.GT_PROSYS_U3_axis_move(
                    c_short(rel_abs), 
                    c_short(no_axis), 
                    axis_array, 
                    dist_array, 
                    c_double(str_vel), 
                    c_double(max_vel), 
                    c_double(tacc)
                )
            except Exception as e:
                print(f"Error moving axis: {e}")

    def get_home_status(self, axis='Z'):
        if self.dll and hasattr(self.dll, 'GT_PROSYS_U3_get_home_status'):
            axis_map = {'X': 0, 'Y': 1, 'Z': 2, 'U': 3, 'V': 4}
            axis_idx = axis_map.get(str(axis).upper(), 2)
            try:
                return self.dll.GT_PROSYS_U3_get_home_status(c_int32(axis_idx))
            except Exception:
                return 0
        return 0

    def get_axis_position(self, axis):
        if self.dll and hasattr(self.dll, 'GT_PROSYS_U3_get_command'):
            axis_map = {'X': 0, 'Y': 1, 'Z': 2, 'U': 3, 'V': 4}
            axis_idx = axis_map.get(str(axis).upper(), 2)
            cmd_val = c_int32(0)
            try:
                self.dll.GT_PROSYS_U3_get_command(c_int32(axis_idx), byref(cmd_val))
                return cmd_val.value
            except Exception as e:
                print(f"Error getting axis position: {e}")
        return 0

    def set_axis_position(self, axis, position_pulses):
        if self.dll and hasattr(self.dll, 'GT_PROSYS_U3_set_command'):
            axis_map = {'X': 0, 'Y': 1, 'Z': 2, 'U': 3, 'V': 4}
            axis_idx = axis_map.get(str(axis).upper(), 2)
            try:
                self.dll.GT_PROSYS_U3_set_command(c_int32(axis_idx), c_int32(int(position_pulses)))
            except Exception as e:
                print(f"Error setting axis position: {e}")

    def set_io(self, io_pin, state):
        if self.dll and hasattr(self.dll, 'GT_PROSYS_U3_set_do_bit'):
            self.dll.GT_PROSYS_U3_set_do_bit(c_short(io_pin), c_short(state))

    def _map_power_to_prosys_pwm(self, power_percent: float) -> float:
        """
        Calibrated lookup: maps user power % -> ProSys PWM duty cycle %.
        Lower duty = higher CO2 excitation on this hardware design.
        At 0% power -> 100% duty (laser off via gate DO1, not PWM starvation).
        At 100% power -> 29.69% duty (maximum CO2 RF excitation).
        """
        pwr = max(0.0, min(100.0, float(power_percent)))
        if pwr <= 0.0:
            return 100.0
        if pwr >= 100.0:
            return 29.69
        bjjcz_power_points = [
            0.0, 5.0, 10.0, 15.0, 20.0, 25.0, 30.0, 35.0, 40.0, 45.0,
            50.0, 55.0, 60.0, 65.0, 70.0, 75.0, 80.0, 85.0, 90.0, 95.0, 100.0
        ]
        prosys_duty_calibration = [
            100.00, 88.39, 86.97, 85.55, 83.92, 80.42, 76.81, 73.40, 69.90, 66.17,
            62.80, 59.40, 55.92, 52.15, 48.52, 44.71, 41.16, 37.62, 33.93, 30.20, 29.69
        ]
        for i in range(len(bjjcz_power_points) - 1):
            p0, p1 = bjjcz_power_points[i], bjjcz_power_points[i + 1]
            if p0 <= pwr <= p1:
                d0, d1 = prosys_duty_calibration[i], prosys_duty_calibration[i + 1]
                t = (pwr - p0) / (p1 - p0)
                return d0 + t * (d1 - d0)
        return 100.0

    def _set_pin33_pwm(self, power_percent: float, force: bool = False):
        """Pin 33: calibrated PWM duty cycle at laser_pwm_freq (20 kHz). Controls CO2 RF excitation level."""
        calibrated_duty = round(float(self._map_power_to_prosys_pwm(power_percent)), 4)
        if not force and getattr(self, "_last_pin33_duty", None) == calibrated_duty:
            return
        if self.dll and hasattr(self.dll, 'GT_PROSYS_U3_set_analog_do_bit'):
            self.dll.GT_PROSYS_U3_set_analog_do_bit(
                c_double(100.0), c_double(calibrated_duty), c_double(self.laser_pwm_freq), c_short(0))
        self._last_pin33_duty = calibrated_duty

    def _set_pin35_analog(self, power_percent: float, force: bool = False):
        """Pin 35: linear 0-5V DAC (0% = 0V, 100% = 5V). Cached so 50 Hz timer isn't reset every hatch segment."""
        pwr = max(0.0, min(100.0, float(power_percent)))
        mapped_dac = round((pwr / 100.0) * 255.0, 4)
        if not force and getattr(self, "_last_pin35_dac", None) == mapped_dac:
            return
        if self.dll and hasattr(self.dll, 'GT_PROSYS_U3_set_analog_do_bit'):
            self.dll.GT_PROSYS_U3_set_analog_do_bit(
                c_double(255.0), c_double(mapped_dac), c_double(50.0), c_short(2))
        self._last_pin35_dac = mapped_dac

    def get_di_bit(self, io_pin):
        if self.dll and hasattr(self.dll, 'GT_PROSYS_U3_get_di_bit'):
            try:
                return self.dll.GT_PROSYS_U3_get_di_bit(c_short(io_pin))
            except Exception as e:
                print(f"Error getting DI bit: {e}")
        return 0

    def laser_on(self):
        self.is_laser_firing = True
        # Set calibrated PWM + Analog BEFORE opening the gate (DO1).
        # This prevents the CO2 tube from ever seeing 0V on the control pins
        # when the gate opens — which was the cause of the 25-35s cold-start delay.
        self._set_pin33_pwm(self.active_power)
        self._set_pin35_analog(self.active_power)
        self.set_io(0, 1)  # DO1 (Main CO2 Laser Gate Pin 19 / Bit 0) ON
        print(f"HARDWARE COMMAND: laser_on() -> Gate OPEN (DO1=1), Power={self.active_power:.1f}%")
        self.send_buffer()

    def laser_off(self):
        self.is_laser_firing = False
        # Close DO1 (gate) AND drop fast 20kHz Pin 33 RF PWM to 0% excitation (100% off-duty)
        # so zero shimmer/travel line emits during vector jumps, while keeping the slow 50Hz
        # Pin 35 Analog DAC latched at active_power to avoid cold-start ramp delays.
        # quench_all_laser_outputs() zeroes both Pin 33 & Pin 35 at job end/abort.
        self.set_io(0, 0)  # DO1 (Main CO2 Laser Gate Pin 19 / Bit 0) OFF
        self._set_pin33_pwm(0.0)
        print("HARDWARE COMMAND: laser_off() -> Gate CLOSED (DO1=0, Pin33=0% excitation). Analog latched on Pin35.")
        self.send_buffer()

    def reddot_on(self):
        # Main CO2 laser gate (DO1) is already off. Just turn on red dot diodes.
        print("HARDWARE COMMAND: reddot_on() - DO2+DO3 ON (Red dot active)")
        self.set_io(1, 1)  # DO2 ON
        self.set_io(2, 1)  # DO3 ON
        self.send_buffer()

    def reddot_off(self):
        self.set_io(1, 0)  # DO2 OFF
        self.set_io(2, 0)  # DO3 OFF
        self.send_buffer()

    def quench_all_laser_outputs(self):
        """
        Forces all laser outputs strictly to safe 0V (quenched) at job end, abort, or idle.
        Pin 33 = 0% PWM, Pin 35 = 0V, DO1 = 0, DO2 = 0, DO3 = 0.
        Called at end of job / emergency abort — NOT between contours within a job.
        """
        self.is_laser_firing = False
        print("HARDWARE COMMAND: quench_all_laser_outputs() - All laser outputs safe (0V).")
        self.set_io(0, 0)  # DO1 LOW
        self.set_io(1, 0)  # DO2 LOW
        self.set_io(2, 0)  # DO3 LOW
        self._set_pin33_pwm(0.0, force=True)
        self._set_pin35_analog(0.0, force=True)
        self._last_pin33_duty = None
        self._last_pin35_dac = None
        self.send_buffer()

    def is_buffer_ready(self):
        """Returns True if the card FIFO buffer is ready (matches idle GT_PROSYS_U3_buffer_ready() state)."""
        if self.dll and hasattr(self.dll, 'GT_PROSYS_U3_buffer_ready'):
            try:
                expected = getattr(self, "_buffer_ready_expected", 0)
                return self.dll.GT_PROSYS_U3_buffer_ready() == expected
            except Exception:
                return True
        return True

    def send_buffer(self):
        if self.dll and hasattr(self.dll, 'GT_PROSYS_U3_send_buffer'):
            self.dll.GT_PROSYS_U3_send_buffer()

    def buf_abort(self):
        """Aborts any active buffered execution, clears the PC buffer, and exits continuous mode."""
        if not self.dll:
            return
        if hasattr(self.dll, 'GT_PROSYS_U3_buf_abort'):
            try:
                self.dll.GT_PROSYS_U3_buf_abort()
                return
            except Exception:
                pass
        if hasattr(self.dll, 'GT_PROSYS_U3_set_continous_mode_off'):
            try:
                self.dll.GT_PROSYS_U3_set_continous_mode_off()
            except Exception:
                pass

    def set_continuous_mode(self, enabled: bool):
        """Switches the ProSYS controller between continuous buffered mode and normal mode."""
        if not self.dll:
            return
        if enabled:
            if hasattr(self.dll, 'GT_PROSYS_U3_set_continous_mode_on'):
                self.dll.GT_PROSYS_U3_set_continous_mode_on()
        else:
            if hasattr(self.dll, 'GT_PROSYS_U3_set_continous_mode_off'):
                self.dll.GT_PROSYS_U3_set_continous_mode_off()

    def ensure_galvo_ready(self):
        """
        Resets any leftover continuous/buffer state and re-enables the FPGA galvo
        engine (GT_PROSYS_U3_Run_Galvo(1)) so XY moves work after stop() or prior jobs.
        """
        if not self.dll or not self.is_initialized:
            return
        try:
            self.wait_for_motion(timeout=2.0)
        except Exception:
            pass
        self.buf_abort()
        self.set_continuous_mode(False)
        if hasattr(self.dll, 'GT_PROSYS_U3_Run_Galvo'):
            try:
                self.dll.GT_PROSYS_U3_Run_Galvo(c_short(1))
            except Exception:
                pass
        if hasattr(self.dll, 'GT_PROSYS_U3_buffer_ready'):
            try:
                # Sample idle/empty card state so inverted firmware polarity never deadlocks chunk flushing
                self._buffer_ready_expected = int(self.dll.GT_PROSYS_U3_buffer_ready())
            except Exception:
                self._buffer_ready_expected = 0

    def stop(self):
        if self.dll:
            # Clear PC buffer and exit continuous mode BEFORE stopping galvo so stale points aren't flushed
            self.buf_abort()
            if hasattr(self.dll, 'GT_PROSYS_U3_galvo_stop'):
                try:
                    self.dll.GT_PROSYS_U3_galvo_stop()
                except Exception:
                    pass
        self.quench_all_laser_outputs()
