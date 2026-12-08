"""Private evidence storage. Production requires GCS; local storage is for tests only."""
from pathlib import Path
import os
import re


def checked_key(key):
    if not re.fullmatch(r'evidence/[a-f0-9]{32}',key):
        raise ValueError('Invalid internal evidence key')
    return key


class LocalStorage:
    def __init__(self,root):
        self.root=Path(root)
        self.root.mkdir(parents=True,exist_ok=True,mode=0o700)

    def put(self,key,body,media_type):
        path=self.root/checked_key(key)
        path.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
        with path.open('xb') as file:
            os.chmod(path,0o600)
            file.write(body)

    def get(self,key):
        try: return (self.root/checked_key(key)).read_bytes()
        except FileNotFoundError: return None

    def delete(self,key):
        (self.root/checked_key(key)).unlink(missing_ok=True)


class GCSStorage:
    def __init__(self,bucket):
        from google.cloud import storage
        self.bucket=storage.Client().bucket(bucket)

    def put(self,key,body,media_type):
        blob=self.bucket.blob(checked_key(key))
        blob.cache_control='no-store'
        blob.upload_from_string(body,content_type=media_type,if_generation_match=0,timeout=15)

    def get(self,key):
        from google.api_core.exceptions import NotFound
        try: return self.bucket.blob(checked_key(key)).download_as_bytes(timeout=15)
        except NotFound: return None

    def delete(self,key):
        from google.api_core.exceptions import NotFound
        try: self.bucket.blob(checked_key(key)).delete(timeout=15)
        except NotFound: pass
