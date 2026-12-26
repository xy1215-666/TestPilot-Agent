from evaluation.benchmark import BenchmarkRequest, evaluate


def test_benchmark_detects_correctness_and_completeness():
    request = BenchmarkRequest(name="baseline", cases=[
        {"caswid": "C1", "expected_tester_id": "T1"},
        {"caswid": "C2", "expected_tester_id": "T2"}], assignments=[
        {"caswid": "C1", "tester_id": "T1"}, {"caswid": "C2", "tester_id": "T2"}])
    result = evaluate(request)
    assert result["passed"] is True
    assert result["accuracy"] == 1


def test_benchmark_detects_duplicate_and_missing():
    request = BenchmarkRequest(name="bad", cases=[
        {"caswid": "C1", "expected_tester_id": "T1"},
        {"caswid": "C2", "expected_tester_id": "T2"}], assignments=[
        {"caswid": "C1", "tester_id": "T2"}, {"caswid": "C1", "tester_id": "T1"}])
    result = evaluate(request)
    assert result["passed"] is False
    assert result["duplicate_count"] == 1
    assert result["missing"] == ["C2"]
