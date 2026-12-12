from enum import Enum


class RequestStatus(Enum):

    REQUEST = "request"
    OCCURS_REQUEST = "occurs_request"
    RESPONSE = "response"
    COMPLETE = "complete"
    FAIL = "fail"
    CLOSE = "close"
