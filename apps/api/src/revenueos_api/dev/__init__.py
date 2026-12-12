"""LOCAL/TEST ONLY synthetic identity tooling (D-11, ROS-003).

!!! TEST-ONLY KEY MATERIAL !!!
``SYNTHETIC_TEST_ONLY_ed25519_PRIVATE_key.pem`` in this directory is a COMMITTED,
PUBLICLY KNOWN Ed25519 private key. It signs synthetic tokens for seeded synthetic
tenants on a developer machine or in CI. It protects nothing. It is:

* never used outside ``REVENUEOS_ENV=local|test`` (``revenueos-dev-token`` refuses);
* recognised by its public-key fingerprint (``SYNTHETIC_PUBLIC_KEY_SHA256``), whatever
  file encoding it arrives in. ``assert_profile_safety()`` refuses to boot the API outside
  local/test if the loaded verification key has that fingerprint (D-11, §1.1 check 2);
* excluded from built wheels/sdists (see ``apps/api/pyproject.toml``).

Nothing in this package is imported by the API request path except the fingerprint
constant and the public-key path (``synthetic_key``).
"""
