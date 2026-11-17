import certifi
from celery import Celery

from app.core.config import settings

_url = settings.redis_url or "memory://"
# Upstash uses TLS (rediss://). Celery needs the cert-reqs option spelled out, and
# python.org builds on macOS ship no CA bundle, so verify against certifi's bundle.
if _url.startswith("rediss://"):
    _sep = "&" if "?" in _url else "?"
    if "ssl_cert_reqs" not in _url:
        _url += f"{_sep}ssl_cert_reqs=CERT_REQUIRED"
        _sep = "&"
    if "ssl_ca_certs" not in _url:
        _url += f"{_sep}ssl_ca_certs={certifi.where()}"

celery_app = Celery("learnsphere", broker=_url, backend=None, include=["app.classes.tasks"])
celery_app.conf.update(
    task_acks_late=True,
    task_ignore_result=True,
    broker_connection_retry_on_startup=True,
)
