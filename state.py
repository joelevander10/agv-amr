import asyncio
import config
import time
import json
import os

class AMRState:
    """
    Holds all shared queues and variables for the AMR.
    Must be instantiated inside an active asyncio event loop.
    """
    def __init__(self):
        # -- Queues for cross-task communication -------------------------------
        self.di_queue     = asyncio.Queue()  # DI readings
        self.rfid_queue   = asyncio.Queue()  # RFID tag reads
        self.sensor_queue = asyncio.Queue()  # CAN magnetic sensor readings
        self.do_queue     = asyncio.Queue()  # commands: (channel_no, state)
        self.ao_queue     = asyncio.Queue()  # commands: (channel_no, voltage)

        self.start_time   = time.time()      # Waktu aplikasi mulai
        self.loop_hz      = 0.0              # Frekuensi aktual loop PID (Hz)

        # -- Hardware state ----------------------------------------------------
        self.latest_di   = None
        self.latest_do   = [False] * config.NUM_DO
        self.latest_ao   = [0.0] * config.NUM_AO
        self.latest_sensor_data = None
        self.latest_rfid_tag = None

        self.dio_last_rx  = 0.0   # timestamp of last DI read
        self.ao_last_write = 0.0  # timestamp of last AO write
        self.can_last_rx  = 0.0   # timestamp of last CAN message received
        self.rfid_last_rx = 0.0   # timestamp of last RFID read

        # -- Emergency flag ----------------------------------------------------
        # Set True by mode_manager when DI_EMERGENCY is triggered.
        # Cleared only after emergency is released.
        # Read by auto_mode as a secondary guard. mode_manager is the primary
        # owner – it cancels active tasks and calls set_brake directly.
        self.emergency_active = False

        # -- Mode state --------------------------------------------------------
        self.current_mode          = None       # None | "manual" | "standby" | "running" | "emergency"
        self.speed_mode            = "NORMAL"   # "EXTRA_SLOW" | "SLOW" | "NORMAL" | "HIGH" | "FAST" | "MAXIMUM"

        # -- UI Integration Fields ---------------------------------------------
        self.target_speed_mps      = 0.0        # Base speed (kecepatan target saat ini)
        self.magnet_offset         = 0.0        # Posisi magnet relatif terhadap center (mm)
        self.ui_nav_cmd            = "idle"     # Perintah navigasi dari Joystick UI
        self.ui_requested_mode     = "idle"     # Mode yang diminta oleh UI ("manual", "standby", "running", "idle")
        self.ui_pusher_cmd         = "idle"     # Perintah Pusher dari UI ("up", "down", "idle")
        self.ui_lidar_area         = "none"     # Area Lidar yang dipilih ("none", "area 1", "area 2")
        self.ui_lidar_safety       = False      # Status Master Switch Lidar (On/Off)

        # -- CSV Logger (dibuka sekali di main.py, dipakai oleh auto_mode) ------
        self.log_file   = None   # file object
        self.log_writer = None   # csv.writer

        # -- Live Event History -----------------------------------------------
        # Ring buffer: maksimal 200 event, diisi oleh mode_manager dan auto_mode
        # Dibaca oleh /api/log_data untuk ditampilkan di HMI live
        self.event_history = []   # list of {"t": timestamp_str, "event": str, "detail": str, "cls": str}
        self._event_max    = 200  # max entries

        def _push_event(event, detail="", cls="info"):
            import datetime
            self.event_history.insert(0, {
                "t":      datetime.datetime.now().strftime('%H:%M:%S.%f')[:-3],
                "event":  event,
                "detail": detail,
                "cls":    cls,
            })
            if len(self.event_history) > self._event_max:
                self.event_history.pop()

        self.push_event = _push_event

        # -- PID Reset Flag ---------------------------------------------------
        # Di-set True oleh rfid_processor (RF_CMD_STOP) atau sumber lain yang
        # menyebabkan AGV berhenti tanpa keluar dari AUTO mode.
        # Di-clear oleh auto_mode setelah reset dieksekusi.
        self.pid_reset_requested   = False

        # -- PID auto-tune (autotune.py), started from the PARAMS page ---------
        self.autotune_request = False   # set by Flask; cleared when the test ends
        self.autotune_params  = {}      # speed_mode, relay_rpm, hyst_mm, err_limit_mm, max_s, cycles
        self.autotune_status  = {"phase": "idle", "message": "", "cycles": 0,
                                 "elapsed_s": 0.0, "params": {}, "result": None}

        # -- CAN / RFID diagnostics (shown on the CAN and RFID pages) ----------
        self.can_stats  = {"channel": None, "connected": False, "frames": 0, "sensor_frames": 0,
                           "other_frames": 0, "short_frames": 0, "reconnects": 0, "rate_hz": 0.0,
                           "last_flags": None, "last_data_hex": "", "last_error": "",
                           "last_other_id": None, "connected_at": 0.0}
        self.rfid_stats = {"connected": False, "frames": 0, "unknown": 0, "ignored": 0, "partial": 0,
                           "reconnects": 0, "last_error": "", "last_frame": "", "connected_at": 0.0}
        self.rfid_history = []   # newest first: {t, tag, dec, cmd, result}
        self._rfid_hist_max = 100

        # -- Connection enable flags (untuk disable koneksi dari UI) -----------
        self.connection_enabled = {
            "dio":  True,
            "ao":   True,
            "can":  True,
            "rfid": True,
        }

        # Load initial distance from parameters.json if exists
        self.auto_travel_distance = 0.0
        try:
            with open('parameters.json', 'r') as f:
                params = json.load(f)
                self.auto_travel_distance = params.get("TOTAL_TRAVEL_DISTANCE", 0.0)
        except Exception as e:
            print(f"Could not load initial distance: {e}")
