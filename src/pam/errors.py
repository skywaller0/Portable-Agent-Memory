"""Domain errors raised by PAM."""


class PAMError(Exception):
    """Base error for expected PAM failures."""


class AssetNotFoundError(PAMError):
    """Raised when an asset cannot be found in the requested scope."""


class InvalidTransitionError(PAMError):
    """Raised when an asset lifecycle transition is not allowed."""


class PackValidationError(PAMError):
    """Raised when an AgentPack is malformed or fails integrity validation."""


class PermissionDeniedError(PAMError):
    """Raised when a caller attempts a governed operation without approval."""


class ConfigValidationError(PAMError):
    """Raised when configuration is malformed or violates local safety policy."""


class SkillValidationError(PAMError):
    """Raised when a configured Skill validator cannot be run safely."""
