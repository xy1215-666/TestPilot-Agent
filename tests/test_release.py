from pathlib import Path
import pytest
from testpilot.db import connect, import_cases, initialize_database, upsert_tester
from testpilot.db_service import fetch_cases, fetch_testers, save_assignments
from testpilot.release_service import get_or_create_release, release_assignment_count
from testpilot.allocator import BaselineAllocator
from testpilot.excel_io import load_test_cases, load_testers

def test_release_is_idempotent_and_assignment_is_bound(tmp_path):
    database=tmp_path/'testpilot.db'; initialize_database(database)
    testers=load_testers(Path('data/elux_testers.xlsx')); cases=load_test_cases(Path('data/elux_v02702_alpha1_cases.xlsx'))
    with connect(database) as connection:
        for tester in testers: upsert_tester(connection,tester.tester_id,tester.name,tester.fixed_device)
        import_cases(connection,cases)
        release_id=get_or_create_release(connection,'7.2702.0','Alpha1','2026-12-18')
        assert get_or_create_release(connection,'7.2702.0','Alpha1','2026-12-18')==release_id
        result=BaselineAllocator(fetch_testers(connection)).allocate(fetch_cases(connection))
        assert save_assignments(connection,result,release_id)==24
        assert release_assignment_count(connection,release_id)==24
        assert connection.execute('SELECT COUNT(*) FROM releases').fetchone()[0]==1
