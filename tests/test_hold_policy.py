"""What the receiver is held on: stops that overnight runs showed give no
voice are let go sooner, or left longer, so the receiver is free for what
does (PLAN 8.5; lab analysis of 2026-12-23/24). No radio needed."""
from scanner import (COSYNC_SKIP_S, DIGITAL_CC_GRACE_S, DMR_CC_SKIP_S, Scanner, SimRadio,
                     lock_events)
from test_scanner import FakeDigital

F = 154_000_000
TX = [(F, "P25", 1.0, 0.0, 0.0, 0.05)]


def scanner(d, trunk="play"):
    s = Scanner(SimRadio(tx=TX), enabled={"vhf_high"}, digital=d)
    s.command("digital", on=True)
    s.command("check", name="trunk", action=trunk)          # follow: held, not passed over
    s.command("hold", mode="until_quiet")
    return s


def first_log(s, seconds):
    logs = [m for m in lock_events(s, seconds) if m.get("type") == "log"]
    assert logs, "no stop ended"
    return logs[0]


def skip_left(s, f=F):
    return s.skips.get(f, 0) - s.clock


def test_a_dmr_control_channel_with_no_voice_is_left_half_an_hour():
    d = FakeDigital(talk=(0, 0), protocol="DMR", system=dict(protocol="DMR", cc_freq_hz=F))
    s = scanner(d)
    e = first_log(s, 30)
    assert e["digital"]["trunked"] and not e["digital"]["voice"]
    assert skip_left(s) > DMR_CC_SKIP_S - 60


def test_a_dmr_control_channel_that_gave_voice_is_not():
    d = FakeDigital(talk=(1.0, 2.0), protocol="DMR", system=dict(protocol="DMR", cc_freq_hz=F))
    s = scanner(d)
    e = first_log(s, 30)
    assert e["digital"]["voice"] and skip_left(s) < 120


def test_a_p25_control_channel_gets_the_shorter_grace_and_the_usual_skip():
    d = FakeDigital(talk=(0, 0), system=dict(protocol="P25p1", cc_freq_hz=F))
    s = scanner(d)
    e = first_log(s, DIGITAL_CC_GRACE_S + 15)
    assert e["digital"]["trunked"]
    assert DIGITAL_CC_GRACE_S <= e["stayed"] < 30            # the old grace was 30 s
    assert skip_left(s) < 120                                # P25 grants are followed


class CoSync(FakeDigital):
    """dsd-neo reporting NXDN, then dPMR, on a channel that carries neither."""

    @property
    def system(self):
        return dict(protocol="NXDN" if self.t < 1.0 else "dPMR")

    @system.setter
    def system(self, v):
        pass


def test_nxdn_with_dpmr_alone_and_no_voice_is_released_as_a_false_sync():
    s = scanner(CoSync(talk=(0, 0)))
    e = first_log(s, 15)
    assert e["why"].startswith("NXDN with dPMR only"), e["why"]
    assert e["stayed"] < 8
    assert skip_left(s) > COSYNC_SKIP_S - 60


def test_nxdn_with_dpmr_and_voice_is_kept():
    s = scanner(CoSync(talk=(1.5, 9.0), protocol="NXDN"))
    e = first_log(s, 30)
    assert not e["why"].startswith("NXDN with dPMR only") and e["digital"]["voice"]


class ClearThenEncrypted(FakeDigital):
    """A clear call, then an encrypted one on the same stop."""

    def push(self, bb):
        super().push(bb)
        if self.calls and self.t >= 3.0:
            self.calls = [dict(self.calls[0], encrypted=True)]


def test_an_encrypted_call_moves_the_stop_on_at_once():
    s = scanner(FakeDigital(talk=(0.5, 20.0), encrypted=True))
    e = first_log(s, 15)
    assert e["why"].startswith("encrypted, not decoded: moved on"), e["why"]
    assert e["stayed"] < 2.0 and e["digital"]["encrypted"]


def test_a_stop_that_played_clear_voice_stays_through_an_encrypted_call():
    s = scanner(ClearThenEncrypted(talk=(0.5, 6.0)))
    e = first_log(s, 30)
    assert not e["why"].startswith("encrypted") and e["digital"]["voice"]
