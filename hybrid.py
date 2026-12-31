"""Shared selector for the native extension and portable Python runtime."""
import os

core = None
if os.getenv("RDX_ENGINE") != "python":
    try:
        import rdx_core as core
    except ModuleNotFoundError as exc:
        if exc.name != "rdx_core" or os.getenv("RDX_ENGINE") == "rust":
            raise
