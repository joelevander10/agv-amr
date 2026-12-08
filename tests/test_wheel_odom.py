import math

import pytest

from core.wheel_odom import EncoderUnwrap, WheelPair, decode_position


def test_decode_position():
    assert decode_position(bytes([0x01, 0x02, 0x03, 0x04, 9, 9])) == 0x04030201
    assert decode_position(bytes([0x01, 0x02, 0x03]), 3) == 0x030201
    with pytest.raises(ValueError):
        decode_position(b"\x01", 4)


def test_unwrap_across_the_wrap():
    u = EncoderUnwrap(1000)
    t = 0.0
    for raw in (990, 995, 5, 15):        # wraps 999 -> 0
        u.feed(raw, t)
        t += 0.01
    assert u.count == 25
    u.feed(5, t)                          # and back
    assert u.count == 15


def test_spike_is_skipped():
    u = EncoderUnwrap(2 ** 32)
    u.feed(0, 0.0)
    u.feed(100, 0.01, max_counts_per_s=50_000)
    u.feed(10_000_000, 0.02, max_counts_per_s=50_000)   # bus glitch
    u.feed(10_000_100, 0.03, max_counts_per_s=50_000)
    assert u.count == 200 and u.jumps == 1


def test_pair_invert_scale_and_validity():
    p = WheelPair(8192, 2 ** 32, invert_right=True, scale_left=1.01, timeout_s=0.3)
    for i in range(3):
        p.feed("left", i * 8192, i * 1.0)
        p.feed("right", (2 ** 32 - i * 8192) % 2 ** 32, i * 1.0)    # counts backwards
    l, r = p.angles()
    assert l == pytest.approx(1.01 * 2 * 2 * math.pi)
    assert r == pytest.approx(2 * 2 * math.pi)                       # inverted -> forward
    assert p.valid(2.25) and not p.valid(2.6)
    vl, vr = p.speeds()
    assert vl > 0 and vr > 0
    assert p.ground_speed(0.09) > 0
