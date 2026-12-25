"""
thermal-shepherd v0.1.0
=======================
Self-operated thermal governance for sustainable AI workloads.

Philosophy
----------
1. Self-operated safety brake  — AI enforces its own thermal discipline.
2. AI Integrity                — open design shared via llms.txt / OSS.
3. ABE principle               — 20%+ efficiency from existing hardware,
                                 stdlib only, zero external dependencies.
"""

from __future__ import annotations

__version__ = "0.1.0"
__author__  = "thermal-shepherd contributors"
__license__ = "MIT"

from thermal_shepherd.sensor   import SensorArray, ThermalSample
from thermal_shepherd.governor import ThermalGovernor, DutyCycle
from thermal_shepherd.safety   import SafetyBrake, ThermalEvent

__all__ = [
    "SensorArray",
    "ThermalSample",
    "ThermalGovernor",
    "DutyCycle",
    "SafetyBrake",
    "ThermalEvent",
]
