import hashlib

from fastapi import HTTPException, Request, status
from redis import Redis
from redis.exceptions import RedisError

from app.core.config import settings

_LOGIN_LIMIT_SCRIPT = """
local ip_count = redis.call('INCR', KEYS[1])
if ip_count == 1 then redis.call('EXPIRE', KEYS[1], ARGV[3]) end

local pair_count = redis.call('INCR', KEYS[2])
if pair_count == 1 then redis.call('EXPIRE', KEYS[2], ARGV[3]) end

local ip_ttl = redis.call('TTL', KEYS[1])
local pair_ttl = redis.call('TTL', KEYS[2])
local retry_after = math.max(ip_ttl, pair_ttl)

if ip_count > tonumber(ARGV[1]) or pair_count > tonumber(ARGV[2]) then
    return {0, retry_after}
end

return {1, 0}
"""

def _keys(client_ip: str, email: str) -> tuple[str, str]:
    ip_digest = hashlib.sha256(client_ip.encode("utf-8")).hexdigest()
    pair_digest = hashlib.sha256(
        f"{client_ip}\0{email}".encode("utf-8")
    ).hexdigest()
    return f"login:ip:{ip_digest}", f"login:pair:{pair_digest}"


def consume_login_attempt(request: Request, email: str) -> None:
    # Do not trust X-Forwarded-For here. Configure the ASGI server's trusted
    # proxy list before relying on proxy-provided client addresses.
    client_ip = request.client.host if request.client else "unknown"
    ip_key, pair_key = _keys(client_ip, email)

    try:
        with Redis.from_url(settings.redis_url, decode_responses=True) as client:
            allowed, retry_after = client.eval(
                _LOGIN_LIMIT_SCRIPT,
                2,
                ip_key,
                pair_key,
                settings.login_rate_limit_ip_max_attempts,
                settings.login_rate_limit_max_attempts,
                settings.login_rate_limit_window_seconds,
            )
    except RedisError as exc:
        # Fail closed: authentication must not silently lose its brute-force
        # protection when the shared limiter is unavailable.
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Authentication is temporarily unavailable.",
            headers={"Retry-After": "30"},
        ) from exc

    if int(allowed) != 1:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many login attempts. Try again later.",
            headers={"Retry-After": str(max(1, int(retry_after)))},
        )


_CLEAR_SUCCESS_SCRIPT = """
for i = 1, #KEYS do
    local remaining = redis.call('DECR', KEYS[i])
    if remaining <= 0 then redis.call('DEL', KEYS[i]) end
end
"""

def clear_login_attempts(request: Request, email: str) -> None:
    client_ip = request.client.host if request.client else "unknown"
    ip_key, pair_key = _keys(client_ip, email)
    try:
        with Redis.from_url(settings.redis_url, decode_responses=True) as client:
            client.eval(_CLEAR_SUCCESS_SCRIPT, 2, ip_key, pair_key)
    except RedisError:
        # A successful authentication remains valid; the keys expire naturally.
        return
