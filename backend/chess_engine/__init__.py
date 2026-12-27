"""
TECHNICAL: Package initialiser for the chess intelligence layer.
           Exports the primary public interface. All routers and
           services import from chess_engine only — never from
           individual submodules directly.
PLAIN ENGLISH: Makes the chess engine folder work as a Python
               package and controls what the rest of the app
               can access from it.
Phase: 4 | Sprint: 4-1
"""
from .san_validator import SANValidator, SANValidationError

__all__ = ["EngineRouter", "SANValidator", "SANValidationError"]


def __getattr__(name):
    """
    TECHNICAL: Lazy-loads EngineRouter so the package can export it
               after engine_router (which imports all clients) exists.
    PLAIN ENGLISH: Loads the main chess engine controller only when
                   something actually asks for it.
    Phase: 4 | Sprint: 4-1
    """
    if name == "EngineRouter":
        from .engine_router import EngineRouter
        return EngineRouter
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
