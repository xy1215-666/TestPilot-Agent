from pathlib import Path
from testpilot.allocator import BaselineAllocator
from testpilot.db import connect, import_cases, initialize_database, upsert_tester
from testpilot.db_service import fetch_cases, fetch_testers, save_assignments
from testpilot.execution_service import record_execution, release_progress
from testpilot.excel_io import load_test_cases, load_testers
from testpilot.release_service import get_or_create_release

def test_execution_result_and_progress(tmp_path):
    database=tmp_path/'testpilot.db'; initialize_database(database)
    with connect(database) as connection:
        for tester in load_testers(Path('data/elux_testers.xlsx')): upsert_tester(connection,tester.tester_id,tester.name,tester.fixed_device)
        import_cases(connection,load_test_cases(Path('data/elux_v02702_alpha1_cases.xlsx')))
        release_id=get_or_create_release(connection,'7.2702.0','Alpha1')
        result=BaselineAllocator(fetch_testers(connection)).allocate(fetch_cases(connection)); save_assignments(connection,result,release_id)
        record_execution(connection,release_id,'FLASH-THIN-01','2026-12-18','Fail','刷机失败','BUG-001')
        record_execution(connection,release_id,'ELUX-002','2026-12-18','Pass','')
        progress=release_progress(connection,release_id)
        assert progress['total']==24
        assert progress['completed']==2
        assert progress['bug_count']==1
        assert progress['remaining']==22

