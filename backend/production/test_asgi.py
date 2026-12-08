import tempfile
import unittest
from pathlib import Path
from fastapi.testclient import TestClient
from server import Store
from production.app import create_app

class AsgiTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.store=Store(Path(self.temp.name)/'test.db')
        with self.store.db() as db: pass
        self.client=TestClient(create_app(self.store))
        self.client.__enter__()
    def tearDown(self):
        self.client.__exit__(None,None,None)
        self.temp.cleanup()
    def test_real_app_health_and_auth(self):
        response=self.client.get('/health')
        self.assertEqual(response.status_code,200)
        self.assertEqual(response.json()['service'],'rn-lounge')
        self.assertEqual(response.headers['cache-control'],'no-store')
        self.assertEqual(self.client.get('/posts').status_code,401)
    def test_stream_body_limits_and_invalid_json(self):
        self.assertEqual(self.client.post('/auth/login',content=b'x'*(3*1024*1024+1)).status_code,413)
        self.assertEqual(self.client.post('/auth/login',content='{',headers={'content-type':'application/json'}).status_code,400)
        self.assertEqual(self.client.post('/auth/login',json=[]).status_code,400)
        self.assertEqual(self.client.post('/auth/login',content='{}').status_code,415)
    def test_no_interactive_docs_or_request_data_in_error(self):
        self.assertNotEqual(self.client.get('/docs').status_code,200)
        self.assertNotIn('traceback',self.client.get('/private').text.lower())
    def test_register_me_and_pending_permissions(self):
        result=self.client.post('/auth/register',json={'email':'new@example.test','password':'TestOnly!2026','nickname':'새로운동료','role':'nurse','consent':True})
        self.assertEqual(result.status_code,200)
        self.assertEqual(result.json()['user']['status'],'pending')
        headers={'authorization':'Bearer '+result.json()['token']}
        self.assertEqual(self.client.get('/me',headers=headers).status_code,200)
        self.assertEqual(self.client.get('/posts',headers=headers).status_code,403)
