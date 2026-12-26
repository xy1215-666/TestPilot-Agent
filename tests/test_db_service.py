from pathlib import Path
from testpilot.db import connect, import_cases, initialize_database, upsert_tester
from testpilot.db_service import fetch_cases, fetch_testers, save_assignments
from testpilot.allocator import BaselineAllocator
from testpilot.excel_io import load_test_cases, load_testers

def test_database_driven_allocation(tmp_path):
    database=tmp_path/'testpilot.db'; initialize_database(database)
    testers=load_testers(Path('data/elux_testers.xlsx')); cases=load_test_cases(Path('data/elux_v02702_alpha1_cases.xlsx'))
    with connect(database) as connection:
        for tester in testers: upsert_tester(connection,tester.tester_id,tester.name,tester.fixed_device)
        import_cases(connection,cases)
        result=BaselineAllocator(fetch_testers(connection)).allocate(fetch_cases(connection))
        assert len(result.assignments)==24
        assert save_assignments(connection,result)==24
        assert connection.execute('SELECT COUNT(*) FROM assignments').fetchone()[0]==24
