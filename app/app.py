import time
from flask import Flask, render_template, jsonify, request
import sys
import os
import psutil
import subprocess

# Menambahkan direktori induk ke path untuk memungkinkan impor dari direktori sebelah
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))
import config

# Objek state global ini akan diisi oleh fungsi run_server
_state = None
app = Flask(__name__)

def run_server(state):
    """
    Titik masuk yang dipanggil oleh main.py di thread terpisah.
    Berbagi objek utama AMRState.
    """
    global _state
    _state = state
    print("Starting Flask server on http://0.0.0.0:8000")
    # Gunakan 'waitress' atau 'gunicorn' di lingkungan produksi, bukan app.run
    app.run(host='0.0.0.0', port=8000, debug=False)

@app.route('/')
def index():
    """Menyajikan halaman monitor utama."""
    return render_template('index.html')

@app.route('/api/pusher', methods=['POST'])
def api_pusher():
    """Menerima perintah kontrol pusher dari UI (up, down, idle)."""
    if not _state:
        return jsonify({"status": "error"}), 503
    
    data = request.json
    cmd = data.get("command", "idle").lower()
    _state.ui_pusher_cmd = cmd
    
    return jsonify({"status": "ok", "received": cmd})

@app.route('/api/lidar', methods=['POST'])
def api_lidar():
    """Menerima perintah pemilihan area Lidar dari UI."""
    if not _state:
        return jsonify({"status": "error"}), 503
    
    data = request.json
    area = data.get("area", "none").lower() # "none", "area 1", "area 2"
    _state.ui_lidar_area = area
    
    return jsonify({"status": "ok", "area": area})

@app.route('/api/lidar_safety', methods=['POST'])
def api_lidar_safety():
    """Menerima perintah Master Switch Lidar Safety dari UI."""
    if not _state:
        return jsonify({"status": "error"}), 503
    
    data = request.json
    # active = data.get("active", True)
    _state.ui_lidar_safety = False # Paksa Lidar selalu OFF karena belum dipakai
    
    return jsonify({"status": "ok", "active": False, "message": "Lidar temporarily disabled"})

@app.route('/api/joystick', methods=['POST'])
def api_joystick():
    """Menerima perintah pergerakan dari UI (Joystick)."""
    if not _state:
        return jsonify({"status": "error"}), 503
    
    data = request.json
    cmd = data.get("command", "idle") # forward, reverse, left, right, stop, idle
    _state.ui_nav_cmd = cmd
    
    return jsonify({"status": "ok", "received": cmd})

@app.route('/api/set_mode', methods=['POST'])
def api_set_mode():
    """Menerima permintaan perubahan mode dari UI."""
    if not _state:
        return jsonify({"status": "error"}), 503
    
    data = request.json
    mode = data.get("mode", "idle").lower() # "manual", "standby", "running" (for auto), "idle"
    _state.ui_requested_mode = mode
    
    return jsonify({"status": "ok", "requested_mode": mode})

@app.route('/api/speed', methods=['POST'])
def api_speed():
    """Menerima perintah pengaturan kecepatan dari UI."""
    if not _state:
        return jsonify({"status": "error"}), 503
    
    data = request.json
    mode = data.get("mode", "NORMAL").upper()
    if mode in ["EXTRA_SLOW", "SLOW", "NORMAL", "HIGH", "MAXIMUM"]:
        _state.speed_mode = mode
        return jsonify({"status": "ok", "speed_mode": mode})
    return jsonify({"status": "error", "message": "Invalid mode"}), 400

@app.route('/api/restart', methods=['POST'])
def api_restart():
    """Restart program AGV menggunakan script bash terpisah.
    
    Kita tidak bisa langsung pkill dari sini karena proses Flask ada di dalam
    main.py  pkill akan membunuh dirinya sendiri sebelum nohup sempat jalan.
    Solusi: tulis script .sh sementara lalu jalankan via setsid (session baru),
    sehingga proses anak benar-benar terpisah dari Flask.
    """
    try:
        script_dir = "/home/igp-amr/Documents/AGV DC/"
        # Tulis script restart sementara
        restart_script = "/tmp/agv_restart.sh"
        with open(restart_script, 'w') as f:
            f.write("#!/bin/bash\n")
            f.write("sleep 2\n")                          # Beri waktu Flask kirim response
            f.write("pkill -f main.py\n")                 # Kill proses lama
            f.write("sleep 2\n")                          # Tunggu proses benar-benar mati
            f.write(f'cd "{script_dir}"\n')
            f.write("export DISPLAY=:0\n")
            f.write("export XAUTHORITY=/home/igp-amr/.Xauthority\n")
            f.write("nohup /usr/bin/python3 main.py > /tmp/agv_output.log 2>&1 &\n")
        
        import stat
        os.chmod(restart_script, stat.S_IRWXU | stat.S_IRGRP | stat.S_IROTH)
        
        # setsid: jalankan di session baru, benar-benar terpisah dari proses Flask
        subprocess.Popen(
            ["setsid", "bash", restart_script],
            close_fds=True,
            start_new_session=True
        )
        return jsonify({"status": "ok", "message": "Restarting AGV program..."})
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500

@app.route('/api/event_history')
def api_event_history():
    """Live event history dari state.event_history."""
    if not _state:
        return jsonify({"events": []}), 503
    events = getattr(_state, 'event_history', [])
    return jsonify({"events": events[:100]})  # 100 terbaru

@app.route('/log')
def log_page():
    return render_template('log.html')

@app.route('/params')
def params_page():
    return render_template('params.html')

@app.route('/api/connection_enable', methods=['POST'])
def api_connection_enable():
    if not _state:
        return jsonify({"status": "error"}), 503
    data    = request.json
    name    = data.get("connection", "").lower()
    enabled = bool(data.get("enabled", True))
    if name in ("dio", "ao", "can", "rfid"):
        if not hasattr(_state, 'connection_enabled'):
            _state.connection_enabled = {"dio": True, "ao": True, "can": True, "rfid": True}
        _state.connection_enabled[name] = enabled
        return jsonify({"status": "ok", "connection": name, "enabled": enabled})
    return jsonify({"status": "error", "message": "Unknown connection"}), 400

@app.route('/api/params', methods=['GET'])
def api_params_get():
    try:
        base_dir   = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
        param_path = os.path.join(base_dir, 'parameters.json')
        with open(param_path, 'r') as f:
            import json as _json
            data = _json.load(f)
        return jsonify({"status": "ok", "data": data})
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500

@app.route('/api/params', methods=['POST'])
def api_params_post():
    try:
        base_dir   = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
        param_path = os.path.join(base_dir, 'parameters.json')
        new_data   = request.json
        if not new_data:
            return jsonify({"status": "error", "message": "No data"}), 400
        import shutil, datetime as _dt, json as _json
        shutil.copy2(param_path, param_path + '.' + _dt.datetime.now().strftime('%Y%m%d_%H%M%S') + '.bak')
        with open(param_path, 'w') as f:
            _json.dump(new_data, f, indent=2)
        return jsonify({"status": "ok", "message": "Saved. Restart program to apply changes."})
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500

# ── PID auto-tune (relay test, see autotune.py) ─────────────────────────────

_AUTOTUNE_LIMITS = {          # key: (min, max)
    "relay_rpm":    (5.0, 400.0),
    "hyst_mm":      (0.5, 10.0),
    "err_limit_mm": (10.0, 80.0),
    "max_s":        (10.0, 120.0),
    "cycles":       (2, 10),
}
_GAIN_LIMITS = {"KP": (0.0, 100.0), "TD": (0.0, 5.0), "N": (1.0, 50.0)}   # by key prefix


@app.route('/api/autotune', methods=['GET'])
def api_autotune_status():
    if not _state:
        return jsonify({"error": "AGV state not initialized"}), 503
    import autotune
    return jsonify({"mode": _state.current_mode,
                    "running": _state.current_mode == "autotune",
                    "modes": {m: {"speed": getattr(config, info[0]),
                                  "keys": list(info[1][:3]),
                                  "current": {k: getattr(config, k) for k in info[1][:3]}}
                              for m, info in autotune.MODE_INFO.items()},
                    "defaults": autotune.DEFAULTS,
                    **_state.autotune_status})


@app.route('/api/autotune/start', methods=['POST'])
def api_autotune_start():
    if not _state:
        return jsonify({"status": "error", "message": "AGV state not initialized"}), 503
    import autotune, math
    if _state.current_mode != "standby":
        return jsonify({"status": "error",
                        "message": f"AGV must be in STANDBY (now {_state.current_mode})."}), 409
    if _state.autotune_request:
        return jsonify({"status": "error", "message": "Auto-tune already requested."}), 409
    data = request.get_json(silent=True) or {}
    mode = str(data.get("speed_mode", "HIGH")).upper()
    if mode not in autotune.MODE_INFO:
        return jsonify({"status": "error",
                        "message": f"speed_mode must be one of {sorted(autotune.MODE_INFO)}"}), 400
    params = {"speed_mode": mode}
    for k, (lo, hi) in _AUTOTUNE_LIMITS.items():
        try:
            v = float(data.get(k, autotune.DEFAULTS[k]))
        except (TypeError, ValueError):
            return jsonify({"status": "error", "message": f"{k} must be a number"}), 400
        if not math.isfinite(v) or not (lo <= v <= hi):
            return jsonify({"status": "error", "message": f"{k} must be between {lo:g} and {hi:g}"}), 400
        params[k] = int(v) if k == "cycles" else v
    _state.autotune_params = params
    _state.autotune_status.update(autotune.new_status())
    _state.autotune_status["phase"] = "starting"
    _state.autotune_status["message"] = "Waiting for the mode manager..."
    _state.autotune_request = True
    print(f"[AUTOTUNE] start requested via HMI: {params}")
    return jsonify({"status": "ok", "params": params})


@app.route('/api/autotune/stop', methods=['POST'])
def api_autotune_stop():
    if not _state:
        return jsonify({"status": "error", "message": "AGV state not initialized"}), 503
    _state.autotune_request = False
    return jsonify({"status": "ok"})


@app.route('/api/autotune/apply', methods=['POST'])
def api_autotune_apply():
    """Save one suggested gain set to parameters.json (with a timestamped backup)
    and load it into the running program, so it is active without a restart."""
    if not _state:
        return jsonify({"status": "error", "message": "AGV state not initialized"}), 503
    import autotune, math, json as _json, shutil, datetime as _dt
    if _state.current_mode == "autotune":
        return jsonify({"status": "error", "message": "Wait until the test has finished."}), 409
    values = (request.get_json(silent=True) or {}).get("values")
    allowed = {k for info in autotune.MODE_INFO.values() for k in info[1][:3]}
    if not isinstance(values, dict) or not values:
        return jsonify({"status": "error", "message": "No values given"}), 400
    clean = {}
    for k, v in values.items():
        if k not in allowed:
            return jsonify({"status": "error", "message": f"{k} is not a tunable gain"}), 400
        try:
            v = float(v)
        except (TypeError, ValueError):
            return jsonify({"status": "error", "message": f"{k} must be a number"}), 400
        prefix = k.split("_")[0]
        lo, hi = _GAIN_LIMITS[prefix]
        if not math.isfinite(v) or not (lo <= v <= hi) or (prefix != "TD" and v <= 0):
            return jsonify({"status": "error", "message": f"{k}={v} is outside {lo:g}..{hi:g}"}), 400
        clean[k] = v
    try:
        base_dir   = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
        param_path = os.path.join(base_dir, 'parameters.json')
        with open(param_path, 'r') as f:
            params = _json.load(f)
        for k in clean:
            if k not in params.get("pid_tuning", {}):
                return jsonify({"status": "error", "message": f"{k} not found in parameters.json"}), 400
        shutil.copy2(param_path, param_path + '.' + _dt.datetime.now().strftime('%Y%m%d_%H%M%S') + '.bak')
        for k, v in clean.items():
            params["pid_tuning"][k] = v
        with open(param_path, 'w') as f:
            _json.dump(params, f, indent=2)
        for k, v in clean.items():          # live: auto_mode reads config each cycle
            setattr(config, k, v)
        _state.push_event("AUTOTUNE", "applied " + ", ".join(f"{k}={v:g}" for k, v in clean.items()), "ok")
        return jsonify({"status": "ok", "applied": clean})
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500


@app.route('/can')
def can_page():
    return render_template('can.html')


@app.route('/rfid')
def rfid_page():
    return render_template('rfid.html')


@app.route('/api/can')
def api_can():
    """CAN bus / MGS1600 diagnostics (read-only)."""
    if not _state:
        return jsonify({"error": "AGV state not initialized"}), 503
    now = time.time()
    cs = dict(_state.can_stats)
    last_rx = _state.can_last_rx
    flags = cs.get("last_flags")
    return jsonify({
        "now": now,
        "ok": (now - last_rx) < config.CAN_TIMEOUT if last_rx else False,
        "age_s": round(now - last_rx, 2) if last_rx else None,
        "stats": cs,
        "uptime_s": round(now - cs["connected_at"], 1) if cs.get("connected") and cs.get("connected_at") else 0,
        "config": {"port": config.CAN_PORT, "baud": config.CAN_BAUD, "node_id": config.CAN_NODE_ID,
                   "cob_id": config.SENSOR_COB_ID, "timeout_s": config.CAN_TIMEOUT},
        "sensor": _state.latest_sensor_data,
        "flags_bits": [bool(flags & (1 << i)) for i in range(8)] if flags is not None else None,
    })


@app.route('/api/rfid')
def api_rfid():
    """RFID reader diagnostics, tag history and the tag -> command map (read-only)."""
    if not _state:
        return jsonify({"error": "AGV state not initialized"}), 503
    now = time.time()
    last_rx = _state.rfid_last_rx
    cmds = [{"tag": t, "command": c} for t, c in config.RFID_COMMANDS.items()]
    return jsonify({
        "now": now,
        "ok": (now - last_rx) < 5.0 if last_rx else False,
        "age_s": round(now - last_rx, 1) if last_rx else None,
        "latest_tag": _state.latest_rfid_tag,
        "stats": dict(_state.rfid_stats),
        "config": {"ip": config.RFID_IP, "port": config.RFID_PORT},
        "speed_mode": _state.speed_mode,
        "history": _state.rfid_history[:60],
        "commands": cmds,
    })


@app.route('/api/log_data')
def api_log_data():
    if not _state:
        return jsonify({"error": "AGV state not initialized"}), 503
    now = time.time()
    if not hasattr(_state, 'connection_enabled'):
        _state.connection_enabled = {"dio": True, "ao": True, "can": True, "rfid": True}
    import glob
    log_rows = []
    try:
        base_dir  = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
        log_files = sorted(glob.glob(os.path.join(base_dir, 'agv_pid_log_*.csv')))
        if log_files:
            with open(log_files[-1], 'r') as f:
                import csv as csv_mod
                log_rows = list(csv_mod.DictReader(f))[-100:]
    except Exception:
        pass
    return jsonify({
        "timestamp":        now,
        "agv_mode":         _state.current_mode,
        "speed_mode":       _state.speed_mode,
        "emergency_active": _state.emergency_active,
        "target_speed":     round(_state.target_speed_mps, 3),
        "magnet_offset":    _state.magnet_offset,
        "latest_rfid":      _state.latest_rfid_tag,
        "connections": {
            "dio":  {"ok": (now-_state.dio_last_rx)<2.0,  "last_seen": round(_state.dio_last_rx,2)},
            "ao":   {"ok": (now-_state.ao_last_write)<2.0, "last_seen": round(_state.ao_last_write,2)},
            "can":  {"ok": (now-_state.can_last_rx)<0.5,   "last_seen": round(_state.can_last_rx,2)},
            "rfid": {"ok": (now-_state.rfid_last_rx)<5.0,  "last_seen": round(_state.rfid_last_rx,2)},
        },
        "sensor":   _state.latest_sensor_data,
        "di":       _state.latest_di,
        "do":       _state.latest_do,
        "ao":       _state.latest_ao,
        "pid_log":  log_rows,
        "events":   getattr(_state, 'event_history', [])[:50],
    })

@app.route('/api/status')
def api_status():
    """Menyediakan objek JSON dengan status lengkap AGV saat ini."""
    if not _state:
        return jsonify({"error": "AGV state not initialized"}), 503

    now = time.time()

    # --- Ambil Performa Sistem ---
    system_stats = {"cpu": 0, "ram": 0, "temp": 0, "disk": 0, "hz": 0, "uptime": 0, "latency": 0}
    try:
        system_stats["cpu"] = int(psutil.cpu_percent())
        system_stats["ram"] = int(psutil.virtual_memory().percent)
        system_stats["disk"] = int(psutil.disk_usage('/').percent)
        system_stats["uptime"] = int(now - _state.start_time)
        system_stats["hz"] = round(_state.loop_hz, 1)
        system_stats["latency"] = int((now - _state.dio_last_rx) * 1000) if _state.dio_last_rx > 0 else 0

        # Membaca suhu CPU (Thermal Zone 0 biasanya CPU)
        if os.path.exists("/sys/class/thermal/thermal_zone0/temp"):
            with open("/sys/class/thermal/thermal_zone0/temp", "r") as f:
                system_stats["temp"] = int(int(f.read()) / 1000)
    except:
        pass

    # --- Tentukan status koneksi berdasarkan timestamp pesan terakhir ---
    # Gunakan timeout 2 detik untuk Modbus/RFID, gunakan timeout yang dikonfigurasi untuk CAN
    dio_ok = (now - _state.dio_last_rx) < 2.0
    ao_ok  = (now - _state.ao_last_write) < 2.0
    can_ok = (now - _state.can_last_rx) < config.CAN_TIMEOUT
    rfid_ok = (now - _state.rfid_last_rx) < 5.0 # RFID bisa lebih lambat melaporkan

    # --- Siapkan data DI/DO dengan nama untuk channel utama ---
    di_names = {v: k.replace('DI_', '') for k, v in config.__dict__.items() if k.startswith('DI_')}
    do_names = {v: k.replace('DO_', '') for k, v in config.__dict__.items() if k.startswith('DO_')}
    # Tambahkan label default untuk pin motor jika tidak didefinisikan di config
    motor_labels = {
        config.DO_L_FWD: "L_FWD", config.DO_L_REV: "L_REV", config.DO_L_BRK: "L_BRK", 
        config.DO_R_FWD: "R_FWD", config.DO_R_REV: "R_REV", config.DO_R_BRK: "R_BRK"
    }
    # Tambahkan label untuk pusher (DO 10, 11, 12, 13)
    pusher_labels = {
        config.DO_PUSH_R1: "PUSH_UP_1", config.DO_PUSH_R2: "PUSH_UP_2", 
        config.DO_PUSH_E1: "PUSH_DWN_1", config.DO_PUSH_E2: "PUSH_DWN_2"
    }
    # Label Lidar Area (DO 6 & 7) sesuai instruksi
    lidar_do_labels = {config.DO_LIDAR_A1: "Lidar Area 1", config.DO_LIDAR_A2: "Lidar Area 2"}
    do_names.update(motor_labels)
    do_names.update(pusher_labels)
    do_names.update(lidar_do_labels)

    # Tambahkan label Lidar Safety (DI 12 & 13) sesuai instruksi
    di_names.update({12: "Lidar Outer", 13: "Lidar Middle & Inner"})

    di_list = []
    # Pastikan selalu mengembalikan 16 channel DI (sesuai NUM_DI)
    di_bits = _state.latest_di if _state.latest_di is not None else [False] * config.NUM_DI
    for i in range(config.NUM_DI):
        bit_val = di_bits[i] if i < len(di_bits) else False
        di_list.append({"channel": i, "name": di_names.get(i, ""), "state": bit_val})

    do_list = []
    # Pastikan selalu mengembalikan 16 channel DO (sesuai NUM_DO)
    for i in range(config.NUM_DO):
        bit_val = _state.latest_do[i] if i < len(_state.latest_do) else False
        do_list.append({"channel": i, "name": do_names.get(i, ""), "state": bit_val})

    # --- Siapkan data AO dengan nama ---
    ao_names = {0: "LEFT_V", 1: "RIGHT_V"}
    ao_list = []
    for i, value in enumerate(_state.latest_ao):
        ao_list.append({"channel": i, "name": ao_names.get(i), "value": value})

    # --- Buat respons JSON akhir ---
    response_data = {
        "connections": {
            "dio": {"connected": dio_ok, "last_seen": _state.dio_last_rx},
            "ao":  {"connected": ao_ok, "last_seen": _state.ao_last_write},
            "can": {"connected": can_ok, "last_seen": _state.can_last_rx},
            "rfid": {"connected": rfid_ok, "last_seen": _state.rfid_last_rx},
        },
        "digital_inputs": di_list,
        "digital_outputs": do_list,
        "analog_outputs": ao_list,
        "sensors": {
            "can": _state.latest_sensor_data,
            "rfid_tag": _state.latest_rfid_tag,
        },
        "lidar": {
            "area": _state.ui_lidar_area,
            "safety_active": _state.ui_lidar_safety,
            "slowdown_active": _state.latest_di[12] if _state.latest_di and len(_state.latest_di) > 12 else False,
            "stopgo_active": _state.latest_di[13] if _state.latest_di and len(_state.latest_di) > 13 else False,
        },
        "agv_mode":         _state.current_mode,
        "speed_mode":       _state.speed_mode,
        "emergency_active": _state.emergency_active,
        "ui_requested_mode": _state.ui_requested_mode,
        "base_speed":       round(_state.target_speed_mps, 3),
        "travel_distance":  round(_state.auto_travel_distance, 2),
        "magnet_offset":    _state.magnet_offset,
        "magnet_filtering": abs(_state.magnet_offset) > config.NEAR_LOSS_START,
        "system_stats":     system_stats,
        "server_time":      now,
    }
    return jsonify(response_data)