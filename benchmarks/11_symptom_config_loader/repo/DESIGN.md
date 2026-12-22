# Config Loader Design Contracts

1. **Deep Merge (`cfgloader/merge.py`)**:
   - `deep_merge(base, override)` recursively merges nested `dict` objects without mutating `base` or `override` (including nested lists/dicts!).
   - Lists and scalar values in `override` replace `base` (copied defensively).
   - Special tombstone key: if an `override` dict maps a key to `"__DELETE__"`, that key MUST be omitted from the merged dict (even if present in `base` or introduced standalone).
2. **Variable Interpolation (`cfgloader/interpolate.py`)**:
   - Strings may contain `${path.to.key}` (dot-separated lookup in the merged root config) or `${ENV:VAR_NAME:-default_val}` (lookup in `env` mapping; if `VAR_NAME` is unset in `env`, use `default_val` if `:-` is present, else raise `ConfigError`; note that an empty string `env["X"] = ""` IS set and should return `""` unless `:-`? Wait: use POSIX `:-` semantics only when key is missing from `env`: if `VAR_NAME in env`, use `env[VAR_NAME]`; if `VAR_NAME not in env`, use `default_val` if `:-` was provided else raise `ConfigError`).
   - Escaped `$${literal}` must render as literal `${literal}` without interpolation!
   - Whole-value type preservation: if an entire string is a single reference `"${db.port}"` and `db.port` resolves to an `int` / `bool` / `list` / `dict`, preserve that native Python type! If embedded inside a larger string like `"host:${db.port}"`, convert resolved scalar to `str`.
   - Transitive & circular references: `${a}` -> `${b}` -> `42` must resolve to `42`; any cycle (`${a}` -> `${b}` -> `${a}`) MUST raise `ConfigCycleError(ConfigError)`.
3. **Pipeline (`cfgloader/loader.py`)**:
   - `load_config(layers, env)` merges `layers` left-to-right via `deep_merge` (raising `ValueError` if `layers` is empty), then interpolates all strings across nested dicts and lists!
