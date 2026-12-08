"""Create an administrator through a local authenticated Cloud SQL Auth Proxy.

Requires operator ADC with secret-access permission. No DB password is printed.
"""
import argparse
import getpass
import re
import sys
import time
from pathlib import Path
import google.auth
from google.auth.transport.requests import AuthorizedSession
import base64
from psycopg import connect
from psycopg.conninfo import conninfo_to_dict,make_conninfo
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'backend'))
from server import password_hash

if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--project',required=True)
    parser.add_argument('--prefix',default='rn-lounge')
    parser.add_argument('--port',type=int,default=55434)
    args=parser.parse_args()
    credentials,_=google.auth.default(scopes=['https://www.googleapis.com/auth/cloud-platform'])
    session=AuthorizedSession(credentials)
    response=session.get(f'https://secretmanager.googleapis.com/v1/projects/{args.project}/secrets/{args.prefix}-app-database-url/versions/latest:access',timeout=30)
    if response.status_code!=200: raise RuntimeError('Cannot access application DB secret; details omitted')
    parts=conninfo_to_dict(base64.b64decode(response.json()['payload']['data']).decode())
    parts.update(host='127.0.0.1',port=str(args.port))
    email=input('Admin email: ').strip().lower()
    if not re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+',email): raise ValueError('Invalid email')
    password=getpass.getpass('Admin password (minimum 14 characters): ')
    if len(password)<14 or password!=getpass.getpass('Confirm password: '): raise ValueError('Password mismatch or too short')
    with connect(make_conninfo(**parts)) as conn:
        conn.execute("INSERT INTO users(email,nickname,password,role,status,created) VALUES(%s,%s,%s,'admin','verified',%s)",(email,'운영팀',password_hash(password),int(time.time())))
    print('Administrator created')
