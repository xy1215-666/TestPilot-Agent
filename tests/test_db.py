from pathlib import Path
from testpilot.db import connect, import_cases, initialize_database, upsert_tester
from testpilot.excel_io import load_test_cases, load_testers
def test_database_schema_and_import(tmp_path):
    database=tmp_path/'testpilot.db'; initialize_database(database)
    testers=load_testers(Path('data/elux_testers.xlsx')); cases=load_test_cases(Path('data/elux_v02702_alpha1_cases.xlsx'))
    with connect(database) as connection:
        for tester in testers: upsert_tester(connection,tester.tester_id,tester.name,tester.fixed_device)
        assert import_cases(connection,cases)==24
        assert connection.execute('SELECT COUNT(*) FROM testers').fetchone()[0]==5
        assert connection.execute('SELECT COUNT(*) FROM test_cases').fetchone()[0]==24
        assert connection.execute('SELECT COUNT(*) FROM case_dependencies').fetchone()[0]>0
