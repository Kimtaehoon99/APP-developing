"""Run explicitly with TEST_DATABASE_URL pointing to an expendable LOCAL PostgreSQL."""
import os
import sys
import tempfile
import unittest
import uuid
from pathlib import Path
import psycopg
from psycopg.conninfo import make_conninfo,conninfo_to_dict
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tests'))
from test_api import ApiTests
from production.database import PostgresStore,migrate
from production.storage import LocalStorage


@unittest.skipUnless(os.environ.get('TEST_DATABASE_URL'),'Explicit local PostgreSQL test database required')
class PostgresApiTests(ApiTests):
    def make_store(self,temp):
        self.base_dsn=os.environ['TEST_DATABASE_URL']
        if conninfo_to_dict(self.base_dsn).get('host') not in ('127.0.0.1','localhost'):
            raise RuntimeError('Tests must use a disposable LOCAL database')
        self.schema='test_'+uuid.uuid4().hex
        with psycopg.connect(self.base_dsn,autocommit=True) as conn:
            conn.execute(psycopg.sql.SQL('CREATE SCHEMA {}').format(psycopg.sql.Identifier(self.schema)))
        dsn=make_conninfo(self.base_dsn,options='-c search_path='+self.schema)
        migrate(dsn)
        return PostgresStore(dsn,LocalStorage(Path(temp)/'evidence'),allow_demo=True)

    def tearDown(self):
        super().tearDown()
        with psycopg.connect(self.base_dsn,autocommit=True) as conn:
            conn.execute(psycopg.sql.SQL('DROP SCHEMA {} CASCADE').format(psycopg.sql.Identifier(self.schema)))

    def test_rate_limit_survives_rollback_and_is_shared(self):
        from server import ApiError
        with self.assertRaises(ApiError):
            with self.store.db():
                self.store.rate_limit('rollback-probe',limit=1)
                raise ApiError(400,'Test rollback')
        second=PostgresStore(self.store.pool.conninfo,self.store.storage,allow_demo=True)
        try:
            with self.assertRaises(ApiError) as error: second.rate_limit('rollback-probe',limit=1)
            self.assertEqual(error.exception.status,429)
        finally: second.close()

    def test_storage_deletion_outbox_retries_after_failure(self):
        import base64
        from test_api import PNG
        token=self.register()['token']
        vid=self.call('/verification','POST',{'organization':'테스트 간호학과','evidence':PNG,'consent':True},token)['id']
        self.call(f'/admin/verifications/{vid}/evidence',token=self.admin)
        original=self.store.storage.delete
        self.store.storage.delete=lambda key: (_ for _ in ()).throw(OSError('Synthetic storage outage'))
        self.call(f'/admin/verifications/{vid}/decision','POST',{'decision':'approve','note':'테스트 승인'},self.admin)
        with self.store.db() as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM evidence_deletions').fetchone()[0],1)
        self.store.storage.delete=original
        self.store.drain_deletions()
        with self.store.db() as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM evidence_deletions').fetchone()[0],0)
        self.assertFalse(list(self.store.storage.root.rglob('evidence/*')))

if __name__=='__main__': unittest.main()
