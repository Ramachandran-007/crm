"""Revenue OS S01 API (ROS-002/003/005/006/007).

Run command (H-SEC-1): ``revenueos-api``. Design: ``docs/architecture/API_DESIGN.md``.

Documented entry points for tests:

* ``revenueos_api.tokens.verify_synthetic_token(token, *, now, config=None)`` (H-SEC-7), with
  ``revenueos_api.tokens.MAX_SKEW_SECONDS`` (60) and ``MAX_LIFETIME_SECONDS`` (900);
* ``revenueos_api.profile_safety.assert_profile_safety`` (§1.1);
* fault hook module ``revenueos_api.fault_inject`` (H-SEC-8; never imported outside test).

This package ``__init__`` imports nothing, so importing a submodule never pulls in FastAPI
or the fault hook as a side effect.
"""

__version__ = "0.1.0"
