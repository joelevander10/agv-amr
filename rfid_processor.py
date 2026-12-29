"""
rfid_processor.py – RFID Command Interpreter
=============================================
Consumes tags from state.rfid_queue and translates them into state flag
changes that auto_mode acts on each control cycle.

Tag -> command mapping lives entirely in parameters.json (rfid_commands).
To add a new tag: add an entry to rfid_commands in parameters.json.
To add a new command behaviour: add an elif branch in _execute_command().
No other files need to change.
"""

import asyncio
import time
import config

async def rfid_processor(state):

    async def _execute_command(cmd: str, tag_id: str):

        if cmd == "RF_CMD_EXTRA_SLOW":
            state.speed_mode = "EXTRA_SLOW"
            state.push_event("RFID", f"tag={tag_id} → EXTRA_SLOW", "info")
            print(f"[RFID] CMD_EXTRA_SLOW – speed -> EXTRA_SLOW ({config.AUTO_TARGET_EXTRA_SLOW_SPEED} m/s)")

        elif cmd == "RF_CMD_SLOW":
            state.speed_mode = "SLOW"
            state.push_event("RFID", f"tag={tag_id} → SLOW", "info")
            print(f"[RFID] CMD_SLOW – speed -> SLOW ({config.AUTO_TARGET_SLOW_SPEED} m/s)")

        elif cmd == "RF_CMD_NORM":
            state.speed_mode = "NORMAL"
            state.push_event("RFID", f"tag={tag_id} → NORMAL", "info")
            print(f"[RFID] CMD_NORM – speed -> NORMAL ({config.AUTO_TARGET_NORMAL_SPEED} m/s)")

        elif cmd == "RF_CMD_FAST":
            state.speed_mode = "HIGH"
            state.push_event("RFID", f"tag={tag_id} → HIGH", "info")
            print(f"[RFID] CMD_FAST – speed -> HIGH ({config.AUTO_TARGET_HIGH_SPEED} m/s)")

        elif cmd == "RF_CMD_MAX":
            state.speed_mode = "MAXIMUM"
            state.push_event("RFID", f"tag={tag_id} → MAXIMUM", "info")
            print(f"[RFID] CMD_MAX – speed -> MAXIMUM ({config.AUTO_TARGET_MAXIMUM_SPEED} m/s)")

        elif cmd == "RF_CMD_TRACK_LEFT":
            state.branch_direction = "left"
            state.push_event("RFID", f"tag={tag_id} → TRACK_LEFT", "info")
            print("[RFID] CMD_TRACK_LEFT – cabang berikutnya belok KIRI")

        elif cmd == "RF_CMD_TRACK_RIGHT":
            state.branch_direction = "right"
            state.push_event("RFID", f"tag={tag_id} → TRACK_RIGHT", "info")
            print("[RFID] CMD_TRACK_RIGHT – cabang berikutnya belok KANAN")

        elif cmd == "RF_CMD_STOP":
            # Minta Mode Manager membatalkan Auto Mode secara bersih via queue
            state.ui_requested_mode = "standby"
            # Reset PID state agar integral tidak menumpuk ke run berikutnya
            state.pid_reset_requested = True
            state.push_event("RFID STOP", f"tag={tag_id}", "warn")
            print("[RFID] CMD_STOP – mode -> STANDBY")

        elif cmd == "RF_CMD_STOP_GO":
            state.push_event("RFID", f"tag={tag_id} STOP_GO (not impl)", "warn")
            print("[RFID] CMD_STOP_GO – [NOT YET IMPLEMENTED]")

        elif cmd == "RF_CMD_HOME":
            state.push_event("RFID", f"tag={tag_id} HOME (not impl)", "warn")
            print("[RFID] CMD_HOME – [NOT YET IMPLEMENTED]")

        elif cmd == "RF_CMD_PIN_UP":
            state.ui_pusher_cmd = "up"
            state.push_event("RFID", f"tag={tag_id} → PIN UP", "info")
            print("[RFID] CMD_PIN_UP – sequence pusher UP")

        elif cmd == "RF_CMD_PIN_DOWN":
            state.ui_pusher_cmd = "down"
            state.push_event("RFID", f"tag={tag_id} → PIN DOWN", "info")
            print("[RFID] CMD_PIN_DOWN – sequence pusher DOWN")

        else:
            print(f"[RFID] Unknown command '{cmd}' – no action.")

    def _log_tag(tag_id, cmd, result):
        try:
            dec = int(tag_id, 16)
        except ValueError:
            dec = None
        import datetime
        state.rfid_history.insert(0, {"t": datetime.datetime.now().strftime('%H:%M:%S.%f')[:-3],
                                      "tag": tag_id, "dec": dec, "cmd": cmd, "result": result})
        del state.rfid_history[state._rfid_hist_max:]

    print("[RFID Processor] Started.")

    last_processed_tag = None
    last_tag_time = 0.0

    while True:
        tag_id = await state.rfid_queue.get()
        now = time.time()

        # Timer pembersih memori: jika sensor tidak membaca tag >3 detik
        # (AGV sudah meninggalkan area tag), hapus ingatan agar tag berikutnya bisa dibaca.
        if now - last_tag_time > 3.0:
            last_processed_tag = None

        last_tag_time = now

        # Anti-stuck: abaikan jika membaca tag STOP berulang-ulang di detik yang berdekatan
        if tag_id == "0400" and last_processed_tag == "0400":
            _log_tag(tag_id, None, "ignored (repeat STOP)")
            state.rfid_stats["ignored"] += 1
            continue

        last_processed_tag = tag_id

        cmd = config.RFID_COMMANDS.get(tag_id)
        if cmd is None:
            print(f"[RFID] Unrecognised tag_id: {tag_id} – ignored.")
            state.rfid_stats["unknown"] += 1
            _log_tag(tag_id, None, "unknown tag")
        else:
            await _execute_command(cmd, tag_id)
            _log_tag(tag_id, cmd, "executed")
