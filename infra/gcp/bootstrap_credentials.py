"""Run ONLY after reviewing costs and applying stage-one infrastructure.

Uses Application Default Credentials. Generates secrets in memory and writes them
straight to Secret Manager. No secret values are printed, written to disk, stored
in Terraform state or passed through shell arguments.
"""
import argparse
import base64
import json
import secrets
import time
from urllib.parse import quote
import google.auth
from google.auth.transport.requests import AuthorizedSession
from psycopg.conninfo import make_conninfo


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--project',required=True)
    parser.add_argument('--instance',default='rn-lounge-pg')
    parser.add_argument('--connection',required=True)
    parser.add_argument('--prefix',default='rn-lounge')
    parser.add_argument('--confirm-create-database-credentials',action='store_true',required=True)
    args=parser.parse_args()
    credentials,_=google.auth.default(scopes=['https://www.googleapis.com/auth/cloud-platform'])
    session=AuthorizedSession(credentials)
    project=quote(args.project,safe='')
    sqlroot=f'https://sqladmin.googleapis.com/sql/v1beta4/projects/{project}'
    secretroot=f'https://secretmanager.googleapis.com/v1/projects/{project}/secrets'
    def call(method,url,body=None):
        response=session.request(method,url,json=body,timeout=30)
        if response.status_code not in (200,201):
            raise RuntimeError(f'Cloud operation failed with HTTP {response.status_code}; response omitted to protect secrets')
        return response.json()
    versions={}
    for kind in ('owner','app'):
        name=quote(args.prefix+'-'+kind+'-database-url',safe='')
        versions[kind]=call('GET',f'{secretroot}/{name}/versions').get('versions',[])
    if all(versions.values()):
        print('Both secret versions already exist; no password rotation performed')
        return
    if any(versions.values()): raise RuntimeError('Partial bootstrap detected. Review existing credentials before recovery; nothing overwritten')
    users=call('GET',f'{sqlroot}/instances/{quote(args.instance,safe="")}/users').get('items',[])
    if any(u.get('name')=='rn_owner' for u in users):
        raise RuntimeError('rn_owner already exists; refusing to reset its password implicitly')
    passwords={kind:secrets.token_urlsafe(36) for kind in ('owner','app')}
    operation=call('POST',f'{sqlroot}/instances/{quote(args.instance,safe="")}/users',{'name':'rn_owner','password':passwords['owner'],'type':'BUILT_IN'})
    for _ in range(150):
        if operation.get('status')=='DONE': break
        time.sleep(2)
        operation=call('GET',f'{sqlroot}/operations/{quote(operation["name"],safe="")}')
    if operation.get('status')!='DONE' or operation.get('error'):
        raise RuntimeError('Database user creation incomplete or failed; inspect Cloud SQL operation, no credentials printed')
    for kind in ('owner','app'):
        dsn=make_conninfo(dbname='postgres' if kind=='owner' else 'rn_lounge',user='rn_'+kind,password=passwords[kind],host='/cloudsql/'+args.connection,connect_timeout=5)
        name=quote(args.prefix+'-'+kind+'-database-url',safe='')
        call('POST',f'{secretroot}/{name}:addVersion',{'payload':{'data':base64.b64encode(dsn.encode()).decode()}})
    print('Owner and application secrets stored in Secret Manager. Execute the migration job before starting the API')

if __name__=='__main__': main()
