"""Platform identities and explicit synthetic adapter selection."""
from importlib import import_module

PLATFORMS = ("DOUYIN_LIFE", "MEITUAN_CATERING", "TAOBAO_SHANGOU_INSTORE")
LABELS = dict(zip(PLATFORMS, ("抖音生活服务", "美团餐饮到店", "淘宝闪购餐饮到店")))
MODULES = dict(zip(PLATFORMS, ("douyin", "meituan", "taobao_shangou")))


def module_for(platform):
    if platform not in PLATFORMS:
        raise ValueError("Unsupported platform")
    return import_module("app." + MODULES[platform])


def context_for(platform):
    module = module_for(platform)
    context = dict(module.fixture_context())
    contracts = import_module(module.__name__ + ".contracts")
    context.setdefault("contract_version", contracts.CONTRACT_VERSION)
    context.setdefault("dataset_version", platform.lower() + "." + contracts.CONTRACT_VERSION)
    return context


def mock_adapter(platform, scenario, settings, *, max_requests, deadline_seconds, writer):
    module = module_for(platform)
    if platform == "DOUYIN_LIFE":
        transport = module.MockTransport(scenario=scenario, fixtures_dir=settings.fixtures_dir)
        return module.DouyinConnector(transport, max_requests=max_requests, deadline_seconds=deadline_seconds,
                                      on_page=writer.page, on_call_start=writer.call_start, on_call_end=writer.call_end)
    transport = ObservedMockTransport(module.MockTransport(scenario=scenario), writer)
    connector = module.MeituanConnector if platform == "MEITUAN_CATERING" else module.TaobaoConnector
    return connector(transport, max_requests=max_requests, deadline_seconds=deadline_seconds)


class ObservedMockTransport:
    """Account each attempted call without retaining raw responses or coupon codes."""
    is_mock = True

    def __init__(self, transport, writer):
        self.transport, self.writer = transport, writer

    def request(self, method, path, *args, **kwargs):
        import time
        # Request parameters may contain single-use coupon codes. Only the
        # endpoint identity enters the shared audit log.
        invocation = self.writer.call_start(dict(endpoint=path.rsplit("/", 1)[-1], method=method, path=path, query={}))
        started = time.monotonic()
        try:
            result = self.transport.request(method, path, *args, **kwargs)
        except Exception:
            self.writer.call_end(dict(success=False, duration_ms=int((time.monotonic()-started)*1000)), invocation)
            raise
        self.writer.call_end(dict(success=True, duration_ms=int((time.monotonic()-started)*1000)), invocation)
        return result
