"""
Rate-limiter singleton — shared between main.py and all routers.

TECHNICAL: Creates a single SlowAPI Limiter instance keyed on the
           client's real IP address (reads X-Forwarded-For if behind
           a reverse proxy, otherwise request.client.host).
           Import `limiter` wherever @limiter.limit() decorators are needed.

PLAIN ENGLISH: One shared rate-limiter object that all routes use so
               the limit counts are consistent across the whole app.
"""
from slowapi import Limiter
from slowapi.util import get_remote_address

limiter = Limiter(key_func=get_remote_address)
