class BaseConnection:
    """
    Abstract base class for all Galvo hardware connections.
    Defines the standard interface that Controllers and UI will use.
    """
    def __init__(self):
        self.is_initialized = False

    def initialize(self):
        """Initializes the connection. Returns (result_code, num_cards)"""
        raise NotImplementedError

    def close(self):
        """Closes the connection safely."""
        raise NotImplementedError

    def galvo_move_xy(self, x, y, speed=None):
        """Moves the galvo mirrors to the specified (x,y) coordinates."""
        raise NotImplementedError

    def wait_for_motion(self):
        """Blocks until the galvo has finished its current motion."""
        raise NotImplementedError

    def axis_move(self, axis, position, speed, is_relative=False):
        """Moves a stepper/servo axis (Z, U, V)."""
        raise NotImplementedError

    def get_home_status(self, axis='Z'):
        """Gets the homing limit switch status of an axis."""
        raise NotImplementedError

    def get_axis_position(self, axis):
        """Gets the current pulse position counter of the specified axis."""
        raise NotImplementedError

    def set_axis_position(self, axis, position_pulses):
        """Sets the pulse position counter of the specified axis."""
        raise NotImplementedError

    def set_io(self, io_pin, state):
        """Sets a digital IO pin high (1) or low (0)."""
        raise NotImplementedError

    def get_di_bit(self, io_pin):
        """Reads a digital input pin."""
        raise NotImplementedError

    def laser_on(self):
        """Turns the laser emission ON."""
        raise NotImplementedError

    def laser_off(self):
        """Turns the laser emission OFF."""
        raise NotImplementedError

    def reddot_on(self):
        """Turns the red dot laser ON."""
        raise NotImplementedError

    def reddot_off(self):
        """Turns the red dot laser OFF."""
        raise NotImplementedError

    def quench_laser_for_framing(self):
        """Locks DO1 LOW and quenches PWM Pin 33 and Analog Pin 35 to 0.0V during framing."""
        pass

    def quench_all_laser_outputs(self):
        """Forces all laser outputs strictly to safe 0V (quenched)."""
        self.quench_laser_for_framing()

    def set_laser_power(self, power_percent: float):
        """Sets CO2 laser power directly via PWM on Pin 33 (Bit 0)."""
        pass

    def is_buffer_ready(self):
        """Returns True if the motion controller FIFO buffer has room for new commands."""
        return True

    def send_buffer(self):
        """Sends the command buffer to the physical hardware."""
        pass

    def buf_abort(self):
        """Aborts buffered execution and returns the controller to normal mode."""
        pass

    def set_continuous_mode(self, enabled: bool):
        """Enables or disables hardware continuous/buffered streaming mode."""
        pass

    def ensure_galvo_ready(self):
        """Ensures the galvo engine is out of any stopped/stale-buffer state and ready for XY motion."""
        pass

    def stop(self):
        """Emergency stops the execution."""
        pass
