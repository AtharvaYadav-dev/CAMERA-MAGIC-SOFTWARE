import time
from core.connection import MockConnection, HardwareConnection, log_command, flush_logs

class GalvoController:
    def __init__(self):
        self.connection = None
        self.is_connected = False
        self.is_demo = True
        self.is_paused = False
        self.live_power = 20.0
        self.live_freq = 20.0
        self._last_applied_power = None
        self._last_applied_freq = None
        self.on_delay_s = 0.0015
        self.off_delay_s = 0.0060
        self.jump_delay_s = 0.0020
        self.end_delay_s = 0.0015
        self.mark_delay_s = 0.00015
        
    def connect(self, force_mock=False):
        if force_mock:
            if self.connection and hasattr(self.connection, 'close'):
                try:
                    self.connection.close()
                except Exception:
                    pass
            self.connection = MockConnection()
            res, cards = self.connection.initialize()
            self.is_connected = bool(self.connection.is_initialized)
            self.is_demo = True
            return self.is_connected

        # If already connected to real hardware and working, reuse active connection
        if self.is_connected and not self.is_demo and self.connection and getattr(self.connection, 'is_initialized', False):
            return True

        # Close existing connection if any before re-opening
        if self.connection and hasattr(self.connection, 'close'):
            try:
                self.connection.close()
            except Exception:
                pass
            self.connection = None

        # Try hardware first
        hw = HardwareConnection()
        res, cards = hw.initialize()
        if hw.is_initialized and cards > 0:
            self.connection = hw
            self.is_connected = True
            self.is_demo = False
            print("[GalvoController] Physical GT5Motion Hardware Card CONNECTED.")
        else:
            # Fallback to mock (Simulator / Demo mode)
            self.connection = MockConnection()
            self.connection.initialize()
            self.is_connected = True
            self.is_demo = True
            print("[GalvoController] Simulation / Demo Mode active (Mock driver initialized).")
            
        return self.is_connected
        
    def disconnect(self):
        if self.connection:
            self.connection.close()
            self.connection = None
        self.is_connected = False
        self.is_demo = True
            
    def execute_queue(self, send_queue, loop_count=1, progress_callback=None, abort_check=None):
        """
        Executes a sequence of verified commands from the send_queue with precise
        hardware-synchronized laser gating and continuous chunk streaming.
        """
        if not self.connection:
            print("Cannot execute, galvo connection not initialized.")
            return False

        log_command("\n" + "="*40)
        log_command(f"EXECUTION BATCH START (Loops: {loop_count})")
        log_command("="*40)
        
        print(f"Executing queue for {loop_count} loops...")

        # Reset any leftover buffer/continuous state and re-arm the FPGA galvo engine
        # (critical after stop() / GT_PROSYS_U3_galvo_stop() or prior framing/aborted runs)
        if hasattr(self.connection, 'ensure_galvo_ready'):
            self.connection.ensure_galvo_ready()

        if hasattr(self.connection, 'laser_off'):
            self.connection.laser_off()
        if hasattr(self.connection, 'reddot_off'):
            self.connection.reddot_off()

        # Lock in constant CO2 laser power via direct PWM (Pin 33 @ 20kHz) & Pin 35 (Analog)
        current_power = getattr(self, 'live_power', 20.0) or 20.0
        if current_power is not None and self.connection and hasattr(self.connection, 'set_laser_power'):
            try:
                self.connection.set_laser_power(float(current_power))
                self._last_applied_power = float(current_power)
                print(f"[GalvoController] Constant print power locked: {float(current_power):.1f}%")
            except Exception as e:
                print(f"[GalvoController] Warning setting print power: {e}")
        
        start_time = time.time()
        mark_count = 0
        jump_count = 0
        
        laser_state = False  # Track current laser state
        is_continuous = (loop_count is not None and int(loop_count) >= 99999)
        self._stop_after_current_pass = False
        qlen = len(send_queue)
        total_cmds = qlen if is_continuous else (qlen * max(1, int(loop_count)))
        
        current_galvo_x = 0.0
        current_galvo_y = 0.0
        
        # Pre-calculate distances and apply calibration
        import collections
        import math
        original_cal_state = False
        if hasattr(self.connection, 'enable_calibration'):
            original_cal_state = self.connection.enable_calibration
            self.connection.enable_calibration = False

        precalc_x = 0.0
        precalc_y = 0.0
        for cmd in send_queue:
            ctype = cmd.get('type')
            if ctype in ('mark', 'jump'):
                raw_x = float(cmd['y'])
                raw_y = float(cmd['x'])
                
                if original_cal_state and hasattr(self.connection, 'calibration'):
                    cal_x, cal_y = self.connection.calibration.apply(raw_x, raw_y)
                else:
                    cal_x, cal_y = raw_x, raw_y
                    
                cmd['cal_x'] = cal_x
                cmd['cal_y'] = cal_y
                
                dist_bits = math.hypot(cal_x - precalc_x, cal_y - precalc_y)
                cmd['dist_bits'] = dist_bits
                cmd['dist_mm'] = dist_bits / 533.89
                    
                precalc_x = cal_x
                precalc_y = cal_y
        
        path_start_time = time.time()
        expected_duration = 0.0
        buffered_in_chunk = 0
        chunk_motion_time = 0.0
        inflight_end_times = collections.deque()
        in_continuous_mode = False
        dll_obj = getattr(self.connection, 'dll', None)

        def _set_continuous(enabled: bool):
            nonlocal in_continuous_mode
            want = bool(enabled)
            if in_continuous_mode == want:
                return
            if hasattr(self.connection, 'set_continuous_mode'):
                try:
                    self.connection.set_continuous_mode(want)
                except Exception:
                    pass
            elif dll_obj:
                fn = 'GT_PROSYS_U3_set_continous_mode_on' if want else 'GT_PROSYS_U3_set_continous_mode_off'
                if hasattr(dll_obj, fn):
                    try:
                        getattr(dll_obj, fn)()
                    except Exception:
                        pass
            in_continuous_mode = want

        def _reset_stream_clock():
            nonlocal path_start_time, expected_duration, buffered_in_chunk, chunk_motion_time
            path_start_time = time.time()
            expected_duration = 0.0
            buffered_in_chunk = 0
            chunk_motion_time = 0.0
            inflight_end_times.clear()

        def _should_abort_now(is_laser_on, check_hardware=True):
            if abort_check and abort_check():
                print("Execution aborted by user.")
                if hasattr(self.connection, 'stop'):
                    try: self.connection.stop()
                    except Exception: pass
                if hasattr(self.connection, 'quench_all_laser_outputs'):
                    try: self.connection.quench_all_laser_outputs()
                    except Exception: pass
                elif is_laser_on and hasattr(self.connection, 'laser_off'):
                    try: self.connection.laser_off()
                    except Exception: pass
                return True
            if check_hardware and self.connection and hasattr(self.connection, 'is_physically_connected'):
                if not self.connection.is_physically_connected():
                    print("Execution aborted: hardware disconnected.")
                    if is_laser_on:
                        try:
                            self.connection.laser_off()
                        except Exception:
                            pass
                    return True
            return False

        def _drain_continuous_buffer(min_timeout=2.5):
            """Actively pumps the DLL host FIFO to the card and waits until ready or aborted."""
            if hasattr(self.connection, 'send_buffer'):
                self.connection.send_buffer()
            if not hasattr(self.connection, 'is_buffer_ready'):
                return True
            wait_timeout = max(float(min_timeout), min(15.0, (chunk_motion_time * 4.0) + 1.5))
            buf_wait_start = time.time()
            buf_wait = 0
            while not self.connection.is_buffer_ready():
                if _should_abort_now(laser_state, check_hardware=(buf_wait > 0 and buf_wait % 25 == 0)):
                    return False
                if getattr(self, "is_paused", False):
                    return True
                if (time.time() - buf_wait_start) >= wait_timeout:
                    # Only proceed if hardware motion is no longer queued/stalled or timeout reached
                    print(f"[GalvoController] Warning: is_buffer_ready() timed out after {wait_timeout:.2f}s (chunk={buffered_in_chunk})")
                    break
                buf_wait += 1
                time.sleep(0.001)
            return True

        def _finish_mark_contour(quench_laser=True):
            """Flushes any active continuous contour, exits continuous mode, settles motion, and closes gate."""
            nonlocal laser_state, buffered_in_chunk, chunk_motion_time
            if in_continuous_mode:
                if not _drain_continuous_buffer():
                    return False
                _set_continuous(False)
                buffered_in_chunk = 0
                chunk_motion_time = 0.0
            elif buffered_in_chunk > 0:
                if hasattr(self.connection, 'send_buffer'):
                    self.connection.send_buffer()
                buffered_in_chunk = 0
                chunk_motion_time = 0.0

            if hasattr(self.connection, 'wait_for_motion'):
                self.connection.wait_for_motion()

            if quench_laser and laser_state:
                end_delay = getattr(self, 'end_delay_s', 0.0015)
                if end_delay > 0:
                    time.sleep(end_delay)
                if hasattr(self.connection, 'laser_off'):
                    self.connection.laser_off()
                off_delay = getattr(self, 'off_delay_s', 0.0060)
                if off_delay > 0:
                    time.sleep(off_delay)
                laser_state = False

            _reset_stream_clock()
            return True

        def _has_multiple_marks_from(start_idx):
            """Returns True if at least 2 consecutive non-degenerate 'mark' commands start at start_idx."""
            count = 0
            px = current_galvo_x
            py = current_galvo_y
            n = len(send_queue)
            j = start_idx
            while j < n:
                c = send_queue[j]
                if c.get('type') != 'mark':
                    break
                nx = c['cal_x']
                ny = c['cal_y']
                if abs(nx - px) >= 0.5 or abs(ny - py) >= 0.5:
                    count += 1
                    px, py = nx, ny
                    if count >= 2:
                        return True
                j += 1
            return False

        # Ensure red dot pointer is strictly OFF during main laser marking
        if hasattr(self.connection, 'reddot_off'):
            try:
                self.connection.reddot_off()
            except Exception:
                pass

        # Start in normal mode so laser_off/jump/laser_on use direct hardware IO (0x2032);
        # continuous mode is enabled strictly around multi-point mark contours.
        _set_continuous(False)
        dll_has_continuous = bool(
            dll_obj and hasattr(dll_obj, 'GT_PROSYS_U3_set_continous_mode_on')
        ) or hasattr(self.connection, 'set_continuous_mode')

        try:
            loop_idx = 0
            while True:
                for i, cmd in enumerate(send_queue):
                    current_idx = i if is_continuous else ((loop_idx * qlen) + i)
                    ctype = cmd.get('type')

                    # Poll USB IsConnected() once per chunk/non-mark transition instead of every mark point
                    if _should_abort_now(laser_state, check_hardware=(ctype != 'mark' or buffered_in_chunk == 0)):
                        return False
                            
                    # --- PAUSE LOGIC ---
                    while getattr(self, "is_paused", False):
                        if laser_state or in_continuous_mode or buffered_in_chunk > 0:
                            try:
                                _finish_mark_contour(quench_laser=True)
                            except Exception:
                                pass
                            laser_state = False
                            
                        if abort_check and abort_check():
                            print("Execution aborted by user while paused.")
                            return False
                            
                        time.sleep(0.05)
                    # -------------------

                    # --- Dynamic Live Power Maintenance & Update ---
                    current_live_power = getattr(self, 'live_power', None)
                    if current_live_power is not None and hasattr(self.connection, 'set_laser_power'):
                        if current_live_power != getattr(self, '_last_applied_power', None):
                            if has_mark_cmd or laser_state:
                                try:
                                    self.connection.set_laser_power(float(current_live_power))
                                    self._last_applied_power = current_live_power
                                    print(f"[GalvoController] Maintained print power locked: {float(current_live_power):.1f}%")
                                except Exception as e:
                                    print(f"[GalvoController] Error updating print power: {e}")
                
                    try:
                        if ctype == 'jump':
                            jump_count += 1
                            # 1. Drain any active mark contour, exit continuous mode, settle mirrors, and close DO1
                            if not _finish_mark_contour(quench_laser=True):
                                return False
                        
                            cmd_x = cmd['cal_x']
                            cmd_y = cmd['cal_y']
                            jump_speed = cmd.get('speed') or 20000
                        
                            # 2. Jump in normal mode with laser strictly OFF, then wait until settled
                            self.connection.galvo_move_xy(cmd_x, cmd_y, jump_speed)
                            if hasattr(self.connection, 'send_buffer'):
                                self.connection.send_buffer()
                            if hasattr(self.connection, 'wait_for_motion'):
                                self.connection.wait_for_motion()
                            jump_delay = getattr(self, 'jump_delay_s', 0.002)
                            if jump_delay > 0:
                                time.sleep(jump_delay)

                            current_galvo_x = float(cmd_x)
                            current_galvo_y = float(cmd_y)
                            _reset_stream_clock()

                            if progress_callback:
                                progress_callback(current_idx, total_cmds, cmd['x'], cmd['y'], ctype)
                    
                        elif ctype == 'mark':
                            cmd_x = cmd['cal_x']
                            cmd_y = cmd['cal_y']

                            # Prevent mirror dwell & burn dots on duplicate consecutive coordinates
                            if abs(cmd_x - current_galvo_x) < 0.5 and abs(cmd_y - current_galvo_y) < 0.5:
                                continue

                            mark_count += 1
                            # 1. If starting a new mark contour, ensure normal mode, open DO1 gate, and hold on_delay
                            if not laser_state:
                                _set_continuous(False)
                                if hasattr(self.connection, 'wait_for_motion'):
                                    self.connection.wait_for_motion()
                                if _should_abort_now(laser_state, check_hardware=False):
                                    return False
                                self.connection.laser_on()
                                on_delay = getattr(self, 'on_delay_s', 0.0015)
                                if on_delay > 0:
                                    time.sleep(on_delay)
                                laser_state = True
                                _reset_stream_clock()
                                # Use continuous FIFO streaming only for multi-segment polylines (>= 2 marks);
                                # single-segment marks execute cleanly in normal mode without FIFO overhead.
                                if dll_has_continuous and _has_multiple_marks_from(i):
                                    _set_continuous(True)
                            
                            speed_val = float(cmd.get('speed') or 1000)
                            seg_bits = math.hypot(cmd_x - current_galvo_x, cmd_y - current_galvo_y)
                            if speed_val > 0.0 and seg_bits > 0.0:
                                dt = max(seg_bits / speed_val, 0.0005 if in_continuous_mode else 0.0)
                                expected_duration += dt
                                chunk_motion_time += dt
                            inflight_end_times.append(expected_duration)

                            self.connection.galvo_move_xy(cmd_x, cmd_y, int(speed_val))
                            buffered_in_chunk += 1
                            current_galvo_x = float(cmd_x)
                            current_galvo_y = float(cmd_y)

                            # Stream continuous contours in 16-point chunks (< 18-pt hardware FIFO safe limit)
                            # and wait cleanly until card buffer drains before queueing the next chunk
                            if in_continuous_mode and buffered_in_chunk >= 16:
                                if not _drain_continuous_buffer():
                                    return False
                                buffered_in_chunk = 0
                                chunk_motion_time = 0.0

                                if dll_obj is not None:
                                    wait_iters = 0
                                    while wait_iters < 2500:
                                        if _should_abort_now(laser_state, check_hardware=(wait_iters > 0 and wait_iters % 25 == 0)):
                                            return False
                                        if getattr(self, "is_paused", False):
                                            break
                                        elapsed = time.time() - path_start_time
                                        while inflight_end_times and inflight_end_times[0] <= elapsed:
                                            inflight_end_times.popleft()
                                        lead_time = expected_duration - elapsed
                                        if lead_time <= 0.12 and len(inflight_end_times) <= 48:
                                            break
                                        wait_iters += 1
                                        time.sleep(0.001)
                            elif not in_continuous_mode:
                                # Single-segment normal-mode mark: wait for stroke completion cleanly
                                if hasattr(self.connection, 'wait_for_motion'):
                                    self.connection.wait_for_motion()
                                buffered_in_chunk = 0
                                chunk_motion_time = 0.0
                            
                            if progress_callback:
                                progress_callback(current_idx, total_cmds, cmd['x'], cmd['y'], ctype)
                        
                        elif ctype == 'laser_on':
                            if not laser_state:
                                _set_continuous(False)
                                if hasattr(self.connection, 'wait_for_motion'):
                                    self.connection.wait_for_motion()
                                if _should_abort_now(laser_state, check_hardware=False):
                                    return False
                                self.connection.laser_on()
                                on_delay = getattr(self, 'on_delay_s', 0.0015)
                                if on_delay > 0:
                                    time.sleep(on_delay)
                                laser_state = True
                                _reset_stream_clock()
                                
                        elif ctype == 'flush':
                            if not _finish_mark_contour(quench_laser=False):
                                return False
                        
                        elif ctype == 'laser_off':
                            if laser_state or in_continuous_mode:
                                if not _finish_mark_contour(quench_laser=True):
                                    return False
                        
                        elif ctype == 'delay':
                            if not _finish_mark_contour(quench_laser=False):
                                return False
                            ms = cmd.get('ms', 0)
                            time.sleep(ms / 1000.0)
                        
                        elif ctype == 'set_params':
                            if in_continuous_mode:
                                if not _finish_mark_contour(quench_laser=True):
                                    return False
                            if 'power' in cmd:
                                self.live_power = float(cmd['power'])
                                self._last_applied_power = float(cmd['power'])
                                if self.connection and hasattr(self.connection, 'set_laser_power'):
                                    try:
                                        self.connection.set_laser_power(float(cmd['power']))
                                    except Exception:
                                        pass
                            if 'freq' in cmd:
                                self.live_freq = float(cmd['freq'])
                        
                        elif ctype == 'pass_change':
                            layer_idx = cmd.get('layer_idx')
                            total_layers = cmd.get('total_layers')
                            depth_mm = float(cmd.get('depth_mm') or 0.0)
                            rot_ang = float(cmd.get('angle_deg') or 0.0)
                            desc = cmd.get('desc', '')
                            if progress_callback:
                                if layer_idx is not None:
                                    progress_callback(current_idx, total_cmds, layer_idx, total_layers or 50, f"3d_layer:{layer_idx}:{total_layers}:{depth_mm:.3f}:{rot_ang:.1f}:{desc}")
                                else:
                                    progress_callback(current_idx, total_cmds, 0, 0, f"pass_change:{cmd.get('idx', 1)}")
                    except ConnectionError as e:
                        print(f"Execution aborted: {e}")
                        return False

                stop_requested = is_continuous and bool(getattr(self, "_stop_after_current_pass", False))
                has_next_loop = (is_continuous and not stop_requested) or (not is_continuous and loop_count > 1 and loop_idx < loop_count - 1)
                if has_next_loop:
                    # Seamless loop turnaround: flush contour, exit continuous mode, close gate cleanly
                    if not _finish_mark_contour(quench_laser=True):
                        return False
                    if progress_callback:
                        progress_callback(max(0, qlen - 1), total_cmds, 0, 0, f"pass_complete:{loop_idx + 1}")
                    time.sleep(0.005)
                    if _should_abort_now(False, check_hardware=True):
                        return False
                    loop_idx += 1
                    continue
                break

            if not _finish_mark_contour(quench_laser=True):
                return False
            if hasattr(self.connection, 'laser_off'):
                self.connection.laser_off()

            # Exit continuous streaming mode BEFORE quenching outputs so normal-mode IO/DAC writes execute immediately
            dll_obj = getattr(self.connection, 'dll', None)
            if dll_obj and hasattr(dll_obj, 'GT_PROSYS_U3_set_continous_mode_off'):
                try:
                    dll_obj.GT_PROSYS_U3_set_continous_mode_off()
                except Exception:
                    pass

            if hasattr(self.connection, 'quench_all_laser_outputs'):
                self.connection.quench_all_laser_outputs()
            elif hasattr(self.connection, 'quench_laser_for_framing'):
                self.connection.quench_laser_for_framing()
            laser_state = False
                
            flush_logs()
        
            end_time = time.time()
            duration = end_time - start_time
            summary = f"EXECUTION FINISHED: Sent {mark_count} Mark commands and {jump_count} Jump commands in {duration:.2f} seconds."
            log_command(summary)
            log_command("="*40 + "\n")
            print(summary)
        
            print("Queue execution complete.")
            self.connection.laser_off() # Always ensure laser is off at the end
            time.sleep(0.005) # Final delay to ensure laser is off before any subsequent home commands
            flush_logs()
        
            return True

        finally:
            # Ensure continuous streaming mode is exited cleanly even on abort/exception
            if abort_check and abort_check():
                if hasattr(self.connection, 'buf_abort'):
                    try:
                        self.connection.buf_abort()
                    except Exception:
                        pass
            dll_obj = getattr(self.connection, 'dll', None)
            if dll_obj and hasattr(dll_obj, 'GT_PROSYS_U3_set_continous_mode_off'):
                try:
                    dll_obj.GT_PROSYS_U3_set_continous_mode_off()
                except Exception:
                    pass
            try:
                if hasattr(self.connection, 'quench_all_laser_outputs'):
                    self.connection.quench_all_laser_outputs()
                elif hasattr(self.connection, 'laser_off'):
                    self.connection.laser_off()
            except Exception:
                pass
            if hasattr(self.connection, 'enable_calibration'):
                self.connection.enable_calibration = original_cal_state
                    
            # Reset tracking variables so next job sets correct parameters
            self._last_applied_power = None
            self._last_applied_freq = None

    def galvo_home(self):
        """Moves the galvo mirrors to the center (home) position with laser OFF."""
        if not self.connection:
            return False
        if hasattr(self.connection, 'ensure_galvo_ready'):
            self.connection.ensure_galvo_ready()
        if hasattr(self.connection, 'laser_off'):
            self.connection.laser_off()
        self.connection.galvo_move_xy(32767, 32767, 20000)
        if hasattr(self.connection, 'send_buffer'):
            self.connection.send_buffer()
        if hasattr(self.connection, 'wait_for_motion'):
            self.connection.wait_for_motion()
        return True

    def get_di_bit(self, io_pin):
        """Reads a digital input from the controller. Returns 1 for unpressed (inactive)."""
        if self.connection:
            return self.connection.get_di_bit(io_pin)
        return 1

    def test_pattern(self):
        """Generates a simple test pattern (square with laser off during jump)"""
        if not self.connection:
            return False
            
        print("Running Test Pattern")
        
        # Ensure laser is OFF before positioning
        if hasattr(self.connection, 'laser_off'):
            self.connection.laser_off()
        if hasattr(self.connection, 'reddot_off'):
            self.connection.reddot_off()

        current_power = getattr(self, 'live_power', 20.0) or 20.0
        if self.connection and hasattr(self.connection, 'set_laser_power'):
            try:
                self.connection.set_laser_power(float(current_power))
            except Exception as e:
                print(f"[GalvoController] Warning setting print power: {e}")
        
        # Jump to initial corner with laser OFF
        self.connection.galvo_move_xy(20000, 20000, 20000)
        if hasattr(self.connection, 'send_buffer'):
            self.connection.send_buffer()
        if hasattr(self.connection, 'wait_for_motion'):
            self.connection.wait_for_motion()
        time.sleep(0.005)
        
        # Laser ON with small ignition delay
        self.connection.laser_on()
        time.sleep(0.002)
        
        # Mark the square perimeter
        self.connection.galvo_move_xy(40000, 20000, 1000)
        self.connection.galvo_move_xy(40000, 40000, 1000)
        self.connection.galvo_move_xy(20000, 40000, 1000)
        self.connection.galvo_move_xy(20000, 20000, 1000)
        
        if hasattr(self.connection, 'send_buffer'):
            self.connection.send_buffer()
        if hasattr(self.connection, 'wait_for_motion'):
            self.connection.wait_for_motion()
        time.sleep(0.001)
        
        # Laser OFF before jumping home
        self.connection.laser_off()
        time.sleep(0.002)
        
        # Return to center with laser OFF
        self.connection.galvo_move_xy(32767, 32767, 20000)
        if hasattr(self.connection, 'send_buffer'):
            self.connection.send_buffer()
        if hasattr(self.connection, 'wait_for_motion'):
            self.connection.wait_for_motion()
        
        return True

    def reddot_on(self):
        """Turns the red dot pointer diode ON (DO2 Pin 20 & DO3 Pin 21)."""
        if self.connection and hasattr(self.connection, 'reddot_on'):
            self.connection.reddot_on()

    def reddot_off(self):
        """Turns the red dot pointer diode OFF (DO2 Pin 20 & DO3 Pin 21)."""
        if self.connection and hasattr(self.connection, 'reddot_off'):
            self.connection.reddot_off()
