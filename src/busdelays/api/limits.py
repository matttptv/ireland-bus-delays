"""Cache and request limits, both in Redis."""
import json
import logging

import redis

log = logging.getLogger("api")
COUNT = """
local count = redis.call('INCR', KEYS[1])
if count == 1 then redis.call('EXPIRE', KEYS[1], ARGV[1]) end
return {count, redis.call('TTL', KEYS[1])}
"""


class Store:
    def __init__(self, url):
        self.redis = redis.Redis.from_url(url, decode_responses=True, socket_timeout=1, socket_connect_timeout=1)

    def count(self, name, seconds):
        """(uses in this window, seconds left). Raises redis.RedisError when Redis is down."""
        return tuple(self.redis.eval(COUNT, 1, f"limit:{name}", seconds))

    def reset(self, name):
        self.redis.delete(f"limit:{name}")

    def cached(self, name, seconds, build):
        """Without Redis the answer is still built, only slower."""
        try:
            saved = self.redis.get(f"cache:{name}")
            if saved is not None:
                return json.loads(saved)
        except redis.RedisError as error:
            log.warning("Cache unavailable: %s", type(error).__name__)
            return build()
        value = build()
        try:
            self.redis.set(f"cache:{name}", json.dumps(value, default=str), ex=seconds)
        except redis.RedisError as error:
            log.warning("Cache unavailable: %s", type(error).__name__)
        return value
