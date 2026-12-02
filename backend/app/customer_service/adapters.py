"""Platform contracts remain closed until official scopes and signatures are verified."""
from dataclasses import dataclass


class PlatformUnavailable(RuntimeError):
    pass


@dataclass(frozen=True)
class PendingAdapter:
    platform: str

    def verify_and_parse(self, headers: dict, raw_body: bytes):
        raise PlatformUnavailable("平台客服消息授权、协议和验签尚未完成")

    def send(self, account_id: str, conversation_id: str, text: str, request_id: str):
        raise PlatformUnavailable("平台客服消息发送接口尚未接通")


ADAPTERS = {platform: PendingAdapter(platform) for platform in ("douyin", "meituan", "taobao-shangou")}
