"""
cli.py — Command-line interface and monitoring loop.
"""

from __future__ import annotations

import sys
import time
import argparse
from typing import Optional

from thermal_shepherd.sensor import SensorArray
from thermal_shepherd.governor import ThermalGovernor
from thermal_shepherd.safety import SafetyBrake, ThermalState


def format_duty_cycle(gov_duty: float, safety_limit: float) -> str:
    """Format duty cycle display."""
    final_duty = gov_duty * safety_limit
    return f"duty={final_duty:.2%} (gov={gov_duty:.2%}, limit={safety_limit:.2%})"


def print_status(
    temp: float,
    duty_cycle,
    safety_state: ThermalState,
    duty_limit: float,
) -> None:
    """Print current status."""
    state_color = {
        ThermalState.NOMINAL: "✓ NOMINAL",
        ThermalState.WARNING: "⚠ WARNING",
        ThermalState.CRITICAL: "✗ CRITICAL",
        ThermalState.RECOVERING: "↑ RECOVERING",
    }
    state_str = state_color.get(safety_state, "UNKNOWN")

    print(
        f"[{state_str}] "
        f"T={temp:6.1f}°C | "
        f"trend={duty_cycle.temp_trend:+.3f}°C/s | "
        f"burst={duty_cycle.burst_score:.2%} | "
        f"{format_duty_cycle(duty_cycle.duty, duty_limit)}"
    )


def monitor_loop(
    sensor: SensorArray,
    governor: ThermalGovernor,
    safety: SafetyBrake,
    interval_s: float = 1.0,
    max_cycles: Optional[int] = None,
) -> int:
    """
    Main monitoring loop.
    
    Returns exit code (0=success, 1=error).
    """
    cycle = 0
    try:
        while max_cycles is None or cycle < max_cycles:
            temp_max = sensor.max_temp()
            duty_cycle = governor.step(temp_max)
            thermal_state = safety.enforce(temp_max)
            duty_limit = safety.duty_limit()

            print_status(temp_max, duty_cycle, thermal_state, duty_limit)

            if thermal_state == ThermalState.CRITICAL:
                print("  [BRAKE] Emergency thermal brake engaged!")

            cycle += 1
            time.sleep(interval_s)

    except KeyboardInterrupt:
        print("\n[Interrupted by user]", file=sys.stderr)
        return 130
    except Exception as e:
        print(f"\n[Error] {e}", file=sys.stderr)
        return 1

    return 0


def main() -> int:
    """Entry point."""
    parser = argparse.ArgumentParser(
        prog="thermal-shepherd",
        description="AI-driven thermal governance for sustainable workloads.",
    )
    parser.add_argument(
        "--critical",
        type=float,
        default=95.0,
        help="Critical temperature threshold (°C)",
    )
    parser.add_argument(
        "--warning",
        type=float,
        default=80.0,
        help="Warning temperature threshold (°C)",
    )
    parser.add_argument(
        "--recovery",
        type=float,
        default=70.0,
        help="Recovery temperature threshold (°C)",
    )
    parser.add_argument(
        "--interval",
        type=float,
        default=1.0,
        help="Sampling interval (seconds)",
    )
    parser.add_argument(
        "--cycles",
        type=int,
        default=None,
        help="Maximum monitoring cycles (None = infinite)",
    )
    parser.add_argument(
        "--simulate",
        action="store_true",
        help="Force simulator instead of Linux sysfs",
    )
    parser.add_argument(
        "--version",
        action="version",
        version="thermal-shepherd 0.1.0",
    )

    args = parser.parse_args()

    sensor = SensorArray(prefer_sim=args.simulate)
    governor = ThermalGovernor()
    safety = SafetyBrake(
        critical_temp_c=args.critical,
        warning_temp_c=args.warning,
        recovery_temp_c=args.recovery,
    )

    print(
        f"[Init] thermal-shepherd v0.1.0\n"
        f"       Zones: {sensor.zone_count()} | "
        f"Critical: {args.critical}°C | "
        f"Warning: {args.warning}°C | "
        f"Recovery: {args.recovery}°C\n"
    )

    return monitor_loop(
        sensor=sensor,
        governor=governor,
        safety=safety,
        interval_s=args.interval,
        max_cycles=args.cycles,
    )


if __name__ == "__main__":
    sys.exit(main())
