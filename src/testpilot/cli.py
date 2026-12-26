import argparse
from .db_service import resource_capacities
from .allocator import BaselineAllocator
from .excel_io import load_resources, load_test_cases, load_testers
from .exporter import export_assignments

def main() -> None:
    parser = argparse.ArgumentParser(description="TestPilot V0.1 baseline allocator")
    parser.add_argument("--cases", required=True)
    parser.add_argument("--testers", required=True)
    parser.add_argument("--resources")
    parser.add_argument("--output", default="assignment_result.xlsx")
    args = parser.parse_args()

    resources = resource_capacities(load_resources(args.resources)) if args.resources else {}

    result = BaselineAllocator(load_testers(args.testers), resources=resources).allocate(load_test_cases(args.cases))
    export_assignments(result, args.output)
    print(f"已分配: {len(result.assignments)}")
    print(f"未分配: {len(result.unassigned)}")
    print(f"警告: {len(result.warnings)}")

if __name__ == "__main__":
    main()
