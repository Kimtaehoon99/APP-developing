"""Pooled PostgreSQL implementation of the shared community business API."""
import hashlib
import logging
import threading
import time
import uuid
from contextlib import contextmanager
from pathlib import Path
import psycopg
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool
from server import Store, ApiError, require

log=logging.getLogger('rn.database')


class Row(dict):
    # Retain the existing Store's scalar indexing without changing public API shapes.
    def __getitem__(self,key):
        return list(self.values())[key] if isinstance(key,int) else super().__getitem__(key)


class Cursor:
    def __init__(self,cursor): self.cursor=cursor
    @property
    def rowcount(self): return self.cursor.rowcount
    def fetchone(self):
        row=self.cursor.fetchone()
        return None if row is None else Row(row)
    def fetchall(self): return [Row(r) for r in self.cursor.fetchall()]


class Connection:
    """Only bound parameters change dialect; business SQL itself is portable SQL.

    All statements are repository-owned constants (no literal '?' strings). Never
    pass user SQL here. User values always remain bound parameters.
    """
    def __init__(self,conn): self.conn=conn
    def execute(self,sql,params=None):
        return Cursor(self.conn.execute(sql.replace('?', '%s'),params))
    def executemany(self,sql,rows):
        with self.conn.cursor() as cursor: cursor.executemany(sql.replace('?', '%s'),rows)


def migrate(dsn):
    with psycopg.connect(dsn) as conn:
        conn.execute('SELECT pg_advisory_xact_lock(73815501)')
        conn.execute('CREATE TABLE IF NOT EXISTS schema_migrations(version INTEGER PRIMARY KEY, applied BIGINT NOT NULL)')
        for file in sorted((Path(__file__).parent/'migrations').glob('*.sql')):
            version=int(file.name.split('_')[0])
            if not conn.execute('SELECT 1 FROM schema_migrations WHERE version=%s',(version,)).fetchone():
                conn.execute(file.read_text())
                conn.execute('INSERT INTO schema_migrations VALUES(%s,%s)',(version,int(time.time())))


class PostgresStore(Store):
    integrity_errors=(psycopg.IntegrityError,)

    def __init__(self,dsn,storage,pool_size=6,allow_demo=False):
        self.storage=storage
        self.pool=ConnectionPool(dsn,min_size=1,max_size=pool_size,open=True,timeout=5,kwargs={'row_factory':dict_row,'connect_timeout':5},check=ConnectionPool.check_connection)
        self.limiter=ConnectionPool(dsn,min_size=0,max_size=2,open=True,timeout=3,kwargs={'row_factory':dict_row,'connect_timeout':5})
        self.cleanup_lock=threading.Lock()
        self.next_cleanup=0
        self._drain_local=threading.local()
        self.pool.wait(timeout=15)
        with self.db() as db:
            require(db.execute('SELECT MAX(version) AS version FROM schema_migrations').fetchone()['version']==1,'Run database migration before starting API',503)
            demo=db.execute("SELECT 1 FROM settings WHERE key='demo' AND value='1'").fetchone()
            require(allow_demo or not demo,'Production database must not contain demo accounts',503)

    @contextmanager
    def db(self):
        with self.pool.connection() as conn:
            with conn.transaction():
                yield Connection(conn)
        if getattr(self._drain_local,'pending',False):
            self._drain_local.pending=False
            self.drain_deletions()

    def close(self):
        self.pool.close()
        self.limiter.close()

    def seed_demo(self):
        raise RuntimeError('Demo seeding is disabled for PostgreSQL production stores')

    def rate_limit(self,key,limit=15,window=600):
        bucket=int(time.time())//window
        digest=hashlib.sha256(key.encode()).hexdigest()
        # Independent pool/transaction: failed logins and rejected writes still count,
        # and an API transaction cannot exhaust its own nested connection pool.
        with self.limiter.connection() as conn:
            row=conn.execute('''INSERT INTO rate_limits(key,bucket,count,expires) VALUES(%s,%s,1,%s)
              ON CONFLICT(key) DO UPDATE SET bucket=excluded.bucket,expires=excluded.expires,
              count=CASE WHEN rate_limits.bucket=excluded.bucket THEN rate_limits.count+1 ELSE 1 END
              RETURNING count''',(digest,bucket,int(time.time())+2*window)).fetchone()
        require(row['count']<=limit,'요청이 많습니다. 잠시 후 다시 시도해주세요',429)

    def cleanup(self,db,now):
        # The separate scheduled maintenance job is authoritative for retention.
        # Read requests should not perform a global cleanup UPDATE every time.
        if now < self.next_cleanup: return
        with self.cleanup_lock:
            if now < self.next_cleanup: return
            self.expire(db,now)
            self.next_cleanup=now+60

    def expire(self,db,now):
        rows=db.execute("SELECT id FROM verifications WHERE status='pending' AND created<? FOR UPDATE",(now-7*86400,)).fetchall()
        for row in rows:
            self.clear_evidence(db,row['id'])
            db.execute("UPDATE verifications SET status='expired',note='7일 보관기간 만료. 다시 신청해주세요' WHERE id=?",(row['id'],))
        db.execute('DELETE FROM sessions WHERE expires<=?',(now,))
        db.execute('DELETE FROM rate_limits WHERE expires<?',(now,))

    def create_verification(self,db,user_id,organization,evidence,media_type,now):
        key='evidence/'+uuid.uuid4().hex
        self.storage.put(key,evidence,media_type)
        try:
            return db.execute('INSERT INTO verifications(user_id,organization,evidence_key,media_type,created) VALUES(?,?,?,?,?) RETURNING id',(user_id,organization,key,media_type,now)).fetchone()['id']
        except Exception:
            # The bucket lifecycle also removes orphan objects after seven days.
            try: self.storage.delete(key)
            except Exception: log.error('evidence_upload_cleanup_failed')
            raise

    def read_evidence(self,row):
        return self.storage.get(row['evidence_key']) if row['evidence_key'] else None

    def clear_evidence(self,db,vid):
        row=db.execute('SELECT evidence_key FROM verifications WHERE id=? FOR UPDATE',(vid,)).fetchone()
        if row and row['evidence_key']:
            self._drain_local.pending=True
            db.execute('INSERT INTO evidence_deletions(key,created) VALUES(?,?) ON CONFLICT DO NOTHING',(row['evidence_key'],int(time.time())))
        db.execute('UPDATE verifications SET evidence=NULL,evidence_key=NULL WHERE id=?',(vid,))

    def drain_deletions(self):
        if getattr(self._drain_local,'active',False): return
        self._drain_local.active=True
        try:
            # This runs after commit. An outbox preserves retries after storage failures.
            with self.pool.connection() as conn:
                rows=conn.execute('SELECT key FROM evidence_deletions ORDER BY created LIMIT 20 FOR UPDATE SKIP LOCKED').fetchall()
                for row in rows:
                    try:
                        self.storage.delete(row['key'])
                        conn.execute('DELETE FROM evidence_deletions WHERE key=%s',(row['key'],))
                    except Exception:
                        log.error('evidence_delete_retry_required')
        finally:
            self._drain_local.active=False
