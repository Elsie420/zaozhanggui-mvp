"""Public ORM models. Alembic uses a frozen DDL snapshot, never live metadata."""
from datetime import datetime, timezone
from .db import Base
from .domain_models.schema import TABLE_CLASSES


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


for _table, _class_name in TABLE_CLASSES.items():
    globals()[_class_name] = type(_class_name, (Base,), {"__table__": Base.metadata.tables[_table], "__module__": __name__})

__all__ = list(TABLE_CLASSES.values()) + ["utc_now"]

# Register the independent media tables for metadata checks; existing models stay frozen.
from .media.models import MediaAsset, MediaModelConfig, MediaStep, MediaWork, MediaPreference  # noqa: E402,F401
from .chat.models import ChatAction, ChatConversation, ChatMessage, ChatSendKey, ModelConfigVersion  # noqa: E402,F401
from .merchant_ai.models import MerchantModelProfile  # noqa: E402,F401
from .customer_service.models import CustomerConversation, CustomerMessage, CustomerSettings, CustomerReplyJob  # noqa: E402,F401
from .costing.models import CostWorksheet, CostWorksheetConfirmation, CostWorksheetVersion  # noqa: E402,F401
from .analytics.models import AnalyticsDaily, AnalyticsImport  # noqa: E402,F401
