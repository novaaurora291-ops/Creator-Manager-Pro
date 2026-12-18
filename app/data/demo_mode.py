"""v1.46.2 "Real data only": the built-in fictional sample data is OFF unless ``CMP_DEMO_DATA=1``.

The sample creators / videos / assets / Dashboard numbers (``app/data/sample_data.py``, ``asset_data.py``,
``video_data.py``) stay in code for tests and screenshot scripts, but the app shows them only when the environment
variable ``CMP_DEMO_DATA`` is ``1`` (tests set it in their module setup). With it off - the default for the owner -
every page shows only the rows saved in the database, with clean empty states.

The switch is read on every call (not cached), so a test can flip it with ``mock.patch.dict(os.environ, ...)``.
This module imports nothing from the app, so any data module can use it without import cycles.
"""

import os

ENV_VAR = "CMP_DEMO_DATA"


def demo_data_enabled() -> bool:
    """True only when ``CMP_DEMO_DATA`` is ``1`` / ``true`` / ``yes`` / ``on`` (case-insensitive)."""
    return os.environ.get(ENV_VAR, "").strip().lower() in {"1", "true", "yes", "on"}
