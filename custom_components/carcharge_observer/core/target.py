"""Manufacturer-neutral SOC curves and time-based surplus filters. No I/O."""

from math import expm1, isfinite


def pchip(xs, ys, value):
    n = len(xs)
    h = [xs[i + 1] - xs[i] for i in range(n - 1)]
    slopes = [(ys[i + 1] - ys[i]) / h[i] for i in range(n - 1)]
    d = []
    for i in range(n):
        if i in (0, n - 1):
            j, k = (0, 1) if i == 0 else (n - 2, n - 3)
            v = ((2 * h[j] + h[k]) * slopes[j] - h[j] * slopes[k]) / (h[j] + h[k])
            if v * slopes[j] <= 0:
                v = 0
            elif slopes[j] * slopes[k] <= 0 and abs(v) > 3 * abs(slopes[j]):
                v = 3 * slopes[j]
        elif slopes[i - 1] * slopes[i] <= 0:
            v = 0
        else:
            w1, w2 = 2 * h[i] + h[i - 1], h[i] + 2 * h[i - 1]
            v = (w1 + w2) / (w1 / slopes[i - 1] + w2 / slopes[i])
        d.append(v)
    i = max(0, min(n - 2, next((i - 1 for i, x in enumerate(xs) if x > value), n - 2)))
    t = max(0, min(1, (value - xs[i]) / h[i]))
    return (
        (2 * t**3 - 3 * t**2 + 1) * ys[i]
        + (t**3 - 2 * t**2 + t) * h[i] * d[i]
        + (-2 * t**3 + 3 * t**2) * ys[i + 1]
        + (t**3 - t**2) * h[i] * d[i + 1]
    )


def curve(soc, target, offset=0, minimum=10, maximum=100, scale=1, charge_limit_w=6000):
    """Port of the established paired PCHIP curve, with explicit % and watts.

    No inferred 0..1 percentages, RCT voltage, or inverter-specific watt cap.
    A target above achievable SOC is a genuine deficit, not missing data.
    """
    values = (soc, target, offset, minimum, maximum, scale, charge_limit_w)
    if any(type(x) not in (int, float) or not isfinite(x) for x in values):
        raise ValueError("curve_input_invalid")
    ceiling = min(95, maximum - 2)
    if not (
        0 <= soc <= 100
        and 0 <= target <= 1000
        and -50 <= offset <= 70
        and 0 < maximum <= 100
        and 0 <= minimum
        and minimum + 11 < ceiling
        and 0.1 <= scale <= 10
        and 0 <= charge_limit_w <= 1000000
    ):
        raise ValueError("curve_limits_invalid")
    requested = target + offset
    goal = min(max(minimum + 6, requested), ceiling - 5)
    knee = max(0.5, minimum, goal - 15)
    if goal <= 30:
        mid, end = goal + 15, goal + 35
    elif goal <= 50:
        mid, end = goal + 15, 65 + (goal - 30) * 0.75
    elif goal <= 70:
        mid, end = 65 + (goal - 50) * 0.75, 80 + (goal - 50) * 0.5
    elif goal <= 85:
        mid, end = 80 + (goal - 70) * 2 / 3, 90 + (goal - 70) / 3
    else:
        mid, end = (goal + ceiling) / 2, ceiling
    end = min(end, ceiling)
    mid = mid if mid < end else (goal + end) / 2
    left = [0] + ([knee - 5] if knee > 5 else []) + [knee]
    b = (goal + ceiling) / 2
    xs = left + [goal, mid, end, 100]
    ons = [2400 * (1 + 1.3 * (1 - p / b)) for p in left] + [1900, 1000, 100, 100]
    offs = [2000 * (1 + 0.3 * (1 - p / b)) for p in left] + [1200, 600, 50, 50]
    on, off = pchip(xs, ons, soc), pchip(xs, offs, soc)
    reason = "curve"
    if charge_limit_w < on:
        on, off, reason = charge_limit_w + 300, charge_limit_w - 150, "battery_charge_limit"
    # Scale both curves, preserving their hysteresis; no installation's fixed voltage.
    on, off = max(100, on * scale), max(50, off * scale)
    if soc <= minimum + 5 or target > maximum:
        on, off = 5000 * scale, 2500 * scale
        reason = "target_unreachable" if target > maximum else "minimum_soc"
    on, off = round(on), round(off)
    return dict(
        pv_on_w=on,
        pv_off_w=off,
        target_requested_pct=requested,
        target_effective_pct=goal,
        target_clamped=goal != requested,
        target_unreachable=target > maximum,
        knee_pct=knee,
        mid_pct=mid,
        end_pct=end,
        reason=reason,
    )


def smooth(previous, value, elapsed, tau):
    """Sample-and-hold EMA; times in seconds. Duplicate timestamps never advance."""
    if previous is None or tau == 0:
        return value
    return previous + (-expm1(-max(0, elapsed) / tau)) * (value - previous)


def surplus(grid_export_w, ev_w, battery_discharge_w=0, battery_is_dc=False, efficiency=1):
    """PV minus household excluding this EV, all at the AC bus.

    Grid includes EV; export positive. Battery discharge positive, charge negative.
    For a DC battery meter, charge AC demand is DC/efficiency, discharge DC*efficiency.
    """
    battery_ac = battery_discharge_w
    if battery_is_dc:
        battery_ac *= efficiency if battery_ac >= 0 else 1 / efficiency
    return grid_export_w + ev_w - battery_ac
