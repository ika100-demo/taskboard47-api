# Project notes

## Deliberate deviations

- `postgresql@16` is in the `devbox.json` packages (added by plan t1). Only the test fixtures
  (`postgres_server` in `tests/conftest.py`) use it, to start a throwaway cluster; the service
  image does not contain it. Re-add it if a platform update drops it.
