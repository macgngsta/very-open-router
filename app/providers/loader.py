"""Provider loader for automatic provider discovery.

This module walks the app/providers directory and imports all provider modules,
which triggers their @register_provider decorators.
"""

import importlib
import logging
import pkgutil
from pathlib import Path
from typing import List

logger = logging.getLogger(__name__)

# Infrastructure modules to skip (not providers)
SKIP_MODULES = {
    "base",
    "registry",
    "factory",
    "loader",
    "db_init",
    "client_manager",
    "__init__",
}


def discover_and_load_providers() -> List[str]:
    """Discover and load all provider modules.

    Walks the app/providers directory, imports all Python modules except
    infrastructure files. This triggers @register_provider decorators.

    Returns:
        List of loaded provider module names
    """
    loaded_modules = []

    # Get the providers package
    import app.providers as providers_package

    providers_path = Path(providers_package.__file__).parent

    # Find all modules in the providers directory
    for finder, name, ispkg in pkgutil.iter_modules([str(providers_path)]):
        # Skip infrastructure modules
        if name in SKIP_MODULES:
            logger.debug(f"Skipping infrastructure module: {name}")
            continue

        # Skip packages (subdirectories)
        if ispkg:
            logger.debug(f"Skipping package: {name}")
            continue

        try:
            # Import the module (triggers @register_provider decorators)
            module_name = f"app.providers.{name}"
            importlib.import_module(module_name)
            loaded_modules.append(name)
            logger.info(f"Loaded provider module: {name}")
        except Exception as e:
            logger.error(f"Failed to load provider module {name}: {e}", exc_info=True)

    # Log summary
    from app.providers.registry import get_all_provider_types

    provider_types = get_all_provider_types()
    logger.info(f"Discovered {len(provider_types)} provider types: {', '.join(provider_types)}")

    return loaded_modules
