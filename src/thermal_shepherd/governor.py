"""
governor.py — Predictive duty-cycle thermal governor.

Algorithm
---------
1. Collect the latest temperature readings from SensorArray.
2. Compute a linear trend over a short horizon of recent samples.
3. Apply proportional control:
       error     = max_observed_temp - setpoint_c
       raw_ratio = kp * error  (clamped to [0.0, 1.0])
4. Wrap the result in a DutyCycle(active_ratio, interval_s).
"""

from __future__ import annotations

import time
from collections import deque
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class DutyCycle:
    """
    Immutable duty-cycle descriptor.

    active_ratio : fraction of interval_s during which the workload runs
                   (1.0 = full speed, 0.0 = fully throttled).
    interval_s   : length of one duty-cycle window in seconds.
    """
    active_ratio: float   # [0.0, 1.0]
    interval_s:   float   # seconds


class ThermalGovernor:
    """
    Proportional thermal governor with optional predictive horizon.

    Parameters
    ----------
    setpoint_c      : target temperature ceiling (Celsius)
    max_temp_c      : hard maximum; at this temp active_ratio → 0.0
    kp              : proportional gain (default 0.1)
    predict_horizon : number of recent samples used for trend projection
    interval_s      : duty-cycle window length in seconds
    """

    def __init__(
        self,
        setpoint_c:      float = 70.0,
        max_temp_c:      float = 85.0,
        kp:              float = 0.1,
        predict_horizon: int   = 3,
        interval_s:      float = 1.0,
    ) -> None:
        if setpoint_c >= max_temp_c:
            raise ValueError("setpoint_c must be less than max_temp_c")
        self.setpoint_c      = setpoint_c
        self.max_temp_c      = max_temp_c
        self.kp              = kp
        self.predict_horizon = predict_horizon
        self.interval_s      = interval_s
        self._history: deque[float] = deque(maxlen=predict_horizon)

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def compute(self, temps_c: list[float]) -> DutyCycle:
        """
        Compute a DutyCycle given the current temperature readings.

        Parameters
        ----------
        temps_c : list of current temperatures (one per zone)

        Returns
        -------
        DutyCycle with active_ratio in [0.0, 1.0].
        """
        if not temps_c:
            return DutyCycle(active_ratio=1.0, interval_s=self.interval_s)

        peak = max(temps_c)
        self._history.append(peak)

        # Project temperature using linear trend if we have enough samples
        projected = self._project(peak)

        temp_range = self.max_temp_c - self.setpoint_c
        error = projected - self.setpoint_c

        if error <= 0.0:
            raw_ratio = 1.0
        elif projected >= self.max_temp_c:
            raw_ratio = 0.0
        else:
            raw_ratio = 1.0 - self.kp * (error / temp_range)

        active_ratio = max(0.0, min(1.0, raw_ratio))
        return DutyCycle(active_ratio=active_ratio, interval_s=self.interval_s)

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _project(self, current: float) -> float:
        """
        Simple linear extrapolation one step ahead using the stored history.
        Falls back to current value when history is too short.
        """
        h = list(self._history)
        if len(h) < 2:
            return current
        # Least-squares slope over the history window
        n = len(h)
        xs = list(range(n))
        x_mean = sum(xs) / n
        y_mean = sum(h) / n
        num = sum((xs[i] - x_mean) * (h[i] - y_mean) for i in range(n))
        den = sum((xs[i] - x_mean) ** 2 for i in range(n))
        slope = num / den if den != 0 else 0.0
        return current + slope
