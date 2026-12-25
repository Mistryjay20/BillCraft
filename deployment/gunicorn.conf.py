"""Gunicorn production configuration for BillCraft FastAPI ASGI backend."""

import multiprocessing
import os
import ipaddress


def _trusted_proxy_allowlist() -> str:
    configured = os.getenv("FORWARDED_ALLOW_IPS", "127.0.0.1,::1")
    entries = [entry.strip() for entry in configured.split(",") if entry.strip()]
    if not entries:
        raise ValueError("FORWARDED_ALLOW_IPS must contain trusted proxy IPs or CIDRs")

    for entry in entries:
        if entry == "*":
            raise ValueError("FORWARDED_ALLOW_IPS cannot trust all proxy addresses")
        try:
            network = ipaddress.ip_network(entry, strict=False)
        except ValueError as exc:
            raise ValueError("FORWARDED_ALLOW_IPS must contain only IP addresses or CIDRs") from exc
        if network.prefixlen == 0:
            raise ValueError("FORWARDED_ALLOW_IPS cannot contain a global wildcard CIDR")
    return ",".join(entries)

bind = f"0.0.0.0:{os.getenv('PORT', '8000')}"
worker_class = "uvicorn.workers.UvicornWorker"
workers = int(os.getenv("WEB_CONCURRENCY", str(min(4, max(2, multiprocessing.cpu_count())))))
threads = 1
timeout = int(os.getenv("GUNICORN_TIMEOUT", "60"))
graceful_timeout = int(os.getenv("GUNICORN_GRACEFUL_TIMEOUT", "30"))
keepalive = int(os.getenv("GUNICORN_KEEPALIVE", "5"))
max_requests = int(os.getenv("GUNICORN_MAX_REQUESTS", "2000"))
max_requests_jitter = int(os.getenv("GUNICORN_MAX_REQUESTS_JITTER", "200"))
# FastAPI emits sanitized request logs. Gunicorn's default access format includes
# the raw request target, which can contain public quotation bearer tokens.
accesslog = None
errorlog = "-"
loglevel = os.getenv("LOG_LEVEL", "info").lower()
# Trust forwarded headers only from explicitly configured reverse proxies.
# Keep the default local-only; deployments must set their proxy address/CIDR.
forwarded_allow_ips = _trusted_proxy_allowlist()
proxy_protocol = False
