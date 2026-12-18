from bench.policies import run_e1
from bench.tables import load_tables


def test_e1_runs_on_committed_tables_and_orders_policies():
    tables = load_tables()
    assert len(tables) >= 4
    out = run_e1(tables, reps=2)["summary"]
    assert out["surrogate-only"]["cost"] == 0
    assert out["always-high"]["cost"] > out["adaptive-z2.0"]["cost"] > 0
    assert out["always-high"]["regret"] <= out["surrogate-only"]["regret"]
