"""Explicit production commands; never create a demo account."""
import argparse
import getpass
import os
import re
import time
from server import password_hash
from production.database import migrate,PostgresStore
from production.app import make_storage


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('command',choices=['migrate','import-hospitals','create-admin','maintenance'])
    parser.add_argument('--file')
    args=parser.parse_args()
    dsn=os.environ['DATABASE_URL']
    if args.command=='migrate':
        migrate(dsn)
        print('Database migrations complete')
        return
    store=PostgresStore(dsn,make_storage())
    try:
        if args.command=='import-hospitals':
            if not args.file: parser.error('--file is required')
            print('Imported hospital records:',store.import_hospitals(args.file))
        elif args.command=='create-admin':
            email=input('Admin email: ').strip().lower()
            if not re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+',email): raise ValueError('Invalid email')
            password=getpass.getpass('Admin password (minimum 14 characters): ')
            if len(password)<14 or password!=getpass.getpass('Confirm password: '): raise ValueError('Password mismatch or too short')
            with store.db() as db:
                db.execute("INSERT INTO users(email,nickname,password,role,status,created) VALUES(?,?,?,'admin','verified',?)",(email,'운영팀',password_hash(password),int(time.time())))
            print('Admin created; no password was written to setup instructions')
        else:
            with store.db() as db: store.expire(db,int(time.time()))
            store.drain_deletions()
            print('Retention and deletion retry job complete')
    finally: store.close()

if __name__=='__main__': main()
