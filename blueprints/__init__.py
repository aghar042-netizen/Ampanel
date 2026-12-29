"""Extracted Flask blueprints (phase 1 of the gradual decomposition).

Each blueprint module exposes a `create_*_bp(...)` factory that receives its
collaborators (auth decorator, helpers, logger) instead of importing app.py.
app.py imports the factory and registers the blueprint at the bottom of the
file, after all collaborators exist. This keeps the extraction free of
circular imports while app.py is being decomposed module by module.

Follow the same pattern for the next phases listed in REFACTORING.md.
"""
