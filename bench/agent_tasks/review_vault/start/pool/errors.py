class PoolError(Exception):
    """The request is refused and nothing has changed."""


class NotAllowed(PoolError):
    """The caller may not do this."""
