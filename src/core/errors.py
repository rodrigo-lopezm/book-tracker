class ConfigurationError(ValueError):
    pass


class AuthConflictError(ValueError):
    """Base error for account/provider conflict during authentication or linking."""


class EmailAlreadyExistsError(AuthConflictError):
    """Raised when an OAuth login email already belongs to another user account."""


class UsernameAlreadyExistsError(AuthConflictError):
    """Raised when a requested local username already belongs to another user account."""


class OAuthAccountConflictError(AuthConflictError):
    """Raised when an OAuth provider identity is already linked elsewhere."""


class LastAuthMethodError(ValueError):
    """Raised when attempting to unlink a user's only remaining sign-in method."""


class ShelfAlreadyExistsError(ValueError):
    """Raised when a user creates or renames a custom shelf to an already-used slug."""


class OAuthExchangeError(RuntimeError):
    """Raised when exchanging an OAuth authorization code or fetching profile info fails."""


class ProviderUnavailableError(RuntimeError):
    """Raised when an external book metadata provider fails due to network or upstream errors."""

    def __init__(
        self,
        message: str,
        *,
        provider: str | None = None,
        status_code: int | None = None,
    ) -> None:
        super().__init__(message)
        self.provider = provider
        self.status_code = status_code
