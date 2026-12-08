"""RN Lounge development API. Standard-library HTTP + SQLite, no production TLS termination."""
import argparse
import base64
import csv
import hashlib
import hmac
import json
import os
import re
import secrets
import sqlite3
import threading
import time
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

BOARDS = [
    ('career', '취업 상담', '면접·자기소개서·병원 선택을 함께 고민해요'),
    ('stories', '취업 후기', '전형별 경험과 준비 과정을 나눠요'),
    ('bullying', '태움 신고·상담', '운영자 비공개 접수 후 검토하여 공개해요'),
    ('student', '실습·국가고시', '실습 준비부터 국가고시까지'),
    ('newgrad', '신규 간호사 적응', '첫 출근부터 독립까지 함께해요'),
    ('shift', '교대근무·커리어', '건강한 근무와 다음 커리어를 이야기해요'),
]
MIN_SALARY_SAMPLES = 3
SCHEMA = '''
CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY,value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY, email TEXT UNIQUE NOT NULL, nickname TEXT NOT NULL,
 password TEXT NOT NULL, role TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'pending', verified_until INTEGER NOT NULL DEFAULT 0, created INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS sessions(token TEXT PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id), expires INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS hospitals(id TEXT PRIMARY KEY, name TEXT NOT NULL, region TEXT NOT NULL, university TEXT NOT NULL, source_url TEXT NOT NULL, provenance TEXT NOT NULL DEFAULT 'curated_unverified');
CREATE TABLE IF NOT EXISTS verifications(id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id), organization TEXT NOT NULL,
 evidence BLOB, media_type TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'pending', note TEXT NOT NULL DEFAULT '', created INTEGER NOT NULL);
CREATE UNIQUE INDEX IF NOT EXISTS one_pending_verification ON verifications(user_id) WHERE status='pending';
CREATE TABLE IF NOT EXISTS posts(id INTEGER PRIMARY KEY, author INTEGER NOT NULL REFERENCES users(id), board TEXT NOT NULL, title TEXT NOT NULL, body TEXT NOT NULL,
 status TEXT NOT NULL, created INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS comments(id INTEGER PRIMARY KEY, post_id INTEGER NOT NULL REFERENCES posts(id), author INTEGER NOT NULL REFERENCES users(id), body TEXT NOT NULL, created INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS reviews(id INTEGER PRIMARY KEY, author INTEGER NOT NULL REFERENCES users(id), hospital_id TEXT NOT NULL REFERENCES hospitals(id), rating INTEGER NOT NULL,
 body TEXT NOT NULL, experience INTEGER NOT NULL, salary_year INTEGER NOT NULL, annual_salary INTEGER NOT NULL, salary_basis TEXT NOT NULL, created INTEGER NOT NULL,
 UNIQUE(author,hospital_id,salary_year));
CREATE TABLE IF NOT EXISTS reports(id INTEGER PRIMARY KEY, reporter INTEGER NOT NULL REFERENCES users(id), target_type TEXT NOT NULL, target_id INTEGER NOT NULL,
 reason TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'pending', created INTEGER NOT NULL, UNIQUE(reporter,target_type,target_id));
CREATE TABLE IF NOT EXISTS blocks(user_id INTEGER NOT NULL REFERENCES users(id), blocked_id INTEGER NOT NULL REFERENCES users(id), PRIMARY KEY(user_id,blocked_id));
CREATE TABLE IF NOT EXISTS likes(user_id INTEGER NOT NULL REFERENCES users(id), post_id INTEGER NOT NULL REFERENCES posts(id), PRIMARY KEY(user_id,post_id));
CREATE TABLE IF NOT EXISTS placements(id INTEGER PRIMARY KEY, kind TEXT NOT NULL, sponsor TEXT NOT NULL, title TEXT NOT NULL, body TEXT NOT NULL,
 url TEXT NOT NULL, audience TEXT NOT NULL, starts INTEGER NOT NULL, ends INTEGER NOT NULL, fee INTEGER NOT NULL, active INTEGER NOT NULL DEFAULT 1);
CREATE TABLE IF NOT EXISTS placement_events(placement_id INTEGER NOT NULL REFERENCES placements(id), user_id INTEGER NOT NULL REFERENCES users(id), kind TEXT NOT NULL, day INTEGER NOT NULL,
 PRIMARY KEY(placement_id,user_id,kind,day));
CREATE TABLE IF NOT EXISTS audit(id INTEGER PRIMARY KEY, actor INTEGER NOT NULL, action TEXT NOT NULL, target INTEGER NOT NULL, created INTEGER NOT NULL);
'''

class ApiError(Exception):
    def __init__(self, status, message):
        self.status, self.message = status, message


def require(condition, message, status=400):
    if not condition:
        raise ApiError(status, message)


def text_field(data, key, minimum=1, maximum=3000):
    value = data.get(key, '')
    require(isinstance(value, str), f'{key}: 문자열이 필요합니다')
    value = value.strip()
    require(minimum <= len(value) <= maximum, f'{key}: {minimum}~{maximum}자 입력해주세요')
    return value


def int_field(data, key, low, high):
    value = data.get(key)
    require(type(value) is int and low <= value <= high, f'{key}: {low}~{high} 범위가 필요합니다')
    return value


def password_hash(password):
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac('sha256', password.encode(), salt.encode(), 310000).hex()
    return f'{salt}:{digest}'


def password_matches(password, stored):
    salt, digest = stored.split(':')
    candidate = hashlib.pbkdf2_hmac('sha256', password.encode(), salt.encode(), 310000).hex()
    return hmac.compare_digest(candidate, digest)


class Store:
    integrity_errors = (sqlite3.IntegrityError,)

    def __init__(self, path):
        self.path = str(path)
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        with self.db() as db:
            db.executescript(SCHEMA)
        os.chmod(path, 0o600)
        self.throttle = {}
        self.throttle_lock = threading.Lock()

    @contextmanager
    def db(self):
        db = sqlite3.connect(self.path, timeout=15)
        db.row_factory = sqlite3.Row
        db.execute('PRAGMA foreign_keys=ON')
        db.execute('PRAGMA secure_delete=ON')
        try:
            with db:
                yield db
        finally:
            db.close()

    def cleanup(self,db,now):
        db.execute("UPDATE verifications SET evidence=NULL,status='expired',note='7일 보관기간 만료. 다시 신청해주세요' WHERE status='pending' AND created<?",(now-7*86400,))
        db.execute('DELETE FROM sessions WHERE expires<=?',(now,))

    def create_verification(self,db,user_id,organization,evidence,media_type,now):
        return db.execute('INSERT INTO verifications(user_id,organization,evidence,media_type,created) VALUES(?,?,?,?,?) RETURNING id',(user_id,organization,evidence,media_type,now)).fetchone()['id']

    def read_evidence(self,row):
        return row['evidence']

    def clear_evidence(self,db,vid):
        db.execute('UPDATE verifications SET evidence=NULL WHERE id=?',(vid,))

    def import_hospitals(self, path):
        with open(path, encoding='utf-8-sig', newline='') as file:
            rows = list(csv.DictReader(file))
        require(bool(rows), '병원 목록이 비어 있습니다')
        for row in rows:
            require(all(row.get(k, '').strip() for k in ('id','name','region','university','source_url')), '병원 CSV 필수 필드 누락')
            require(re.fullmatch(r'[a-z0-9]+(?:-[a-z0-9]+)*',row['id']), '병원 ID는 영문 소문자·숫자·하이픈을 사용해주세요')
            require(row['source_url'].startswith('https://'), '공식 출처 HTTPS URL이 필요합니다')
        require(len({r['id'] for r in rows}) == len(rows), '병원 ID 중복')
        with self.db() as db:
            db.executemany('INSERT INTO hospitals(id,name,region,university,source_url,provenance) VALUES(?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET name=excluded.name,region=excluded.region,university=excluded.university,source_url=excluded.source_url,provenance=excluded.provenance',
                           [(r['id'],r['name'],r['region'],r['university'],r['source_url'],r.get('provenance') or 'curated_unverified') for r in rows])
        return len(rows)

    def rate_limit(self, key, limit=15, window=600):
        now = time.time()
        with self.throttle_lock:
            if len(self.throttle) > 10000:
                self.throttle = {k:v for k,v in self.throttle.items() if v[0] > now-window}
            start, count = self.throttle.get(key, (now, 0))
            if now-start >= window:
                start, count = now, 0
            self.throttle[key] = (start, count+1)
            require(count < limit, '요청이 많습니다. 잠시 후 다시 시도해주세요', 429)

    def public_user(self, user):
        return {k:user[k] for k in ('id','nickname','role','status','verified_until')}

    def user(self, db, token, verified=True, admin=False):
        token_hash = hashlib.sha256(token.encode()).hexdigest()
        row = db.execute('SELECT u.* FROM sessions s JOIN users u ON u.id=s.user_id WHERE s.token=? AND s.expires>?', (token_hash,int(time.time()))).fetchone()
        require(row is not None, '로그인이 필요합니다', 401)
        require(row['status'] != 'suspended', '이용이 제한된 계정입니다', 403)
        if row['role']!='admin' and row['status']=='verified' and row['verified_until']<int(time.time()):
            db.execute("UPDATE users SET status='pending' WHERE id=?", (row['id'],))
            row = db.execute('SELECT * FROM users WHERE id=?',(row['id'],)).fetchone()
        if verified:
            require(row['status']=='verified', '학생/현직자 인증 승인이 필요합니다', 403)
        if admin:
            require(row['role']=='admin', '운영자 권한이 필요합니다', 403)
        return row

    def post_access(self, db, post_id, user):
        row = db.execute('SELECT * FROM posts WHERE id=?', (post_id,)).fetchone()
        require(row is not None and row['status']!='removed' and (row['status']=='published' or row['author']==user['id'] or user['role']=='admin'), '게시글을 찾을 수 없습니다', 404)
        require(not db.execute('SELECT 1 FROM blocks WHERE user_id=? AND blocked_id=?',(user['id'],row['author'])).fetchone(), '차단한 이용자의 글입니다', 404)
        return row

    def dispatch(self, method, path, query, data, token, ip):
        now = int(time.time())
        with self.db() as db:
            self.cleanup(db,now)
            if path=='/health' and method=='GET':
                db.execute('SELECT 1').fetchone()
                return {'status':'ok','service':'rn-lounge','schema':1}
            if path in ('/auth/register','/auth/login') and method=='POST':
                self.rate_limit(ip+':auth',limit=120)
                email = text_field(data,'email',3,254).lower()
                require(re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+', email), '이메일 형식을 확인해주세요')
                self.rate_limit('auth-account:'+email)
                password = text_field(data,'password',10,128)
                if path.endswith('register'):
                    role = data.get('role')
                    require(role in ('student','nurse'), '학생 또는 현직 간호사를 선택해주세요')
                    nickname = text_field(data,'nickname',2,20)
                    require(data.get('consent') is True, '이용약관·개인정보 처리 동의가 필요합니다')
                    try:
                        db.execute('INSERT INTO users(email,nickname,password,role,created) VALUES(?,?,?,?,?)',(email,nickname,password_hash(password),role,now))
                    except self.integrity_errors:
                        raise ApiError(409,'이미 사용 중인 이메일입니다')
                row = db.execute('SELECT * FROM users WHERE email=?',(email,)).fetchone()
                # Compute an equivalent hash even for unknown accounts.
                ok = password_matches(password, row['password']) if row else password_matches(password,'0'*32+':'+'0'*64)
                require(ok and row is not None, '이메일 또는 비밀번호가 일치하지 않습니다', 401)
                require(row['status']!='suspended','이용이 제한된 계정입니다',403)
                raw = secrets.token_urlsafe(32)
                db.execute('INSERT INTO sessions VALUES(?,?,?)',(hashlib.sha256(raw.encode()).hexdigest(),row['id'],now+7*86400))
                return {'token':raw,'user':self.public_user(row)}
            if path=='/me' and method=='GET':
                user = self.user(db,token,False)
                requests = db.execute('SELECT id,organization,status,note,created FROM verifications WHERE user_id=? ORDER BY id DESC LIMIT 5',(user['id'],)).fetchall()
                return {'user':self.public_user(user),'verifications':[dict(r) for r in requests]}
            if path=='/auth/logout' and method=='POST':
                db.execute('DELETE FROM sessions WHERE token=?',(hashlib.sha256(token.encode()).hexdigest(),))
                return {'ok':True}
            if path=='/verification' and method=='POST':
                user = self.user(db,token,False)
                require(user['status']=='pending','인증 신청이 필요하지 않은 계정입니다',409)
                self.rate_limit(f"{user['id']}:verification", 5, 3600)
                organization = text_field(data,'organization',2,100)
                require(data.get('consent') is True, '증빙 검토·보관 동의가 필요합니다')
                try:
                    evidence = base64.b64decode(data.get('evidence',''), validate=True)
                except (ValueError,TypeError):
                    raise ApiError(400,'증빙 파일 형식 오류')
                require(50 <= len(evidence) <= 2*1024*1024, '증빙은 2MB 이하 PNG/JPEG 이미지를 사용해주세요')
                png = evidence.startswith(b'\x89PNG\r\n\x1a\n')
                jpg = evidence.startswith(b'\xff\xd8\xff')
                require(png or jpg,'증빙은 PNG/JPEG만 허용됩니다')
                media_type = 'image/png' if png else 'image/jpeg'
                try:
                    vid = self.create_verification(db,user['id'],organization,evidence,media_type,now)
                except self.integrity_errors:
                    raise ApiError(409,'검토 중인 인증 신청이 있습니다')
                return {'id':vid,'status':'pending'}
            if path.startswith('/admin/'):
                user = self.user(db,token,admin=True)
                if path=='/admin/placements' and method=='GET':
                    rows=db.execute('SELECT p.*, (SELECT COUNT(*) FROM placement_events e WHERE e.placement_id=p.id AND e.kind=\'click\') AS clicks FROM placements p ORDER BY p.id DESC').fetchall()
                    return {'placements':[dict(r) for r in rows]}
                if path=='/admin/placements' and method=='POST':
                    kind=data.get('kind'); audience=data.get('audience')
                    require(kind in ('sponsor','job') and audience in ('all','student','nurse'),'광고 유형·대상을 확인해주세요')
                    sponsor=text_field(data,'sponsor',2,80); title=text_field(data,'title',2,100); body=text_field(data,'body',5,1000)
                    url=text_field(data,'url',10,500); parsed=urlparse(url)
                    require(parsed.scheme=='https' and parsed.hostname and not parsed.username and not parsed.password,'외부 링크는 자격증명이 없는 HTTPS URL이어야 합니다')
                    days=int_field(data,'days',1,90); fee=int_field(data,'fee',0,100000000)
                    cur=db.execute('INSERT INTO placements(kind,sponsor,title,body,url,audience,starts,ends,fee) VALUES(?,?,?,?,?,?,?,?,?) RETURNING id',(kind,sponsor,title,body,url,audience,now,now+days*86400,fee))
                    placement_id=cur.fetchone()['id']
                    db.execute('INSERT INTO audit(actor,action,target,created) VALUES(?,?,?,?)',(user['id'],'create_placement',placement_id,now))
                    return {'id':placement_id}
                match=re.fullmatch(r'/admin/placements/(\d+)',path)
                if match and method=='DELETE':
                    db.execute('UPDATE placements SET active=0 WHERE id=?',(int(match[1]),))
                    return {'ok':True}
                if path=='/admin/queue' and method=='GET':
                    ver = db.execute("SELECT v.id,v.user_id,v.organization,v.created,u.role,u.nickname FROM verifications v JOIN users u ON u.id=v.user_id WHERE v.status='pending' ORDER BY v.id").fetchall()
                    posts = db.execute("SELECT id,title,body,created FROM posts WHERE status='pending' ORDER BY id").fetchall()
                    reports = db.execute("SELECT id,target_type,target_id,reason,created FROM reports WHERE status='pending'").fetchall()
                    enriched = []
                    for report in reports:
                        table = {'post':'posts','comment':'comments','review':'reviews'}[report['target_type']]
                        target = db.execute(f'SELECT * FROM {table} WHERE id=?',(report['target_id'],)).fetchone()
                        item = dict(report)
                        item['content'] = target['body'] if target else '(삭제된 콘텐츠)'
                        item['author'] = target['author'] if target else 0
                        enriched.append(item)
                    return {'verifications':[dict(r) for r in ver],'posts':[dict(r) for r in posts],'reports':enriched}
                match = re.fullmatch(r'/admin/verifications/(\d+)/evidence',path)
                if match and method=='GET':
                    row = db.execute("SELECT * FROM verifications WHERE id=? AND status='pending'",(int(match[1]),)).fetchone()
                    require(row is not None,'증빙이 없거나 보관기간이 만료되었습니다',404)
                    evidence = self.read_evidence(row)
                    require(evidence,'증빙이 없거나 보관기간이 만료되었습니다',404)
                    db.execute('INSERT INTO audit(actor,action,target,created) VALUES(?,?,?,?)',(user['id'],'read_evidence',int(match[1]),now))
                    return {'evidence':base64.b64encode(evidence).decode(),'media_type':row['media_type']}
                match = re.fullmatch(r'/admin/verifications/(\d+)/decision',path)
                if match and method=='POST':
                    decision = data.get('decision')
                    require(decision in ('approve','reject'),'approve 또는 reject가 필요합니다')
                    vid = int(match[1])
                    row = db.execute("SELECT * FROM verifications WHERE id=? AND status='pending'",(vid,)).fetchone()
                    require(row is not None,'검토 중인 신청을 찾을 수 없습니다',404)
                    note = text_field(data,'note',2,300)
                    require(row['user_id']!=user['id'],'본인의 인증을 승인할 수 없습니다',403)
                    require(decision!='approve' or db.execute("SELECT 1 FROM audit WHERE actor=? AND action='read_evidence' AND target=?",(user['id'],vid)).fetchone(),'증빙을 먼저 열어 검토해주세요',409)
                    self.clear_evidence(db,vid)
                    db.execute('UPDATE verifications SET status=?,note=?,evidence=NULL WHERE id=?',('approved' if decision=='approve' else 'rejected',note,vid))
                    if decision=='approve':
                        db.execute("UPDATE users SET status='verified',verified_until=? WHERE id=?",(now+180*86400,row['user_id']))
                    db.execute('INSERT INTO audit(actor,action,target,created) VALUES(?,?,?,?)',(user['id'],decision+'_verification',vid,now))
                    return {'ok':True}
                match = re.fullmatch(r'/admin/posts/(\d+)/decision',path)
                if match and method=='POST':
                    decision = data.get('decision')
                    require(decision in ('approve','reject'),'approve 또는 reject가 필요합니다')
                    cur = db.execute("UPDATE posts SET status=? WHERE id=? AND status='pending'",('published' if decision=='approve' else 'rejected',int(match[1])))
                    require(cur.rowcount==1,'검토 중인 글을 찾을 수 없습니다',404)
                    db.execute('INSERT INTO audit(actor,action,target,created) VALUES(?,?,?,?)',(user['id'],decision+'_post',int(match[1]),now))
                    return {'ok':True}
                match = re.fullmatch(r'/admin/reports/(\d+)/decision',path)
                if match and method=='POST':
                    row = db.execute("SELECT * FROM reports WHERE id=? AND status='pending'",(int(match[1]),)).fetchone()
                    require(row is not None,'신고를 찾을 수 없습니다',404)
                    action = data.get('decision')
                    require(action in ('dismiss','remove'),'dismiss 또는 remove가 필요합니다')
                    if action=='remove':
                        table = {'post':'posts','comment':'comments','review':'reviews'}[row['target_type']]
                        if table=='posts':
                            db.execute("UPDATE posts SET status='removed' WHERE id=?",(row['target_id'],))
                        else:
                            db.execute(f'DELETE FROM {table} WHERE id=?',(row['target_id'],))
                    db.execute("UPDATE reports SET status='resolved' WHERE id=?",(int(match[1]),))
                    db.execute('INSERT INTO audit(actor,action,target,created) VALUES(?,?,?,?)',(user['id'],action+'_report',int(match[1]),now))
                    return {'ok':True}
                match = re.fullmatch(r'/admin/users/(\d+)/suspend',path)
                if match and method=='POST':
                    uid = int(match[1])
                    require(uid!=user['id'],'자신의 계정은 정지할 수 없습니다')
                    cur = db.execute("UPDATE users SET status='suspended' WHERE id=? AND role!='admin'",(uid,))
                    require(cur.rowcount==1,'계정을 찾을 수 없거나 운영자 계정입니다',404)
                    db.execute('DELETE FROM sessions WHERE user_id=?',(uid,))
                    db.execute('INSERT INTO audit(actor,action,target,created) VALUES(?,?,?,?)',(user['id'],'suspend_user',uid,now))
                    return {'ok':True}
                raise ApiError(404,'운영자 API를 찾을 수 없습니다')
            user = self.user(db,token,verified=not(path=='/account' and method=='DELETE'))
            if method in ('POST','DELETE'):
                self.rate_limit(f"{user['id']}:write",60,60)
            if path=='/placements' and method=='GET':
                rows=db.execute("SELECT id,kind,sponsor,title,body,url FROM placements WHERE active=1 AND starts<=? AND ends>? AND audience IN ('all',?) ORDER BY kind,id DESC",(now,now,user['role'])).fetchall()
                return {'placements':[dict(r) for r in rows]}
            match=re.fullmatch(r'/placements/(\d+)/click',path)
            if match and method=='POST':
                pid=int(match[1])
                row=db.execute("SELECT url FROM placements WHERE id=? AND active=1 AND starts<=? AND ends>? AND audience IN ('all',?)",(pid,now,now,user['role'])).fetchone()
                require(row is not None,'종료되었거나 접근할 수 없는 광고입니다',404)
                db.execute("INSERT INTO placement_events VALUES(?,?,'click',?) ON CONFLICT DO NOTHING",(pid,user['id'],now//86400))
                return {'url':row['url']}
            if path=='/boards' and method=='GET':
                return {'boards':[{'id':b,'name':n,'description':d} for b,n,d in BOARDS]}
            if path=='/posts' and method=='GET':
                board = query.get('board',[''])[0]
                search = query.get('q',[''])[0][:100]
                before_text=query.get('before',[''])[0]
                require(not before_text or before_text.isdigit(),'페이지 커서를 확인해주세요')
                before=int(before_text) if before_text else 2**63-1
                require(before<=2**63-1,'페이지 커서를 확인해주세요')
                require(not board or board in dict((b,n) for b,n,_ in BOARDS),'게시판을 확인해주세요')
                rows = db.execute('''SELECT p.id,p.author,p.board,p.title,p.body,p.status,p.created,u.nickname,u.role,
                  (SELECT COUNT(*) FROM comments c WHERE c.post_id=p.id) AS comments,
                  (SELECT COUNT(*) FROM likes l WHERE l.post_id=p.id) AS likes
                  FROM posts p JOIN users u ON p.author=u.id
                  WHERE (p.status='published' OR (p.author=? AND p.status IN ('pending','rejected')))
                  AND p.id<? AND (?='' OR p.board=?) AND (?='' OR p.title LIKE ? OR p.body LIKE ?)
                  AND p.author NOT IN (SELECT blocked_id FROM blocks WHERE user_id=?) ORDER BY p.id DESC LIMIT 100''',
                  (user['id'],before,board,board,search,'%'+search+'%','%'+search+'%',user['id'])).fetchall()
                return {'posts':[dict(r) for r in rows],'next_before':rows[-1]['id'] if len(rows)==100 else None}
            if path=='/posts' and method=='POST':
                board = data.get('board')
                require(board in {b for b,_,_ in BOARDS},'게시판을 확인해주세요')
                title, body = text_field(data,'title',2,100), text_field(data,'body',5,5000)
                require(data.get('privacy_ack') is True,'환자·동료의 식별정보를 제외했는지 확인해주세요')
                status = 'pending' if board=='bullying' else 'published'
                cur = db.execute('INSERT INTO posts(author,board,title,body,status,created) VALUES(?,?,?,?,?,?) RETURNING id',(user['id'],board,title,body,status,now))
                return {'id':cur.fetchone()['id'],'status':status}
            match = re.fullmatch(r'/posts/(\d+)(/comments|/like)?',path)
            if match:
                pid, part = int(match[1]), match[2]
                post = self.post_access(db,pid,user)
                if part=='/comments' and method=='GET':
                    rows = db.execute('SELECT c.id,c.author,c.body,c.created,u.nickname FROM comments c JOIN users u ON u.id=c.author WHERE c.post_id=? AND c.author NOT IN (SELECT blocked_id FROM blocks WHERE user_id=?) ORDER BY c.id LIMIT 200',(pid,user['id'])).fetchall()
                    return {'comments':[dict(r) for r in rows]}
                if part=='/comments' and method=='POST':
                    require(post['status']=='published','공개된 글에만 댓글을 쓸 수 있습니다',403)
                    cur = db.execute('INSERT INTO comments(post_id,author,body,created) VALUES(?,?,?,?) RETURNING id',(pid,user['id'],text_field(data,'body',1,1000),now))
                    return {'id':cur.fetchone()['id']}
                if part=='/like' and method=='POST':
                    require(post['status']=='published','공개된 글만 추천할 수 있습니다',403)
                    exists = db.execute('SELECT 1 FROM likes WHERE user_id=? AND post_id=?',(user['id'],pid)).fetchone()
                    if exists: db.execute('DELETE FROM likes WHERE user_id=? AND post_id=?',(user['id'],pid))
                    else: db.execute('INSERT INTO likes VALUES(?,?)',(user['id'],pid))
                    return {'liked':not bool(exists)}
                if part is None and method=='DELETE':
                    require(post['author']==user['id'] or user['role']=='admin','작성자만 삭제할 수 있습니다',403)
                    db.execute("UPDATE posts SET status='removed' WHERE id=?",(pid,))
                    return {'ok':True}
            if path=='/hospitals' and method=='GET':
                search = query.get('q',[''])[0][:100]
                region = query.get('region',[''])[0]
                rows = db.execute('SELECT h.*, (SELECT COUNT(*) FROM reviews r WHERE r.hospital_id=h.id) AS review_count FROM hospitals h WHERE (h.name LIKE ? OR h.university LIKE ?) AND (?=\'\' OR h.region=?) ORDER BY h.region,h.name',('%'+search+'%','%'+search+'%',region,region)).fetchall()
                return {'hospitals':[dict(r) for r in rows],'coverage':'초기 수동 정리 목록 · 전국 전수·최신성 미검증','total':db.execute('SELECT COUNT(*) FROM hospitals').fetchone()[0]}
            match = re.fullmatch(r'/hospitals/([a-z0-9-]+)/reviews',path)
            if match:
                hid = match[1]
                require(db.execute('SELECT 1 FROM hospitals WHERE id=?',(hid,)).fetchone(),'병원을 찾을 수 없습니다',404)
                if method=='POST':
                    require(user['role']=='nurse','인증된 현직 간호사만 병원 리뷰를 작성할 수 있습니다',403)
                    require(data.get('privacy_ack') is True,'식별정보를 제외했는지 확인해주세요')
                    rating = int_field(data,'rating',1,5)
                    experience = int_field(data,'experience',1,45)
                    current_year = time.gmtime().tm_year
                    year = int_field(data,'salary_year',current_year-5,current_year)
                    salary = int_field(data,'annual_salary',1000,30000)
                    basis = data.get('salary_basis')
                    require(basis in ('base','total'),'기본급/총수령 기준을 선택해주세요')
                    body = text_field(data,'body',10,3000)
                    try:
                        cur = db.execute('INSERT INTO reviews(author,hospital_id,rating,body,experience,salary_year,annual_salary,salary_basis,created) VALUES(?,?,?,?,?,?,?,?,?) RETURNING id',(user['id'],hid,rating,body,experience,year,salary,basis,now))
                    except self.integrity_errors:
                        raise ApiError(409,'병원별로 같은 기준연도 리뷰는 한 번만 작성할 수 있습니다')
                    return {'id':cur.fetchone()['id']}
                if method=='GET':
                    rows = db.execute('SELECT id,author,rating,body,experience,salary_year,created FROM reviews WHERE hospital_id=? AND author NOT IN (SELECT blocked_id FROM blocks WHERE user_id=?) ORDER BY id DESC LIMIT 100',(hid,user['id'])).fetchall()
                    # No raw salary, author identity, or nickname is exposed on hospital reviews.
                    reviews = [dict({k:r[k] for k in ('id','rating','body','experience','salary_year','created')},is_mine=r['author']==user['id']) for r in rows]
                    stats = db.execute('SELECT experience,salary_year,salary_basis,COUNT(*) AS samples,CAST(ROUND(AVG(annual_salary)) AS INTEGER) AS average,MIN(annual_salary) AS low,MAX(annual_salary) AS high FROM reviews WHERE hospital_id=? GROUP BY experience,salary_year,salary_basis HAVING COUNT(*)>=? ORDER BY salary_year DESC,experience',(hid,MIN_SALARY_SAMPLES)).fetchall()
                    return {'reviews':reviews,'salaries':[dict(r) for r in stats],'salary_notice':'자가보고·세전·만원/년. 동일 연차·연도·급여기준 3건 이상부터 공개. 실제 급여를 보장하지 않습니다.'}
            match = re.fullmatch(r'/reviews/(\d+)(/block-author)?',path)
            if match:
                row = db.execute('SELECT author FROM reviews WHERE id=?',(int(match[1]),)).fetchone()
                require(row is not None,'리뷰를 찾을 수 없습니다',404)
                if match[2] and method=='POST':
                    require(row['author']!=user['id'],'자신은 차단할 수 없습니다')
                    db.execute('INSERT INTO blocks VALUES(?,?) ON CONFLICT DO NOTHING',(user['id'],row['author']))
                    return {'ok':True}
                if not match[2] and method=='DELETE':
                    require(row['author']==user['id'] or user['role']=='admin','작성자만 삭제할 수 있습니다',403)
                    db.execute('DELETE FROM reviews WHERE id=?',(int(match[1]),))
                    return {'ok':True}
            if path=='/reports' and method=='POST':
                target_type = data.get('target_type')
                require(target_type in ('post','comment','review'),'신고 대상을 확인해주세요')
                target_id = int_field(data,'target_id',1,2**31-1)
                if target_type=='post': self.post_access(db,target_id,user)
                elif target_type=='comment':
                    comment = db.execute('SELECT post_id FROM comments WHERE id=?',(target_id,)).fetchone()
                    require(comment is not None,'대상을 찾을 수 없습니다',404)
                    self.post_access(db,comment['post_id'],user)
                else:
                    require(db.execute('SELECT 1 FROM reviews WHERE id=?',(target_id,)).fetchone(),'대상을 찾을 수 없습니다',404)
                try:
                    db.execute('INSERT INTO reports(reporter,target_type,target_id,reason,created) VALUES(?,?,?,?,?)',(user['id'],target_type,target_id,text_field(data,'reason',3,500),now))
                except self.integrity_errors:
                    raise ApiError(409,'이미 신고한 콘텐츠입니다')
                return {'ok':True}
            if path=='/blocks' and method=='POST':
                blocked_id = int_field(data,'user_id',1,2**31-1)
                require(blocked_id!=user['id'],'자신은 차단할 수 없습니다')
                require(db.execute('SELECT 1 FROM users WHERE id=?',(blocked_id,)).fetchone(),'이용자를 찾을 수 없습니다',404)
                db.execute('INSERT INTO blocks VALUES(?,?) ON CONFLICT DO NOTHING',(user['id'],blocked_id))
                return {'ok':True}
            if path=='/account' and method=='DELETE':
                uid = user['id']
                for evidence_row in db.execute('SELECT id FROM verifications WHERE user_id=?',(uid,)).fetchall():
                    self.clear_evidence(db,evidence_row['id'])
                # Transactional erasure; aggregate salaries are recomputed from remaining reviews.
                db.execute('DELETE FROM comments WHERE post_id IN (SELECT id FROM posts WHERE author=?) OR author=?',(uid,uid))
                db.execute('DELETE FROM likes WHERE post_id IN (SELECT id FROM posts WHERE author=?) OR user_id=?',(uid,uid))
                db.execute('DELETE FROM posts WHERE author=?',(uid,))
                for table, field in [('sessions','user_id'),('verifications','user_id'),('reviews','author'),('reports','reporter'),('placement_events','user_id')]:
                    db.execute(f'DELETE FROM {table} WHERE {field}=?',(uid,))
                db.execute('DELETE FROM blocks WHERE user_id=? OR blocked_id=?',(uid,uid))
                db.execute('DELETE FROM audit WHERE actor=?',(uid,))
                db.execute('DELETE FROM users WHERE id=?',(uid,))
                return {'ok':True}
            raise ApiError(404,'API를 찾을 수 없습니다')

    def seed_demo(self):
        """Explicit local development data only. Never called by normal startup."""
        now = int(time.time())
        with self.db() as db:
            db.execute("INSERT INTO settings VALUES('demo','1') ON CONFLICT(key) DO UPDATE SET value=excluded.value")
            for email,nick,role,status in [('student@example.test','실습중인별','student','verified'),('nurse@example.test','차분한오프','nurse','verified'),('admin@example.test','라운지운영팀','admin','verified')]:
                db.execute('INSERT INTO users(email,nickname,password,role,status,created) VALUES(?,?,?,?,?,?) ON CONFLICT(email) DO NOTHING',(email,nick,password_hash('DemoOnly!2026'),role,status,now))
            db.execute("UPDATE users SET verified_until=? WHERE email IN ('student@example.test','nurse@example.test','admin@example.test')",(now+180*86400,))
            uid = db.execute("SELECT id FROM users WHERE email='nurse@example.test'").fetchone()[0]
            if not db.execute('SELECT 1 FROM posts').fetchone():
                for board,title,body in [('career','[예시] 신규 간호사 면접, 어떻게 준비하셨나요?','개발용 예시 게시글입니다. 실제 취업 경험이나 조언이 아닙니다.'),('stories','[예시] 나만의 취업 준비 기록을 남겨보세요','이곳에 전형과 준비 과정을 공유할 수 있습니다. 실제 후기가 아닌 안내용 데이터입니다.'),('newgrad','[예시] 첫 출근을 앞둔 동료에게 한마디','서로를 존중하고 환자와 동료의 개인정보는 작성하지 말아주세요.')]:
                    db.execute('INSERT INTO posts(author,board,title,body,status,created) VALUES(?,?,?,?,?,?) RETURNING id',(uid,board,title,body,'published',now))


class Handler(BaseHTTPRequestHandler):
    server_version = 'RNLounge/0.1'
    def log_message(self, *_):
        pass  # Never log request bodies, tokens, email addresses, or evidence.

    def do_GET(self): self.handle_api()
    def do_POST(self): self.handle_api()
    def do_DELETE(self): self.handle_api()

    def handle_api(self):
        try:
            raw_length = self.headers.get('Content-Length','0')
            require(raw_length.isdigit(),'Content-Length 오류')
            length = int(raw_length)
            require(length<=3*1024*1024,'요청이 너무 큽니다',413)
            self.connection.settimeout(15)
            data = {}
            if length:
                require(self.headers.get('Content-Type','').split(';')[0]=='application/json','JSON 요청이 필요합니다',415)
                raw = self.rfile.read(length)
                require(len(raw)==length,'요청 본문이 잘렸습니다')
                data = json.loads(raw)
                require(isinstance(data,dict),'JSON 객체가 필요합니다')
            url = urlparse(self.path)
            token = self.headers.get('Authorization','').removeprefix('Bearer ')
            result = self.server.store.dispatch(self.command,url.path,parse_qs(url.query),data,token,self.client_address[0])
            self.reply(200,result)
        except ApiError as err:
            self.reply(err.status,{'error':err.message})
        except (json.JSONDecodeError,UnicodeDecodeError,ValueError):
            self.reply(400,{'error':'입력 형식을 확인해주세요'})
        except Exception:
            self.reply(500,{'error':'서버 처리 오류입니다'})

    def reply(self,status,result):
        body = json.dumps(result,ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header('Content-Type','application/json; charset=utf-8')
        self.send_header('Cache-Control','no-store')
        self.send_header('X-Content-Type-Options','nosniff')
        self.send_header('Content-Length',str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def create_server(store,host='127.0.0.1',port=8787):
    server = ThreadingHTTPServer((host,port),Handler)
    server.daemon_threads = True
    server.store = store
    return server


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--db',default=str(Path(__file__).parent/'data'/'community.db'))
    parser.add_argument('--host',default='127.0.0.1')
    parser.add_argument('--port',type=int,default=8787)
    parser.add_argument('--seed-demo',action='store_true')
    parser.add_argument('--create-admin', metavar='EMAIL')
    parser.add_argument('--import-hospitals',type=Path)
    args = parser.parse_args()
    os.umask(0o077)
    store = Store(args.db)
    if args.import_hospitals:
        print(f'Imported {store.import_hospitals(args.import_hospitals)} hospitals; coverage must be reviewed separately.')
    else:
        with store.db() as db:
            empty = db.execute('SELECT COUNT(*) FROM hospitals').fetchone()[0]==0
        if empty: store.import_hospitals(Path(__file__).parent/'data'/'hospitals.csv')
    if args.create_admin:
        import getpass
        password = getpass.getpass('Admin password (minimum 14 characters): ')
        require(len(password)>=14,'운영자 비밀번호는 14자 이상이어야 합니다')
        require(re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+',args.create_admin),'이메일 형식을 확인해주세요')
        with store.db() as db:
            db.execute("INSERT INTO users(email,nickname,password,role,status,created) VALUES(?,?,?,'admin','verified',?)",(args.create_admin.lower(),'운영팀',password_hash(password),int(time.time())))
        print('Admin created. No server started.')
        return
    if args.seed_demo:
        require(args.host in ('127.0.0.1','localhost'),'데모 데이터는 로컬 바인딩에서만 사용하세요')
        store.seed_demo()
        print('LOCAL DEMO ONLY. Accounts use password DemoOnly!2026; never expose this database publicly.')
    with store.db() as db:
        demo = db.execute("SELECT 1 FROM settings WHERE key='demo' AND value='1'").fetchone()
    require(not demo or args.host in ('127.0.0.1','localhost'),'데모 DB를 외부 인터페이스에 바인딩할 수 없습니다')
    server = create_server(store,args.host,args.port)
    print(f'RN Lounge listening on {args.host}:{args.port}',flush=True)
    try: server.serve_forever()
    except KeyboardInterrupt: pass
    finally: server.server_close()

if __name__=='__main__': main()
