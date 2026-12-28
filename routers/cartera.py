"""Cartera sobre la que actúa cada petición."""

from typing import Annotated

from fastapi import Depends

from database import DEFAULT_PORTFOLIO


def current_portfolio() -> int:
    """De momento solo hay una. Cuando haya usuarios saldrá de su sesión, nunca de un dato que envíe la página."""
    return DEFAULT_PORTFOLIO


CurrentPortfolio = Annotated[int, Depends(current_portfolio)]
