`original/` holds the JavaScript library semver. Port it to Python as the package `semver` in this folder: standard library only, one job per file, with tests. Do not count on Node being installed: read the code and its README closely: every answer has to be the same as from the original, also for odd input.

These functions are needed, with the same order of arguments as the original: `parse`, `valid`, `compare`, `compare_build`, `sort`, `diff`, `inc(version, release, identifier=None)`, `satisfies(version, range, include_prerelease=False)`, `max_satisfying`, `min_satisfying`, `min_version`, `valid_range`, `coerce` and `intersects`.

`parse` returns an object with `major`, `minor`, `patch`, `prerelease` and `build` (both lists), and `str()` of it is the version as the original prints it. Where the original returns null, return None. Where it throws an error, raise ValueError. Leave out the loose mode, `rtl` and the command line program. Do not change `original/`.
