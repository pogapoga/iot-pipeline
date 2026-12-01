from iot.simulator import PROFILES, MachineSim


def test_deterministic_for_same_seed():
    a, b = MachineSim(PROFILES[0], seed=5), MachineSim(PROFILES[0], seed=5)
    assert [a.step() for _ in range(200)] == [b.step() for _ in range(200)]


def test_power_matches_status():
    sim = MachineSim(PROFILES[0], seed=2, anomaly_prob=0.0)
    for _ in range(3000):
        power, status = sim.step()
        rated = PROFILES[0].rated_kw
        if status == "running":
            assert 0.6 * rated - 0.01 <= power <= 0.9 * rated + 0.01
        elif status == "idle":
            assert power < 0.1 * rated
        else:
            assert power <= 0.03 * rated


def test_spikes_are_injected_and_last_three_readings():
    sim = MachineSim(PROFILES[0], seed=3, anomaly_prob=0.01)
    flags = [sim.step() and sim.last_was_anomaly for _ in range(5000)]
    assert 20 < sum(flags) < 400
    runs, current = [], 0
    for f in flags:
        if f:
            current += 1
        elif current:
            runs.append(current)
            current = 0
    assert max(runs) >= 3
