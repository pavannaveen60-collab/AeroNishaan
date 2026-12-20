# backend/app/environment/__init__.py
# Nishvesh's environment intelligence module
# Exports: router (FastAPI), fetch_environment (callable by other modules)

from .router import router
from .weather import fetch_environment

__all__ = ["router", "fetch_environment"]
