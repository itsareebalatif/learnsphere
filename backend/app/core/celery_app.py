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

celery_app = Celery("learnsphere", broker=_url, backend=None, include=["app.classes.tasks", "app.ai.jobs.tasks"])
celery_app.conf.update(
    task_acks_late=True,
    task_ignore_result=True,
    broker_connection_retry_on_startup=True,
    # A dead address must fail fast. Without a connect timeout the OS waits ~60 s per unreachable IP,
    # which froze uploads (the API publishes the job while handling the request) and stalled the worker.
    broker_connection_timeout=5,
    task_publish_retry_policy={"max_retries": 1, "interval_start": 0, "interval_step": 0.2, "interval_max": 0.5},
    broker_transport_options={
        "socket_connect_timeout": 5,
        "socket_timeout": 30,
        "socket_keepalive": True,
        "retry_on_timeout": True,
        "health_check_interval": 30,
    },
)
