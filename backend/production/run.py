import os
import uvicorn

if __name__=='__main__':
    # One worker per container; keep pool caps meaningful when scaling containers.
    uvicorn.run('production.app:app',host='0.0.0.0',port=int(os.environ.get('PORT','8787')),workers=1,limit_concurrency=32,timeout_keep_alive=5,proxy_headers=False,access_log=False,log_level='info')
