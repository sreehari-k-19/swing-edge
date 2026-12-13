"""Typed errors. Catch these by type; never use a bare except."""


class SwingEdgeError(Exception):
    """Base for every error this app raises on purpose."""


class ConfigError(SwingEdgeError):
    """Settings are missing or invalid."""


class InvalidModelError(SwingEdgeError, ValueError):
    """A domain object was built with values that break its rules."""


class NaiveDatetimeError(SwingEdgeError, ValueError):
    """A datetime without a timezone was passed where an aware one is required."""


class DataError(SwingEdgeError):
    """Base for market-data problems."""


class DataSourceError(DataError):
    """An external data source failed or returned unusable data."""


class MissingDataError(DataError):
    """Expected data (a candle, a file) is not there."""


class StaleDataError(DataError):
    """Data is older than allowed; signals must not run."""


class RiskLimitError(SwingEdgeError):
    """A trade breaks a risk rule and must be dropped."""


class NotFoundError(SwingEdgeError):
    """A requested record does not exist."""


class TrialBudgetError(SwingEdgeError):
    """The lab's trial budget for this quarter is used up (ADR 0007)."""
