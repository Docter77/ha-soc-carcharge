"""Continuous read-only energy calculations, independent of charger ownership."""

from .target import curve, smooth, surplus


class PowerMetrics:
    def __init__(self):
        self.data = {}
        self.sample_at = None
        self.held = False

    def update(self, snapshot, config):
        s, c = snapshot, config
        rows = [s.grid_export_w, s.ev_power_w]
        ranges = [(-1000000, 1000000), (0, 50000)]
        if s.has_battery:
            rows.append(s.battery_discharge_w)
            ranges.append((-100000, 100000))
        if c.soc_current_enabled:
            rows.append(s.pv_power_w)
            ranges.append((0, 1000000))
        if any(r is None or not r.valid(s.now, c.power_max_age_s, *bounds) for r, bounds in zip(rows, ranges)):
            self.held = True
            return self.data | {"calculation_held": True, "calculation_reason": "power_data_missing"}
        stamps = [r.observed_at for r in rows]
        if max(stamps) - min(stamps) > c.power_max_skew_s:
            self.held = True
            return self.data | {"calculation_held": True, "calculation_reason": "power_samples_not_aligned"}
        discharge = s.battery_discharge_w.value if s.has_battery else 0
        raw = surplus(
            s.grid_export_w.value, s.ev_power_w.value, discharge, c.battery_power_is_dc, c.battery_conversion_efficiency
        )
        if not c.target_enabled:
            raw = s.grid_export_w.value + s.ev_power_w.value - max(0, discharge)
        sample = min(stamps)
        if self.sample_at is None or sample > self.sample_at:
            elapsed = 0 if self.sample_at is None else sample - self.sample_at
            rebase = self.held or elapsed > c.power_max_age_s
            self.data.update(
                surplus_raw_w=raw,
                surplus_fast_w=smooth(
                    None if rebase else self.data.get("surplus_fast_w"), raw, elapsed, c.surplus_fast_tau_s
                ),
                surplus_slow_w=smooth(
                    None if rebase else self.data.get("surplus_slow_w"), raw, elapsed, c.surplus_slow_tau_s
                ),
            )
            self.sample_at = sample
        self.held = False
        self.data.update(calculation_held=False, calculation_reason="measured")
        if c.target_enabled:
            soc = s.battery_soc
            target = (
                s.battery_target_soc.value
                if s.target_source_configured
                and s.battery_target_soc
                and s.battery_target_soc.valid(s.now, c.target_max_age_s, 0, 1000)
                else None
                if s.target_source_configured
                else c.target_soc_pct
            )
            if soc and soc.valid(s.now, c.power_max_age_s, 0, 100) and target is not None:
                values = curve(
                    soc.value,
                    target,
                    c.target_offset_pct,
                    c.battery_min_soc_pct,
                    c.battery_max_soc_pct,
                    c.curve_scale,
                    c.battery_charge_limit_w,
                )
                self.data.update(
                    pv_on_w=values["pv_on_w"],
                    pv_off_w=values["pv_off_w"],
                    effective_target_pct=values["target_effective_pct"],
                )
            else:
                self.data.update(calculation_held=True, calculation_reason="curve_data_missing")
        return dict(self.data)
