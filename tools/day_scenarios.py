"""Deterministic offline days: physical storage balance, household loads and weather.

No network/HA/device imports. 20-second virtual measurement cycle; outputs JSON
and CSV. Scenario target schedules are test inputs, not a PV forecast algorithm.
"""

from dataclasses import dataclass, asdict
import argparse
import csv
import json
import math
from pathlib import Path
import random
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from carcharge_core.policy import Config, Snapshot, Charger, Reading, Memory, evaluate
from carcharge_core.phase import PhaseConfig, PhaseMemory, phase_plan


@dataclass(frozen=True)
class Day:
    name: str
    sunrise: float
    sunset: float
    pv_peak_w: float
    weather: str
    initial_soc: float = 50
    battery_kwh: float = 12
    inverter_w: float = 6000
    mode: str = "pv"
    data_gap: bool = False
    curve_mode: bool = True


DAYS = (
    Day("winter_clear", 8, 16, 8000, "clear"),
    Day("winter_clouds", 8, 16, 8000, "clouds"),
    Day("winter_dark", 8.5, 15.5, 8000, "dark"),
    Day("summer_clear", 5, 21, 10000, "clear"),
    Day("summer_clouds", 5, 21, 10000, "clouds"),
    Day("fast_clouds", 5, 21, 10000, "fast"),
    Day("small_pv", 6, 20, 3000, "clear", 80, inverter_w=3000),
    Day("large_pv", 5, 21, 16000, "clouds", 70, inverter_w=12000),
    Day("full_battery", 7, 18, 8000, "clear", 97),
    Day("low_battery", 8, 16, 8000, "clear", 30),
    Day("two_hour_outage", 5, 21, 10000, "clear", 80, data_gap=True),
    Day("manual_soc", 5, 21, 10000, "clouds", 80, mode="manual_soc"),
    Day("manual_direct", 5, 21, 10000, "clouds", 80, mode="manual_direct"),
    Day("basic_surplus", 5, 21, 10000, "clouds", 60, curve_mode=False),
)


def household(t, noise):
    h = t / 3600
    base = 300 + noise
    cooking = 2200 if 12 <= h < 12.5 or 18 <= h < 18.6 else 0
    dishwasher = 1800 if 12.15 <= h < 12.4 or 13.1 <= h < 13.3 else 75 if 12.15 <= h < 14 else 0
    washer = 2000 if 11.8 <= h < 12.1 else 350 if 12.1 <= h < 13.0 else 0
    kettle = 1800 if 7.5 <= h < 7.55 or 16 <= h < 16.05 else 0
    return base + cooking + dishwasher + washer + kettle


def run_day(day, seed=1):
    rng = random.Random(seed)
    cfg = Config(
        target_enabled=day.curve_mode,
        soc_current_enabled=day.curve_mode,
        reserve_pct=30,
        full_battery_soc_pct=96,
        battery_discharge_limit_w=6000,
        inverter_ac_limit_w=day.inverter_w,
        current_change_delay_s=40,
        surplus_fast_tau_s=20,
        surplus_slow_tau_s=90,
        power_max_skew_s=40,
    )
    pc = PhaseConfig(pv_peak_w=day.pv_peak_w, inverter_limit_w=day.inverter_w)
    mem = Memory()
    pm = PhaseMemory()
    soc = day.initial_soc
    car_soc = 40.0
    current = 6
    phases = 1
    allowed = False
    pending = None
    packet = None
    trace = []
    decisions = []
    imported = exported = ev_kwh = 0.0
    last_phase_at = None
    phase_changes = 0
    starts = stops = 0
    max_balance_error = 0.0
    last_mode = "off"
    last_packet = None
    for t in range(0, 86400, 20):
        if pending and pending[0] <= t:
            _, kind, value = pending
            if kind == "allow":
                starts += int(value and not allowed)
                stops += int(not value and allowed)
                allowed = value
            elif kind == "current":
                current = value
            else:
                assert not allowed, "phase switch while charging"
                if last_phase_at is not None:
                    assert t - last_phase_at >= 360, "automatic phase cooldown"
                last_phase_at = t
                phase_changes += 1
                phases = value
            pending = None
        h = t / 3600
        sun = (
            max(0, math.sin(math.pi * (h - day.sunrise) / (day.sunset - day.sunrise)))
            if day.sunrise < h < day.sunset
            else 0
        )
        cloud = (
            0.15
            if day.weather == "dark"
            else 0.2 + 0.8 * rng.random()
            if day.weather == "fast"
            else 0.3 + 0.7 * (0.5 + 0.5 * math.sin(t / 1600 + seed))
            if day.weather == "clouds"
            else 1
        )
        pv = min(day.inverter_w, day.pv_peak_w * sun * cloud)
        house = household(t, rng.uniform(-30, 30))
        connected = 8 <= h < 23
        if not connected:
            allowed = False
            pending = None
        ev = current * 230 * phases if allowed and connected else 0
        ev = min(ev, max(0, 100 - car_soc) / 100 * 60 * 3600000 / 20)
        assert 6 <= current <= 16
        assert phases in (1, 3)
        assert 0 <= soc <= 100 + 1e-8
        # Independent storage plant, AC charge/discharge with round-trip losses.
        balance = pv - house - ev
        if balance >= 0:
            charge = min(balance, 6000, (100 - soc) / 100 * day.battery_kwh * 3600000 / 20 / 0.95)
            battery = -charge
            soc += charge * 20 / 3600000 * 0.95 / day.battery_kwh * 100
        else:
            discharge = min(-balance, 6000, max(0, soc - 10) / 100 * day.battery_kwh * 3600000 / 20 * 0.95)
            battery = discharge
            soc -= discharge * 20 / 3600000 / 0.95 / day.battery_kwh * 100
        grid = pv + battery - house - ev
        max_balance_error = max(max_balance_error, abs(pv + battery - house - ev - grid))
        imported += max(0, -grid) * 20 / 3600000
        exported += max(0, grid) * 20 / 3600000
        ev_kwh += ev * 20 / 3600000
        car_soc = min(100, car_soc + ev * 20 / 3600000 / 60 * 100)
        mode = day.mode if connected else "off"
        # Explicit dynamic target fixture: daylight rises to 90%; evening reserve 40%.
        target = 40 if h >= day.sunset else min(90, 50 + 40 * max(0, h - day.sunrise) / (day.sunset - day.sunrise))
        gap = day.data_gap and 12 <= h < 14
        if not gap or packet is None:
            packet = (
                Reading(grid, t),
                Reading(ev, t),
                Reading(battery, t),
                Reading(soc, t),
                Reading(pv, t),
                Reading(target, t),
            )
        grid_r, ev_r, bat_r, soc_r, pv_r, target_r = packet
        s = Snapshot(
            t,
            mode,
            Charger(t, connected, allowed, current, phases, 230 * phases, 16, 16),
            grid_r,
            ev_r,
            bat_r,
            True,
            soc_r,
            manual_current_a=10,
            owner="carcharge",
            reconciled=True,
            battery_target_soc=target_r,
            target_source_configured=day.curve_mode,
            pv_power_w=pv_r,
            vehicle_soc=Reading(car_soc, t),
            vehicle_target_soc=80,
            vehicle_soc_configured=mode == "manual_soc",
        )
        before = mem
        d, mem = evaluate(cfg, s, mem)
        if gap and mem.power_missing_since is not None and last_mode == mode:
            assert d.action not in ("start", "stop", "set_current"), "data outage changed charging state"
        phase_d, pm = phase_plan(
            pc,
            pm,
            now=t,
            phases=phases,
            allowed=allowed,
            power_w=ev,
            feedback_fresh=True,
            slow_w=mem.surplus_slow_w,
            soc=soc_r.value,
            soc_threshold=target + 5,
            inputs_fresh=not gap,
            mode="pv" if mode == "pv" else "off",
        )
        assert pm.stage != "fault", "healthy phase sequence timed out"
        command = None
        if phase_d["action"] == "stop":
            command = ("allow", False)
        elif phase_d["action"] == "set_phases":
            command = ("phases", phase_d["target"])
        elif pm.stage == "steady":
            if d.action == "stop":
                command = ("allow", False)
            elif d.action == "start":
                command = ("allow", True)
            elif d.action == "set_current":
                command = ("current", d.current_a)
        if command and pending is None:
            actual = allowed if command[0] == "allow" else current if command[0] == "current" else phases
            if actual != command[1]:
                pending = (t + 20, *command)
        if t % 300 == 0:
            trace.append(
                dict(
                    hour=round(h, 3),
                    pv_w=round(pv),
                    house_w=round(house),
                    ev_w=ev,
                    battery_soc=round(soc, 2),
                    car_soc=round(car_soc, 2),
                    target_soc=round(target, 2),
                    phases=phases,
                    reason=d.reason,
                    phase_reason=phase_d["reason"],
                )
            )
        signature = (d.action, d.reason, d.current_a, phase_d["reason"])
        if signature != last_packet:
            decisions.append(
                dict(
                    schema=2,
                    at=t,
                    config=asdict(cfg),
                    snapshot=asdict(s),
                    memory_before=asdict(before),
                    decision=asdict(d),
                    phase=phase_d,
                )
            )
            last_packet = signature
        last_mode = mode
    assert ev_kwh <= 36.000001, "vehicle accepted more than remaining capacity"
    assert max_balance_error < 1e-6
    if day.name in ("summer_clear", "large_pv"):
        assert ev_kwh > 5, "sunny-day charging did not resume"
    assert starts < 100, "excessive starts"
    if day.pv_peak_w < 4840:
        assert phase_changes == 0, "small PV attempted 3P"
    return dict(
        name=day.name,
        seed=seed,
        passed=True,
        ev_kwh=round(ev_kwh, 3),
        import_kwh=round(imported, 3),
        export_kwh=round(exported, 3),
        final_house_soc=round(soc, 2),
        final_car_soc=round(car_soc, 2),
        starts=starts,
        stops=stops,
        phase_changes=phase_changes,
        trace=trace,
        decisions=decisions,
    )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--seeds", type=int, default=3)
    args = parser.parse_args()
    if not 1 <= args.seeds <= 50:
        parser.error("--seeds must be 1..50")
    args.output.mkdir(parents=True, exist_ok=True)
    (args.output / "summary.json").write_text(json.dumps({"passed": False, "status": "running"}), encoding="utf-8")
    rows = []
    for day in DAYS:
        for seed in range(1, args.seeds + 1):
            try:
                row = run_day(day, seed)
            except Exception as exc:
                (args.output / "summary.json").write_text(json.dumps({"passed": False, "status": "failed", "case": day.name, "seed": seed, "error": str(exc)}), encoding="utf-8")
                raise
            rows.append(row)
            with (args.output / f"{day.name}-{seed}.csv").open("w", newline="", encoding="utf-8") as f:
                writer = csv.DictWriter(f, fieldnames=row["trace"][0].keys())
                writer.writeheader()
                writer.writerows(row["trace"])
            (args.output / f"{day.name}-{seed}-decisions.json").write_text(
                json.dumps(row["decisions"], separators=(",", ":")), encoding="utf-8"
            )
    summary = [{k: v for k, v in row.items() if k not in ("trace", "decisions")} for row in rows]
    result = dict(
        days=len(rows),
        virtual_hours=24 * len(rows),
        step_s=20,
        passed=True,
        limitations=[
            "Synthetic weather and target schedules, no forecast quality claim",
            "No charge taper or thermal battery model",
            "Transport at 20s in this runner; exact delayed ACK/faults covered in virtual simulator tests",
        ],
        runs=summary,
    )
    (args.output / "summary.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps({k: v for k, v in result.items() if k != "runs"}))


if __name__ == "__main__":
    main()
