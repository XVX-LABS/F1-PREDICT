"""
Unit tests for the Monte Carlo Simulation Engine
"""
import unittest

from engine.simulation.monte_carlo import (
    Strategy,
    calculate_robustness,
    simulate_strategy,
)


class TestMonteCarlo(unittest.TestCase):
    def setUp(self):
        self.strategy = Strategy(
            pit_laps=[10],
            tyre_compounds=["SOFT", "MEDIUM"],
            noise_sigma=0.01,
        )

    def test_strategy_initialization(self):
        self.assertEqual(self.strategy.pit_laps, [10])
        self.assertEqual(self.strategy.tyre_compounds, ["SOFT", "MEDIUM"])

    def test_simulation_returns_requested_distribution(self):
        results = simulate_strategy(
            strategy=self.strategy,
            total_laps=20,
            base_lap_time=90.0,
            initial_fuel=100.0,
            fuel_burn_rate=1.5,
            fuel_k=0.03,
            tyre_params={
                "SOFT": {"alpha": 0.1, "beta": 1.0, "gamma": 0.2},
                "MEDIUM": {"alpha": 0.08, "beta": 0.8, "gamma": 0.15},
            },
            n_simulations=10,
        )

        self.assertEqual(len(results), 10)
        self.assertTrue(all(result > 0 for result in results))

    def test_robustness_is_dimensionless(self):
        robustness = calculate_robustness([100.0, 101.0, 99.0])
        self.assertGreaterEqual(robustness, 0.0)
        self.assertEqual(calculate_robustness([]), 0.0)


if __name__ == '__main__':
    unittest.main()
