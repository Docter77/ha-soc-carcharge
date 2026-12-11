"""SOC-dependent current rules, explicit AC power ceiling, no device writes."""

from math import floor


def soc_stages(target, offset, minimum, maximum):
    knee = min(max(minimum, target + offset), maximum - 7)
    end = maximum - 2
    span = max(6, end - (knee + 5))
    start = knee + 5
    middle = start + span / 2
    if start <= knee:
        start = knee + 1
    if middle <= start:
        middle = start + 1
    if end <= middle:
        end = middle + 1
    if end >= maximum:
        end = maximum - 1
    if middle >= end:
        middle = end - 2
    if start >= middle:
        start = middle - 2
    return tuple(round(v, 1) for v in (knee, start, middle, end))


def current_target(
    fast_w,
    soc,
    stages,
    phases,
    volts,
    minimum,
    limit,
    one_phase_max,
    three_phase_max,
    pv_ac_w,
    house_w,
    inverter_limit_w,
    battery_limit_w,
    margin_w,
):
    """Established min/max adjustments, normalized to measured phase voltages.

    Threshold admission is separate. A running/admitted charge keeps its minimum
    until Slow exits, so temporary battery/grid support at that minimum is allowed.
    """
    _, start, mid, end = stages
    power = fast_w if phases == 1 else min(fast_w, max(0, min(pv_ac_w, inverter_limit_w) - house_w))
    a = min(limit, max(minimum, floor(max(0, power) / volts)))
    # Same SOC adaptation for either phase count; only the physical amp ceiling differs.
    if soc <= start:
        a -= (1 if a > minimum else 0) + (1 if a >= 14 else 0)
    else:
        extra = (
            (soc - start) / max(1, mid - start)
            if soc < mid
            else 1 + (soc - mid) / max(1, end - mid) * 3
            if soc < end
            else 4
        )
        a += extra
    phase_max = one_phase_max if phases == 1 else three_phase_max
    if soc >= end:
        a = phase_max
    cap = min(limit, phase_max)
    budget = max(0, min(inverter_limit_w, max(0, pv_ac_w) + battery_limit_w) - max(0, house_w) - margin_w)
    # A confirmed physical ceiling below minimum cannot support an admitted charge.
    cap = min(cap, floor(budget / volts))
    if cap < minimum:
        return 0, budget
    return min(cap, max(minimum, floor(a + 0.5))), budget
