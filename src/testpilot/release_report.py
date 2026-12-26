import argparse
from .db import connect, initialize_database
from .report_service import find_release, release_report

def main():
    parser=argparse.ArgumentParser(); parser.add_argument('--database',default='data/testpilot_v02.db'); parser.add_argument('--version',required=True); parser.add_argument('--release-name',required=True); args=parser.parse_args()
    initialize_database(args.database)
    with connect(args.database) as connection:
        release=find_release(connection,args.version,args.release_name)
        if not release: raise SystemExit('找不到指定版本')
        report=release_report(connection,release['id'])
    print(f"版本: {args.version} / {args.release_name}")
    print(f"完成率: {report['completion_rate']:.1%} ({report['completed']}/{report['total']})")
    print(f"难度积分: {report['difficulty_points']}")
    print('人员汇总:')
    for row in report['by_tester']: print(f"  {row['tester_id']} {row['name']}: {row['completed']}/{row['assigned']}，积分{row['points'] or 0}")
    print(f"Blocked: {len(report['blocked'])}")
    print(f"Bug: {len(report['bugs'])}")
if __name__=='__main__': main()
