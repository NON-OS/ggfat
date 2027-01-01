This is the source of a Python library for command-line programs. Its users sent four reports:

1. An option with `default=""` and `show_default=True` shows no default in the help text. With `default="x"` it does. I expect to see `[default: ""]`.
2. My option is `--cache/--no-cache` with `default=False, show_default=True`, and the program sets `default_map={"cache": True}`. It runs with the cache on, as it should, but the help text still says `[default: no-cache]`.
3. I set `ctx.color = False` and my command then raises a ClickException whose message has colour codes in it. The codes are still in the output. `click.echo` in the same command leaves them out.
4. My command has `help_option_names=["-h", "--help"]` and its own eager `--version` flag, which prints the version and exits. `prog -h --version` prints the version. The help should win, because it came first, as it does when I do not set the names.

Find the cause of each and fix it in `src/click`. Everything else has to stay as it is. Add a test for each report to the tests in `tests/`.
