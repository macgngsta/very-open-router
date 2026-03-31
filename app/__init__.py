"""LLM Gateway - Intelligent routing for multiple LLM providers."""

try:
    from importlib.metadata import version

    __version__ = version("very-open-router")
except Exception:
    # Fallback for dev environments where package isn't installed
    from pathlib import Path

    try:
        import tomllib
    except ModuleNotFoundError:
        import tomli as tomllib  # type: ignore[no-redef]

    _pyproject = Path(__file__).resolve().parent.parent / "pyproject.toml"
    try:
        if _pyproject.exists():
            with open(_pyproject, "rb") as f:
                __version__ = tomllib.load(f)["project"]["version"]
        else:
            __version__ = "0.0.0"
    except (KeyError, ValueError, OSError):
        __version__ = "0.0.0"
