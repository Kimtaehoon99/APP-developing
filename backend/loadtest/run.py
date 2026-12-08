"""Disposable local-only PostgreSQL + real Uvicorn workload. Never target production.

Run with TEST_DATABASE_URL and the production virtualenv; results include achieved
throughput, HTTP failures and latencies. This does not prove cloud capacity.
"""
import argparse
import concurrent.futures
import hashlib
import json
import math
import os
from pathlib import Path
import secrets
import signal
import socket
import subprocess
import sys
import tempfile
import time
import uuid
import httpx
import psycopg
from psycopg.conninfo import conninfo_to_dict,make_conninfo
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from server import password_hash
from production.database import migrate,PostgresStore
from production.storage import LocalStorage


def percentile(values,p): return sorted(values)[max(0,math.ceil(len(values)*p)-1)] if values else 0


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--rps',type=int,default=10)
    parser.add_argument('--seconds',type=int,default=30)
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    if not 1<=args.rps<=100 or not 5<=args.seconds<=120: parser.error('Use 1..100 RPS and 5..120 seconds')
    base=os.environ['TEST_DATABASE_URL']
    if conninfo_to_dict(base).get('host') not in ('127.0.0.1','localhost'): raise RuntimeError('LOCAL disposable PostgreSQL only')
    schema='load_'+uuid.uuid4().hex
    with psycopg.connect(base,autocommit=True) as db:
        db.execute(psycopg.sql.SQL('CREATE SCHEMA {}').format(psycopg.sql.Identifier(schema)))
    dsn=make_conninfo(base,options='-c search_path='+schema)
    temp=tempfile.TemporaryDirectory()
    process=None
    try:
        migrate(dsn)
        store=PostgresStore(dsn,LocalStorage(Path(temp.name)/'evidence'))
        store.import_hospitals(Path(__file__).resolve().parents[1]/'data'/'hospitals.csv')
        tokens=[secrets.token_urlsafe(32) for _ in range(1000)]
        now=int(time.time())
        with store.db() as db:
            hashed=password_hash('SyntheticLoadOnly!2026')
            for i in range(1000):
                uid=db.execute("INSERT INTO users(email,nickname,password,role,status,verified_until,created) VALUES(?,?,?,'nurse','verified',?,?) RETURNING id",(f'load{i}@example.test','부하테스트합성회원',hashed,now+86400,now)).fetchone()['id']
                db.execute('INSERT INTO sessions VALUES(?,?,?)',(hashlib.sha256(tokens[i].encode()).hexdigest(),uid,now+86400))
            db.executemany("INSERT INTO posts(author,board,title,body,status,created) VALUES(?,'career','SYNTHETIC LOAD TEST','Disposable synthetic content; not real community data.','published',?)",[(i%1000+1,now) for i in range(10000)])
        store.close()
        sock=socket.socket();sock.bind(('127.0.0.1',0));port=sock.getsockname()[1];sock.close()
        env=dict(os.environ,DATABASE_URL=dsn,APP_ENV='development',EVIDENCE_DIR=str(Path(temp.name)/'evidence'),PORT=str(port),PYTHONPATH=str(Path(__file__).resolve().parents[1]))
        log=open(Path(temp.name)/'server.log','w')
        process=subprocess.Popen([sys.executable,'-m','production.run'],env=env,stdout=log,stderr=log)
        url=f'http://127.0.0.1:{port}'
        with httpx.Client(base_url=url,timeout=15,trust_env=False) as client:
            for _ in range(100):
                try:
                    if client.get('/health').status_code==200: break
                except httpx.HTTPError: pass
                time.sleep(.1)
            else: raise RuntimeError('Uvicorn did not become ready')
            # Warm-up is explicit; cold-start latency is outside this local measurement.
            for token in tokens[:5]: client.get('/posts',headers={'authorization':'Bearer '+token})
            def send(i):
                start=time.perf_counter()
                headers={'authorization':'Bearer '+tokens[i%len(tokens)]}
                try:
                    choice=i%20
                    if choice<12: response=client.get('/posts?board=career',headers=headers); good='posts' in response.json()
                    elif choice<16: response=client.get('/hospitals?q=',headers=headers); good=len(response.json().get('hospitals',[]))==81
                    elif choice<19: response=client.get('/hospitals/snu/reviews',headers=headers); good='salary_notice' in response.json()
                    else: response=client.post('/posts',headers=headers,json={'board':'career','title':'SYNTHETIC LOAD TEST','body':'Disposable automated test content.','privacy_ack':True});good='id' in response.json()
                    return (time.perf_counter()-start)*1000,response.status_code==200 and good
                except Exception: return (time.perf_counter()-start)*1000,False
            started=time.perf_counter();futures=[]
            with concurrent.futures.ThreadPoolExecutor(max_workers=16) as pool:
                for i in range(args.rps*args.seconds):
                    delay=started+i/args.rps-time.perf_counter()
                    if delay>0: time.sleep(delay)
                    futures.append(pool.submit(send,i))
                results=[f.result() for f in futures]
            elapsed=time.perf_counter()-started
        latencies=[x[0] for x in results];failed=sum(not x[1] for x in results)
        report={'environment':'local Uvicorn + Docker PostgreSQL 16; NOT a cloud capacity guarantee','synthetic_users':1000,'synthetic_posts':10000,'warmup_excluded':True,'workload':'60% post list,20% hospital list,15% salary/reviews,5% create post; no login or image upload load','target_rps':args.rps,'duration_seconds':args.seconds,'requests':len(results),'failures':failed,'error_rate':failed/len(results),'achieved_rps':round(len(results)/elapsed,2),'p50_ms':round(percentile(latencies,.5),2),'p95_ms':round(percentile(latencies,.95),2),'p99_ms':round(percentile(latencies,.99),2)}
        args.output.parent.mkdir(parents=True,exist_ok=True);args.output.write_text(json.dumps(report,ensure_ascii=False,indent=2))
        print(json.dumps(report,ensure_ascii=False,indent=2))
        if report['error_rate']>=.01 or report['p95_ms']>500 or report['achieved_rps']<args.rps*.9: raise SystemExit(1)
    finally:
        if process:
            process.terminate()
            try: process.wait(timeout=10)
            except subprocess.TimeoutExpired: process.kill();process.wait()
        temp.cleanup()
        with psycopg.connect(base,autocommit=True) as db:
            db.execute(psycopg.sql.SQL('DROP SCHEMA {} CASCADE').format(psycopg.sql.Identifier(schema)))

if __name__=='__main__': main()
