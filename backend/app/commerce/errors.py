"""One error type for every business-rule refusal.

`code` is a stable machine-readable string. The REST layer maps it to an HTTP status and the
MCP layer returns it as a tool error, so the agent and external clients see the same codes.
"""
from typing import Any


class CommerceError(Exception):
    # code -> HTTP status used by the REST API
    HTTP_STATUS = {
        "NOT_FOUND": 404,
        "RESTAURANT_CLOSED": 409,
        "UNSAFE_DISH": 422,
        "DIFFERENT_RESTAURANT": 409,
        "QUANTITY_INVALID": 422,
        "CART_EMPTY": 409,
        "NO_ADDRESS": 409,
        "OUT_OF_DELIVERY_RANGE": 422,
        "CONFIRMATION_INVALID": 409,
        "CONFIRMATION_EXPIRED": 409,
        "CONFIRMATION_USED": 409,
        "CART_CHANGED": 409,
        "HIGH_VALUE_ACK_REQUIRED": 409,
        "NOT_CANCELLABLE": 409,
        "GROUP_CLOSED": 409,
        "GROUP_FULL": 409,
        "NOT_A_MEMBER": 403,
    }

    def __init__(self, code: str, message: str, **details: Any):
        super().__init__(message)
        self.code = code
        self.message = message
        self.details = details

    @property
    def http_status(self) -> int:
        return self.HTTP_STATUS.get(self.code, 400)

    def to_dict(self) -> dict[str, Any]:
        return {"error": self.code, "message": self.message, **({"details": self.details} if self.details else {})}
