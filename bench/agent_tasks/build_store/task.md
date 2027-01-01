Build a small key-value store in Python, standard library only, as a package `store` with one job per file, tests and a README.

- `python3 -m store FILE set KEY VALUE [--ttl SECONDS]` saves a value, `get KEY` prints it, `del KEY` removes it, `list [PREFIX]` prints the keys in order, one per line.
- `get` and `del` of a key that is missing or expired print one line to stderr and exit with 1.
- FILE is a log that is only appended to: one JSON object per line. A last line that was cut off by a crash is ignored, and the next write still works. A broken line anywhere else prints one line to stderr and exits with 2.
- `python3 -m store FILE compact` rewrites the log with only the live keys and never leaves a half-written file behind.
- A value for KEY can be read from standard input: `set KEY -` takes all of it, unchanged.
- Keys and values are any text, also with newlines and other alphabets.
