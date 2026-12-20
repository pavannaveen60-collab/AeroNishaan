# backend/app/evidence/__init__.py
# Nishvesh's evidence PDF and clustering module
# Exports: router (FastAPI), generate_evidence_pdf (callable by other modules)

from .router import router
from .pdf_builder import generate_evidence_pdf

__all__ = ["router", "generate_evidence_pdf"]
