"""
sensor.py — Thermal zone reader with simulator fallback.

Linux path : /sys/class/thermal/thermal_zone*/temp
             (value is millidegrees Celsius → divide by 1000)
Fallback   : mathematical simulator driven by CPU-bound busy-loop
             measurement; suitable for containers / macOS / Windows.
"""

from __future__ import annotations

import glob
import math
import os
import time
from dataclasses import dataclass, field
from typing import Iterator


@dataclass(frozen=True, slots=True)
class ThermalSample:
    """Single thermal observation."""
    timestamp:    float          # epoch seconds
    zone_id:      str            # e.g. "thermal_zone0" or "sim_zone0"
    temp_c:       float          # Celsius
    zone_type:    str            # e.g. "x86_pkg_temp", "simulated"
    is_simulated: bool = False


_THERMAL_BASE   = "/sys/class/thermal"
_MILLI_TO_CEL   = 1_000.0

_SIM_AMBIENT_C      = 35.0
_SIM_HEAT_COEFF     = 18.0
_SIM_COOL_TAU       = 20.0
_SIM_NOISE_AMP      = 0.4
_SIM_ZONES          = 3
_BUSY_LOOP_ITERS    = 50_000


def _linux_zones() -> list[tuple[str, str]]:
    """Return [(zone_path, zone_type), …] for all readable thermal zones."""
    zones: list[tuple[str, str]] = []
    for zone_dir in sorted(glob.glob(f"{_THERMAL_BASE}/thermal_zone*")):
        temp_path = os.path.join(zone_dir, "temp")
        type_path = os.path.join(zone_dir, "type")
        if not os.path.isfile(temp_path):
            continue
        try:
            with open(type_path) as f:
                z_type = f.read().strip()
        except OSError:
            z_type = "unknown"
        zones.append((zone_dir, z_type))
    return zones


def _read_zone(zone_dir: str, zone_type: str) -> ThermalSample | None:
    """Read one thermal zone; return None on I/O error."""
    temp_path = os.path.join(zone_dir, "temp")
    zone_id   = os.path.basename(zone_dir)
    try:
        with open(temp_path) as f:
            raw = int(f.read().strip())
        return ThermalSample(
            timestamp    = time.monotonic(),
            zone_id      = zone_id,
            temp_c       = raw / _MILLI_TO_CEL,
            zone_type    = zone_type,
            is_simulated = False,
        )
    except (OSError, ValueError):
        return None


class _ThermalSimulator:
    """
    Physics-based thermal simulator.

    Model (discrete first-order RC):
        T[n] = T[n-1] + dt/τ * (T_target - T[n-1]) + noise

    T_target = T_ambient + load_norm * HEAT_COEFF
    load_norm ∈ [0, 1] estimated from busy-loop timing jitter.
    """

    def __init__(self, n_zones: int = _SIM_ZONES) -> None:
        self._n        = n_zones
        self._temps    = [_SIM_AMBIENT_C] * n_zones
        self._t_prev   = time.monotonic()
        self._rng_seed = 42

    def _next_noise(self) -> float:
        """LCG-based noise in [-_SIM_NOISE_AMP, +_SIM_NOISE_AMP]."""
        self._rng_seed = (self._rng_seed * 1_664_525 + 1_013_904_223) & 0xFFFF_FFFF
        unit = (self._rng_seed / 0xFFFF_FFFF) * 2.0 - 1.0
        return unit * _SIM_NOISE_AMP

    @staticmethod
    def _measure_load() -> float:
        """
        Estimate normalised CPU busyness [0,1] via timing a busy-loop.
        Slower = more contention = higher load proxy.
        """
        t0 = time.perf_counter()
        acc = 0.0
        for i in range(_BUSY_LOOP_ITERS):
            acc += math.sqrt(i + 1)
        elapsed = time.perf_counter() - t0
        load = min(1.0, elapsed / 0.020)
        return load

    def sample(self) -> list[ThermalSample]:
        """Return current simulated thermal sample for all zones."""
        now = time.monotonic()
        dt  = max(now - self._t_prev, 0.01)
        self._t_prev = now

        load_norm = self._measure_load()
        alpha = min(1.0, dt / _SIM_COOL_TAU)

        samples = []
        for zone_idx in range(self._n):
            t_target = _SIM_AMBIENT_C + load_norm * _SIM_HEAT_COEFF
            self._temps[zone_idx] = (
                (1.0 - alpha) * self._temps[zone_idx] +
                alpha * t_target +
                self._next_noise()
            )
            samples.append(ThermalSample(
                timestamp    = now,
                zone_id      = f"sim_zone{zone_idx}",
                temp_c       = self._temps[zone_idx],
                zone_type    = "simulated",
                is_simulated = True,
            ))
        return samples


class SensorArray:
    """
    Unified sensor interface.

    Tries to read real Linux thermal zones first; falls back to the
    simulator when none are available or prefer_sim=True is passed.
    """

    def __init__(self, prefer_sim: bool = False) -> None:
        self._use_simulator: bool
        self._simulator: _ThermalSimulator | None = None
        self._zones: list[tuple[str, str]] = []

        if prefer_sim:
            self._use_simulator = True
            self._simulator = _ThermalSimulator()
        else:
            zones = _linux_zones()
            if zones:
                self._use_simulator = False
                self._zones = zones
            else:
                self._use_simulator = True
                self._simulator = _ThermalSimulator()

    def sample(self) -> list[ThermalSample]:
        """Return a fresh list of ThermalSample objects."""
        if self._use_simulator:
            assert self._simulator is not None
            return self._simulator.sample()

        results: list[ThermalSample] = []
        for zone_dir, zone_type in self._zones:
            s = _read_zone(zone_dir, zone_type)
            if s is not None:
                results.append(s)

        if not results:
            # All real reads failed — fall back to simulator on the fly
            self._use_simulator = True
            self._simulator = _ThermalSimulator()
            return self._simulator.sample()

        return results
