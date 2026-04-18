"""
File: exceptions.py
Purpose: Typed exception hierarchy for Model 1 extraction error handling.
Used by: extraction parser, validator, engine, and records route error mapping.
"""

class Model1ExtractionError(Exception):
    """Base error for Model 1 (VLM) extraction pipeline."""


class ExtractionConfigError(Model1ExtractionError):
    """Raised when required configuration (model/provider/env vars) is missing."""


class ExtractionRequestError(Model1ExtractionError):
    """Raised when the provider rejects the request (bad payload, invalid params, etc)."""


class ExtractionProviderError(Model1ExtractionError):
    """Raised when the provider fails (network/API/service errors)."""


class ExtractionResponseParseError(Model1ExtractionError):
    """Raised when the provider's response cannot be parsed into the expected JSON."""


class ExtractionValidationError(Model1ExtractionError):
    """Raised when extraction output cannot be converted into backend DB models."""

