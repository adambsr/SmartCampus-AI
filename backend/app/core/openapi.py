from app.schemas.error import ErrorResponse

ERROR_RESPONSES = {
    400: {"model": ErrorResponse, "description": "Application error"},
    404: {"model": ErrorResponse, "description": "Resource not found"},
    422: {"model": ErrorResponse, "description": "Request validation error"},
    500: {"model": ErrorResponse, "description": "Unexpected server error"},
}

GROUNDED_MESSAGE_RESPONSES = {
    404: ERROR_RESPONSES[404],
    409: {"model": ErrorResponse, "description": "Conversation closed or changed, or cited evidence changed"},
    422: ERROR_RESPONSES[422],
    502: {"model": ErrorResponse, "description": "Invalid embedding or assistant response"},
    503: {"model": ErrorResponse, "description": "Assistant busy or service unavailable"},
    504: {"model": ErrorResponse, "description": "Embedding or assistant service timed out"},
}

ACTION_DECISION_RESPONSES = {
    401: {"model": ErrorResponse, "description": "Account authentication required"},
    403: {"model": ErrorResponse, "description": "Role or tool denied"},
    404: ERROR_RESPONSES[404],
    409: {"model": ErrorResponse, "description": "Confirmation expired, replayed, cancelled or business state changed"},
    422: ERROR_RESPONSES[422],
    500: ERROR_RESPONSES[500],
    503: {"model": ErrorResponse, "description": "Action service unavailable"},
}
