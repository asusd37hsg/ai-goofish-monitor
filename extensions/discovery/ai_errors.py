"""Discovery AI error taxonomy."""
from __future__ import annotations


class DiscoveryAIError(RuntimeError):
    """Base class for discovery AI runtime failures."""


class DiscoveryAIRequestError(DiscoveryAIError):
    """Upstream AI request failed."""


class DiscoveryAIEmptyResponseError(DiscoveryAIRequestError):
    """AI request returned empty content."""


class DiscoveryAIJSONParseError(DiscoveryAIError):
    """AI response text cannot be parsed as JSON object."""


class DiscoveryAISchemaError(DiscoveryAIError):
    """AI response JSON does not satisfy required schema."""


class DiscoveryAIFailureThresholdExceededError(DiscoveryAIError):
    """Job-level AI instability exceeded configured thresholds."""

