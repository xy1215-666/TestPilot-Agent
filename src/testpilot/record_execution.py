import argparse
from .db import connect, initialize_database
from .execution_service import record_execution, release_progress
from .release_service import get_or_create_release

def main():
    parser=argparse.ArgumentParser(); parser.add_argument('--database',default='data/testpilot_v02.db'); parser.add_argument('--version',required=True); parser.add_argument('--release-name',required=True); parser.add_argument('--caswid',required=True); parser.add_argument('--date',required=True); parser.add_argument('--result',required=True,choices=['Pass','Fail','Blocked']); parser.add_argument('--comment',default=''); parser.add_argument('--bug-id',default=''); parser.add_argument('--incomplete',action='store_true'); args=parser.parse_args()
    initialize_database(args.database)
    with connect(args.database) as connection:
        release_id=get_or_create_release(connection,args.version,args.release_name)
        record_execution(connection,release_id,args.caswid,args.date,args.result,args.comment,args.bug_id,not args.incomplete)
        print(release_progress(connection,release_id))
if __name__=='__main__': main()
