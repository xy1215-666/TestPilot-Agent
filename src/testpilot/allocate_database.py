import argparse
from .allocator import BaselineAllocator
from .db import connect, initialize_database
from .db_service import fetch_cases, fetch_resources, fetch_testers, resource_capacities, save_assignments

def main():
    parser=argparse.ArgumentParser(); parser.add_argument('--database',default='data/testpilot_v02.db'); args=parser.parse_args()
    initialize_database(args.database)
    with connect(args.database) as connection:
        result=BaselineAllocator(fetch_testers(connection), resources=resource_capacities(fetch_resources(connection))).allocate(fetch_cases(connection))
        saved=save_assignments(connection,result)
    print(f'数据库分配完成: {saved} 条')
    print(f'未分配: {len(result.unassigned)}')
    print(f'警告: {len(result.warnings)}')
if __name__=='__main__': main()


