from dataclasses import dataclass, field

@dataclass(frozen=True)
class TestCase:
    caswid: str
    summary: str
    steps: str = ""
    module: str = ""
    priority: str = ""
    precondition: str = ""
    expected_result: str = ""
    execution_version: str = ""
    execution_date: str = ""
    difficulty: int = 2
    required_resources: tuple[str, ...] = ()
    dependency_ids: tuple[str, ...] = ()
    network_type: str = "wired_server"
    installation_media: str = ""
    flash_required: bool = False
    environment_state: str = ""
    task_type: str = "functional"
    target_device: str = ""
    image_version: str = ""
    image_file: str = ""
    image_path: str = ""

@dataclass(frozen=True)
class Tester:
    tester_id: str
    name: str
    available_days: frozenset[str]
    fixed_device: str = ""
    skills: dict[str, int] = field(default_factory=dict)
    hours_by_date: dict[str, float] = field(default_factory=dict)

    def hours_on(self, day: str) -> float:
        if day and day != "all" and "all" not in self.available_days and day not in self.available_days:
            return 0
        return self.hours_by_date.get(day, 8)

@dataclass(frozen=True)
class Resource:
    resource_id: str
    name: str
    quantity: int = 1
    shared: bool = True
    allocation_mode: str = "parallel"

@dataclass(frozen=True)
class Assignment:
    caswid: str
    tester_id: str
    tester_name: str
    reason: str
    execution_version: str = ""
    execution_date: str = ""
    execution_device: str = ""
    environment_status: str = ""
    module: str = ""
    difficulty: int = 2

@dataclass
class AssignmentResult:
    assignments: list[Assignment] = field(default_factory=list)
    unassigned: list[tuple[str, str]] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
