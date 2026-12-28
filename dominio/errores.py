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


class NeedsConfirmation(OperationError):
    """Se puede hacer, pero cambia algo que el usuario debe ver antes. details: los datos para enseñárselo."""

    def __init__(self, message: str, code: str, **details):
        super().__init__(message)
        self.code, self.details = code, details
