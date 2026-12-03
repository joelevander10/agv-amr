"""The start-up map (owner 2026-12-03): after boot reaches IDLE the supervisor activates
<state_dir>/default_map.json's revision once, as the web's Use this map would."""

import json
import types

from amr_bringup import supervisor_node as sn
from amr_bringup.supervisor_node import Supervisor


class Log:
    def info(self, *_):
        pass

    warn = error = info


def sv(tmp_path, monkeypatch, admit_ok=True):
    monkeypatch.delenv("AMR_STATE_DIR", raising=False)
    s = types.SimpleNamespace(state_dir=str(tmp_path), maps_dir="/maps", instance="inst", mode=sn.fsm.IDLE)
    s.events, s.begun = [], []
    s._event = lambda level, code, text: s.events.append((code, text))
    s.get_logger = Log
    s._conditions = lambda: None
    s._default_due, s._default_next = 0.0, 0.0
    s.book = types.SimpleNamespace(submit=lambda rid, kind, **f: (types.SimpleNamespace(rid=rid, **f), True))
    s._begin_transaction = lambda op, mode, map_id, rev, sha: s.begun.append((mode, map_id, rev, sha))
    s._default_map_path = types.MethodType(Supervisor._default_map_path, s)
    s._default_map = types.MethodType(Supervisor._default_map, s)
    monkeypatch.setattr(
        sn.fsm, "admit", lambda *_a: types.SimpleNamespace(ok=admit_ok, reason="E-stop active")
    )
    monkeypatch.setattr(sn.rd, "resolve_map", lambda _d, m, r: (m, r, "sha-" + m))
    return s


def test_no_default_stays_idle(tmp_path, monkeypatch):
    s = sv(tmp_path, monkeypatch)
    s._default_map(1.0)
    assert s.begun == [] and s.events == [] and s._default_due is None


def test_the_default_map_is_switched_on_once(tmp_path, monkeypatch):
    (tmp_path / "default_map.json").write_text(json.dumps({"map_id": "hall", "revision": 7}))
    s = sv(tmp_path, monkeypatch)
    s._default_map(1.0)
    assert s.begun == [(sn.fsm.NAVIGATION, "hall", 7, "sha-hall")]
    assert [c for c, _ in s.events] == ["DEFAULT_MAP_STARTED"] and s._default_due is None


def test_not_admitted_is_retried_then_given_up(tmp_path, monkeypatch):
    (tmp_path / "default_map.json").write_text(json.dumps({"map_id": "hall", "revision": 7}))
    s = sv(tmp_path, monkeypatch, admit_ok=False)
    s._default_map(1.0)
    assert s.begun == [] and s._default_due == 0.0  # still waiting (an E-stop at boot)
    s._default_map(1.5)
    assert s._default_next == 3.0  # tried every 2 s, not every tick
    s._default_map(sn.DEFAULT_MAP_WAIT_S + 1.0)
    assert s._default_due is None and [c for c, _ in s.events] == ["DEFAULT_MAP_FAILED"]


def test_the_operator_first_wins_and_a_bad_file_is_reported(tmp_path, monkeypatch):
    (tmp_path / "default_map.json").write_text(json.dumps({"map_id": "hall", "revision": 7}))
    s = sv(tmp_path, monkeypatch)
    s.mode = sn.fsm.NAVIGATION  # the operator chose a map already
    s._default_map(1.0)
    assert s.begun == [] and s._default_due is None
    (tmp_path / "default_map.json").write_text("{not json")
    s = sv(tmp_path, monkeypatch)
    s._default_map(1.0)
    assert s.begun == [] and [c for c, _ in s.events] == ["DEFAULT_MAP_FAILED"]
