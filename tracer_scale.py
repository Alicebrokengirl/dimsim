"""Fixed model units for both probes and all pixels (not calibrated CO/PM).

Alarm 1.5 sits inside the coarse/refined mesh band (3.72 vs 1.77 at node B),
so the red state does not depend on mesh resolution.
"""
UNIT = 1e-6  # one millionth of the unit-strength source tracer
WARN = 0.8
ALARM = 1.5


def signal(c):
    return 2 if c >= ALARM*UNIT else 1 if c >= WARN*UNIT else 0
