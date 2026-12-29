import asyncio
import time
import json
import os

import config
import motion
import autotune
import csv
import datetime

def save_distance_to_json(distance):
    """Persists the total travel distance to parameters.json."""
    try:
        base_dir = os.path.dirname(os.path.abspath(__file__))
        param_path = os.path.join(base_dir, "parameters.json")

        params = {}
        if os.path.exists(param_path):
            with open(param_path, 'r') as f:
                params = json.load(f)

        params["TOTAL_TRAVEL_DISTANCE"] = distance
        with open(param_path, 'w') as f:
            json.dump(params, f, indent=2)
    except Exception as e:
        print(f"[AUTO] Error saving travel distance to JSON: {e}")


# ------------------------------------------------------------------------------
#  AUTO MODE
# ------------------------------------------------------------------------------

async def auto_mode(state):
    await motion.idle(state)
    await motion.set_left(state, 0.0)

    state.target_speed_mps = 0.0
    state.auto_travel_distance = 0.0
    integral             = 0.0
    last_pv              = 0.0
    filtered_d           = 0.0
    last_speed_reduction = 0.0
    tape_was_lost        = False
    last_known_e         = 0.0
    last_speed_mode      = state.speed_mode  # Track mode changes for SR reset

    # alpha is recomputed each cycle from the active TD and N – see PID block.
    # Initialise with HIGH speed values as the starting default.
    alpha = config.DT / ((config.TD / config.N) + config.DT)

    last_loop_time = time.perf_counter()
    last_save_dist = state.auto_travel_distance

    # ==========================================================================
    # CSV LOGGER SETUP
    # ==========================================================================
    log_filename = f"agv_pid_log_{datetime.datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"
    log_file = open(log_filename, mode='w', newline='')
    log_writer = csv.writer(log_file)
    log_writer.writerow([
        "Time", "Speed_Mode", "Target_Speed", "Error_mm",
        "P_Term", "I_Term", "D_Term", "PID_Out", "Speed_Reduction",
        "Left_Volt", "Right_Volt"
    ])
    log_cycle_counter = 0

    state.push_event("AUTO START", f"mode={state.speed_mode}", "info")

    try:
        while True:
            # Hitung Loop Frequency (Hz)
            now_loop = time.perf_counter()
            dt_actual = now_loop - last_loop_time
            if dt_actual > 0:
                state.loop_hz = 0.9 * state.loop_hz + 0.1 * (1.0 / dt_actual)
            last_loop_time = now_loop

            # -- PID Reset (dipicu oleh RFID stop atau kondisi berhenti lainnya) --
            if state.pid_reset_requested:
                integral             = 0.0
                last_pv              = 0.0
                filtered_d           = 0.0
                last_speed_reduction = 0.0
                state.pid_reset_requested = False
                print("[AUTO] PID state reset: integral, D-filter, speed reduction cleared.")

            # -- Emergency guard -----------------------------------------------
            if state.emergency_active:
                await motion.set_brake(state)
                await asyncio.sleep(config.DT)
                continue

            di_bits = state.latest_di if state.latest_di else [False] * 16

            if di_bits[8]:  # Jika input fisik DI 8 menyala (True)
                print("[SAFETY] DI 8 Menyala! AGV dipaksa STOP dan keluar dari AUTO.")
                state.target_speed_mps = 0.0
                state.speed_mode = "STOP"
                await state.ao_queue.put((0.0, 0.0))
                state.ui_requested_mode = "standby"
                await asyncio.sleep(0.5)
                continue

            # -- SR reset on speed mode change ---------------------------------
            if state.speed_mode != last_speed_mode:
                last_speed_reduction = 0.0
                state.push_event("SPEED MODE", f"{last_speed_mode}→{state.speed_mode}", "info")
                print(f"[AUTO] Speed mode changed {last_speed_mode}→{state.speed_mode}: SR reset to 0")
                last_speed_mode = state.speed_mode

            # -- Resolve target speed from RFID speed_mode --------------------
            if state.speed_mode == "EXTRA_SLOW":
                target_speed = config.AUTO_TARGET_EXTRA_SLOW_SPEED
            elif state.speed_mode == "SLOW":
                target_speed = config.AUTO_TARGET_SLOW_SPEED
            elif state.speed_mode == "NORMAL":
                target_speed = config.AUTO_TARGET_NORMAL_SPEED
            elif state.speed_mode in ["HIGH", "FAST"]:
                target_speed = config.AUTO_TARGET_HIGH_SPEED
            elif state.speed_mode == "MAXIMUM":
                target_speed = config.AUTO_TARGET_MAXIMUM_SPEED
            else:
                target_speed = config.AUTO_TARGET_SLOW_SPEED

            # -- Lidar Speed Overrides -----------------------------------------
            if state.ui_lidar_safety:
                di = state.latest_di if state.latest_di else [False] * 16
                if di[13]:
                    target_speed = 0.0
                elif di[12]:
                    target_speed = min(target_speed, config.AUTO_TARGET_EXTRA_SLOW_SPEED)

            # -- Select PID gains for current speed mode -----------------------
            if state.speed_mode in ["HIGH", "FAST"]:
                kp = config.KP
                td = config.TD
                n  = config.N
            elif state.speed_mode == "MAXIMUM":
                kp = config.KP_MAX
                td = config.TD_MAX
                n  = config.N_MAX
            elif state.speed_mode == "EXTRA_SLOW":
                kp = config.KP_EXTRA_SLOW
                td = config.TD_EXTRA_SLOW
                n  = config.N_EXTRA_SLOW
            else:  # SLOW, NORMAL, default
                kp = config.KP_SLOW
                td = config.TD_SLOW
                n  = config.N_SLOW

            # Recompute derivative filter coefficient
            alpha = config.DT / ((td / n) + config.DT)

            # -- Drain sensor queue – keep only the latest frame ---------------
            sensor = None
            while not state.sensor_queue.empty():
                sensor = await state.sensor_queue.get()

            if sensor is not None:
                if not sensor["tape_detected"]:
                    print("[AUTO] LOST TAPE – stopping")
                    state.push_event("TAPE LOST", "", "err")
                    await motion.set_brake(state)
                    state.target_speed_mps = 0.0
                    integral             = 0.0
                    last_pv              = 0.0
                    filtered_d           = 0.0
                    last_speed_reduction = 0.0
                    tape_was_lost        = True
                    await asyncio.sleep(config.DT)
                    continue

                if tape_was_lost:
                    print("[AUTO] TAPE REACQUIRED – resuming")
                    state.push_event("TAPE FOUND", "", "ok")
                    await motion.set_forward(state, 0.0)
                    tape_was_lost = False

                abs_pv = abs(sensor["right_mm"])

                # -- Acceleration / deceleration ramp --------------------------
                actual_target = target_speed

                # Penurunan speed tajam secara dinamis (kuadratik)
                if abs_pv > config.NEAR_LOSS_START:
                    ratio = (abs_pv - config.NEAR_LOSS_START) / (config.NEAR_LOSS_CRITICAL - config.NEAR_LOSS_START)
                    ratio = min(1.0, max(0.0, ratio))
                    scaling = 1.0 - (ratio ** 2) * (1.0 - config.NEAR_LOSS_MIN_SCALING)
                    actual_target *= scaling

                if state.target_speed_mps < actual_target:
                    state.target_speed_mps += config.ACCEL_RATE * config.DT
                    if state.target_speed_mps > actual_target:
                        state.target_speed_mps = actual_target
                elif state.target_speed_mps > actual_target:
                    state.target_speed_mps -= config.ACCEL_RATE * config.DT
                    if state.target_speed_mps < actual_target:
                        state.target_speed_mps = actual_target

                base_rpm = motion.mps_to_rpm(state.target_speed_mps)

                # -- PID -------------------------------------------------------
                pv = sensor["right_mm"]
                if last_pv == 0.0: last_pv = pv
                e  = 0.0 - pv
                last_known_e = e

                p_term = kp * e

                if config.TI is not None:
                    if abs(e) < config.TI_DEADBAND:
                        integral += e * config.DT
                        integral  = max(-config.TI_MAX, min(config.TI_MAX, integral))
                    i_term = kp * (1.0 / config.TI) * integral
                else:
                    i_term = 0.0

                raw_d      = -kp * td * ((pv - last_pv) / config.DT)
                filtered_d = filtered_d + alpha * (raw_d - filtered_d)

                output = p_term + i_term + filtered_d
                output = max(-config.OUTPUT_CLAMP_RPM, min(config.OUTPUT_CLAMP_RPM, output))

                # -- Speed reduction with asymmetric low-pass filter -----------
                if state.speed_mode in ["HIGH", "FAST"]:
                    v_red = config.V_RED_COEF
                elif state.speed_mode == "MAXIMUM":
                    v_red = config.V_RED_COEF_MAX
                elif state.speed_mode == "EXTRA_SLOW":
                    v_red = config.V_RED_COEF_EXTRA_SLOW
                else:
                    v_red = config.V_RED_COEF_SLOW

                raw_sr               = abs(e * v_red) + abs((pv - last_pv) / config.DT) * 0.5
                raw_sr               = min(raw_sr, base_rpm * config.SR_CAP)
                sr_alpha = config.SR_ALPHA if raw_sr > last_speed_reduction else config.SR_ALPHA * 0.3
                speed_reduction      = last_speed_reduction + sr_alpha * (raw_sr - last_speed_reduction)
                last_speed_reduction = speed_reduction

                left_rpm  = base_rpm - speed_reduction - output
                right_rpm = base_rpm - speed_reduction + output

                left_v    = max(0.0, min(5.0, motion.rpm_to_voltage(left_rpm)))
                right_v   = max(0.0, min(5.0, motion.rpm_to_voltage(right_rpm)))

                await state.ao_queue.put((left_v, right_v))

                is_moving = (state.target_speed_mps > 0.0)

                if state.latest_do[config.DO_HORN] != is_moving:
                    await state.do_queue.put((config.DO_HORN, is_moving))

                state.magnet_offset = pv

                # ==============================================================
                # CSV LOGGER WRITE
                # ==============================================================
                log_writer.writerow([
                    f"{time.time():.3f}",
                    state.speed_mode,
                    f"{state.target_speed_mps:.2f}",
                    f"{e:.1f}",
                    f"{p_term:.2f}",
                    f"{i_term:.2f}",
                    f"{filtered_d:.2f}",
                    f"{output:.2f}",
                    f"{speed_reduction:.2f}",
                    f"{left_v:.2f}",
                    f"{right_v:.2f}"
                ])

                log_cycle_counter += 1
                if log_cycle_counter % 50 == 0:
                    log_file.flush()

                print(
                    f"[{state.speed_mode}] "
                    f"Target={state.target_speed_mps:.2f}m/s e={e:+.1f}mm "
                    f"P={p_term:+.1f} I={i_term:+.1f} D={filtered_d:+.1f} "
                    f"out={output:+.1f} L={left_rpm:.1f} R={right_rpm:.1f}rpm "
                    f"Vred={speed_reduction:.1f}rpm"
                )

                last_pv = pv

            # -- CAN timeout ---------------------------------------------------
            if time.time() - state.can_last_rx > config.CAN_TIMEOUT:
                if not tape_was_lost:
                    print("CAN TIMEOUT – sensor lost, stopping AGV")
                    state.push_event("CAN TIMEOUT", "sensor lost", "err")
                    await motion.set_brake(state)
                    state.target_speed_mps = 0.0
                    integral             = 0.0
                    last_pv              = 0.0
                    filtered_d           = 0.0
                    last_speed_reduction = 0.0
                    tape_was_lost        = True

                await asyncio.sleep(config.DT)
                continue

            # -- Akumulasi Jarak Tempuh ----------------------------------------
            if not tape_was_lost and not state.emergency_active:
                state.auto_travel_distance += state.target_speed_mps * dt_actual

                if state.auto_travel_distance - last_save_dist > 5.0:
                    save_distance_to_json(state.auto_travel_distance)
                    last_save_dist = state.auto_travel_distance

            await asyncio.sleep(config.DT)

    finally:
        save_distance_to_json(state.auto_travel_distance)
        state.push_event("AUTO STOP", f"dist={state.auto_travel_distance:.1f}m", "warn")

        try:
            log_file.close()
            print(f"[LOGGER] File CSV '{log_filename}' berhasil disimpan.")
        except Exception:
            pass

# ------------------------------------------------------------------------------
#  MANUAL MODE
# ------------------------------------------------------------------------------

async def manual_mode(state):
    """
    Handles pendant jogging.
    Emergency is fully owned by mode_manager – this task does not check it.
    """
    v_high = motion.rpm_to_voltage(motion.mps_to_rpm(config.MANUAL_TARGET_HIGH_SPEED))
    v_slow = motion.rpm_to_voltage(motion.mps_to_rpm(config.MANUAL_TARGET_SLOW_SPEED))
    current_motion = None
    last_pusher_cmd = "idle"

    while True:
        try:
            # Clear queue to get latest physical input
            while not state.di_queue.empty():
                await state.di_queue.get()

            di_bits = state.latest_di if state.latest_di else [False] * 16

            # -- Pusher Control Logic (Continuous Enforcement) -----------------
            p_cmd = state.ui_pusher_cmd.lower() if state.ui_pusher_cmd else "idle"

            if p_cmd == "down":
                if not (state.latest_do[config.DO_PUSH_R2] and state.latest_do[config.DO_PUSH_R1]):
                    await state.do_queue.put((config.DO_PUSH_R2, True))
                    await state.do_queue.put((config.DO_PUSH_R1, True))
                    await state.do_queue.put((config.DO_PUSH_E2, False))
                    await state.do_queue.put((config.DO_PUSH_E1, False))
            elif p_cmd == "up":
                if not (state.latest_do[config.DO_PUSH_E2] and state.latest_do[config.DO_PUSH_E1]):
                    await state.do_queue.put((config.DO_PUSH_E2, True))
                    await state.do_queue.put((config.DO_PUSH_E1, True))
                    await state.do_queue.put((config.DO_PUSH_R2, False))
                    await state.do_queue.put((config.DO_PUSH_R1, False))
            elif p_cmd == "idle" and last_pusher_cmd != "idle":
                for ch in [config.DO_PUSH_R1, config.DO_PUSH_R2, config.DO_PUSH_E1, config.DO_PUSH_E2]:
                    await state.do_queue.put((ch, False))

            if p_cmd != last_pusher_cmd and p_cmd != "idle":
                state.push_event("PUSHER", p_cmd.upper(), "info")
            last_pusher_cmd = p_cmd

            ui_cmd = state.ui_nav_cmd.lower() if state.ui_nav_cmd else "idle"

            # Tentukan skala kecepatan manual berdasarkan speed_mode yang aktif
            m_scale = 1.0
            if state.speed_mode == "EXTRA_SLOW": m_scale = 0.3
            elif state.speed_mode == "SLOW":     m_scale = 0.5
            elif state.speed_mode == "NORMAL":   m_scale = 0.8
            elif state.speed_mode == "MAXIMUM":  m_scale = 1.2

            vh, vs = v_high * m_scale, v_slow * m_scale

            # -- Lidar Speed Overrides (Manual) --------------------------------
            if state.ui_lidar_safety:
                if di_bits[13]:
                    vh, vs = 0.0, 0.0
                elif di_bits[12]:
                    vh, vs = v_slow * m_scale, v_slow * m_scale

            pb_fwd   = di_bits[config.DI_FWD]   or (ui_cmd in ["forward", "up"])
            pb_rvs   = di_bits[config.DI_REV]   or (ui_cmd in ["reverse", "down"])
            pb_left  = di_bits[config.DI_LEFT]  or (ui_cmd == "left")
            pb_right = di_bits[config.DI_RIGHT] or (ui_cmd == "right")
            pb_stop  = (ui_cmd == "stop")

            if pb_fwd and pb_left:
                motion_state = "fwd_left"
            elif pb_fwd and pb_right:
                motion_state = "fwd_right"
            elif pb_rvs and pb_left:
                motion_state = "rvs_left"
            elif pb_rvs and pb_right:
                motion_state = "rvs_right"
            elif pb_fwd:
                motion_state = "forward"
            elif pb_rvs:
                motion_state = "reverse"
            elif pb_left:
                motion_state = "left"
            elif pb_right:
                motion_state = "right"
            elif pb_stop:
                motion_state = "stop"
            else:
                motion_state = "idle"

            if motion_state in ["forward", "reverse", "fwd_left", "fwd_right", "rvs_left", "rvs_right"]:
                state.target_speed_mps = config.MANUAL_TARGET_HIGH_SPEED * m_scale
            elif motion_state in ["left", "right"]:
                state.target_speed_mps = config.MANUAL_TARGET_SLOW_SPEED * m_scale
            else:
                state.target_speed_mps = 0.0

            if motion_state != current_motion:
                print(f"Manual Control: {motion_state.upper()}")
                if motion_state not in ("idle", "stop"):
                    state.push_event("MANUAL", motion_state.upper(), "info")
                if   motion_state == "fwd_left":  await motion.set_forward_left(state, vh, vs)
                elif motion_state == "fwd_right": await motion.set_forward_right(state, vh, vs)
                elif motion_state == "rvs_left":  await motion.set_reverse_left(state, vh, vs)
                elif motion_state == "rvs_right": await motion.set_reverse_right(state, vh, vs)
                elif motion_state == "forward":   await motion.set_forward(state, vh)
                elif motion_state == "reverse":   await motion.set_reverse(state, vh)
                elif motion_state == "left":      await motion.set_left(state, vs)
                elif motion_state == "right":     await motion.set_right(state, vs)
                elif motion_state == "stop":      await motion.set_brake(state)
                elif motion_state == "idle":      await motion.idle(state)
                current_motion = motion_state

        except Exception as e:
            print(f"Manual mode cycle error: {e}")

        await asyncio.sleep(0.01)


# ------------------------------------------------------------------------------
#  MODE MANAGER
# ------------------------------------------------------------------------------

async def mode_manager(state):
    """
    Central state machine.
    States: None | "manual" | "standby" | "running" | "emergency"

    DI conventions (from parameters.json)
    --------------------------------------
    DI_MODE_SWITCH : HIGH = MANUAL, LOW = AUTO
    DI_EMERGENCY   : NO contact – True = triggered, False = safe
    DI_START       : momentary NO – rising edge = start
    DI_RESET       : momentary NO – rising edge = reset (debounced)
    """

    current_mode = None
    active_task  = None
    last_start   = False
    last_reset   = False

    # RESET debounce: require 5 consecutive ticks to prevent noise-triggered stops
    RESET_DEBOUNCE_TICKS = 5
    reset_debounce_count = 0

    async def _cancel_active():
        nonlocal active_task
        if active_task:
            active_task.cancel()
            try:
                await active_task
            except asyncio.CancelledError:
                pass
            active_task = None

    async def _flush_and_idle():
        # Drain semua antrian
        while not state.do_queue.empty():
            state.do_queue.get_nowait()
        while not state.ao_queue.empty():
            state.ao_queue.get_nowait()

        # Direct Modbus write: zero AO dan matikan motor DO
        try:
            from pymodbus.client import AsyncModbusTcpClient
            ao_client  = AsyncModbusTcpClient(config.AO_IP,  port=config.MODBUS_PORT)
            dio_client = AsyncModbusTcpClient(config.DIO_IP, port=config.MODBUS_PORT)
            await ao_client.connect()
            await dio_client.connect()
            for i in range(config.NUM_AO):
                await ao_client.write_register(address=config.AO_BASE + i, value=0, device_id=config.DEVICE_ID)
            for ch in [config.DO_L_FWD, config.DO_L_REV, config.DO_R_FWD, config.DO_R_REV,
                       config.DO_PUSH_R1, config.DO_PUSH_R2, config.DO_PUSH_E1, config.DO_PUSH_E2]:
                await dio_client.write_coil(address=config.DO_BASE + ch, value=False, device_id=config.DEVICE_ID)
            ao_client.close()
            dio_client.close()
            print("[IDLE] Direct hardware zero: AO=0V, motor DO=OFF")
        except Exception as e:
            print(f"[IDLE] Direct write failed ({e}), falling back to queue")
            await motion.idle(state)
            await asyncio.sleep(0.3)

    async def _flush_and_brake():
        # Drain semua antrian agar tidak ada perintah lama yang tereksekusi
        while not state.do_queue.empty():
            state.do_queue.get_nowait()
        while not state.ao_queue.empty():
            state.ao_queue.get_nowait()

        # Kirim 0V langsung ke hardware via Modbus TANPA lewat queue
        try:
            from pymodbus.client import AsyncModbusTcpClient
            ao_client  = AsyncModbusTcpClient(config.AO_IP,  port=config.MODBUS_PORT)
            dio_client = AsyncModbusTcpClient(config.DIO_IP, port=config.MODBUS_PORT)
            await ao_client.connect()
            await dio_client.connect()
            for i in range(config.NUM_AO):
                await ao_client.write_register(address=config.AO_BASE + i, value=0, device_id=config.DEVICE_ID)
            for ch in [config.DO_L_FWD, config.DO_L_REV, config.DO_R_FWD, config.DO_R_REV,
                       config.DO_PUSH_R1, config.DO_PUSH_R2, config.DO_PUSH_E1, config.DO_PUSH_E2]:
                await dio_client.write_coil(address=config.DO_BASE + ch, value=False, device_id=config.DEVICE_ID)
            ao_client.close()
            dio_client.close()
            print("[BRAKE] Direct hardware zero: AO=0V, motor DO=OFF")
        except Exception as e:
            print(f"[BRAKE] Direct write failed ({e}), falling back to queue")
            await motion.set_brake(state)
            await asyncio.sleep(0.3)

    def _reset_rfid_state():
        print("[SYSTEM] Hard Reset: Menguras memori untuk putaran baru...")

        # Reset semua target kecepatan dan status mode kembali ke default
        state.speed_mode = "NORMAL"
        state.target_speed_mps = 0.0

        # Kuras sisa antrean tag RFID lama
        while not state.rfid_queue.empty():
            try:
                state.rfid_queue.get_nowait()
            except Exception:
                pass

        # Kuras sisa antrean posisi garis magnet (sensor) lama
        while not state.sensor_queue.empty():
            try:
                state.sensor_queue.get_nowait()
            except Exception:
                pass

    while True:
        if state.latest_di is None:
            await asyncio.sleep(0.01)
            continue

        di                = state.latest_di
        ui_requested_mode = state.ui_requested_mode
        ui_active         = (state.ui_nav_cmd.lower() != "idle") or \
                            (state.ui_pusher_cmd.lower() != "idle") or \
                            (ui_requested_mode == "manual")
        emergency_safe    = not di[config.DI_EMERGENCY]

        # Pembacaan tombol fisik
        switch_manual  = di[config.DI_MODE_SWITCH]
        btn_start      = di[config.DI_START]
        btn_reset      = di[config.DI_RESET]

        start_rising = btn_start and not last_start
        last_start   = btn_start

        # -- RESET debounce: only trigger after RESET_DEBOUNCE_TICKS consecutive ticks --
        if btn_reset:
            reset_debounce_count += 1
        else:
            reset_debounce_count = 0
        reset_rising = (reset_debounce_count == RESET_DEBOUNCE_TICKS)
        last_reset   = btn_reset

        # -- Lidar Area DO Control (DO 14 & 15) ----------------------------------
        l_area = state.ui_lidar_area.lower()
        target_do6 = (l_area == "area 1") and state.ui_lidar_safety
        target_do7 = (l_area == "area 2") and state.ui_lidar_safety

        if state.latest_do[config.DO_LIDAR_A1] != target_do6: await state.do_queue.put((config.DO_LIDAR_A1, target_do6))
        if state.latest_do[config.DO_LIDAR_A2] != target_do7: await state.do_queue.put((config.DO_LIDAR_A2, target_do7))

        # ----------------------------------------------------------------------
        #  EMERGENCY
        # ----------------------------------------------------------------------

        if not emergency_safe:
            if current_mode != "emergency":
                print("!! EMERGENCY – all motion stopped")
                state.push_event("EMERGENCY", "E-Stop pressed", "err")
                await _cancel_active()
                await _flush_and_brake()
                _reset_rfid_state()
                state.emergency_active = True
                current_mode = "emergency"
                state.current_mode = current_mode
            await asyncio.sleep(0.01)
            continue

        # ----------------------------------------------------------------------
        #  EMERGENCY RECOVERY
        # ----------------------------------------------------------------------

        if current_mode == "emergency":
            if not emergency_safe:
                await asyncio.sleep(0.01)
                continue

            print("Emergency dilepas! Otomatis reset ke STANDBY.")
            state.push_event("EMERGENCY OFF", "released", "ok")
            state.emergency_active = False

            if switch_manual or ui_active:
                print("Entering MANUAL.")
                await _flush_and_idle()
                active_task  = asyncio.create_task(manual_mode(state))
                current_mode = "manual"
                state.current_mode = current_mode
            else:
                print("Entering STAND BY. Press START to run AUTO.")
                await _flush_and_idle()
                current_mode = "standby"
                state.ui_requested_mode = "idle"
                state.current_mode = current_mode
            state.ui_requested_mode = "idle"

            await asyncio.sleep(0.01)
            continue

        # ----------------------------------------------------------------------
        #  NORMAL TRANSITIONS
        # ----------------------------------------------------------------------

        if current_mode is None:
            if switch_manual or ui_active:
                print("Startup: MANUAL")
                state.push_event("STARTUP", "MANUAL mode", "info")
                active_task  = asyncio.create_task(manual_mode(state))
                current_mode = "manual"
                state.current_mode = current_mode
                state.ui_requested_mode = "idle"
            else:
                print("Startup: AUTO selector – STAND BY. Press START.")
                state.push_event("STARTUP", "STANDBY", "info")
                current_mode = "standby"
                state.current_mode = current_mode

        elif (switch_manual or ui_active) and current_mode == "standby":
            print("Mode switch: MANUAL")
            state.push_event("MODE", "STANDBY→MANUAL", "info")
            await _cancel_active()
            await _flush_and_idle()
            _reset_rfid_state()
            active_task  = asyncio.create_task(manual_mode(state))
            current_mode = "manual"
            state.current_mode = current_mode
            state.ui_requested_mode = "idle"

        elif (switch_manual or ui_active) and current_mode in ("running", "autotune"):
            print("Manual override during AUTO/AUTOTUNE – switching to MANUAL.")
            state.autotune_request = False
            state.push_event("MODE", f"{'AUTOTUNE' if current_mode == 'autotune' else 'AUTO'}→MANUAL (override)", "warn")
            await _cancel_active()
            await _flush_and_idle()
            _reset_rfid_state()
            active_task  = asyncio.create_task(manual_mode(state))
            current_mode = "manual"
            state.current_mode = current_mode
            state.ui_requested_mode = "idle"

        elif not switch_manual and not ui_active and current_mode == "manual":
            print("Mode switch: AUTO – STAND BY. Place AGV on tape and press START.")
            state.push_event("MODE", "MANUAL→STANDBY", "info")
            await _cancel_active()
            await _flush_and_idle()
            current_mode = "standby"
            state.current_mode = current_mode
            state.ui_requested_mode = "idle"

        elif current_mode == "standby" and (start_rising or ui_requested_mode == "running"):
            tape_present  = False
            latest_sensor = None
            while not state.sensor_queue.empty():
                latest_sensor = state.sensor_queue.get_nowait()
            if latest_sensor is not None:
                tape_present = latest_sensor.get("tape_detected", False)
                await state.sensor_queue.put(latest_sensor)

            if not tape_present:
                print("START ignored – tape not detected. Place AGV on tape first.")
                state.push_event("START IGNORED", "no tape", "warn")
                state.ui_requested_mode = "idle"
            else:
                print("START – launching AUTO mode.")
                state.push_event("START", "AUTO mode launched", "ok")
                active_task  = asyncio.create_task(auto_mode(state))
                current_mode = "running"
                state.current_mode = current_mode
                state.ui_requested_mode = "idle"

        elif current_mode == "standby" and state.autotune_request:
            # PID auto-tune (relay test) on a straight tape - see autotune.py.
            tape_present  = False
            latest_sensor = None
            while not state.sensor_queue.empty():
                latest_sensor = state.sensor_queue.get_nowait()
            if latest_sensor is not None:
                tape_present = latest_sensor.get("tape_detected", False)
                await state.sensor_queue.put(latest_sensor)

            if not tape_present:
                print("AUTOTUNE ignored – tape not detected. Place AGV on tape first.")
                state.push_event("AUTOTUNE", "ignored - no tape", "warn")
                state.autotune_status.update(autotune.new_status())
                state.autotune_status["phase"] = "failed"
                state.autotune_status["message"] = "Tape not detected - place the AGV on a straight tape first"
                state.autotune_request = False
            else:
                print("AUTOTUNE START – launching relay test.")
                active_task  = asyncio.create_task(autotune.autotune_mode(state))
                current_mode = "autotune"
                state.current_mode = current_mode
                state.ui_requested_mode = "idle"

        elif current_mode == "autotune" and (reset_rising or ui_requested_mode == "standby"
                                             or not state.autotune_request):
            print("AUTOTUNE END – returning to STAND BY.")
            state.autotune_request = False
            state.push_event("AUTOTUNE", "end → STANDBY", "info")
            await _cancel_active()
            await _flush_and_idle()
            _reset_rfid_state()
            current_mode = "standby"
            state.current_mode = current_mode
            state.ui_requested_mode = "idle"

        elif current_mode == "autotune" and (start_rising or ui_requested_mode == "running"):
            # START / START AUTO are ignored while the test runs.
            state.ui_requested_mode = "idle"

        elif current_mode == "running" and (start_rising or ui_requested_mode == "running"):
            state.push_event("START (running)", "already running", "info")
            state.ui_requested_mode = "idle"

        elif current_mode == "running" and (reset_rising or ui_requested_mode == "standby"):
            print("RESET/UI STOP – stopping AUTO, returning to STAND BY.")
            state.push_event("RESET", "AUTO→STANDBY", "warn")
            await _cancel_active()
            await _flush_and_idle()
            _reset_rfid_state()
            current_mode = "standby"
            state.current_mode = current_mode
            print("STAND BY. Press START to run again.")
            state.ui_requested_mode = "idle"

        await asyncio.sleep(0.01)
