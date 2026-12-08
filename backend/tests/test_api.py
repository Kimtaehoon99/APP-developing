"""HTTP integration tests against an isolated real server and disposable SQLite DB."""
import base64
import http.client
import json
import tempfile
import threading
import time
import unittest
from urllib.parse import quote
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from server import Store, create_server, password_hash

PNG = base64.b64encode(base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+aJ1sAAAAASUVORK5CYII=')).decode()

class ApiTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.store = self.make_store(self.temp.name)
        self.store.import_hospitals(Path(__file__).resolve().parents[1]/'data'/'hospitals.csv')
        Store.seed_demo(self.store)
        self.server = create_server(self.store,port=0)
        self.thread = threading.Thread(target=self.server.serve_forever,daemon=True)
        self.thread.start()
        self.nurse = self.login('nurse@example.test')['token']
        self.student = self.login('student@example.test')['token']
        self.admin = self.login('admin@example.test')['token']

    def make_store(self,temp):
        return Store(Path(temp)/'test.db')

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()
        if hasattr(self.store,'close'): self.store.close()
        self.temp.cleanup()

    def call(self,path,method='GET',data=None,token='',expected=200):
        connection = http.client.HTTPConnection('127.0.0.1',self.server.server_port,timeout=10)
        headers = {'Authorization':'Bearer '+token}
        body = None
        if data is not None:
            body = json.dumps(data).encode()
            headers['Content-Type']='application/json'
        connection.request(method,quote(path,safe='/?=&'),body,headers)
        response = connection.getresponse()
        result = json.loads(response.read())
        self.assertEqual(response.status,expected,result)
        self.assertEqual(response.getheader('Cache-Control'),'no-store')
        connection.close()
        return result

    def login(self,email):
        return self.call('/auth/login','POST',{'email':email,'password':'DemoOnly!2026'})

    def register(self, role='student', email='pending@example.test'):
        return self.call('/auth/register','POST',{'email':email,'password':'SecureTest!2026','nickname':'새로운동료','role':role,'consent':True})

    def review(self,**changes):
        data={'rating':4,'body':'실제 테스트를 위한 근무 경험 내용입니다.','experience':3,'salary_year':time.gmtime().tm_year,'annual_salary':5000,'salary_basis':'total','privacy_ack':True}
        data.update(changes)
        return data

    def test_health_and_authentication(self):
        self.assertEqual(self.call('/health')['status'],'ok')
        self.call('/boards',expected=401)
        self.call('/auth/login','POST',{'email':'nurse@example.test','password':'WrongPassword!'},expected=401)
        self.call('/auth/register','POST',{'email':'bad','password':'short'},expected=400)
        self.call('/admin/queue',token=self.nurse,expected=403)

    def test_pending_cannot_access_community_or_self_approve(self):
        result=self.register(); token=result['token']
        self.assertEqual(result['user']['status'],'pending')
        self.call('/posts',token=token,expected=403)
        self.call('/hospitals',token=token,expected=403)
        self.call('/admin/queue',token=token,expected=403)
        self.call('/auth/register','POST',{'email':'admin2@example.test','password':'SecureTest!2026','nickname':'운영자위조','role':'admin','consent':True},expected=400)

    def test_verification_review_requires_evidence_and_deletes_it(self):
        token=self.register('nurse')['token']
        data={'organization':'테스트병원 간호사 재직·면허','evidence':PNG,'consent':True}
        vid=self.call('/verification','POST',data,token)['id']
        self.call('/verification','POST',data,token,expected=409)
        self.call(f'/admin/verifications/{vid}/evidence',token=token,expected=403)
        decision={'decision':'approve','note':'자격 및 현재 재직 증빙 확인'}
        self.call(f'/admin/verifications/{vid}/decision','POST',decision,self.admin,expected=409)
        self.call(f'/admin/verifications/{vid}/evidence',token=self.admin)
        self.call(f'/admin/verifications/{vid}/decision','POST',decision,self.admin)
        self.assertEqual(self.call('/me',token=token)['user']['status'],'verified')
        self.call('/boards',token=token)
        self.call(f'/admin/verifications/{vid}/evidence',token=self.admin,expected=404)
        with self.store.db() as db:
            self.assertIsNone(db.execute('SELECT evidence FROM verifications WHERE id=?',(vid,)).fetchone()[0])

    def test_oversize_and_non_image_evidence_rejected(self):
        token=self.register()['token']
        self.call('/verification','POST',{'organization':'간호학과','evidence':base64.b64encode(b'not an image'*20).decode(),'consent':True},token,expected=400)
        self.call('/verification','POST',{'organization':'간호학과','evidence':PNG,'consent':False},token,expected=400)

    def test_expired_evidence_and_membership(self):
        token=self.register()['token']
        vid=self.call('/verification','POST',{'organization':'간호학과','evidence':PNG,'consent':True},token)['id']
        with self.store.db() as db:
            db.execute('UPDATE verifications SET created=? WHERE id=?',(int(time.time())-8*86400,vid))
            db.execute("UPDATE users SET verified_until=1 WHERE email='nurse@example.test'")
        if hasattr(self.store,'next_cleanup'): self.store.next_cleanup=0
        self.assertEqual(self.call('/me',token=token)['verifications'][0]['status'],'expired')
        self.call('/posts',token=self.nurse,expected=403)
        self.assertEqual(self.call('/me',token=self.nurse)['user']['status'],'pending')
        with self.store.db() as db:
            self.assertIsNone(db.execute('SELECT evidence FROM verifications WHERE id=?',(vid,)).fetchone()[0])

    def test_student_cannot_write_hospital_review_even_with_forged_role(self):
        payload=self.review(role='nurse',status='verified')
        self.call('/hospitals/snu/reviews','POST',payload,self.student,expected=403)
        self.call('/hospitals/snu/reviews','POST',payload,self.nurse)
        self.call('/hospitals/snu/reviews','POST',payload,self.nurse,expected=409)
        self.call('/hospitals/unknown/reviews',token=self.nurse,expected=404)

    def test_salary_validation_and_threshold(self):
        for changes in [{'experience':0},{'annual_salary':-1},{'salary_year':2099},{'rating':True},{'salary_basis':'net'}]:
            self.call('/hospitals/snu/reviews','POST',self.review(**changes),self.nurse,expected=400)
        self.call('/hospitals/snu/reviews','POST',self.review(),self.nurse)
        first=self.call('/hospitals/snu/reviews',token=self.student)
        self.assertEqual(first['salaries'],[])
        for key in ['author','nickname','annual_salary','email']:
            self.assertNotIn(key,first['reviews'][0])
        with self.store.db() as db:
            hashed=password_hash('SecureTest!2026')
            for i,salary in enumerate([6000,7000]):
                uid=db.execute("INSERT INTO users(email,nickname,password,role,status,verified_until,created) VALUES(?,?,?,'nurse','verified',?,?) RETURNING id",(f'colleague{i}@example.test','동료',hashed,int(time.time())+86400,int(time.time()))).fetchone()['id']
                db.execute('INSERT INTO reviews(author,hospital_id,rating,body,experience,salary_year,annual_salary,salary_basis,created) VALUES(?,?,?,?,?,?,?,?,?)',(uid,'snu',4,'실제 테스트용 리뷰',3,time.gmtime().tm_year,salary,'total',int(time.time())))
        grouped=self.call('/hospitals/snu/reviews',token=self.student)['salaries']
        self.assertEqual(len(grouped),1)
        self.assertEqual(grouped[0]['samples'],3)
        self.assertEqual(grouped[0]['average'],6000)

    def test_bullying_is_private_until_moderated(self):
        item=self.call('/posts','POST',{'board':'bullying','title':'검토를 요청하는 상담','body':'공개 전 확인이 필요한 상담 내용입니다.','privacy_ack':True},self.nurse)
        pid=item['id'];self.assertEqual(item['status'],'pending')
        own=self.call('/posts?board=bullying',token=self.nurse)['posts']
        self.assertEqual(len(own),1)
        self.assertEqual(self.call('/posts?board=bullying',token=self.student)['posts'],[])
        self.call(f'/posts/{pid}/comments',token=self.student,expected=404)
        self.call(f'/posts/{pid}/comments','POST',{'body':'댓글'},self.nurse,expected=403)
        self.call(f'/admin/posts/{pid}/decision','POST',{'decision':'approve'},self.nurse,expected=403)
        self.call(f'/admin/posts/{pid}/decision','POST',{'decision':'approve'},self.admin)
        self.assertEqual(len(self.call('/posts?board=bullying',token=self.student)['posts']),1)

    def test_post_comment_like_block_and_delete_permissions(self):
        pid=self.call('/posts','POST',{'board':'career','title':'면접 준비 질문입니다','body':'병원 면접 준비에 대해 이야기해요.','privacy_ack':True},self.nurse)['id']
        self.call(f'/posts/{pid}/comments','POST',{'body':'함께 준비해요'},self.student)
        self.assertEqual(len(self.call(f'/posts/{pid}/comments',token=self.nurse)['comments']),1)
        self.assertTrue(self.call(f'/posts/{pid}/like','POST',{},self.student)['liked'])
        self.assertFalse(self.call(f'/posts/{pid}/like','POST',{},self.student)['liked'])
        self.call(f'/posts/{pid}','DELETE',token=self.student,expected=403)
        author=next(p['author'] for p in self.call('/posts',token=self.student)['posts'] if p['id']==pid)
        self.call('/blocks','POST',{'user_id':author},self.student)
        self.assertFalse(any(p['id']==pid for p in self.call('/posts',token=self.student)['posts']))
        self.call(f'/posts/{pid}/comments',token=self.student,expected=404)
        self.call(f'/posts/{pid}','DELETE',token=self.nurse)
        self.call(f'/posts/{pid}/comments',token=self.nurse,expected=404)

    def test_report_moderation_and_suspension(self):
        rid=self.call('/hospitals/snu/reviews','POST',self.review(),self.nurse)['id']
        report={'target_type':'review','target_id':rid,'reason':'개인정보 포함 의심'}
        self.call('/reports','POST',report,self.student)
        self.call('/reports','POST',report,self.student,expected=409)
        queue=self.call('/admin/queue',token=self.admin)
        report_id=queue['reports'][0]['id'];author=queue['reports'][0]['author']
        self.assertIn('근무 경험',queue['reports'][0]['content'])
        self.call(f'/admin/reports/{report_id}/decision','POST',{'decision':'remove'},self.admin)
        self.assertEqual(self.call('/hospitals/snu/reviews',token=self.student)['reviews'],[])
        self.call(f'/admin/users/{author}/suspend','POST',{},self.admin)
        self.call('/posts',token=self.nurse,expected=401)
        self.call('/auth/login','POST',{'email':'nurse@example.test','password':'DemoOnly!2026'},expected=403)

    def test_anonymous_review_block_and_own_deletion(self):
        rid=self.call('/hospitals/snu/reviews','POST',self.review(),self.nurse)['id']
        self.call(f'/reviews/{rid}','DELETE',token=self.student,expected=403)
        self.call(f'/reviews/{rid}/block-author','POST',{},self.student)
        self.assertEqual(self.call('/hospitals/snu/reviews',token=self.student)['reviews'],[])
        self.call(f'/reviews/{rid}','DELETE',token=self.nurse)
        self.assertEqual(self.call('/hospitals/snu/reviews',token=self.nurse)['reviews'],[])

    def test_pending_and_verified_account_erasure(self):
        token=self.register()['token']
        self.call('/verification','POST',{'organization':'간호학과','evidence':PNG,'consent':True},token)
        self.call('/account','DELETE',token=token)
        self.call('/me',token=token,expected=401)
        self.call('/hospitals/snu/reviews','POST',self.review(),self.nurse)
        self.call('/account','DELETE',token=self.nurse)
        self.call('/posts',token=self.nurse,expected=401)
        with self.store.db() as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM verifications').fetchone()[0],0)
            self.assertEqual(db.execute('SELECT COUNT(*) FROM reviews').fetchone()[0],0)
            self.assertFalse(db.execute("SELECT 1 FROM users WHERE email='nurse@example.test'").fetchone())

    def test_hospital_search_and_required_boards(self):
        hospitals=self.call('/hospitals?q=서울대학교',token=self.student)
        self.assertTrue(any(h['id']=='snu' for h in hospitals['hospitals']))
        self.assertTrue(all(h['source_url'].startswith('https://') for h in hospitals['hospitals']))
        regions=self.call('/hospitals?region=제주',token=self.student)['hospitals']
        self.assertTrue(regions);self.assertTrue(all(h['region']=='제주' for h in regions))
        self.assertEqual(len(self.call('/boards',token=self.student)['boards']),6)

    def test_session_logout_and_invalid_json(self):
        self.call('/auth/logout','POST',{},self.student)
        self.call('/posts',token=self.student,expected=401)
        conn=http.client.HTTPConnection('127.0.0.1',self.server.server_port,timeout=10)
        conn.request('POST','/auth/login',b'{',{'Content-Type':'application/json'})
        response=conn.getresponse();self.assertEqual(response.status,400);response.read();conn.close()

    def test_feed_cursor_has_no_duplicate_posts(self):
        with self.store.db() as db:
            uid=db.execute("SELECT id FROM users WHERE email='nurse@example.test'").fetchone()[0]
            db.executemany("INSERT INTO posts(author,board,title,body,status,created) VALUES(?,'career','페이지 테스트','테스트용 페이지 내용입니다.','published',?)",[(uid,int(time.time())) for _ in range(105)])
        first=self.call('/posts?board=career',token=self.student)
        self.assertEqual(len(first['posts']),100)
        cursor=first['next_before']
        self.assertIsNotNone(cursor)
        second=self.call(f'/posts?board=career&before={cursor}',token=self.student)
        self.assertTrue(second['posts'])
        self.assertFalse({p['id'] for p in first['posts']} & {p['id'] for p in second['posts']})
        self.call('/posts?before=invalid',token=self.student,expected=400)

    def test_paid_placements_audience_expiry_and_aggregate_clicks(self):
        data={'kind':'job','audience':'nurse','sponsor':'테스트 병원','title':'경력 간호사 채용 안내','body':'테스트용 공고이며 실제 채용이 아닙니다.','url':'https://example.org/jobs','fee':100000,'days':30}
        self.call('/admin/placements','POST',data,self.nurse,expected=403)
        self.call('/admin/placements','POST',dict(data,url='http://example.org'),self.admin,expected=400)
        pid=self.call('/admin/placements','POST',data,self.admin)['id']
        self.assertEqual(self.call('/placements',token=self.student)['placements'],[])
        self.assertEqual(self.call('/placements',token=self.nurse)['placements'][0]['id'],pid)
        self.assertNotIn('fee',self.call('/placements',token=self.nurse)['placements'][0])
        self.call(f'/placements/{pid}/click','POST',{},self.student,expected=404)
        self.call(f'/placements/{pid}/click','POST',{},self.nurse)
        self.call(f'/placements/{pid}/click','POST',{},self.nurse)
        self.assertEqual(self.call('/admin/placements',token=self.admin)['placements'][0]['clicks'],1)
        self.call(f'/admin/placements/{pid}','DELETE',token=self.admin)
        self.assertEqual(self.call('/placements',token=self.nurse)['placements'],[])
        self.call(f'/placements/{pid}/click','POST',{},self.nurse,expected=404)

    def test_contract_details_are_admin_only(self):
        self.call('/admin/placements',token=self.student,expected=403)
        pending=self.register()['token']
        self.call('/placements',token=pending,expected=403)

if __name__=='__main__': unittest.main()
