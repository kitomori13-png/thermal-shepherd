import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from thermal_shepherd.sensor import SensorArray, ThermalSample, _ThermalSimulator
from thermal_shepherd.governor import ThermalGovernor, DutyCycle
from thermal_shepherd.safety import SafetyBrake, ThermalEvent


class TestThermalSample(unittest.TestCase):
    """Test ThermalSample dataclass."""
    
    def test_thermal_sample_creation(self):
        sample = ThermalSample(
            timestamp=1000.0,
            zone_id="thermal_zone0",
            temp_c=65.5,
            zone_type="x86_pkg_temp",
            is_simulated=False,
        )
        self.assertEqual(sample.timestamp, 1000.0)
        self.assertEqual(sample.zone_id, "thermal_zone0")
        self.assertEqual(sample.temp_c, 65.5)
        self.assertEqual(sample.zone_type, "x86_pkg_temp")
        self.assertFalse(sample.is_simulated)
    
    def test_thermal_sample_simulated_flag(self):
        sample = ThermalSample(
            timestamp=2000.0,
            zone_id="sim_zone0",
            temp_c=70.0,
            zone_type="simulated",
            is_simulated=True,
        )
        self.assertTrue(sample.is_simulated)
        self.assertEqual(sample.zone_type, "simulated")
    
    def test_thermal_sample_immutable(self):
        sample = ThermalSample(
            timestamp=3000.0,
            zone_id="thermal_zone1",
            temp_c=75.0,
            zone_type="x86_pkg_temp",
        )
        with self.assertRaises(AttributeError):
            sample.temp_c = 80.0


class TestThermalSimulator(unittest.TestCase):
    """Test _ThermalSimulator physics model."""
    
    def test_simulator_initialization(self):
        sim = _ThermalSimulator(n_zones=3)
        self.assertEqual(sim._n, 3)
        self.assertEqual(len(sim._temps), 3)
        for temp in sim._temps:
            self.assertAlmostEqual(temp, 35.0, places=1)
    
    def test_simulator_sample_count(self):
        sim = _ThermalSimulator(n_zones=4)
        samples = sim.sample()
        self.assertEqual(len(samples), 4)
        for sample in samples:
            self.assertTrue(sample.is_simulated)
    
    def test_simulator_zone_ids(self):
        sim = _ThermalSimulator(n_zones=2)
        samples = sim.sample()
        zone_ids = [s.zone_id for s in samples]
        self.assertIn("sim_zone0", zone_ids)
        self.assertIn("sim_zone1", zone_ids)
    
    def test_simulator_temperature_bounds(self):
        sim = _ThermalSimulator(n_zones=1)
        for _ in range(50):
            samples = sim.sample()
            temp = samples[0].temp_c
            self.assertGreater(temp, 20.0)
            self.assertLess(temp, 120.0)
            time.sleep(0.01)
    
    def test_simulator_load_measurement(self):
        load = _ThermalSimulator._measure_load()
        self.assertGreaterEqual(load, 0.0)
        self.assertLessEqual(load, 1.0)
    
    def test_simulator_temperature_response(self):
        sim = _ThermalSimulator(n_zones=1)
        t0 = sim._temps[0]
        
        for _ in range(20):
            samples = sim.sample()
            time.sleep(0.05)
        
        t_final = sim._temps[0]
        self.assertNotEqual(t0, t_final)


class TestSensorArray(unittest.TestCase):
    """Test SensorArray unified interface."""
    
    def test_sensor_array_prefer_sim(self):
        sensor = SensorArray(prefer_sim=True)
        self.assertTrue(sensor._use_simulator)
        self.assertIsNotNone(sensor._simulator)
    
    def test_sensor_array_sample_returns_list(self):
        sensor = SensorArray(prefer_sim=True)
        samples = sensor.sample()
        self.assertIsInstance(samples, list)
        self.assertGreater(len(samples), 0)
    
    def test_sensor_array_sample_content(self):
        sensor = SensorArray(prefer_sim=True)
        samples = sensor.sample()
        for sample in samples:
            self.assertIsInstance(sample, ThermalSample)
            self.assertGreater(sample.temp_c, 0)
            self.assertGreater(sample.timestamp, 0)
    
    def test_sensor_array_multiple_samples(self):
        sensor = SensorArray(prefer_sim=True)
        s1 = sensor.sample()
        time.sleep(0.05)
        s2 = sensor.sample()
        
        self.assertEqual(len(s1), len(s2))
        self.assertGreater(s2[0].timestamp, s1[0].timestamp)


class TestThermalGovernor(unittest.TestCase):
    """Test ThermalGovernor duty-cycle computation."""
    
    def test_governor_initialization(self):
        gov = ThermalGovernor(setpoint_c=75.0, max_temp_c=85.0)
        self.assertEqual(gov._setpoint_c, 75.0)
        self.assertEqual(gov._max_temp_c, 85.0)
    
    def test_governor_duty_cycle_below_setpoint(self):
        gov = ThermalGovernor(setpoint_c=75.0, max_temp_c=85.0)
        duty = gov.compute_duty_cycle(70.0)
        self.assertIsInstance(duty, DutyCycle)
        self.assertEqual(duty.active_ratio, 1.0)
    
    def test_governor_duty_cycle_at_max(self):
        gov = ThermalGovernor(setpoint_c=75.0, max_temp_c=85.0)
        duty = gov.compute_duty_cycle(85.0)
        self.assertLess(duty.active_ratio, 1.0)
        self.assertGreater(duty.active_ratio, 0.0)
    
    def test_governor_duty_cycle_above_max(self):
        gov = ThermalGovernor(setpoint_c=75.0, max_temp_c=85.0)
        duty = gov.compute_duty_cycle(90.0)
        self.assertLess(duty.active_ratio, 0.5)
    
    def test_governor_duty_cycle_interval(self):
        gov = ThermalGovernor(setpoint_c=75.0, max_temp_c=85.0)
        duty = gov.compute_duty_cycle(78.0)
        self.assertGreater(duty.interval_s, 0)
    
    def test_governor_proportional_response(self):
        gov = ThermalGovernor(setpoint_c=75.0, max_temp_c=85.0, kp=0.1)
        duty1 = gov.compute_duty_cycle(78.0)
        duty2 = gov.compute_duty_cycle(80.0)
        self.assertGreater(duty1.active_ratio, duty2.active_ratio)
    
    def test_governor_predictive_horizon(self):
        gov = ThermalGovernor(
            setpoint_c=75.0,
            max_temp_c=85.0,
            predict_horizon=5,
        )
        self.assertEqual(gov._predict_horizon, 5)
    
    def test_governor_multiple_computations(self):
        gov = ThermalGovernor(setpoint_c=75.0, max_temp_c=85.0)
        duties = []
        for temp in [70.0, 75.0, 80.0, 82.0, 85.0]:
            duty = gov.compute_duty_cycle(temp)
            duties.append(duty.active_ratio)
        
        for i in range(len(duties) - 1):
            self.assertGreaterEqual(duties[i], duties[i + 1])


class TestDutyCycle(unittest.TestCase):
    """Test DutyCycle dataclass."""
    
    def test_duty_cycle_creation(self):
        duty = DutyCycle(active_ratio=0.8, interval_s=1.0)
        self.assertEqual(duty.active_ratio, 0.8)
        self.assertEqual(duty.interval_s, 1.0)
    
    def test_duty_cycle_bounds(self):
        duty = DutyCycle(active_ratio=0.5, interval_s=0.5)
        self.assertGreaterEqual(duty.active_ratio, 0.0)
        self.assertLessEqual(duty.active_ratio, 1.0)
        self.assertGreater(duty.interval_s, 0)


class TestSafetyBrake(unittest.TestCase):
    """Test SafetyBrake thermal emergency system."""
    
    def test_safety_brake_initialization(self):
        brake = SafetyBrake(throttle_threshold_c=85.0, shutdown_threshold_c=95.0)
        self.assertEqual(brake._throttle_threshold_c, 85.0)
        self.assertEqual(brake._shutdown_threshold_c, 95.0)
    
    def test_safety_brake_normal(self):
        brake = SafetyBrake(throttle_threshold_c=85.0, shutdown_threshold_c=95.0)
        event = brake.check(70.0)
        self.assertEqual(event, ThermalEvent.NORMAL)
    
    def test_safety_brake_throttle(self):
        brake = SafetyBrake(throttle_threshold_c=85.0, shutdown_threshold_c=95.0)
        event = brake.check(87.0)
        self.assertEqual(event, ThermalEvent.THROTTLE)
    
    def test_safety_brake_shutdown(self):
        brake = SafetyBrake(throttle_threshold_c=85.0, shutdown_threshold_c=95.0)
        event = brake.check(96.0)
        self.assertEqual(event, ThermalEvent.SHUTDOWN)
    
    def test_safety_brake_boundary_throttle(self):
        brake = SafetyBrake(throttle_threshold_c=85.0, shutdown_threshold_c=95.0)
        event = brake.check(85.0)
        self.assertEqual(event, ThermalEvent.THROTTLE)
    
    def test_safety_brake_boundary_shutdown(self):
        brake = SafetyBrake(throttle_threshold_c=85.0, shutdown_threshold_c=95.0)
        event = brake.check(95.0)
        self.assertEqual(event, ThermalEvent.SHUTDOWN)
    
    def test_safety_brake_hysteresis(self):
        brake = SafetyBrake(throttle_threshold_c=85.0, shutdown_threshold_c=95.0)
        
        event1 = brake.check(84.0)
        self.assertEqual(event1, ThermalEvent.NORMAL)
        
        event2 = brake.check(90.0)
        self.assertEqual(event2, ThermalEvent.THROTTLE)


class TestThermalEvent(unittest.TestCase):
    """Test ThermalEvent enum."""
    
    def test_thermal_event_values(self):
        self.assertTrue(hasattr(ThermalEvent, 'NORMAL'))
        self.assertTrue(hasattr(ThermalEvent, 'THROTTLE'))
        self.assertTrue(hasattr(ThermalEvent, 'SHUTDOWN'))
    
    def test_thermal_event_comparison(self):
        event1 = ThermalEvent.THROTTLE
        event2 = ThermalEvent.THROTTLE
        self.assertEqual(event1, event2)
        self.assertNotEqual(event1, ThermalEvent.NORMAL)


class TestIntegration(unittest.TestCase):
    """Integration tests: sensor + governor + safety."""
    
    def test_integration_sensor_to_governor(self):
        sensor = SensorArray(prefer_sim=True)
        gov = ThermalGovernor(setpoint_c=75.0, max_temp_c=85.0)
        
        samples = sensor.sample()
        self.assertGreater(len(samples), 0)
        
        temp = samples[0].temp_c
        duty = gov.compute_duty_cycle(temp)
        
        self.assertIsNotNone(duty)
        self.assertGreaterEqual(duty.active_ratio, 0.0)
        self.assertLessEqual(duty.active_ratio, 1.0)
    
    def test_integration_full_pipeline(self):
        sensor = SensorArray(prefer_sim=True)
        gov = ThermalGovernor(setpoint_c=75.0, max_temp_c=85.0)
        brake = SafetyBrake(throttle_threshold_c=85.0, shutdown_threshold_c=95.0)
        
        for _ in range(10):
            samples = sensor.sample()
            temp = samples[0].temp_c
            
            duty = gov.compute_duty_cycle(temp)
            event = brake.check(temp)
            
            self.assertIsNotNone(duty)
            self.assertIsNotNone(event)
            self.assertIn(event, [ThermalEvent.NORMAL, ThermalEvent.THROTTLE, ThermalEvent.SHUTDOWN])
            
            time.sleep(0.05)
    
    def test_integration_sustained_monitoring(self):
        sensor = SensorArray(prefer_sim=True)
        gov = ThermalGovernor(setpoint_c=75.0, max_temp_c=85.0)
        
        temps = []
        duties = []
        
        for _ in range(20):
            samples = sensor.sample()
            temp = samples[0].temp_c
            duty = gov.compute_duty_cycle(temp)
            
            temps.append(temp)
            duties.append(duty.active_ratio)
            
            time.sleep(0.03)
        
        self.assertEqual(len(temps), 20)
        self.assertEqual(len(duties), 20)
        self.assertGreater(max(temps), min(temps))


if __name__ == "__main__":
    unittest.main()
