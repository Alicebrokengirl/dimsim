"""Deterministic virtual firmware and server for the DYM presentation."""
from dataclasses import dataclass

LED_NAMES = ("ЗЕЛЕНИЙ", "ЖОВТИЙ", "ЧЕРВОНИЙ")


def led_level(index):
    return 2 if index >= 65 else 1 if index >= 25 else 0


@dataclass(frozen=True)
class Sample:
    t: int
    running: bool
    noise: int
    co_a: float
    co_b: float
    pm_b: float
    led: int
    wifi: bool
    pending: int
    delivered: int
    replayed: int
    advice: bool


def series(case, frames, peak, wifi_demo=False, *, reference_a=None):
    """Each poll creates one packet per node; the local alarm never needs Wi-Fi.

    CO and PM map one CFD tracer to explicitly synthetic display indices. The
    microphone source is synthetic; hysteresis is firmware logic, not CFD.
    """
    if peak <= 0:
        raise ValueError("positive reference peak required")
    result = []
    running = False
    pending = delivered = 0
    for i, frame in enumerate(frames):
        t = round(frame["t"])
        noise = (70 + (i*7)%12) if case != "off" and t > 0 else 11+(i*3)%5
        running = noise >= (37 if running else 54)
        co_b = min(100, 100*frame["b"]/peak)
        pm_b = co_b
        co_a = min(100, 100*frame["a"]/(reference_a or peak))
        exposure = max(co_b, pm_b)
        led = led_level(exposure)
        wifi = not (wifi_demo and 10 <= t < 25)
        replayed = pending if wifi else 0
        if wifi:
            delivered += 2 + replayed
            pending = 0
        else:
            pending += 2
        result.append(Sample(t, running, noise, co_a, co_b, pm_b, led, wifi, pending, delivered,
                             replayed, wifi and running and led == 2))
    return result
