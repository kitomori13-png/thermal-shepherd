import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from thermal_shepherd.sensor import SensorArray
from thermal_shepherd.governor import ThermalGovernor, DutyCycle
from thermal_shepherd.safety import SafetyBrake, ThermalEvent


def simulate_workload_uncontrolled(duration_s: float, intensity: float = 0.9) -> dict:
    """
    Uncontrolled burst: run CPU-bound work at full intensity.
    Returns: {peak_temp, throttle_count, throughput}
    """
    sensor = SensorArray(prefer_sim=True)
    safety = SafetyBrake(throttle_threshold_c=85.0, shutdown_threshold_c=95.0)
    
    start_time = time.monotonic()
    end_time = start_time + duration_s
    work_count = 0
    peak_temp = 0.0
    throttle_count = 0
    temps_recorded = []
    
    while time.monotonic() < end_time:
        samples = sensor.sample()
        for sample in samples:
            temps_recorded.append(sample.temp_c)
            peak_temp = max(peak_temp, sample.temp_c)
            event = safety.check(sample.temp_c)
            if event == ThermalEvent.THROTTLE:
                throttle_count += 1
            elif event == ThermalEvent.SHUTDOWN:
                break
        
        # Simulate work: busy-loop with intensity factor
        for _ in range(int(1_000_000 * intensity)):
            work_count += 1 % 2
        
        time.sleep(0.01)
    
    effective_throughput = work_count / max(duration_s, 0.001)
    
    return {
        "peak_temp": round(peak_temp, 2),
        "throttle_count": throttle_count,
        "throughput": round(effective_throughput, 1),
        "avg_temp": round(sum(temps_recorded) / len(temps_recorded), 2) if temps_recorded else 0.0,
        "workload_type": "uncontrolled_burst",
    }


def simulate_workload_controlled(duration_s: float, intensity: float = 0.9) -> dict:
    """
    thermal-shepherd predictive pacing: governor modulates duty cycle.
    Returns: {peak_temp, throttle_count, throughput}
    """
    sensor = SensorArray(prefer_sim=True)
    governor = ThermalGovernor(
        setpoint_c=75.0,
        max_temp_c=85.0,
        kp=0.08,
        kd=0.12,
        predict_horizon=5,
    )
    safety = SafetyBrake(throttle_threshold_c=85.0, shutdown_threshold_c=95.0)
    
    start_time = time.monotonic()
    end_time = start_time + duration_s
    work_count = 0
    peak_temp = 0.0
    throttle_count = 0
    temps_recorded = []
    paced_work_time = 0.0
    
    while time.monotonic() < end_time:
        samples = sensor.sample()
        max_sample_temp = 0.0
        for sample in samples:
            temps_recorded.append(sample.temp_c)
            max_sample_temp = max(max_sample_temp, sample.temp_c)
            peak_temp = max(peak_temp, sample.temp_c)
            event = safety.check(sample.temp_c)
            if event == ThermalEvent.THROTTLE:
                throttle_count += 1
            elif event == ThermalEvent.SHUTDOWN:
                break
        
        duty = governor.compute_duty_cycle(max_sample_temp)
        
        if duty.active_ratio > 0.0:
            work_duration = duty.interval_s * duty.active_ratio
            rest_duration = duty.interval_s * (1.0 - duty.active_ratio)
            
            work_start = time.monotonic()
            while time.monotonic() - work_start < work_duration:
                for _ in range(int(100_000 * intensity)):
                    work_count += 1 % 2
                paced_work_time += 0.001
                time.sleep(0.0001)
            
            if rest_duration > 0:
                time.sleep(min(rest_duration, 0.01))
        else:
            time.sleep(0.01)
    
    effective_throughput = work_count / max(paced_work_time, 0.001)
    
    return {
        "peak_temp": round(peak_temp, 2),
        "throttle_count": throttle_count,
        "throughput": round(effective_throughput, 1),
        "avg_temp": round(sum(temps_recorded) / len(temps_recorded), 2) if temps_recorded else 0.0,
        "workload_type": "controlled_paced",
    }


def benchmark_comparison():
    """Run side-by-side benchmark: uncontrolled vs. controlled."""
    print("=" * 70)
    print("thermal-shepherd Benchmark: Uncontrolled vs. Predictive Pacing")
    print("=" * 70)
    print()
    
    test_duration = 5.0
    
    print(f"Test duration: {test_duration}s per scenario")
    print()
    
    print("Running uncontrolled burst workload...")
    uncontrolled = simulate_workload_uncontrolled(test_duration, intensity=0.85)
    
    print("Running controlled predictive-paced workload...")
    controlled = simulate_workload_controlled(test_duration, intensity=0.85)
    
    print()
    print("-" * 70)
    print(f"{'Metric':<30} {'Uncontrolled':>18} {'Controlled':>18}")
    print("-" * 70)
    print(f"{'Peak Temperature (°C)':<30} {uncontrolled['peak_temp']:>18.2f} {controlled['peak_temp']:>18.2f}")
    print(f"{'Throttle Events':<30} {uncontrolled['throttle_count']:>18} {controlled['throttle_count']:>18}")
    print(f"{'Avg Temperature (°C)':<30} {uncontrolled['avg_temp']:>18.2f} {controlled['avg_temp']:>18.2f}")
    print(f"{'Effective Throughput':<30} {uncontrolled['throughput']:>18.1f} {controlled['throughput']:>18.1f}")
    print("-" * 70)
    
    temp_reduction = max(0, uncontrolled['peak_temp'] - controlled['peak_temp'])
    throttle_reduction = max(0, uncontrolled['throttle_count'] - controlled['throttle_count'])
    
    print()
    print("Impact Analysis:")
    print(f"  Peak temperature reduction: {temp_reduction:.2f}°C ({100*temp_reduction/max(uncontrolled['peak_temp'], 1):.1f}%)")
    print(f"  Throttle events prevented: {throttle_reduction} events")
    
    thr_ratio = controlled['throughput'] / max(uncontrolled['throughput'], 1)
    print(f"  Throughput ratio (ctrl/unctr): {thr_ratio:.2f}x")
    print()
    print("=" * 70)


if __name__ == "__main__":
    benchmark_comparison()
