"""Motivos por los que se rechaza una operación. El mensaje se enseña tal cual al usuario."""


class OperationError(Exception):
    """Base de los demás."""


class Invalid(OperationError):
    """La operación no se puede hacer con esos datos."""


class MissingData(OperationError):
    """Falta un dato obligatorio."""


class NotFound(OperationError):
    """Lo que se quería cambiar ya no existe."""


class Conflict(OperationError):
    """Existe, pero no está como esperaba quien lo pide."""
