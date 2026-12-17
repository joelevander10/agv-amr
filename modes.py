import asyncio
import collections
import logging
import time

import config
import motion
import calibration
import autotune
import rotate

from core.pid import PIDController
from core.track_select import TrackSelector
from debugging.plotter import RunRecorder

logger = logging.getLogger(__name__)


# ══════════════════════════════════════════════════════════════════════════════
#  AUTO MODE  (forward tape-following only)
# ══════════════════════════════════════════════════════════════════════════════

MARKER_GAP_S = 0.5      # a marker missing for less than this still counts as held (few lost ~10 Hz frames)


def _lidar_zone(state, ignore_fields=False):
    """What the lidar asks for right now: "fault" (ready output off), "inner",
    "middle", "outer" or None (clear / lidar disabled). NO wiring: a field
    output ON = object; NORMALLY_CLOSED: OFF = object. ignore_fields (station
    docking) skips the fields but never the ready check."""
    if not config.LIDAR_ENABLED:
        return None
    di = state.latest_di
    if di is None:
        return None
    def has(idx):
        return 0 <= idx < len(di)
    if config.LIDAR_FILTER_MS > 0:
        # Blip filter on (lidar.FILTER_MS): the DI reader keeps the filtered
        # zone up to date every 10 ms sample (core/lidar_watch.LidarFilter).
        z = state.lidar_zone_filtered
        if z == "fault":
            return "fault"
        return None if ignore_fields else z
    if has(config.LIDAR_DI_READY) and not di[config.LIDAR_DI_READY]:
        return "fault"
    if ignore_fields:
        return None
    def on(idx):                      # True = object in this field
        if not has(idx):
            return False
        return (not di[idx]) if config.LIDAR_NORMALLY_CLOSED else bool(di[idx])
    if on(config.LIDAR_DI_INNER):
        return "inner"
    if on(config.LIDAR_DI_MIDDLE):
        return "middle"
    if on(config.LIDAR_DI_OUTER):
        return "outer"
    return None


def _mode_gains(mode, curve=False):
    """(KP, TD, N, V_RED_COEF, clamp_hi, clamp_lo) of a speed mode, read live
    from config so PARAMS changes apply at once. Unknown modes run as HIGH.
    curve=True (MEDIUM set by a "curve_gains" tag, AGV1 001C): the MEDIUM CURVE set."""
    c = config.OUTPUT_CLAMP_RPM
    if mode == "MEDIUM" and curve:
        return (config.KP_MEDIUM_CURVE, config.TD_MEDIUM_CURVE, config.N_MEDIUM_CURVE,
                config.V_RED_COEF_MEDIUM_CURVE, c, -c)
    if mode == "MEDIUM":
        return (config.KP_MEDIUM, config.TD_MEDIUM, config.N_MEDIUM, config.V_RED_COEF_MEDIUM, c, -c)
    if mode == "MAX":
        return (config.KP_MAX, config.TD_MAX, config.N_MAX, config.V_RED_COEF_MAX, c, -c)
    if mode == "SLOW":
        return (config.KP_SLOW, config.TD_SLOW, config.N_SLOW, config.V_RED_COEF_SLOW, c, -c)
    if mode == "APPROACH":
        # Asymmetric clamp: barely steer into the one-sided guide bar (it
        # centres the AGV mechanically), keep authority to steer off the bar.
        # Positive output = yaw right = into the bar.
        return (config.KP_APPROACH, config.TD_APPROACH, config.N_APPROACH,
                config.V_RED_COEF_APPROACH,
                config.OUTPUT_CLAMP_INTO_BAR_APPROACH, -config.OUTPUT_CLAMP_AWAY_APPROACH)
    return (config.KP, config.TD, config.N, config.V_RED_COEF, c, -c)


async def auto_mode(state, engine=None):
    """Forward tape-following PID loop.

    Sensor at front, speed modes active, sequence stops active, RFID + proximity
    marker hooks active. The AGV only ever runs auto forward.

    Args:
        engine: SequenceEngine instance. The marker-hook calls are guarded with
                `if engine`.
    """
    await motion.idle(state)
    await motion.set_forward(state, 0.0)
    # e = ERROR_SIGN_FORWARD * pv: -1 on AGV1 (positive pv → steer left),
    # +1 on an AGV whose sensor reads the other way (profile pid_tuning).
    error_sign = config.ERROR_SIGN_FORWARD

    # Initialise PID with SLOW gains; forward mode will switch to HIGH on first
    # cycle if speed_mode == "HIGH".
    pid = PIDController(
        kp           = config.KP_SLOW,
        td           = config.TD_SLOW,
        n            = config.N_SLOW,
        ti           = config.TI,
        ti_deadband  = config.TI_DEADBAND,
        ti_max       = config.TI_MAX,
        dt           = config.DT,
        output_clamp = config.OUTPUT_CLAMP_RPM,
        v_red_coef   = config.V_RED_COEF_SLOW,
        sr_alpha     = config.SR_ALPHA,
        sr_cap       = config.SR_CAP,
    )

    current_target_speed = 0.0
    tape_was_lost        = False
    was_sequence_stopped = False
    lidar_stopped        = False  # braked by the lidar (INNER field or not ready)
    lidar_clear_since    = None   # when it cleared (drive on after RESUME_DELAY_S)
    lidar_cap            = None   # speed cap from the OUTER / MIDDLE field (m/s)
    last_speed_mode      = None   # tracks when gain set must change
    last_valid_pv        = None   # last accepted lateral offset (mm) for slew limit
    _dbg_count           = 0      # throttles the per-cycle PID debug log
    ff_filtered          = 0.0    # low-pass filtered curvature feedforward (rpm)
    prox_was_active      = False  # edge-detect for the DI proximity station marker
    selector             = TrackSelector()  # fork tracks vs floor-disturbance "tracks"
    travelled_m          = 0.0    # distance driven in AUTO (from the commanded speed)
    hold_until_m         = None   # sensor_hold: steer without the sensor until here
    hold_pv              = 0.0    # reading frozen at the start of the hold
    hold_out             = 0.0    # steering used while the sensor is ignored (rpm)
    hold_kind            = None   # "dist" (sensor_hold) | "tag" (straight_start … straight_end)
    hold_end_tag         = False  # the straight zone was ended by its end tag
    recent_out           = collections.deque(maxlen=100)   # last ~1 s of steering output
    resync_d             = False  # first frame after a hold: no derivative kick
    blend_from           = None   # gains of the previous speed mode while the speed changes
    marker_hold          = {}     # marker pattern -> [first seen, last seen, used] (monotonic s)
    start_pair           = None   # AUTO started ON the homepost marker pair (None = no frame yet)
    start_pair_last      = 0.0    # last time a marker was seen while leaving that pair
    blend_v0             = 0.0    # speed when the speed mode changed
    frame_t              = None   # perf_counter of the previous sensor frame
    release_held         = False  # VDA 5050: stopped at the last released node, brakes on

    recorder = RunRecorder()
    recorder.start()
    rec_tag = state.latest_rfid_tag   # RFID tag already seen → not an event
    rec_mode = None

    try:
        while True:

            # ── Emergency guard ───────────────────────────────────────────────
            # Emergency: brakes ON (every stop brakes).
            if state.emergency_active:
                await motion.set_brake(state)
                current_target_speed = 0.0
                pid.reset()
                last_valid_pv = None
                ff_filtered   = 0.0
                hold_until_m  = None
                state.sensor_hold_request = None
                state.sensor_hold_active  = False
                await asyncio.sleep(config.DT)
                continue

            # ── VDA 5050 pause (fleet manager startPause) ─────────────────────
            # Hold on the spot, brakes on, still RUNNING; stopPause (or a RESET
            # on the AGV) drives on.
            if state.vda_pause:
                if not was_sequence_stopped:
                    logger.warning("[AUTO] PAUSED by the fleet manager (VDA 5050) — holding.")
                    await motion.set_brake(state)
                    current_target_speed = 0.0
                    pid.reset()
                    last_valid_pv = None
                    ff_filtered   = 0.0
                    was_sequence_stopped = True
                await asyncio.sleep(config.DT)
                continue

            # ── VDA 5050 traffic: wait for release ────────────────────────────
            # The AGV read its last released node (core/vda5050.py,
            # rfid_processor): it slows down with DECEL_RATE (speed ramp below,
            # still steering) and then holds with the brakes on, still RUNNING,
            # until the fleet manager releases more nodes; then it drives on by
            # itself (no START). Reading a node that is NOT released (wait tag
            # missed) = hard stop at once.
            _wr = state.vda_wait_release
            if _wr and (release_held or _wr.get("overrun")):
                if not release_held:
                    logger.error("[AUTO] node %s is NOT released (wait tag missed?) — hard stop",
                                 _wr.get("node"))
                    await motion.set_brake(state)
                    current_target_speed = 0.0
                    state.target_speed   = 0.0
                    pid.reset()
                    last_valid_pv = None
                    ff_filtered   = 0.0
                    release_held  = True
                await asyncio.sleep(config.DT)
                continue
            if release_held:
                logger.info("[AUTO] released by the fleet manager — driving on")
                await motion.set_forward(state, 0.0)
                release_held = False

            # ── Sequence stop ─────────────────────────────────────────────────
            if state.sequence_stop:
                if not was_sequence_stopped:
                    logger.info("[AUTO] Sequence stop — holding.")
                    await motion.set_brake(state)
                    current_target_speed = 0.0
                    pid.reset()
                    last_valid_pv = None
                    ff_filtered   = 0.0
                    was_sequence_stopped = True
                await asyncio.sleep(config.DT)
                continue

            if was_sequence_stopped:
                logger.info("[AUTO] Sequence stop ended — resuming.")
                await motion.set_forward(state, 0.0)
                was_sequence_stopped = False

            # ── Lidar safety (forward AUTO driving only) ──────────────────────
            # Fields are ignored while a trolley station is armed / docking
            # (lidar.IGNORE_AT_STATIONS) so the trolley itself does not stop it.
            _ign = bool(config.LIDAR_ENABLED and config.LIDAR_IGNORE_AT_STATIONS
                        and engine is not None and engine.station_busy)
            if _ign != state.lidar_ignored:
                state.lidar_ignored = _ign
                logger.info("[AUTO] LIDAR fields %s", "ignored — trolley station"
                            if _ign else "active again")
            zone = _lidar_zone(state, ignore_fields=_ign)
            state.lidar_zone = zone
            if zone in ("inner", "fault"):
                if not lidar_stopped:
                    if zone == "fault":
                        logger.error("[AUTO] LIDAR NOT READY (ready output DI%d off) — stopping",
                                     config.LIDAR_DI_READY)
                    else:
                        logger.warning("[AUTO] LIDAR INNER field — stopping")
                    await motion.set_brake(state)
                    current_target_speed = 0.0
                    state.target_speed   = 0.0
                    pid.reset()
                    last_valid_pv = None
                    ff_filtered   = 0.0
                    lidar_stopped = True
                lidar_clear_since = None
                _prev = state.lidar_stop or {}
                state.lidar_stop = {"reason": zone, "resume_in": None,
                                    "since": _prev.get("since") if _prev.get("reason") in ("inner", "fault", "clear") else time.time()}
                await asyncio.sleep(config.DT)
                continue
            if lidar_stopped:
                _lt = time.perf_counter()
                if lidar_clear_since is None:
                    lidar_clear_since = _lt
                    logger.info("[AUTO] LIDAR clear — driving on in %.1f s",
                                config.LIDAR_RESUME_DELAY_S)
                state.lidar_stop = {**(state.lidar_stop or {}), "reason": "clear",
                                    "resume_in": round(max(0.0, config.LIDAR_RESUME_DELAY_S - (_lt - lidar_clear_since)), 1)}
                if _lt - lidar_clear_since < config.LIDAR_RESUME_DELAY_S:
                    await asyncio.sleep(config.DT)
                    continue
                logger.info("[AUTO] LIDAR — driving on")
                await motion.set_forward(state, 0.0)
                lidar_stopped     = False
                lidar_clear_since = None
                state.lidar_stop  = None

            # ── Target speed and PID gain selection ───────────────────────────
            # Speed modes, slowest to fastest: APPROACH, SLOW, MEDIUM, HIGH, MAX.
            # Anything else (e.g. a typo in a sequence) runs as HIGH.
            if state.speed_mode == "APPROACH":
                target_speed = config.AUTO_TARGET_APPROACH_SPEED
            elif state.speed_mode == "SLOW":
                target_speed = config.AUTO_TARGET_SLOW_SPEED
            elif state.speed_mode == "MEDIUM":
                target_speed = config.AUTO_TARGET_MEDIUM_SPEED
            elif state.speed_mode == "MAX":
                target_speed = config.AUTO_TARGET_MAX_SPEED
            else:
                target_speed = config.AUTO_TARGET_HIGH_SPEED

            # Gains follow the ACTUAL speed: when the speed mode changes (e.g. a
            # tag SLOW -> MEDIUM after a curve) the new gains would otherwise
            # apply at once while the AGV is still at the old speed — weak
            # MEDIUM gains at 0.09 m/s let it drift off as it leaves the curve.
            # So the gains are blended from the old mode's to the new mode's as
            # the commanded speed ramps from the old speed to the new one.
            # APPROACH (guide-bar clamp) always switches at once.
            if state.speed_mode != last_speed_mode:
                if (last_speed_mode is not None
                        and "APPROACH" not in (state.speed_mode, last_speed_mode)
                        and abs(target_speed - current_target_speed) > 0.01):
                    blend_from = _gains_now if blend_from is not None else _mode_gains(last_speed_mode)
                    blend_v0 = current_target_speed
                else:
                    blend_from = None
                last_speed_mode = state.speed_mode
            if state.curve_gains and state.speed_mode != "MEDIUM":
                state.curve_gains = False         # left MEDIUM (any way): curve gains end
            _to = _mode_gains(state.speed_mode, state.curve_gains)
            if blend_from is not None and abs(target_speed - blend_v0) > 1e-6:
                _f = (current_target_speed - blend_v0) / (target_speed - blend_v0)
                _f = max(0.0, min(1.0, _f))
                if _f >= 1.0:
                    blend_from = None
                    _gains_now = _to
                else:
                    _gains_now = tuple(a + _f * (b - a) for a, b in zip(blend_from, _to))
            else:
                blend_from = None
                _gains_now = _to
            pid.update_gains(*_gains_now[:4], clamp_hi=_gains_now[4], clamp_lo=_gains_now[5])

            # ── Drain sensor queue — keep only the latest frame ───────────────
            sensor = None
            while not state.sensor_queue.empty():
                sensor = await state.sensor_queue.get()

            if sensor is not None:

                logger.debug("[AUTO] left_marker=%s", sensor["left_marker"])

                # ── Distance driven + driving without the sensor ──────────────
                # Over floor spots that upset the reading the AGV can drive
                # straight WITHOUT the sensor, keeping the average steering of
                # the last ~1 s (= what it needed to run straight there):
                #   RFID "sensor_hold"     for the next distance_m (≤ SENSOR_HOLD_MAX_M)
                #   RFID "straight_start"  until an RFID "straight_end" tag, at most
                #                          STRAIGHT_ZONE_MAX_M (missed end tag → the
                #                          AGV follows the tape again).
                # Tape loss is ignored inside. Distance = commanded speed × time.
                _ft = time.perf_counter()
                _fdt = 0.0 if frame_t is None else min(max(_ft - frame_t, 0.0), 0.2)
                frame_t = _ft
                travelled_m += current_target_speed * _fdt
                _req = state.sensor_hold_request
                if _req is not None:
                    state.sensor_hold_request = None
                    _kind, _val = _req if isinstance(_req, tuple) else ("dist", _req)
                    if _kind == "end":
                        if hold_until_m is not None:
                            hold_until_m, hold_end_tag = travelled_m, True
                            logger.info("[AUTO] straight zone END tag")
                    else:
                        if _kind == "tag":
                            _d = min(float(_val or config.STRAIGHT_ZONE_MAX_M), config.STRAIGHT_ZONE_MAX_M)
                        else:
                            _d = max(0.0, min(float(_val), config.SENSOR_HOLD_MAX_M))
                        hold_kind, hold_end_tag = _kind, False
                        hold_until_m = travelled_m + _d
                        hold_pv = last_valid_pv if last_valid_pv is not None else 0.0
                        hold_out = sum(recent_out) / len(recent_out) if recent_out else 0.0
                        logger.info("[AUTO] %s — driving straight without the sensor "
                                    "(steering %+.1f rpm, max %.2f m)",
                                    "straight zone START tag" if _kind == "tag" else "sensor hold",
                                    hold_out, _d)
                holding = hold_until_m is not None and travelled_m < hold_until_m
                if hold_until_m is not None and not holding:
                    if hold_kind == "tag" and not hold_end_tag:
                        logger.warning("[AUTO] straight zone: no END tag within %.1f m — "
                                       "following the tape again", config.STRAIGHT_ZONE_MAX_M)
                    hold_until_m, last_valid_pv, resync_d = None, None, True
                    logger.info("[AUTO] sensor back on — following the tape again")
                state.sensor_hold_active = holding

                # ── Tape-loss guard ───────────────────────────────────────────
                if not sensor["tape_detected"] and not holding:
                    logger.warning("[AUTO] LOST TAPE — stopping")
                    await motion.set_brake(state)
                    current_target_speed = 0.0
                    pid.reset()
                    last_valid_pv = None
                    ff_filtered   = 0.0
                    tape_was_lost = True
                    await asyncio.sleep(0.01)
                    continue

                if tape_was_lost:
                    logger.info("[AUTO] TAPE REACQUIRED — resuming")
                    await motion.set_forward(state, 0.0)
                    tape_was_lost = False

                # ── Homepost: ignore the marker pair the AGV starts on ────────
                # START at the homepost sits on the left + right marker pair; it
                # must NOT count as "pair at HIGH -> MEDIUM". Markers are ignored
                # until the AGV has driven off it (no marker for MARKER_GAP_S),
                # then they work as usual.
                _l0, _r0 = bool(sensor["left_marker"]), bool(sensor["right_marker"])
                if start_pair is None:
                    start_pair, start_pair_last = _l0 and _r0, time.monotonic()
                    if start_pair:
                        logger.info("[HOME] START on the marker pair — markers ignored "
                                    "until the AGV has left it (speed %s)", state.speed_mode)
                elif start_pair:
                    if _l0 or _r0:
                        start_pair_last = time.monotonic()
                    elif time.monotonic() - start_pair_last > MARKER_GAP_S:
                        start_pair = False
                        logger.info("[HOME] left the homepost marker pair — markers active again")

                # ── Marker hook (sequence engine) ──────────────────────────────
                if engine is not None and not start_pair:
                    if sensor["left_marker"]:
                        await engine.on_marker("left")
                    if sensor["right_marker"]:
                        await engine.on_marker("right")
                    # Marker patterns with how long they have been seen without
                    # a break (gaps under MARKER_GAP_S are ignored):
                    #   "both"       left AND right (e.g. marker_both_medium)
                    #   "left_only"  left, right off (e.g. marker_left_high, 2 s)
                    #   "right_only" right, left off
                    _l, _r = bool(sensor["left_marker"]), bool(sensor["right_marker"])
                    _pat = "both" if _l and _r else "left_only" if _l else "right_only" if _r else None
                    if _pat is not None:
                        _now = time.monotonic()
                        _h = marker_hold.get(_pat)
                        if _h is None or _now - _h[1] > MARKER_GAP_S:
                            _h = [_now, _now, False]     # new strip: [first seen, last seen, used]
                        _h[1] = _now
                        marker_hold[_pat] = _h
                        # One strip = one action: once a marker sequence fired on
                        # it, it is ignored until the AGV has driven off it, so
                        # e.g. a long RIGHT strip (MEDIUM -> SLOW at 0.5 s) cannot
                        # switch back SLOW -> MEDIUM at 1 s (marker_right_slow_to_medium),
                        # and SLOW -> MEDIUM at 1 s cannot drop back to SLOW.
                        if not _h[2]:
                            if await engine.on_marker(_pat, held_s=_now - _h[0]):
                                _h[2] = True

                # ── Acceleration / deceleration ramp ──────────────────────────
                # Real time between sensor frames (~10 Hz), so the rates are true
                # m/s². (Before 2026-10-27 each frame stepped as if 10 ms had
                # passed: every ramp ran ~10x slower than set; saved values are
                # converted in config.py so the AGV behaves the same.)
                # Speeding up uses the TARGET mode's rate: ACCEL_RATE_MEDIUM /
                # _HIGH / _MAX, else ACCEL_RATE (SLOW, APPROACH).
                _rdt = _fdt if _fdt > 0 else config.DT
                # Lidar OUTER / MIDDLE field: drive at a percentage of the
                # current speed mode's speed (gains stay those of the mode).
                lidar_cap = None
                if zone == "middle":
                    lidar_cap = target_speed * config.LIDAR_MIDDLE_PERCENT / 100.0
                elif zone == "outer":
                    lidar_cap = target_speed * config.LIDAR_OUTER_PERCENT / 100.0
                if lidar_cap is not None and target_speed > lidar_cap:
                    target_speed = lidar_cap
                if _wr:
                    target_speed = 0.0            # VDA 5050: brake to the wait point
                if current_target_speed < target_speed:
                    current_target_speed += config.accel_rate(state.speed_mode) * _rdt
                    if current_target_speed > target_speed:
                        current_target_speed = target_speed
                elif current_target_speed > target_speed:
                    # APPROACH crawl uses a gentler decel so the RFID-armed
                    # slow-down is smooth before the prox marker hard-stops;
                    # corner/HIGH->SLOW slowdowns use the normal decel rate.
                    decel_rate = (config.APPROACH_DECEL_RATE
                                  if state.speed_mode == "APPROACH"
                                  else config.DECEL_RATE)
                    if lidar_cap is not None and target_speed == lidar_cap:
                        decel_rate = config.LIDAR_DECEL_RATE
                    current_target_speed -= decel_rate * _rdt
                    if current_target_speed < target_speed:
                        current_target_speed = target_speed

                if _wr and current_target_speed <= 0.0:
                    logger.warning("[AUTO] stopped at %s — waiting for release by the fleet manager "
                                   "(next node %s)", _wr.get("node"), _wr.get("next"))
                    await motion.set_brake(state)
                    state.target_speed = 0.0
                    pid.reset()
                    last_valid_pv = None
                    ff_filtered   = 0.0
                    release_held  = True
                    await asyncio.sleep(config.DT)
                    continue

                base_rpm = motion.mps_to_rpm(current_target_speed)

                # ── Sensor sanity + slew limit ────────────────────────────────
                # Reject physically impossible readings (a glitch frame would
                # otherwise jerk the steering). Out-of-range → skip this frame
                # and hold the last command; a large jump → clamp toward the
                # last accepted value.
                # Fork selection: follow whichever track a set_track sequence
                # chose (default left). On a single line both readings are
                # superimposed, so switching there is seamless; mid-fork the
                # slew clamp below bounds any residual step.
                # Outside a fork area a second "track" is a floor disturbance:
                # the selector keeps the track nearest the last good reading
                # (core/track_select.py).
                if holding:
                    pv = hold_pv
                else:
                    pv, _ = selector.select(sensor, state.track_follow, state.track_set_seq,
                                            last_valid_pv, time.perf_counter())
                    state.track_noise = {"locked": selector.locked, "events": selector.events,
                                         "last": selector.last_event, "fork": selector.fork}
                if pv is None or abs(pv) > config.SENSOR_MAX_MM:
                    _dbg_count += 1
                    if _dbg_count % 25 == 0:
                        logger.warning("[AUTO] sensor pv out of range (%s mm) — skipping frame", pv)
                    await asyncio.sleep(config.DT)
                    continue
                if last_valid_pv is not None:
                    step = pv - last_valid_pv
                    if abs(step) > config.SENSOR_MAX_STEP_MM:
                        pv = last_valid_pv + (config.SENSOR_MAX_STEP_MM
                                              if step > 0 else -config.SENSOR_MAX_STEP_MM)
                last_valid_pv = pv

                # ── Curvature feedforward (forward auto, corner zones only) ───
                # Supply the geometric turn so the PID doesn't need a standing
                # error to hold the curve. Low-pass filtered to smooth the
                # step at corner entry/exit. ff = sign*0.5*base*(W/R).
                # Direction and radius come from the corner tag (state.curve,
                # set_speed "corner": "left"/"right", "radius_m"), else the
                # profile. Only in the curve speed modes (SLOW): a keypad /
                # HMI speed change inside a corner zone must not keep it on.
                ff_target = 0.0
                if (config.FF_ENABLED and state.nav_in_corner
                        and state.speed_mode in config.FF_CURVE_MODES):
                    _c = state.curve or {}
                    ff_target = (config.FF_SCALE * _c.get("sign", config.FF_DIRECTION_SIGN)
                                 * 0.5 * base_rpm
                                 * (config.TRACK_WIDTH / _c.get("radius", config.CURVE_RADIUS)))
                # Gentle ramp when entering/deepening a corner; fast collapse on
                # exit so the residual turn command doesn't bleed into the straight
                # and over-rotate the AGV. ff_target is 0 outside corners (always
                # same sign as ff_filtered), so abs(ff_target) > abs(ff_filtered)
                # is true only while ramping up.
                _ff_alpha = (config.FF_ALPHA if abs(ff_target) > abs(ff_filtered)
                             else config.FF_EXIT_ALPHA)
                ff_filtered += _ff_alpha * (ff_target - ff_filtered)

                # ── PID compute ───────────────────────────────────────────────
                if holding:
                    # Sensor ignored: keep the average steering from before.
                    left_rpm, right_rpm = base_rpm + hold_out, base_rpm - hold_out
                    dbg = {"e": 0.0, "p": 0.0, "i": 0.0, "d": 0.0, "output": hold_out,
                           "output_total": hold_out, "speed_reduction": 0.0}
                else:
                    if resync_d:                  # reading may have moved during a hold
                        pid.last_e, resync_d = error_sign * pv, False
                    left_rpm, right_rpm, dbg = pid.compute(pv, base_rpm, error_sign,
                                                           feedforward=ff_filtered,
                                                           steer_limit=motion.steer_limit(base_rpm))
                    recent_out.append(dbg["output_total"])
                # Near top speed one wheel would need more than 5 V and get
                # clipped, losing half the steering. Slow BOTH wheels by the
                # excess instead so the left/right difference is kept (as Kayaba).
                # Wheel balance first (a wheel that runs fast would otherwise
                # need a constant steering output = a constant tape offset that
                # grows with speed), then keep steering inside the 5 V limit.
                left_rpm, right_rpm = motion.balance(left_rpm, right_rpm)
                left_rpm, right_rpm = motion.keep_steering(left_rpm, right_rpm)

                left_v  = motion.rpm_to_voltage(left_rpm,  "left")
                right_v = motion.rpm_to_voltage(right_rpm, "right")

                state.set_ao(0, left_v)
                state.set_ao(1, right_v)

                state.left_rpm     = left_rpm
                state.right_rpm    = right_rpm
                state.pid_output   = dbg["output"]
                state.target_speed = current_target_speed

                # Events for the run log: RFID tags read, speed-mode changes.
                _ev = []
                if state.latest_rfid_tag != rec_tag:
                    rec_tag = state.latest_rfid_tag
                    _ev.append(f"RFID {rec_tag}")
                if state.speed_mode != rec_mode:
                    rec_mode = state.speed_mode
                    _ev.append(f"MODE {rec_mode}")
                recorder.record(error_mm=dbg["e"], left_rpm=left_rpm,
                                right_rpm=right_rpm, pid_output=dbg["output"],
                                d_term=dbg["d"],
                                target_speed_ms=target_speed,
                                speed_mode=state.speed_mode,
                                cmd_speed_ms=current_target_speed,
                                left_mm=sensor.get("left_mm"),
                                right_mm=sensor.get("right_mm"),
                                track=state.track_follow,
                                p=dbg["p"], i=dbg["i"],
                                ff=ff_filtered,
                                kp=pid._kp, td=pid._td, n=pid._n,
                                hold=int(holding),
                                lidar=zone or "",
                                left_v=left_v, right_v=right_v,
                                event=" | ".join(_ev))
                if state.runlog_save_request:      # web "SAVE CURRENT RUN"
                    state.runlog_save_request = False
                    recorder.stop()
                    recorder.start()
                    rec_mode = None

                # Throttle the per-cycle PID debug line (~every 25 cycles) so an
                # accidental console DEBUG level can't flood at 100 Hz.
                _dbg_count += 1
                if _dbg_count % 25 == 0:
                    logger.debug(
                        "[%s] Target=%.2fm/s e=%+.1fmm P=%+.1f I=%+.1f D=%+.1f "
                        "out=%+.1f L=%.1f R=%.1frpm Vred=%.1frpm",
                        state.speed_mode, current_target_speed, dbg["e"],
                        dbg["p"], dbg["i"], dbg["d"], dbg["output"],
                        left_rpm, right_rpm, dbg["speed_reduction"],
                    )

            # ── DI proximity station marker ───────────────────────────────────
            # A magnetic proximity sensor on DI_PROX acts as a station marker for
            # sequences with marker_side "prox" (e.g. trolley_load_00). Fire on
            # the rising edge so one pass triggers one marker event. Independent
            # of the CAN tape frame, so it works even between sensor frames.
            # Only active when both SEQ and SLMP are enabled (the prox marker only
            # drives PLC-handshake sequences, which need SLMP).
            if (engine is not None and config.DI_PROX >= 0
                    and config.SEQ_ENABLED and config.SLMP_ENABLED):
                di = state.latest_di
                prox_active = bool(di and len(di) > config.DI_PROX and di[config.DI_PROX])
                if prox_active and not prox_was_active:
                    await engine.on_marker("prox")
                prox_was_active = prox_active

            # ── CAN timeout ───────────────────────────────────────────────────
            if time.time() - state.can_last_rx > config.CAN_TIMEOUT:
                if not tape_was_lost:
                    logger.warning("[AUTO] CAN TIMEOUT — sensor lost, stopping")
                    await motion.set_brake(state)
                    current_target_speed = 0.0
                    pid.reset()
                    last_valid_pv = None
                    ff_filtered   = 0.0
                    tape_was_lost = True

                await asyncio.sleep(config.DT)
                continue

            await asyncio.sleep(config.DT)

    finally:
        recorder.stop()


# ══════════════════════════════════════════════════════════════════════════════
#  MANUAL MODE
# ══════════════════════════════════════════════════════════════════════════════

class _ManualLidar:
    """Lidar in MANUAL (lidar.IN_MANUAL / PARAMS LIDAR IN MANUAL). The lidar
    looks forward, so only FORWARD jogs are limited: OUTER / MIDDLE -> the same
    OUTER_PERCENT / MIDDLE_PERCENT as AUTO, INNER or lidar not ready -> forward
    blocked (brake) until the area has been clear for RESUME_DELAY_S. Reverse
    and turns on the spot always work, so the operator can back away.
    step() returns (motion_state to drive, forward speed factor, pop-up info);
    the pop-up info is only set once forward was asked while blocked, so a
    person standing in front of a parked AGV does not raise the pop-up."""
    FWD = ("forward", "fwd_left", "fwd_right")

    def __init__(self):
        self.blocked = False
        self.reason = None
        self.clear_since = None
        self.since = None
        self.shown = False

    def step(self, zone, motion_state, now, now_wall):
        fwd = motion_state in self.FWD
        if zone in ("inner", "fault"):
            if not self.blocked:
                self.blocked, self.since = True, now_wall
            self.reason, self.clear_since = zone, None
        elif self.blocked:
            if self.clear_since is None:
                self.clear_since = now
            if now - self.clear_since >= config.LIDAR_RESUME_DELAY_S:
                self.blocked = self.shown = False
                self.clear_since = self.since = self.reason = None
        scale = 1.0
        if fwd:
            if self.blocked:
                if not self.shown:
                    logger.warning("[MANUAL] LIDAR %s — forward blocked (reverse / turn still work)",
                                   "NOT READY" if self.reason == "fault" else "INNER field")
                self.shown = True
                motion_state = "idle"
            elif zone == "middle":
                scale = config.LIDAR_MIDDLE_PERCENT / 100.0
            elif zone == "outer":
                scale = config.LIDAR_OUTER_PERCENT / 100.0
        stop = None
        if self.blocked and self.shown:
            if self.clear_since is None:
                stop = {"reason": self.reason, "since": self.since, "resume_in": None, "manual": True}
            else:
                left = max(0.0, config.LIDAR_RESUME_DELAY_S - (now - self.clear_since))
                stop = {"reason": "clear", "since": self.since, "resume_in": round(left, 1), "manual": True}
        return motion_state, scale, stop


def _manual_ramp(cur, target, up_rpm_s, down_rpm_s, dt):
    """One MANUAL ramp step from cur to target (signed wheel rpm, left / right).
    Both wheels move together on a straight line from cur to target, so a curve
    stays the same curve while it speeds up or slows down. Speeding up uses
    up_rpm_s (MANUAL_ACCEL_RATE), slowing down down_rpm_s (MANUAL_DECEL_RATE);
    a rate <= 0 jumps at once. A wheel that would change direction (forward ->
    reverse, drive -> spin) first slows both wheels to 0, then starts again."""
    if any(c * t < 0 for c, t in zip(cur, target)):
        goal = (0.0, 0.0)
    else:
        goal = target
    d0, d1 = goal[0] - cur[0], goal[1] - cur[1]
    m = max(abs(d0), abs(d1))
    if m < 1e-6:
        return (float(goal[0]), float(goal[1]))
    up = max(abs(goal[0]), abs(goal[1])) > max(abs(cur[0]), abs(cur[1]))
    rate = up_rpm_s if up else down_rpm_s
    if rate <= 0 or rate * dt >= m:
        return (float(goal[0]), float(goal[1]))
    k = rate * dt / m
    new = (cur[0] + k * d0, cur[1] + k * d1)
    if goal == (0.0, 0.0) and max(abs(new[0]), abs(new[1])) < 1.0:
        return (0.0, 0.0)                        # last rpm: snap to standstill
    return new


async def manual_mode(state):
    """Handles web remote, USB keypad and (if io_mapping.PENDANT_ENABLED) the
    physical jog pendant.
    Web remote (state.web_manual_command) takes priority over physical DI buttons.
    While nothing is jogging the wheel brakes are ON (set_brake), not released.
    Emergency is fully owned by mode_manager — this task does not check it."""
    current_motion = None
    last_rpms      = None   # (rpm_high, rpm_slow, trim, lidar factor) actually commanded
    mlidar         = _ManualLidar()
    cur            = (0.0, 0.0)   # signed wheel rpm (left, right) last commanded
    t_last         = time.perf_counter()
    braked         = False        # brake already commanded for this standstill
    di_motion      = None         # last jog state from the pendant DI frame

    while True:
        # Target motor RPM for each speed; motion helpers convert to per-wheel
        # volts. Re-read every cycle so live speed edits from the params page
        # apply immediately — this task keeps running for the whole time the
        # selector is in MANUAL, so caching these before the loop would pin them
        # to whatever the profile held at task start.
        rpm_high = motion.mps_to_rpm(config.MANUAL_TARGET_HIGH_SPEED)
        rpm_slow = motion.mps_to_rpm(config.MANUAL_TARGET_SLOW_SPEED)

        # ── Drain DI queue — keep only the latest frame ───────────────────────
        di = None
        while not state.di_queue.empty():
            di = await state.di_queue.get()

        # ── Web remote takes priority; fall back to physical DI ───────────────
        # Auto-expire stale web command (network lag / dropped connection safety)
        if state.web_manual_command is not None and time.time() > state.web_manual_expire:
            state.web_manual_command = None

        web_cmd = state.web_manual_command
        if web_cmd is not None:
            motion_state = web_cmd
        elif di is not None:
            if config.PENDANT_ENABLED:
                pb_fwd   = di[config.DI_FWD]
                pb_rvs   = di[config.DI_REV]
                pb_left  = di[config.DI_LEFT]
                pb_right = di[config.DI_RIGHT]
            else:
                # No pendant fitted: DI4-DI7 are ignored, the AGV stays braked
                # unless the keypad / web page is jogging.
                pb_fwd = pb_rvs = pb_left = pb_right = False

            if pb_fwd and pb_left:       motion_state = "fwd_left"
            elif pb_fwd and pb_right:    motion_state = "fwd_right"
            elif pb_rvs and pb_left:     motion_state = "rvs_left"
            elif pb_rvs and pb_right:    motion_state = "rvs_right"
            elif pb_fwd:                 motion_state = "forward"
            elif pb_rvs:                 motion_state = "reverse"
            elif pb_left:                motion_state = "left"
            elif pb_right:               motion_state = "right"
            else:                        motion_state = "idle"
            di_motion = motion_state
        elif di_motion is not None:
            motion_state = di_motion       # between DI frames: the pendant state holds
        elif cur != (0.0, 0.0) or current_motion not in (None, "idle"):
            # Web jog released / expired and no DI yet: still stop (and keep a
            # ramp going).
            motion_state = "idle"
        else:
            await asyncio.sleep(0.01)
            continue

        # ── Lidar (forward only) ───────────────────────────────────────────────
        zone = _lidar_zone(state) if config.LIDAR_IN_MANUAL else None
        asked_fwd = motion_state in _ManualLidar.FWD
        motion_state, lscale, lstop = mlidar.step(zone, motion_state, time.perf_counter(), time.time())
        # What the lidar does to the AGV right now (pop-up strip, IO page): only
        # while driving forward, not for someone standing at a parked AGV.
        state.lidar_zone = zone if (asked_fwd or mlidar.shown) else None
        state.lidar_stop = lstop

        # Re-issue on a speed change too, otherwise an edit made while a jog
        # button is held would not take effect until it is released and pressed
        # again.
        # Wheel balance (PARAMS > LIVE TUNING > WHEEL BALANCE, also used in AUTO).
        # Manual driving is open-loop, so if one wheel runs slightly faster the
        # AGV curves. > 0 slows the left wheel and speeds the right one (fixes a
        # drift to the right); < 0 the opposite. Spins on the spot are not
        # balanced. tl / tr scale the left / right wheel.
        trim = config.WHEEL_BALANCE_PCT
        tl, tr = 1.0 - trim / 200.0, 1.0 + trim / 200.0
        rpms = (rpm_high, rpm_slow, trim, lscale)
        fh, fs = rpm_high * lscale, rpm_slow * lscale      # forward jogs only
        target = {
            "fwd_left":  ( fs * tl,  fh * tr),
            "fwd_right": ( fh * tl,  fs * tr),
            "rvs_left":  (-rpm_slow * tl, -rpm_high * tr),
            "rvs_right": (-rpm_high * tl, -rpm_slow * tr),
            "forward":   ( fh * tl,  fh * tr),
            "reverse":   (-rpm_high * tl, -rpm_high * tr),
            "left":      (-rpm_slow,  rpm_slow),          # spin on the spot (not balanced)
            "right":     ( rpm_slow, -rpm_slow),
        }.get(motion_state, (0.0, 0.0))                   # idle = stand still
        if motion_state != current_motion:
            logger.debug("Manual: %s", motion_state.upper())

        now_p = time.perf_counter()
        dt = min(0.1, now_p - t_last)
        t_last = now_p
        # Brake at once (no ramp) when the lidar blocks the way forward: forward
        # asked but blocked, or INNER / not ready while still rolling forward.
        # Emergency never gets here (mode_manager cancels this task and brakes).
        rolling_fwd = cur[0] > 0 and cur[1] > 0
        if motion_state == "idle" and (asked_fwd or (rolling_fwd and zone in ("inner", "fault"))):
            new = (0.0, 0.0)
        else:
            new = _manual_ramp(cur, target, motion.mps_to_rpm(config.MANUAL_ACCEL_RATE),
                               motion.mps_to_rpm(config.MANUAL_DECEL_RATE), dt)
        if new == (0.0, 0.0) and target == (0.0, 0.0):
            if not braked:
                # Standing still, not jogging -> wheel brakes ON, so the AGV holds
                # still in MANUAL (released again by _drive on the next jog).
                await motion.set_brake(state)
                braked = True
        elif new != cur or rpms != last_rpms or braked:
            await motion.set_wheels(state, *new)
            braked = False
        cur = new
        current_motion = motion_state
        last_rpms      = rpms

        await asyncio.sleep(0.01)


# ══════════════════════════════════════════════════════════════════════════════
#  MODE MANAGER
# ══════════════════════════════════════════════════════════════════════════════

DO_FORCE_TIMEOUT_S = 10.0   # IO page must keep polling /api/io to hold a forced DO


async def mode_manager(state, engine=None, manager=None):
    """Central state machine.

    States: None | "manual" | "armed" | "running" | "calibrate" | "emergency"

    DI conventions (from parameters.json / profile)
    ------------------------------------------------
    DI_MODE_SWITCH : HIGH = MANUAL, LOW = AUTO
    DI_EMERGENCY   : NO contact — True = triggered, False = safe
    DI_START       : momentary NO — rising edge = start
    DI_RESET       : momentary NO — rising edge = reset

    engine: SequenceEngine (Phase 3). Passed through to auto_mode and used for
            cancel_armed() on mode transitions. None until Phase 3 is wired up.
    """

    current_mode = None
    active_task  = None
    last_start   = False
    last_reset   = False
    last_phys_manual = None   # physical MANUAL/AUTO selector, for the Q-key override
    rotate_from_manual = False   # mode a 180° turn started from (back to it after)

    async def _cancel_active():
        nonlocal active_task
        if engine is not None:
            await engine.cancel_active()
        if active_task:
            active_task.cancel()
            try:
                await active_task
            except asyncio.CancelledError:
                pass
            active_task = None

    async def _flush_and_brake():
        # Every stop holds the wheel brakes ON (ARMED, MANUAL idle, RESET,
        # emergency, end of a turn / calibration / auto-tune). Setpoint tables
        # are latest-wins, so this overwrites any prior command.
        await motion.set_brake(state)

    def _reset_sequence_state():
        state.speed_mode          = config.DEFAULT_SPEED_MODE
        state.sequence_stop       = False
        state.nav_in_corner       = False
        state.curve_gains         = False
        state.track_follow        = "left"
        state.pending_sequence    = None
        state.calibration_request = False
        state.autotune_request    = False
        state.rotate_request      = None    # a T/Y press before this transition is dropped
        state.end_run_request     = None
        state.lidar_area          = list(config.LIDAR_DEFAULT_AREA)
        # selected_fork_target is intentionally NOT reset here — it's the
        # operator's chosen destination from the homepost HMI and should
        # survive a RESET/EMERGENCY/mode-switch so the operator doesn't have
        # to re-pick it every time the AGV briefly stops. It only changes when
        # the operator explicitly sets a new one (or clears it) from the HMI.
        if engine is not None:
            engine.cancel_armed()

    run_started_at = 0.0        # time of the last START (homepost tag guard)
    state.lidar_area = list(config.LIDAR_DEFAULT_AREA)
    state.speed_mode = config.DEFAULT_SPEED_MODE   # boot: profile speeds.DEFAULT_SPEED

    while True:
        # ── IO page DO forcing: never while AUTO runs / in emergency, and not
        #    after the IO page stopped polling (closed, tablet asleep) ─────────
        if state.do_force:
            _why = None
            if state.current_mode in ("running", "emergency") or state.emergency_active:
                _why = "mode " + str(state.current_mode)
            elif time.time() - state.do_force_seen > DO_FORCE_TIMEOUT_S:
                _why = "IO page closed"
            if _why:
                logger.warning("[IO] forced DOs %s released (%s)", sorted(state.do_force), _why)
                state.release_do_force()

        # ── Horn (DO_HORN) and light (DO_LIGHT) ───────────────────────────
        # ON while AUTO is RUNNING. Mode "moving": only while actually driving
        # (off during station / checkpoint stops). Never in emergency.
        _running = state.current_mode == "running" and not state.emergency_active
        _moving = _running and not state.sequence_stop and (state.target_speed or 0) > 0.001
        if config.DO_HORN >= 0:
            state.set_do(config.DO_HORN, _moving if config.HORN_MODE == "moving" else _running)
        if config.DO_LIGHT >= 0:
            state.set_do(config.DO_LIGHT, _moving if config.LIGHT_MODE == "moving" else _running)
        # Lidar field-set select (In1 / In2), pattern from set_lidar_area.
        for _k, _ch in enumerate(config.LIDAR_DO_AREA):
            if _ch >= 0:
                state.set_do(_ch, state.lidar_area[_k])
        if state.current_mode not in ("running", "manual"):   # manual_mode sets its own
            state.lidar_zone, state.lidar_ignored = None, False
            state.lidar_stop = None

        if state.latest_di is None:
            await asyncio.sleep(0.01)
            continue

        di = state.latest_di

        # Physical emergency is always active regardless of web_button_mode.
        # Web emergency adds on top: either source can trigger emergency.
        phys_emergency = di[config.DI_EMERGENCY]
        if state.web_button_mode:
            emergency_safe = not phys_emergency and not state.web_btn_emergency
            switch_manual  = state.web_btn_manual
            btn_start      = state.web_btn_start
            btn_reset      = state.web_btn_reset
        else:
            emergency_safe = not phys_emergency
            phys_manual    = bool(di[config.DI_MODE_SWITCH])
            # Q key (keyboard/keypad) overrides the selector until the
            # selector itself is moved — then the physical switch rules again.
            if (last_phys_manual is not None and phys_manual != last_phys_manual
                    and state.kb_mode_override is not None):
                state.kb_mode_override = None
                logger.info("Mode selector moved — keyboard MANUAL/AUTO override cleared")
            last_phys_manual = phys_manual
            switch_manual  = (phys_manual if state.kb_mode_override is None
                              else state.kb_mode_override)
            # DI_START / DI_RESET = -1: no such button (start with G / web).
            btn_start      = (0 <= config.DI_START < len(di)) and bool(di[config.DI_START])
            btn_reset      = (0 <= config.DI_RESET < len(di)) and bool(di[config.DI_RESET])

        start_rising = btn_start and not last_start
        reset_rising = btn_reset and not last_reset

        last_start = btn_start
        last_reset = btn_reset

        # ENTER key (keyboard/keypad) = one RESET press, in any mode.
        if state.kb_reset_request:
            state.kb_reset_request = False
            reset_rising = True

        # A RESET on the AGV also ends a fleet-manager (VDA 5050) pause.
        if reset_rising and state.vda_pause:
            state.vda_pause = False
            logger.info("VDA 5050 pause ended by RESET on the AGV.")

        # G key (keyboard/keypad) = one START press. Only ARMED acts on it
        # (same tape check as the START button); anywhere else it is dropped.
        if state.kb_start_request:
            state.kb_start_request = False
            start_rising = True

        # E key emergency stop: latched until RESET. The same RESET press then
        # also performs the normal emergency recovery below.
        if state.kb_estop and reset_rising:
            state.kb_estop = False
            logger.info("Keyboard EMERGENCY STOP released by RESET.")
        if state.kb_estop:
            emergency_safe = False

        # Clear momentary web buttons after reading so they act as single pulses
        if state.web_button_mode:
            if state.web_btn_start: state.web_btn_start = False
            if state.web_btn_reset: state.web_btn_reset = False

        # ── System error guard (watchdog — Phase 4) ───────────────────────────
        if state.system_error and current_mode not in ("emergency", None):
            logger.error("SYSTEM ERROR — hardware driver lost, stopping")
            await _cancel_active()
            await _flush_and_brake()
            _reset_sequence_state()
            # Hold here until watchdog clears system_error
            await asyncio.sleep(0.01)
            continue

        # ══════════════════════════════════════════════════════════════════════
        #  EMERGENCY
        # ══════════════════════════════════════════════════════════════════════

        if not emergency_safe:
            if current_mode != "emergency":
                logger.critical("!! EMERGENCY — all motion stopped")
                await _cancel_active()
                # Brakes ON in emergency too (every stop brakes). To push the
                # AGV by hand, switch its power off.
                await _flush_and_brake()
                _reset_sequence_state()
                state.emergency_active = True
                current_mode           = "emergency"
                state.current_mode     = current_mode
            await asyncio.sleep(0.01)
            continue

        # ══════════════════════════════════════════════════════════════════════
        #  EMERGENCY RECOVERY
        # ══════════════════════════════════════════════════════════════════════

        if current_mode == "emergency":
            if not reset_rising:
                await asyncio.sleep(0.01)
                continue

            logger.info("Emergency cleared by operator RESET.")
            state.emergency_active = False

            if switch_manual:
                logger.info("Entering MANUAL.")
                await _flush_and_brake()
                active_task        = asyncio.create_task(manual_mode(state))
                current_mode       = "manual"
                state.current_mode = current_mode
            else:
                logger.info("Entering ARMED. Press START to run AUTO.")
                await _flush_and_brake()
                current_mode       = "armed"
                state.current_mode = current_mode

            await asyncio.sleep(0.01)
            continue

        # ══════════════════════════════════════════════════════════════════════
        #  NORMAL TRANSITIONS
        # ══════════════════════════════════════════════════════════════════════

        if current_mode is None:
            await _flush_and_brake()   # trigger DO/AO writer connections; they connect async
            # Always enter ARMED first so the DO/AO Modbus writers have time to
            # establish their TCP connections before manual_mode accepts pendant
            # input. The switch_manual check below fires on the very next loop
            # iteration and immediately transitions to MANUAL if the selector is
            # already in that position.
            logger.info("Startup: ARMED (initializing outputs)")
            current_mode       = "armed"
            state.current_mode = current_mode

        # ── 180° spin-turn (rotate.py) ────────────────────────────────────
        # Started by T / Y (keyboard + AGV keypad) or the manual page, from
        # MANUAL or ARMED. Ends centred on the tape, stopped, back in the mode
        # it came from (stop and wait). RESET, T/Y again, the web STOP or
        # moving the selector stops it; emergency is handled above.
        elif current_mode == "rotating":
            done = active_task is None or active_task.done()
            stop_req = state.rotate_request == "stop"
            if reset_rising or stop_req or done or bool(switch_manual) != rotate_from_manual:
                if done:
                    if active_task is not None and not active_task.cancelled():
                        exc = active_task.exception()
                        if exc is not None:
                            logger.error("[ROTATE] task error: %r", exc)
                            state.rotate_status = {"phase": "failed", "message": f"error: {exc}",
                                                   "angle": 0, "t": time.time()}
                    active_task = None
                else:
                    logger.info("[ROTATE] %s — stopping the turn.",
                                "RESET" if reset_rising else
                                "STOP" if stop_req else "mode selector moved")
                    await _cancel_active()
                await _flush_and_brake()
                state.rotate_request = None
                if switch_manual:
                    logger.info("[ROTATE] finished — back to MANUAL.")
                    active_task        = asyncio.create_task(manual_mode(state))
                    current_mode       = "manual"
                else:
                    logger.info("[ROTATE] finished — back to ARMED.")
                    current_mode       = "armed"
                state.current_mode = current_mode

        elif (current_mode in ("manual", "armed") and state.rotate_request
              and (current_mode == "manual") == bool(switch_manual)):
            direction = state.rotate_request
            state.rotate_request = None
            ok, why = (False, "nothing to stop") if direction == "stop" else rotate.check_start(state)
            if not ok:
                if direction != "stop":
                    logger.warning("[ROTATE] %s ignored — %s", direction.upper(), why)
                    state.rotate_status = {"phase": "refused", "message": why,
                                           "angle": 0, "t": time.time()}
            else:
                rotate_from_manual = current_mode == "manual"
                await _cancel_active()          # stops manual_mode's jog loop
                await _flush_and_brake()
                state.web_manual_command = None
                active_task        = asyncio.create_task(rotate.rotate_mode(state, direction))
                current_mode       = "rotating"
                state.current_mode = current_mode

        elif switch_manual and current_mode != "manual":
            logger.info("Mode switch: MANUAL")
            await _cancel_active()
            await _flush_and_brake()
            _reset_sequence_state()
            active_task        = asyncio.create_task(manual_mode(state))
            current_mode       = "manual"
            state.current_mode = current_mode

        elif not switch_manual and current_mode == "manual":
            logger.info("Mode switch: AUTO — ARMED. Place AGV on tape and press START.")
            await _cancel_active()
            await _flush_and_brake()
            current_mode       = "armed"
            state.current_mode = current_mode

        elif current_mode == "armed" and start_rising:
            tape_present  = False
            latest_sensor = None
            while not state.sensor_queue.empty():
                latest_sensor = state.sensor_queue.get_nowait()
            if latest_sensor is not None:
                tape_present = latest_sensor.get("tape_detected", False)
                await state.sensor_queue.put(latest_sensor)
            # Starting on the homepost marker pair (left + right together)?
            # Then the trip starts at HOMEPOST_START_SPEED, whatever the speed
            # was before (RESET / power-up set HIGH).
            _on_pair = bool(latest_sensor and latest_sensor.get("left_marker")
                            and latest_sensor.get("right_marker"))

            if not tape_present:
                logger.warning("START ignored — tape not detected. Place AGV on tape first.")
            else:
                if _on_pair and state.speed_mode != config.HOMEPOST_START_SPEED:
                    logger.info("[HOME] START on the homepost marker pair — speed %s -> %s",
                                state.speed_mode, config.HOMEPOST_START_SPEED)
                    state.speed_mode = config.HOMEPOST_START_SPEED
                logger.info("START — launching AUTO mode (speed %s).", state.speed_mode)
                state.end_run_request = None
                run_started_at     = time.time()
                state.last_run_end = None
                active_task        = asyncio.create_task(auto_mode(state, engine=engine))
                current_mode       = "running"
                state.current_mode = current_mode

        elif current_mode == "armed" and state.calibration_request:
            # Open-loop wheel-speed calibration ramp. No tape needed (no PID /
            # tape-following): the runner drives both wheels straight and logs
            # the encoder. Allowed only from ARMED (AUTO selector, safe).
            logger.info("CALIBRATION START — launching open-loop wheel-speed ramp.")
            await _cancel_active()
            await _flush_and_brake()
            active_task        = asyncio.create_task(
                calibration.calibrate_mode(state, manager))
            current_mode       = "calibrate"
            state.current_mode = current_mode

        elif current_mode == "armed" and state.autotune_request:
            # PID auto-tune (relay test) on a straight tape — see autotune.py.
            # Tape check is done by the web endpoint; RFID tags are ignored.
            logger.info("AUTOTUNE START — launching relay test.")
            await _cancel_active()
            await _flush_and_brake()
            active_task        = asyncio.create_task(autotune.autotune_mode(state))
            current_mode       = "autotune"
            state.current_mode = current_mode

        elif current_mode == "autotune" and (reset_rising or not state.autotune_request):
            logger.info("AUTOTUNE END — returning to ARMED.")
            state.autotune_request = False
            await _cancel_active()
            await _flush_and_brake()
            current_mode       = "armed"
            state.current_mode = current_mode

        elif current_mode == "calibrate" and (reset_rising or not state.calibration_request):
            logger.info("CALIBRATION STOP — returning to ARMED.")
            await _cancel_active()
            await _flush_and_brake()
            state.calibration_request = False
            current_mode       = "armed"
            state.current_mode = current_mode

        elif current_mode == "running" and state.end_run_request is not None:
            _ignore = state.end_run_request
            state.end_run_request = None
            if time.time() - run_started_at < _ignore:
                logger.info("[HOME] homepost tag ignored — AUTO started %.1f s ago (< %.0f s)",
                            time.time() - run_started_at, _ignore)
            else:
                logger.info("[HOME] Homepost reached — braking, AUTO ends, back to ARMED. "
                            "Press START (or G) for the next trip.")
                await _cancel_active()
                await _flush_and_brake()
                _reset_sequence_state()
                state.last_run_end = "homepost"
                # The next trip starts here: use the homepost start speed
                # (not HIGH) even if the sensor no longer sees the marker pair.
                state.speed_mode   = config.HOMEPOST_START_SPEED
                logger.info("[HOME] next START from the homepost at %s", state.speed_mode)
                current_mode       = "armed"
                state.current_mode = current_mode

        elif current_mode == "running" and reset_rising:
            logger.info("RESET — stopping AUTO, returning to ARMED.")
            await _cancel_active()
            await _flush_and_brake()
            _reset_sequence_state()
            state.last_run_end = "reset"
            current_mode       = "armed"
            state.current_mode = current_mode
            logger.info("ARMED. Press START to run again.")

        elif current_mode == "running" and state.vda_cancel_request:
            # Fleet manager cancelOrder (VDA 5050): end AUTO like RESET, but it
            # is NOT a RESET (cannot clear an emergency or the keyboard E-stop).
            state.vda_cancel_request = False
            logger.warning("VDA 5050 cancelOrder — stopping AUTO, returning to ARMED.")
            await _cancel_active()
            await _flush_and_brake()
            _reset_sequence_state()
            state.last_run_end = "cancel"
            current_mode       = "armed"
            state.current_mode = current_mode

        if current_mode != "running" and state.vda_cancel_request:
            state.vda_cancel_request = False      # stale: AUTO already ended

        await asyncio.sleep(0.01)