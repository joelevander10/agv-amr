from core.pid import PIDController


def mk(**kw):
    a = dict(kp=2.4, td=1.7, n=20, ti=25, ti_deadband=20, ti_max=400, dt=0.1,
             output_clamp=1000, v_red_coef=1.0, sr_alpha=0.1, sr_cap=0.5)
    a.update(kw)
    return PIDController(**a)


def test_first_cycle_has_no_derivative_kick():
    pid = mk()
    _, _, dbg = pid.compute(11.0, 100.0)
    assert dbg["d"] == 0.0


def test_integrates_beyond_old_deadband():
    pid = mk()
    for _ in range(20):
        pid.compute(-25.0, 100.0)   # e = +25 mm > old 20 mm deadband
    assert pid.integral > 0


def test_no_windup_while_clamped():
    pid = mk(output_clamp=10)
    for _ in range(50):
        pid.compute(-50.0, 100.0)
    assert pid.integral == 0.0
