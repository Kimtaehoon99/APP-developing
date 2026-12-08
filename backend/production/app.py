"""ASGI entrypoint: python -m uvicorn production.app:app --app-dir backend."""
import json
import logging
import os
import time
from contextlib import asynccontextmanager
from urllib.parse import parse_qs
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool
from server import ApiError
from production.database import PostgresStore
from production.storage import GCSStorage, LocalStorage

log=logging.getLogger('rn.api')
MAX_BODY=3*1024*1024


def make_storage():
    mode=os.environ.get('APP_ENV','production')
    if mode=='production':
        bucket=os.environ.get('EVIDENCE_BUCKET')
        if not bucket: raise RuntimeError('EVIDENCE_BUCKET must name a private GCS bucket')
        return GCSStorage(bucket)
    if mode!='development': raise RuntimeError('APP_ENV must be production or development')
    return LocalStorage(os.environ.get('EVIDENCE_DIR','.runtime/evidence'))


def create_app(store=None):
    @asynccontextmanager
    async def lifespan(app):
        if store is not None:
            app.state.store=store
        else:
            dsn=os.environ.get('DATABASE_URL')
            if not dsn: raise RuntimeError('DATABASE_URL is required')
            app.state.store=PostgresStore(dsn,make_storage(),pool_size=int(os.environ.get('DB_POOL_MAX','6')))
        try: yield
        finally:
            if store is None: app.state.store.close()

    app=FastAPI(title='RN Lounge API',docs_url=None,redoc_url=None,openapi_url=None,lifespan=lifespan)
    def response(status,body):
        return JSONResponse(body,status_code=status,headers={'Cache-Control':'no-store','X-Content-Type-Options':'nosniff'})

    @app.api_route('/{path:path}',methods=['GET','POST','DELETE'])
    async def route(request:Request,path:str):
        started=time.monotonic()
        status=500
        try:
            data={}
            chunks=[]; size=0
            async for chunk in request.stream():
                size+=len(chunk)
                if size>MAX_BODY: raise ApiError(413,'요청이 너무 큽니다')
                chunks.append(chunk)
            raw=b''.join(chunks)
            if raw:
                if request.headers.get('content-type','').split(';')[0]!='application/json':
                    raise ApiError(415,'JSON 요청이 필요합니다')
                data=json.loads(raw)
                if not isinstance(data,dict): raise ApiError(400,'JSON 객체가 필요합니다')
            token=request.headers.get('authorization','').removeprefix('Bearer ')
            # Proxy headers are NOT blindly trusted. A documented, trusted ingress
            # chain must set TRUSTED_PROXY_HOPS before forwarded client IPs are used.
            ip=request.client.host if request.client else 'unknown'
            hops=int(os.environ.get('TRUSTED_PROXY_HOPS','0'))
            forwarded=[x.strip() for x in request.headers.get('x-forwarded-for','').split(',') if x.strip()]
            if hops and len(forwarded)>=hops: ip=forwarded[-hops]
            result=await run_in_threadpool(request.app.state.store.dispatch,request.method,'/'+path,parse_qs(request.url.query),data,token,ip)
            status=200
            return response(status,result)
        except ApiError as error:
            status=error.status
            return response(status,{'error':error.message})
        except (json.JSONDecodeError,UnicodeDecodeError,ValueError):
            status=400
            return response(status,{'error':'입력 형식을 확인해주세요'})
        except Exception:
            # Do not log tokens, query strings, submitted evidence, SQL parameters or DSNs.
            status=503
            log.error('request_failed')
            return response(status,{'error':'서비스 처리 중 오류가 발생했습니다. 잠시 후 다시 시도해주세요'})
        finally:
            # Aggregate operational signals only; omit paths containing identifiers.
            log.info('request_complete status=%d elapsed_ms=%d',status,int((time.monotonic()-started)*1000))
    return app

app=create_app()
