import argparse
from pathlib import Path
from .db import connect, import_cases, import_resources, initialize_database, upsert_tester
from .excel_io import load_resources, load_test_cases, load_testers

def main():
    parser=argparse.ArgumentParser(); parser.add_argument('--database',default='data/testpilot_v02.db'); parser.add_argument('--cases',required=True); parser.add_argument('--testers',required=True); parser.add_argument('--resources'); args=parser.parse_args()
    Path(args.database).parent.mkdir(parents=True,exist_ok=True); initialize_database(args.database)
    cases=load_test_cases(args.cases); testers=load_testers(args.testers); resources=load_resources(args.resources) if args.resources else []
    with connect(args.database) as connection:
        for tester in testers: upsert_tester(connection,tester.tester_id,tester.name,tester.fixed_device)
        imported_cases=import_cases(connection,cases); imported_resources=import_resources(connection,resources)
    print(f'已导入测试人员: {len(testers)}'); print(f'已导入测试用例: {imported_cases}'); print(f'已导入资源: {imported_resources}')
if __name__=='__main__': main()
