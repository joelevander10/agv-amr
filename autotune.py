"""
autotune.py - PID auto-tune for tape following (relay excitation + model fit)
=============================================================================
Started from the web PARAMS page, from STANDBY, with the AGV on a STRAIGHT tape.
Ported from the AGV KIM2A controller and adapted to the DC Supply AGV: same
relay + model-fit method, but the warm-up PID, the wheel mapping and the speed
modes are the ones used by modes.auto_mode here.

Why not plain Ziegler-Nichols: lateral tape following is a double integrator
(steering difference -> turn rate -> sideways offset). Classic relay/ZN rules
assume a self-settling process and give poor gains here. Instead:

1. WARMUP  normal PID following (the mode's CURRENT gains) while ramping to the
           speed of the chosen mode, until the AGV runs straight at that speed.
2. RELAY   the PID is replaced by a small relay: steer +d rpm when the error is
           above +h mm, -d below -h mm. The AGV weaves gently.
3. FIT     from the recorded steering u(t) and tape position e(t) the model
               e'' = -Kg * ( u(t-T) + tauL * u'(t-T) )
           is fitted (least squares, best delay T searched):
               Kg   how strongly steering moves the AGV sideways (mm/s^2 per rpm)
               tauL sensor look-ahead time (sensor distance ahead of the axle / v)
               T    total lag of drivers, motors and sensor (s)
4. DESIGN  PD gains that give the closed loop a chosen damping zeta and natural
           frequency wn (limited by the measured lag T):
               KP = wn^2 / Kg      TD = 2*zeta/wn - tauL      N ~ TD / 0.04 s
           Three choices are offered (calm / recommended / responsive).

Steering convention (same as auto_mode): output u > 0 slows the left wheel and
speeds up the right wheel:  left = base - u,  right = base + u,  e = 0 - pv.

Safety: aborts (brake -> STANDBY) on tape loss, CAN timeout, DI8 stop, lidar
stop zone, RESET, emergency, joystick/manual switch or the web STOP. An error
above err_limit ends the test (the data recorded up to then is still used if
there is enough). RFID speed tags are not acted on (the test uses its own
speed). Gains are only changed when the engineer presses APPLY on the PARAMS
page.

Needs numpy for the fit (pip3 install numpy).
"""
import asyncio
import logging
import math
import time

import config
import motion

logger = logging.getLogger(__name__)

# speed mode -> (target speed attr, gain keys KP / TD / N / V_RED).
# NORMAL shares the SLOW gain set in auto_mode, so tuning NORMAL writes KP_SLOW.
MODE_INFO = {
    "EXTRA_SLOW": ("AUTO_TARGET_EXTRA_SLOW_SPEED",
                   ("KP_EXTRA_SLOW", "TD_EXTRA_SLOW", "N_EXTRA_SLOW", "V_RED_COEF_EXTRA_SLOW")),
    "SLOW":       ("AUTO_TARGET_SLOW_SPEED",
                   ("KP_SLOW", "TD_SLOW", "N_SLOW", "V_RED_COEF_SLOW")),
    "NORMAL":     ("AUTO_TARGET_NORMAL_SPEED",
                   ("KP_SLOW", "TD_SLOW", "N_SLOW", "V_RED_COEF_SLOW")),
    "HIGH":       ("AUTO_TARGET_HIGH_SPEED",
                   ("KP", "TD", "N", "V_RED_COEF")),
    "MAXIMUM":    ("AUTO_TARGET_MAXIMUM_SPEED",
                   ("KP_MAX", "TD_MAX", "N_MAX", "V_RED_COEF_MAX")),
}

# Relay amplitude is in rpm of the motor shaft. A normal PID output on this AGV
# is some tens of rpm, so 40 rpm weaves clearly without throwing the AGV off.
DEFAULTS = {"relay_rpm": 40.0, "hyst_mm": 1.5, "err_limit_mm": 50.0,
            "max_s": 30.0, "cycles": 4}
MIN_RELAY_S = 3.0          # least relay data the fit needs
LEAD_S = 0.3               # relay switches on e + LEAD_S*de/dt (adds weaves -> better fit)
RELAY_S = 10.0             # relay test length when the cycle count is not reached first
# Sensor-noise budget for the proposed N: KP*N is how many rpm a 1 mm jump of
# the reading (MGS1600 reports whole mm) moves each wheel at once. N is capped
# so 1 mm moves each wheel by at most NOISE_BUDGET of the base speed.
NOISE_BUDGET = 0.10
N_MIN = 2.0

# (id, label, damping zeta, wn = factor / T)
DESIGNS = [
    ("calm",        "Calm (least overshoot)",  0.90, 0.20),
    ("recommended", "Recommended",             0.80, 0.30),
    ("responsive",  "Responsive",              0.70, 0.40),
]


def new_status():
    return {"phase": "idle", "message": "", "cycles": 0, "elapsed_s": 0.0,
            "params": {}, "result": None}


def sensor_lookahead_m():
    return float(getattr(config, "SENSOR_LOOKAHEAD_M", 0.076))


# ------------------------------------------------------------------------------
#  Warm-up PID: identical maths to modes.auto_mode (P + I + D on measurement,
#  asymmetric speed-reduction filter), so the warm-up behaves like a real run.
# ------------------------------------------------------------------------------

class _Pid:
    def __init__(self, kp, td, n, v_red):
        self.kp, self.td, self.n, self.v_red = kp, td, n, v_red
        self.alpha = config.DT / ((td / n) + config.DT)
        self.integral = 0.0
        self.last_pv = 0.0
        self.filtered_d = 0.0
        self.last_sr = 0.0

    def compute(self, pv, base_rpm):
        if self.last_pv == 0.0:
            self.last_pv = pv
        e = 0.0 - pv
        p_term = self.kp * e
        if config.TI is not None:
            if abs(e) < config.TI_DEADBAND:
                self.integral += e * config.DT
                self.integral = max(-config.TI_MAX, min(config.TI_MAX, self.integral))
            i_term = self.kp * (1.0 / config.TI) * self.integral
        else:
            i_term = 0.0
        raw_d = -self.kp * self.td * ((pv - self.last_pv) / config.DT)
        self.filtered_d += self.alpha * (raw_d - self.filtered_d)
        output = p_term + i_term + self.filtered_d
        output = max(-config.OUTPUT_CLAMP_RPM, min(config.OUTPUT_CLAMP_RPM, output))

        raw_sr = abs(e * self.v_red) + abs((pv - self.last_pv) / config.DT) * 0.5
        raw_sr = min(raw_sr, base_rpm * config.SR_CAP)
        a = config.SR_ALPHA if raw_sr > self.last_sr else config.SR_ALPHA * 0.3
        sr = self.last_sr + a * (raw_sr - self.last_sr)
        self.last_sr = sr
        self.last_pv = pv
        return base_rpm - sr - output, base_rpm - sr + output, output, self.filtered_d


# ------------------------------------------------------------------------------
#  Model fit and gain design
# ------------------------------------------------------------------------------

def fit_model(ts, us, pvs):
    """Least-squares fit of e = -Kg*(double-int u(t-T)) - Kg*tauL*(int u(t-T)) + y0 + v0*t + c*t^2
    (the t^2 term absorbs a constant side-pull, e.g. a caster or trolley bias).
    Returns dict(kg, tau_l, lag, r2) for the best delay T."""
    import numpy as np
    t = np.asarray(ts) - ts[0]
    dt = 0.01
    tu = np.arange(0.0, t[-1], dt)
    u = np.interp(tu, t, np.asarray(us))
    pv = np.interp(tu, t, np.asarray(pvs))
    best = None
    for lag in np.arange(0.0, 0.41, 0.01):
        ud = np.interp(tu - lag, tu, u, left=u[0])
        i1 = np.cumsum(ud) * dt
        i2 = np.cumsum(i1) * dt
        A = np.column_stack([i2, i1, np.ones_like(tu), tu, tu * tu])
        coef, *_ = np.linalg.lstsq(A, pv, rcond=None)
        res = pv - A @ coef
        sse = float(res @ res)
        if best is None or sse < best[0]:
            best = (sse, lag, coef)
    sse, lag, coef = best
    sst = float(((pv - pv.mean()) ** 2).sum()) or 1e-9
    # Positive steering output REDUCES the error (negative feedback), so the
    # plant gain from u to e is -Kg.
    kg = -float(coef[0])
    tau_l = float(coef[1] / coef[0]) if coef[0] != 0 else float("nan")
    return {"kg": kg, "tau_l": tau_l, "lag": float(lag), "r2": 1.0 - sse / sst}


def design(mode, fit, speed):
    """Only the NET lead (look-ahead minus lag) is identifiable from the data;
    the drive lag is recovered with the known sensor look-ahead
    (SENSOR_LOOKAHEAD_M / speed) and limits how fast the loop may be."""
    keys = MODE_INFO[mode][1]
    kg = fit["kg"]
    tau_net = fit["tau_l"] - fit["lag"]
    tau_geom = sensor_lookahead_m() / max(speed, 0.05)
    t_lag = max(0.05, tau_geom - tau_net)
    base = motion.mps_to_rpm(speed)
    out = []
    for did, label, zeta, f in DESIGNS:
        wn = min(3.0, max(0.5, f / t_lag))
        kp = wn * wn / kg
        td = max(0.0, 2.0 * zeta / wn - tau_net)
        n = min(30.0, max(5.0, td / 0.04)) if td > 0 else getattr(config, keys[2])
        n_cap = NOISE_BUDGET * base / kp if kp > 0 else n
        capped = n > n_cap
        n = max(N_MIN, min(n, n_cap))
        out.append({"id": did, "label": label, "n_capped": capped,
                    "zeta": zeta, "wn": round(wn, 2),
                    "values": {keys[0]: round(kp, 3), keys[1]: round(td, 3), keys[2]: round(n, 1)}})
    return out


def build_result(mode, d, h, ts, us, pvs, periods, amps, speed):
    fit = fit_model(ts, us, pvs)
    tau_net = fit["tau_l"] - fit["lag"]
    lag_est = max(0.0, sensor_lookahead_m() / max(speed, 0.05) - tau_net)
    keys = MODE_INFO[mode][1]
    warn = []
    if not (fit["kg"] > 0):
        warn.append("Fitted gain is not positive - check that the AGV runs forward on the tape "
                    "and the tape is straight; gains are not reliable.")
    if fit["r2"] < 0.7:
        warn.append(f"Model fit is weak (R2 {fit['r2']:.2f}) - repeat on a straighter tape or with a bigger relay.")
    if mode == "NORMAL":
        warn.append("NORMAL uses the same gain set as SLOW (KP_SLOW / TD_SLOW / N_SLOW). "
                    "Applying these also changes SLOW.")
    if lag_est >= 0.35:
        warn.append(f"Drive lag ~ {lag_est:.2f} s is large - the motor drivers react slowly "
                    "(check the drivers' own accel/decel time setting).")
    res = {"mode": mode, "relay_rpm": d, "hyst_mm": h,
           "relay_s": round(ts[-1] - ts[0], 2), "cycles": len(periods),
           "tu_s": round(sum(periods) / len(periods), 2) if periods else None,
           "amplitude_mm": round(sum(amps) / len(amps), 1) if amps else None,
           "kg": round(fit["kg"], 4), "net_lead_s": round(tau_net, 3),
           "lag_s": round(lag_est, 3), "r2": round(fit["r2"], 3),
           "sensor_lookahead_m": sensor_lookahead_m(),
           "current": {k: getattr(config, k) for k in keys[:3]},
           "suggestions": design(mode, fit, speed) if fit["kg"] > 0 else [],
           "warnings": warn}
    if any(s.get("n_capped") for s in res["suggestions"]):
        warn.append(f"N was lowered (noise limit): at {speed:.2f} m/s a large KP would make "
                    "the wheels jump fast/slow on every 1 mm of sensor noise. "
                    f"Each 1 mm now moves a wheel by at most {NOISE_BUDGET * 100:.0f} % of the speed.")
    return res


# ------------------------------------------------------------------------------
#  The mode (runs as a task of mode_manager, like auto_mode)
# ------------------------------------------------------------------------------

async def autotune_mode(state):
    st = state.autotune_status
    p = dict(DEFAULTS)
    p.update(state.autotune_params or {})
    mode = p.get("speed_mode", "HIGH")
    speed_attr, keys = MODE_INFO[mode]
    target_speed = float(getattr(config, speed_attr))
    d, h = float(p["relay_rpm"]), float(p["hyst_mm"])
    err_limit, max_s, want = float(p["err_limit_mm"]), float(p["max_s"]), int(p["cycles"])
    kp, td, n, vred = (getattr(config, k) for k in keys)

    # The AO output is clamped to 5 V. If the mode's speed already needs (nearly)
    # that, the relay has no voltage left to steer with, so the test runs at the
    # highest speed that still leaves headroom and says so in the result.
    speed_note = None
    full_rpm = motion.voltage_to_rpm(5.0)
    cap_rpm = max(0.0, full_rpm - (1.5 * d + 50.0))
    if motion.mps_to_rpm(target_speed) > cap_rpm:
        cap_speed = cap_rpm / motion.mps_to_rpm(1.0)
        speed_note = (f"{mode} ({target_speed:.2f} m/s) needs almost the full 5 V output, which leaves no "
                      f"room to steer. The test ran at {cap_speed:.2f} m/s instead, so these gains are "
                      f"for that speed. At the real {mode} speed steering is stronger, so start with "
                      "the Calm set.")
        target_speed = cap_speed

    st.update(new_status())
    st["params"] = dict(p, speed_mode=mode, target_speed_ms=target_speed)

    def finish(phase, message, result=None):
        st["phase"] = phase
        st["message"] = message
        st["result"] = result
        print(f"[AUTOTUNE] {phase.upper()} - {message}")
        state.push_event("AUTOTUNE", f"{phase}: {message}",
                         "ok" if phase == "done" else ("err" if phase in ("failed", "aborted") else "info"))

    try:
        import numpy  # noqa: F401  (fail early, not after a full run)
    except ImportError:
        finish("failed", "numpy is not installed on the AGV PC - run: pip3 install numpy")
        state.autotune_request = False
        return

    st["phase"] = "warmup"
    st["message"] = f"Accelerating to {target_speed:.2f} m/s ({mode})"
    state.push_event("AUTOTUNE", f"start {mode} @ {target_speed:.2f} m/s, relay +/-{d:.0f} rpm", "info")
    print(f"[AUTOTUNE] start {mode} @ {target_speed:.2f} m/s, relay +/-{d:.0f} rpm, "
          f"hyst {h:.1f} mm, limit {err_limit:.0f} mm")

    pid = _Pid(kp, td, n, vred)
    # Same start-up sequence as auto_mode so the drive relays are in the
    # direction a normal AUTO run uses.
    await motion.idle(state)
    await motion.set_left(state, 0.0)

    t0 = time.time()
    cmd_speed = 0.0
    last_pv = None
    straight_since = None
    ramp_t = None
    relay_u, relay_t0 = 0.0, None
    last_cross, prev_e = None, None
    sig_prev_e, sig_prev_t, de_f = None, None, 0.0
    warm_out = []              # PID output while running straight (side-pull bias)
    u_bias = 0.0
    switches = 0
    cyc_max, cyc_min = -1e9, 1e9
    periods, amps = [], []
    ts, us, pvs = [], [], []
    straight_band = max(10.0, 3 * h, 0.4 * err_limit)

    def finish_with_fit(reason, ok_note=""):
        if relay_t0 is not None and switches < 3:
            finish("failed", f"{reason} - the relay never steered the AGV back to the tape "
                             f"(+/-{d:.0f} rpm is too weak against the side-pull at this speed, "
                             "or the tape is not straight). Increase Relay (rpm), e.g. "
                             f"{min(400, int(d * 2.5))}, and use a straight section.")
            return
        if relay_t0 is None or len(ts) < 2 or ts[-1] - ts[0] < MIN_RELAY_S:
            finish("failed", f"{reason} - not enough relay data (needs {MIN_RELAY_S:.0f} s). "
                             "Use a longer straight tape, a smaller relay or a longer time limit.")
            return
        try:
            r = build_result(mode, d, h, ts, us, pvs, periods[2:] or periods, amps[2:] or amps,
                             target_speed)
            if speed_note:
                r["warnings"].insert(0, speed_note)
            finish("done", f"{reason} - model fitted{ok_note} (R2 {r['r2']})", r)
        except Exception as ex:                      # never crash the mode on a bad fit
            finish("failed", f"Fit failed: {ex}")

    try:
        while True:
            now = time.time()
            st["elapsed_s"] = round(now - t0, 1)

            if state.emergency_active:
                finish("aborted", "Emergency stop"); break
            di = state.latest_di if state.latest_di else [False] * 16
            if di[8]:
                finish("aborted", "DI 8 stop input is on"); break
            if state.ui_lidar_safety and di[13]:
                finish("aborted", "Lidar stop zone is occupied"); break

            if now - t0 > max_s:
                if st["phase"] == "relay":
                    finish_with_fit("Time limit")
                else:
                    finish("failed", f"Time limit ({max_s:.0f} s) reached before the AGV ran straight "
                                     f"at speed (kept within +/-{straight_band:.0f} mm). Use a longer "
                                     "straight tape or a longer time limit.")
                break
            if time.time() - state.can_last_rx > config.CAN_TIMEOUT:
                finish("aborted", "Magnetic sensor (CAN) timeout"); break

            sensor = None
            while not state.sensor_queue.empty():
                sensor = await state.sensor_queue.get()
            if sensor is None:
                await asyncio.sleep(config.DT)
                continue
            if not sensor["tape_detected"]:
                finish("aborted", "Tape lost"); break

            pv = sensor["right_mm"]
            if pv is None:
                await asyncio.sleep(config.DT)
                continue
            last_pv = pv
            e = 0.0 - pv
            state.magnet_offset = pv
            if abs(e) > err_limit:
                if st["phase"] == "relay":
                    finish_with_fit(f"Error reached the {err_limit:.0f} mm limit")
                else:
                    finish("aborted", f"Error {e:+.0f} mm above the {err_limit:.0f} mm limit during warm-up")
                break

            # real-time ramp (sensor frames arrive at their own rate)
            _now = time.perf_counter()
            _rdt = config.DT if ramp_t is None else min(max(_now - ramp_t, 0.0), 0.2)
            ramp_t = _now
            if cmd_speed < target_speed:
                # the AUTO acceleration, but at least 0.2 m/s^2 so the warm-up
                # does not use up the straight
                cmd_speed = min(target_speed, cmd_speed + max(0.2, config.ACCEL_RATE) * _rdt)
            base = motion.mps_to_rpm(cmd_speed)

            if st["phase"] == "warmup":
                left, right, out, dterm = pid.compute(pv, base)
                if cmd_speed >= target_speed and abs(e) < straight_band:
                    straight_since = straight_since or now
                    warm_out.append(out)
                    if now - straight_since >= 1.0:
                        # Steering the AGV needed to run straight = constant
                        # side-pull; the relay swings +/-d around it.
                        u_bias = sum(warm_out) / len(warm_out)
                        st["phase"] = "relay"
                        st["message"] = "Relay test running"
                        relay_t0 = now
                        relay_u = u_bias + (d if e > 0 else -d)
                        print(f"[AUTOTUNE] relay phase started (bias {u_bias:+.1f} rpm)")
                else:
                    straight_since = None
                    warm_out.clear()
            else:
                # switching signal with a little lead (filtered derivative)
                if sig_prev_e is not None and now > sig_prev_t:
                    de_f += 0.2 * ((e - sig_prev_e) / (now - sig_prev_t) - de_f)
                sig_prev_e, sig_prev_t = e, now
                sigma = e + LEAD_S * de_f
                new_u = relay_u
                if sigma > h:
                    new_u = u_bias + d
                elif sigma < -h:
                    new_u = u_bias - d
                if new_u != relay_u:
                    switches += 1
                relay_u = new_u
                left, right = base - relay_u, base + relay_u
                out, dterm = relay_u, 0.0
                ts.append(now); us.append(relay_u); pvs.append(e)
                cyc_max, cyc_min = max(cyc_max, e), min(cyc_min, e)
                if prev_e is not None and prev_e < 0 <= e:
                    if last_cross is not None:
                        periods.append(now - last_cross)
                        amps.append((cyc_max - cyc_min) / 2.0)
                    last_cross, cyc_max, cyc_min = now, e, e
                prev_e = e
                usable = periods[2:]
                st["cycles"] = len(usable)
                st["message"] = (f"Relay test {now - relay_t0:.1f} s - {len(periods)} weave(s)"
                                 + (f" - Tu~{sum(usable) / len(usable):.2f} s" if usable else ""))
                relay_el = now - relay_t0
                if (len(usable) >= want and relay_el >= MIN_RELAY_S + 0.5) or relay_el >= RELAY_S:
                    finish_with_fit(f"{len(periods)} weaves / {now - relay_t0:.1f} s recorded")
                    break

            left_v = max(0.0, min(5.0, motion.rpm_to_voltage(left)))
            right_v = max(0.0, min(5.0, motion.rpm_to_voltage(right)))
            await state.ao_queue.put((left_v, right_v))
            state.target_speed_mps = cmd_speed
            await asyncio.sleep(config.DT)
    except asyncio.CancelledError:
        if st["phase"] in ("warmup", "relay"):
            finish("aborted", "Stopped (STOP / RESET / emergency / manual)")
        raise
    finally:
        try:
            await motion.set_brake(state)
        except Exception:
            pass
        state.target_speed_mps = 0.0
        state.autotune_request = False
