from typing import Dict


class RedisPubSubPusher:
    def __init__(self, channel: str) -> None:
        self._channel = channel

    def publish(self, payload: Dict[str, str]) -> None:
        raise NotImplementedError("Redis integration is not configured")
