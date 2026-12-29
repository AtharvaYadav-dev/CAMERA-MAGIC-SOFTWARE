from PySide6.QtCore import QThread, Signal

class ExecutionThread(QThread):
    finished_signal = Signal(bool)
    progress_signal = Signal(int, int, float, float, str)
    depth_signal = Signal(int, int, float, float) # (current_layer, total_layers, current_depth, target_depth)
    
    def __init__(self, controller, queue, loop_count=1, 
                 stepper_controller=None, 
                 enable_engraving=False, 
                 z_step_mm=0.05, 
                 target_depth_mm=1.0, 
                 settle_delay_s=0.15, 
                 safe_return_z=None):
        super().__init__()
        self.controller = controller
        self.queue = queue
        self.loop_count = loop_count
        self.stepper_controller = stepper_controller
        self.enable_engraving = enable_engraving
        self.z_step_mm = z_step_mm
        self.target_depth_mm = target_depth_mm
        self.settle_delay_s = settle_delay_s
        self.safe_return_z = safe_return_z
        self.is_continuous = (int(loop_count) >= 99999 or int(loop_count) <= 0)
        self._abort = False
        
    def abort(self):
        self._abort = True
        
    def _safe_progress_counts(self, idx, total):
        """Keeps emitted progress counts within signed 32-bit Qt int range and wraps per-pass on huge/continuous loops."""
        qlen = max(1, len(self.queue))
        if self.is_continuous or int(total) > 2000000000:
            return int(idx) % qlen, qlen
        return int(idx), int(total)

    def run(self):
        import time
        self._last_update_time = 0
        total_cmds = len(self.queue) * max(1, self.loop_count)

        def on_pos_factory(pass_offset):
            def on_pos(i, total, x, y, ctype):
                current_time = time.time()
                overall_idx = pass_offset + i
                c_str = str(ctype or "")
                is_important = c_str.startswith("pass_change:") or c_str.startswith("pass_complete:")
                if is_important or i == 0 or i == total - 1 or (current_time - self._last_update_time) > 0.05:
                    emit_i, emit_t = self._safe_progress_counts(overall_idx, total_cmds)
                    self.progress_signal.emit(emit_i, emit_t, x, y, ctype)
                    self._last_update_time = current_time
            return on_pos

        # Ensure red dot diode is strictly OFF before execution begins
        if hasattr(self.controller, 'reddot_off'):
            try:
                self.controller.reddot_off()
            except Exception:
                pass
        elif hasattr(self.controller, 'connection') and hasattr(self.controller.connection, 'reddot_off'):
            try:
                self.controller.connection.reddot_off()
            except Exception:
                pass

        success = True
        try:
            if not self.enable_engraving or not self.stepper_controller or self.loop_count <= 1:
                # Standard execution (single or continuous loop without Z drop)
                def on_pos(i, total, x, y, ctype):
                    current_time = time.time()
                    c_str = str(ctype or "")
                    is_important = c_str.startswith("pass_change:") or c_str.startswith("pass_complete:")
                    if is_important or i == 0 or i == total - 1 or (current_time - self._last_update_time) > 0.05:
                        emit_i, emit_t = self._safe_progress_counts(i, total)
                        self.progress_signal.emit(emit_i, emit_t, x, y, ctype)
                        self._last_update_time = current_time

                success = self.controller.execute_queue(
                    self.queue, 
                    self.loop_count, 
                    progress_callback=on_pos, 
                    abort_check=lambda: self._abort
                )
            else:
                # Multi-Pass Z-Drop Deep Engraving Loop
                current_depth = 0.0
                step = float(self.z_step_mm)
                max_allowed_depth = min(5.0, float(self.target_depth_mm))

                for pass_idx in range(self.loop_count):
                    if self._abort:
                        print("Execution aborted before pass.")
                        success = False
                        break

                    # Emit pass and depth update
                    self.depth_signal.emit(pass_idx + 1, self.loop_count, current_depth, max_allowed_depth)
                    
                    callback = on_pos_factory(pass_idx * len(self.queue))
                    pass_ok = self.controller.execute_queue(
                        self.queue, 
                        loop_count=1, 
                        progress_callback=callback, 
                        abort_check=lambda: self._abort
                    )
                    
                    if not pass_ok or self._abort:
                        success = False
                        break

                    # Ensure laser is strictly OFF between passes
                    if hasattr(self.controller, 'connection') and self.controller.connection:
                        if hasattr(self.controller.connection, 'laser_off'):
                            self.controller.connection.laser_off()
                        if hasattr(self.controller.connection, 'wait_for_motion'):
                            self.controller.connection.wait_for_motion()

                    # Safety Limit Check
                    next_depth = (pass_idx + 1) * step
                    if next_depth >= max_allowed_depth - 0.0001 or next_depth >= 5.0:
                        print(f"[Engraving] Target depth reached ({next_depth:.3f} mm / {max_allowed_depth:.3f} mm). Stopping.")
                        current_depth = min(next_depth, max_allowed_depth)
                        self.depth_signal.emit(pass_idx + 1, self.loop_count, current_depth, max_allowed_depth)
                        break

                    # Drop Z-axis for the next pass
                    if pass_idx < self.loop_count - 1:
                        print(f"[Engraving] Dropping Z-axis by -{step:.3f} mm (next depth: {next_depth:.3f} mm)...")
                        self.stepper_controller.move_z_relative(-step)
                        current_depth = next_depth
                        self.depth_signal.emit(pass_idx + 1, self.loop_count, current_depth, max_allowed_depth)

                        # Damping delay for motor vibrations to settle
                        time.sleep(self.settle_delay_s)

        finally:
            # Ensure laser is OFF
            if hasattr(self.controller, 'connection') and self.controller.connection:
                if hasattr(self.controller.connection, 'laser_off'):
                    self.controller.connection.laser_off()

            # Safe Height Retract: return Z to initial starting focus
            if self.enable_engraving and self.safe_return_z is not None and self.stepper_controller:
                try:
                    print(f"[Engraving] Retracting Z-axis to safe starting height: {self.safe_return_z:.2f} mm")
                    self.stepper_controller.move_z_absolute(self.safe_return_z)
                except Exception as e:
                    print(f"[Engraving] Error retracting Z-axis: {e}")

        self.finished_signal.emit(success)

class PreviewThread(QThread):
    finished_signal = Signal(bool)
    def __init__(self, controller, min_x, max_x, min_y, max_y):
        super().__init__()
        self.controller = controller
        self.min_x = min_x
        self.max_x = max_x
        self.min_y = min_y
        self.max_y = max_y
        self.running = True
        self.needs_refresh = False
        
    def update_bounds(self, min_x, max_x, min_y, max_y):
        self.min_x = min_x
        self.max_x = max_x
        self.min_y = min_y
        self.max_y = max_y
        self.needs_refresh = True
        
    def run(self):
        import time
        conn = getattr(self.controller, 'connection', None)
        if not conn:
            self.finished_signal.emit(False)
            return

        speed = 1000000  # Max 1,000,000 points/sec per ProSYS V10 manual
        # SAFETY WHILE RED FRAMING IS ACTIVE:
        # 1. Main CO2 Laser Gate DO1 (Pin 19 / Bit 0) is locked LOW (0).
        if hasattr(conn, 'laser_off'):
            conn.laser_off()
        # 2. Pin 33 (PWM) and Pin 35 (Analog) are pulled strictly to 0.0V (quenched).
        if hasattr(conn, 'quench_laser_for_framing'):
            conn.quench_laser_for_framing()
        elif hasattr(conn, 'set_analog_do_bit'):
            conn.set_analog_do_bit(100.0, 0.0, 20000.0, 0)
            conn.set_analog_do_bit(255.0, 0.0, 50.0, 2)

        # Ensure any previous stop/continuous state is cleared and galvo FPGA engine is active
        if hasattr(conn, 'ensure_galvo_ready'):
            conn.ensure_galvo_ready()

        # 3. Turn ON Red dot diode (DO2/DO3) BEFORE entering continuous buffer mode
        if hasattr(conn, 'reddot_on'):
            conn.reddot_on()

        dll_obj = getattr(conn, 'dll', None)
        has_continuous = dll_obj and hasattr(dll_obj, 'GT_PROSYS_U3_set_continous_mode_on')

        if has_continuous:
            if hasattr(conn, 'set_continuous_mode'):
                conn.set_continuous_mode(True)
            else:
                dll_obj.GT_PROSYS_U3_set_continous_mode_on()

        try:
            while self.running:
                if hasattr(conn, 'is_physically_connected') and not conn.is_physically_connected():
                    print("Preview aborted: hardware disconnected.")
                    self.finished_signal.emit(False)
                    break

                if self.needs_refresh:
                    if hasattr(conn, 'buf_abort'):
                        conn.buf_abort()
                    elif has_continuous:
                        dll_obj.GT_PROSYS_U3_set_continous_mode_off()
                    if hasattr(conn, 'wait_for_motion'):
                        try:
                            conn.wait_for_motion(timeout=1.0)
                        except Exception:
                            time.sleep(0.05)
                    else:
                        time.sleep(0.05)
                    if hasattr(conn, 'ensure_galvo_ready'):
                        conn.ensure_galvo_ready()
                    if has_continuous:
                        if hasattr(conn, 'set_continuous_mode'):
                            conn.set_continuous_mode(True)
                        else:
                            dll_obj.GT_PROSYS_U3_set_continous_mode_on()
                    self.needs_refresh = False

                if dll_obj and hasattr(dll_obj, 'GT_PROSYS_U3_galvo_move_XY'):
                    def move(x, y):
                        dll_obj.GT_PROSYS_U3_galvo_move_XY(int(y), int(x), speed, 0.0, 0.0, 0.0)

                    # Outer bounding box
                    move(self.min_x, self.min_y)
                    move(self.max_x, self.min_y)
                    move(self.max_x, self.max_y)
                    move(self.min_x, self.max_y)
                    move(self.min_x, self.min_y)

                    # Flush buffered bounding-box points to the card per ProSYS continuous-mode spec
                    if hasattr(conn, 'is_buffer_ready'):
                        wait_start = time.time()
                        while self.running and not conn.is_buffer_ready() and (time.time() - wait_start) < 0.2:
                            time.sleep(0.002)
                    if hasattr(conn, 'send_buffer'):
                        conn.send_buffer()

                    if hasattr(conn, 'wait_for_motion'):
                        try:
                            conn.wait_for_motion()
                        except Exception:
                            time.sleep(0.02)
                    else:
                        time.sleep(0.02)
                else:
                    time.sleep(0.05)
        finally:
            if hasattr(conn, 'buf_abort'):
                conn.buf_abort()
            elif has_continuous:
                dll_obj.GT_PROSYS_U3_set_continous_mode_off()

            if hasattr(conn, 'reddot_off'):
                conn.reddot_off()
