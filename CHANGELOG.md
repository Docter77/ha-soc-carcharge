# 0.0.8b1 — public BETA

- Generic vehicle profiles and explicit optional HA output mapping.
- Native Start/Stop, mode, phase, current and target/reserve controls, with acknowledged command sequencing.
- Graphical live Bedienung bound only to the selected SCC entry; simulation remains separate.
- Source-aware house/vehicle SOC displays and setup handoff to native HA options.
- Three-phase SOC current adjustment follows the same stages as one phase, within physical limits.
- No production deployment or real hardware acceptance yet.

# Changelog

## 0.0.7 — unpublished HACS candidate

- HACS metadata and self-contained integration folder, including all dashboard assets.
- Serve bundled static frontend through HA; no extra file copying needed after HACS installation.
- Dashboard v12 adds a graphical Bedienung start tab. Existing six tabs remain. All new controls operate an isolated browser simulation.
- Auto-SOC guard also applies in the new AUTO preview; target-stop cancels pending phase proposals. Old laboratory and Python observer remain unchanged.
- Tested current/target changes preserve the virtual session; Stop takes precedence over phase switching.
- PVFlow-style energy diagram with owner-provided battery artwork, visible house-battery effective target and retained vehicle SOC hero.
- Preview supports 11/22 kW wallbox profiles (16/32 A), cable/hardware caps, and vehicle SOC steps of ten percentage points.
- HACS installation instructions and explicit single-controller takeover guidance for a future active release.
- Setup acceptance checklist separates implemented observation from pending output setup/control and automatic dashboard creation.

## 0.0.6 — unpublished candidate

- Generic HA entity feedback alongside go-e snapshots, read-only.
- Explicit units/booleans, phase/voltage consistency, oldest report age and skew checks; old entries keep go-e defaults.
- Dashboard v9 supports generic inputs. No device services.
- Retain v8 fix: rejected targets are not shown as accepted current targets.
- Reproducible installation/source artifacts, content checks and CI preparation.
- Current documentation replaces contradictory front-page development notes.

## 0.0.5

SOC curves/current rules, MAN vehicle-SOC/direct simulation, automatic phase timing and offline whole-day scenarios. Observer remains read-only.
