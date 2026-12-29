from core.connection import BaseConnection

class StepperController:
    DEFAULT_STEPS_PER_MM = 860.208 # Calibrated for 6400 pulses/rev (16x from 400 pulses/rev baseline: 53.763 * 16)
    DEFAULT_SPEED = 1720           # ~2.0 mm/s at 860.208 pulses/mm

    def __init__(self, connection: BaseConnection, steps_per_mm=DEFAULT_STEPS_PER_MM, default_speed=DEFAULT_SPEED):
        self.connection = connection
        self.z_position = 0.0
        self.steps_per_mm = float(steps_per_mm)
        self.default_speed = max(1, int(default_speed))
        self.next_ready_time = 0.0

    def get_physical_z(self):
        """Reads the exact pulse counter from the hardware and converts it to mm."""
        if not self.connection or not getattr(self.connection, 'is_initialized', False):
            return self.z_position
        
        pulses = self.connection.get_axis_position('Z')
        return -pulses / self.steps_per_mm

    def move_axis(self, axis, position_mm, speed=None):
        """
        Moves a stepper motor axis (e.g., Z-axis for focus, or XY table).
        Position is given in millimeters.
        """
        if not self.connection or not getattr(self.connection, 'is_initialized', False):
            print("Cannot move axis, system not initialized.")
            return False

        speed = self.default_speed if speed is None else max(1, int(speed))

        if axis.upper() == 'Z':
            distance = position_mm - self.z_position
            return self.move_z_relative(distance, speed)
            
        pulses = int(round(position_mm * self.steps_per_mm))
        print(f"Moving Axis {axis} to {position_mm} mm ({pulses} pulses) at speed {speed}")
        self.connection.axis_move(axis, pulses, speed)
        
        return True

    def move_z_relative(self, distance_mm, speed=None, ignore_limits=False):
        """Moves the Z axis relative to the current position in mm.
        (Pulses are inverted so that positive distance moves UPWARD physically)"""
        speed = self.default_speed if speed is None else max(1, int(speed))

        if not ignore_limits:
            new_pos = self.z_position + distance_mm
            if new_pos > 120.0:
                print(f"Warning: Reached Z-Axis Max limit (120.0 mm). Truncating move.")
                distance_mm = 120.0 - self.z_position
            elif new_pos < 0.0:
                print(f"Warning: Reached Z-Axis Min limit (0.0 mm). Truncating move.")
                distance_mm = 0.0 - self.z_position
                
        if abs(distance_mm) < 0.001:
            return False
            
        import time
        if time.time() < self.next_ready_time:
            wait_time = self.next_ready_time - time.time()
            print(f"Z Axis is busy moving. Waiting {wait_time:.2f}s for previous move to finish...")
            time.sleep(wait_time)

        pulses = int(round(-distance_mm * self.steps_per_mm))
        print(f"Moving Axis Z relative by {distance_mm:.3f} mm ({pulses} pulses) at speed {speed}")
        self.connection.axis_move('Z', pulses, speed, is_relative=True)
        
        # Calculate how long the physical move takes (speed is pulses/sec, acceleration time is ~0.2s)
        travel_time = (abs(pulses) / speed) + 0.2
        self.next_ready_time = time.time() + travel_time
        
        self.z_position += distance_mm
        return True

    def move_z_absolute(self, position_mm, speed=None, ignore_limits=False):
        """Moves the Z axis to an absolute position in mm (like Marlin G90; G1 Z)."""
        speed = self.default_speed if speed is None else max(1, int(speed))

        if not ignore_limits:
            if position_mm > 120.0:
                print(f"Warning: Requested position {position_mm} exceeds Max limit (120.0 mm). Clamping.")
                position_mm = 120.0
            elif position_mm < 0.0:
                print(f"Warning: Requested position {position_mm} below Min limit (0.0 mm). Clamping.")
                position_mm = 0.0
                
        distance_mm = position_mm - self.z_position
        if abs(distance_mm) < 0.001:
            return False
            
        import time
        if time.time() < self.next_ready_time:
            wait_time = self.next_ready_time - time.time()
            print(f"Z Axis is busy moving. Waiting {wait_time:.2f}s for previous move to finish...")
            time.sleep(wait_time)
            
        pulses = int(round(-distance_mm * self.steps_per_mm))
        print(f"Moving Axis Z absolute to {position_mm:.3f} mm (distance: {distance_mm:.3f} mm, {pulses} pulses) at speed {speed}")
        self.connection.axis_move('Z', pulses, speed, is_relative=True)
        
        travel_time = (abs(pulses) / speed) + 0.2
        self.next_ready_time = time.time() + travel_time
        
        self.z_position = position_mm
        return True
        
    def home_z(self, app_instance=None, speed=None):
        """
        Custom Homing Sequence (S-Wave):
        Commands a single long smooth movement towards the home position.
        Polls the limit switch and stops/resets immediately when hit.
        """
        import time
        if not self.connection or not getattr(self.connection, 'is_initialized', False):
            print("Cannot home axis, system not initialized.")
            return False
            
        print("Starting Smooth Z-Axis Homing Sequence (S-Wave)...")
        speed = self.default_speed if speed is None else max(1, int(speed))
        max_dist_mm = 200.0 # Maximum travel distance
        
        # Start a single smooth move downwards
        self.move_z_relative(-max_dist_mm, speed, ignore_limits=True)
        
        timeout = time.time() + (max_dist_mm / (speed / self.steps_per_mm)) + 5.0
        
        while time.time() < timeout:
            status = self.connection.get_home_status('Z')
            if status == 0:
                print("Limit Switch Triggered! Homing successful.")
                
                # Hardware typically auto-stops on limit switch, but we issue a Reset to clear the buffer/alarms
                if hasattr(self.connection, 'dll') and hasattr(self.connection.dll, 'GT_PROSYS_U3_ResetAxis'):
                    from ctypes import c_short
                    self.connection.dll.GT_PROSYS_U3_ResetAxis(c_short(2))
                    
                # Reset the internal wait timer so the next move doesn't get blocked
                self.next_ready_time = 0.0
                
                # Allow it to stop physically
                time.sleep(0.5)

                # Move slightly away from the switch (backoff UPWARD)
                self.move_z_relative(1.0, speed=speed, ignore_limits=True)
                time.sleep(max(0.5, (abs(1.0 * self.steps_per_mm) / speed) + 0.3))
                self.next_ready_time = 0.0
                # Reset logical position to 0 
                self.z_position = 0.0
                if hasattr(self.connection, 'set_axis_position'):
                    self.connection.set_axis_position('Z', 0)
                return True
                
            # Keep UI responsive
            if app_instance:
                app_instance.processEvents()
            
            time.sleep(0.05)
                
        print("Homing failed: Reached max time without hitting switch.")
        self.next_ready_time = 0.0
        return False
