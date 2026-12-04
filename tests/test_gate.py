from evals.gate import aggregate, check

TH = {"metrics": {"M": {"floor": 0.8, "max_drop": 0.1}}, "min_case_pass_rate": 0.5}


def case(score, ok=True):
    return {"success": ok, "metrics": [{"name": "M", "score": score}]}


def test_pass():
    _, ok = check(aggregate([case(0.9), case(0.9)]), TH, {"metrics": {"M": 0.9}})
    assert ok


def test_floor_fail():
    _, ok = check(aggregate([case(0.5, False)]), TH, None)
    assert not ok


def test_drop_fail():
    _, ok = check(aggregate([case(0.85), case(0.85)]), TH, {"metrics": {"M": 0.99}})
    assert not ok


def test_missing_metric_fail():
    _, ok = check(aggregate([{"success": True, "metrics": []}]), TH, None)
    assert not ok
