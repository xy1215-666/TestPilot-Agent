from pathlib import Path
import pytest
from testpilot.allocator import BaselineAllocator
from testpilot.db import connect, import_cases, initialize_database, upsert_tester
from testpilot.db_service import fetch_cases, fetch_testers, save_assignments
from testpilot.excel_io import load_test_cases, load_testers
from testpilot.release_service import get_or_create_release
from testpilot.reassignment_service import reassign

def test_reassignment_keeps_history(tmp_path):
    database=tmp_path/'testpilot.db'; initialize_database(database)
    with connect(database) as connection:
        for tester in load_testers('data/elux_testers.xlsx'): upsert_tester(connection,tester.tester_id,tester.name,tester.fixed_device)
        import_cases(connection,load_test_cases('data/elux_v02702_alpha1_cases.xlsx'))
        release_id=get_or_create_release(connection,'7.2702.0','Alpha1')
        result=BaselineAllocator(fetch_testers(connection)).allocate(fetch_cases(connection)); save_assignments(connection,result,release_id)
        assignment_id=reassign(connection,release_id,'FLASH-THIN-01','E','版本中途人员调整')
        row=connection.execute('SELECT t.tester_id FROM assignments a JOIN testers t ON t.id=a.tester_id WHERE a.id=?',(assignment_id,)).fetchone()
        assert row['tester_id']=='E'
        assert connection.execute('SELECT COUNT(*) FROM assignment_history').fetchone()[0]==1
