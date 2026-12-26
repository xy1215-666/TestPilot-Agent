import argparse
from .allocator import BaselineAllocator
from .db import connect, initialize_database
from .db_service import fetch_cases, fetch_resources, fetch_testers, resource_capacities, save_assignments
from .release_service import release_day, get_or_create_release, release_assignment_count

def main():
    parser=argparse.ArgumentParser(); parser.add_argument('--database',default='data/testpilot_v02.db'); parser.add_argument('--version',required=True); parser.add_argument('--release-name',required=True); parser.add_argument('--date',default=''); args=parser.parse_args()
    initialize_database(args.database)
    with connect(args.database) as connection:
        release_id=get_or_create_release(connection,args.version,args.release_name,args.date)
        if release_assignment_count(connection,release_id):
            raise SystemExit(f'版本已存在分配记录，拒绝重复分配: {args.version} / {args.release_name}')
        result=BaselineAllocator(fetch_testers(connection), workday=release_day(connection, release_id), resources=resource_capacities(fetch_resources(connection))).allocate(fetch_cases(connection, release_id))
        saved=save_assignments(connection,result,release_id)
    print(f'版本: {args.version} / {args.release_name}')
    print(f'已保存分配: {saved} 条')
    print(f'未分配: {len(result.unassigned)}')
    print(f'警告: {len(result.warnings)}')
if __name__=='__main__': main()


