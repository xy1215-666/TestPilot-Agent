from pathlib import Path
from testpilot.allocator import BaselineAllocator
from testpilot.db import connect, import_cases, initialize_database, upsert_tester
from testpilot.db_service import fetch_cases, fetch_testers, save_assignments
from testpilot.execution_service import record_execution, release_progress
from testpilot.excel_io import load_test_cases, load_testers
from testpilot.release_service import get_or_create_release
from testpilot.report_service import release_report

def test_release_report(tmp_path):
    database=tmp_path/'testpilot.db'; initialize_database(database)
    with connect(database) as connection:
        for tester in load_testers(Path('data/elux_testers.xlsx')): upsert_tester(connection,tester.tester_id,tester.name,tester.fixed_device)
        import_cases(connection,load_test_cases(Path('data/elux_v02702_alpha1_cases.xlsx')))
        release_id=get_or_create_release(connection,'7.2702.0','Alpha1')
        result=BaselineAllocator(fetch_testers(connection)).allocate(fetch_cases(connection)); save_assignments(connection,result,release_id)
        record_execution(connection,release_id,'FLASH-THIN-01','2026-12-18','Blocked','等待安装盘')
        record_execution(connection,release_id,'ELUX-002','2026-12-18','Fail','配置失败','BUG-002')
        report=release_report(connection,release_id)
        assert report['total']==24 and report['completed']==1
        assert release_progress(connection, release_id)["remaining"] == 23
        assert len(report['blocked'])==1 and len(report['bugs'])==1
        assert len(report['by_tester'])==5
