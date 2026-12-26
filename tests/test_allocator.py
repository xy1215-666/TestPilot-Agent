from testpilot.allocator import BaselineAllocator
from testpilot.models import TestCase as CaseModel, Tester as PersonModel
def test_allocates_every_unique_case():
    people = [PersonModel("A","小A",frozenset({"all"})),PersonModel("B","小B",frozenset({"all"}))]
    result = BaselineAllocator(people).allocate([CaseModel("C1","安装",difficulty=2),CaseModel("C2","网络",difficulty=3)])
    assert len(result.assignments) == 2 and not result.unassigned
def test_duplicate_case_is_reported():
    result = BaselineAllocator([PersonModel("A","小A",frozenset({"all"}))]).allocate([CaseModel("C1","重复1"),CaseModel("C1","重复2")])
    assert len(result.assignments) == 1 and len(result.warnings) == 1
def test_no_available_tester_is_unassigned():
    result = BaselineAllocator([PersonModel("A","小A",frozenset({"monday"}))],workday="tuesday").allocate([CaseModel("C1","周二")])
    assert result.unassigned == [("C1","没有可用测试人员")]
def test_shared_resource_conflict_is_warned():
    people=[PersonModel("A","小A",frozenset({"all"})),PersonModel("B","小B",frozenset({"all"}))]
    result=BaselineAllocator(people,resources={"headset":1}).allocate([CaseModel("C1","耳机",required_resources=("headset",)),CaseModel("C2","耳机2",required_resources=("headset",))])
    assert any("headset" in w for w in result.warnings)
def test_missing_dependency_is_warned():
    result=BaselineAllocator([PersonModel("A","小A",frozenset({"all"}))]).allocate([CaseModel("C1","Citrix",dependency_ids=("MISSING",))])
    assert any("不存在" in w for w in result.warnings)
def test_dependency_cycle_is_warned():
    people=[PersonModel("A","小A",frozenset({"all"}))]
    result=BaselineAllocator(people).allocate([CaseModel("C1","安装",dependency_ids=("C2",)),CaseModel("C2","配置",dependency_ids=("C1",))])
    assert any("循环" in w for w in result.warnings)
def test_flash_case_requires_media_and_uses_device():
    person=PersonModel("A","小A",frozenset({"all"}),fixed_device="THIN-01")
    result=BaselineAllocator([person]).allocate([CaseModel("C1","刷机",flash_required=True,installation_media="ELUX.iso")])
    assert result.assignments[0].execution_device=="THIN-01" and not any("没有填写" in w for w in result.warnings)
def test_functional_case_requires_prepared_version():
    person=PersonModel("A","小A",frozenset({"all"}),fixed_device="THIN-01")
    result=BaselineAllocator([person]).allocate([CaseModel("C1","Citrix",execution_version="v1")])
    assert any("尚未确认刷入版本" in w for w in result.warnings)
def test_flash_then_functional_case_is_valid():
    person=PersonModel("A","小A",frozenset({"all"}),fixed_device="THIN-01")
    result=BaselineAllocator([person]).allocate([CaseModel("C0","刷机",execution_version="v1",flash_required=True,installation_media="iso"),CaseModel("C1","Citrix",execution_version="v1")])
    assert [a.caswid for a in result.assignments] == ["C0","C1"]
    assert result.assignments[1].environment_status == "已准备: v1"
def test_dependencies_are_ordered_before_dependents():
    person=PersonModel("A","小A",frozenset({"all"}),fixed_device="THIN-01")
    result=BaselineAllocator([person]).allocate([CaseModel("C1","功能",execution_version="v1",dependency_ids=("C0",)),CaseModel("C0","刷机",execution_version="v1",flash_required=True,installation_media="iso")])
    assert [a.caswid for a in result.assignments] == ["C0","C1"]
