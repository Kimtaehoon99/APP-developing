"""Run hourly in production. A real scheduler must invoke this retained script."""
import argparse
import time
from server import Store

if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--db',required=True)
    args=parser.parse_args()
    store=Store(args.db)
    with store.db() as db:
        cursor=db.execute("UPDATE verifications SET evidence=NULL,status='expired',note='7일 보관기간 만료. 다시 신청해주세요' WHERE status='pending' AND created<?",(int(time.time())-7*86400,))
        print(f'Expired evidence records: {cursor.rowcount}')
