"""Expected, user-facing errors for the Data Quality Toolkit."""

from __future__ import annotations


class DataQualityError(Exception):
    """Base class for errors that can be shown to an end user."""


class EmptyDatasetError(DataQualityError):
    """The file or selected sheet does not contain data rows."""


class UnsupportedFormatError(DataQualityError):
    """The file extension or format is not supported."""


class FileTooLargeError(DataQualityError):
    """The input exceeds the configured size limit."""


class SheetNotFoundError(DataQualityError):
    """The requested Excel sheet does not exist."""


class ReadFileError(DataQualityError):
    """The file exists but cannot be parsed as CSV or XLSX."""


class ExportError(DataQualityError):
    """A report could not be generated or written."""


class HistoryError(DataQualityError):
    """The local history store could not be read or written."""