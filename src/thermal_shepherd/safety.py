"""
safety.py — Safety brake: hard thermal limits with hysteresis.

ThermalEvent
------------
Enum-like class describing the outcome of a SafetyBrake evaluation:
  NORMAL   — temperature is within safe operating range
  THROTTLE — temperature exceeds throttle threshold; reduce workload
  SHUTDOWN — temperature exceeds shutdown threshold; halt immediately

SafetyBrake
-----------
Stateful evaluator that applies hysteresis to avoid rapid oscillation
between states.
"""

from __future__ import annotations

import enum
import time
from dataclasses import dataclass


class ThermalEvent(enum.Enum):
    """Thermal safety event levels."""
    NORMAL   = "normal"
    THROTTLE = "throttle"
    SHUTDOWN = "shutdown"


class SafetyBrake:
    """
    Hard thermal limiter with hysteresis.

    Parameters
    ----------
    throttle_threshold_c : temperature at which THROTTLE is triggered
    shutdown_threshold_c : temperature at which SHUTDOWN is triggered
    hysteresis_c         : degrees below threshold before returning to
                           a lower state (default 2.0 °C)
    """

    def __init__(
        self,
        throttle_threshold_c: float = 85.0,
        shutdown_threshold_c: float = 95.0,
        hysteresis_c:         float = 2.0,
    ) -> None:
        if throttle_threshold_c >= shutdown_threshold_c:
            raise ValueError(
                "throttle_threshold_c must be less than shutdown_threshold_c"
            )
        self.throttle_threshold_c = throttle_threshold_c
        self.shutdown_threshold_c = shutdown_threshold_c
        self.hysteresis_c         = hysteresis_c
        self._state               = ThermalEvent.NORMAL

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    @property
    def state(self) -> ThermalEvent:
        """Current (hysteresis-filtered) thermal event state."""
        return self._state

    def evaluate(self, temp_c: float) -> ThermalEvent:
        """
        Evaluate a temperature reading and return the resulting ThermalEvent.

        Hysteresis rules
        ----------------
        - Transitions *up*   (NORMAL → THROTTLE → SHUTDOWN) happen
          immediately when thresholds are crossed.
        - Transitions *down* (SHUTDOWN → THROTTLE → NORMAL) only happen
          when temperature drops hysteresis_c below the relevant threshold.
        """
        # Upward transitions (immediate)
        if temp_c >= self.shutdown_threshold_c:
            self._state = ThermalEvent.SHUTDOWN
        elif temp_c >= self.throttle_threshold_c:
            if self._state != ThermalEvent.SHUTDOWN:
                self._state = ThermalEvent.THROTTLE
        else:
            # Downward transitions (hysteresis-gated)
            if self._state == ThermalEvent.SHUTDOWN:
                if temp_c < self.shutdown_threshold_c - self.hysteresis_c:
                    self._state = ThermalEvent.THROTTLE
            if self._state == ThermalEvent.THROTTLE:
                if temp_c < self.throttle_threshold_c - self.hysteresis_c:
                    self._state = ThermalEvent.NORMAL

        return self._state

    def reset(self) -> None:
        """Force state back to NORMAL (use after deliberate cool-down)."""
        self._state = ThermalEvent.NORMAL
