class ConfigurationError(ValueError):
    pass


class AuthConflictError(ValueError):
    """Base error for account/provider conflict during authentication or linking."""


class EmailAlreadyExistsError(AuthConflictError):
    """Raised when an OAuth login email already belongs to another user account."""


class OAuthAccountConflictError(AuthConflictError):
    """Raised when an OAuth provider identity is already linked elsewhere."""


class LastAuthMethodError(ValueError):
    """Raised when attempting to unlink a user's only remaining sign-in method."""


class OAuthExchangeError(RuntimeError):
    """Raised when exchanging an OAuth authorization code or fetching profile info fails."""
