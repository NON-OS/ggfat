import sys
from pathlib import Path

sys.path.insert(0, "src")
import click
from click.testing import CliRunner

assert Path(click.__file__).resolve().is_relative_to(Path("src").resolve()), "another click was tested"


def says(command, *args, **more):
    result = CliRunner().invoke(command, list(args), **more)
    assert result.exception is None or isinstance(result.exception, SystemExit), repr(result.exception)
    return result.output


def help_line(default, flag="--name", default_map=None, **more):
    command = click.Command("prog", params=[click.Option([flag], default=default, show_default=True, **more)], callback=lambda **_: None)
    return next(line for line in says(command, "--help", default_map=default_map).splitlines() if flag.split("/")[0] in line)


assert '[default: ""]' in help_line(""), f"report 1: {help_line('')}"
assert "[default: x]" in help_line("x") and "default" not in help_line(None)
SWITCH = "--cache/--no-cache"
for default, mapped, shown in ((False, {"cache": True}, "cache"), (True, {"cache": False}, "no-cache"), (False, None, "no-cache"), (True, {}, "cache")):
    assert f"[default: {shown}]" in help_line(default, SWITCH, mapped), f"report 2: {default}, {mapped}: {help_line(default, SWITCH, mapped)}"


def fails(color):
    @click.command()
    @click.pass_context
    def prog(ctx):
        ctx.color = color
        raise click.ClickException("\x1b[31mbad\x1b[0m")
    return says(prog, color=True)


assert fails(False) == "Error: bad\n", f"report 3: {fails(False)!r}"
assert "\x1b[31m" in fails(True) and "\x1b[31m" in fails(None), "colours are lost where they were wanted"


def show_version(ctx, _param, value):
    if value:
        click.echo("version 1")
        ctx.exit()


for settings in ({"help_option_names": ["-h", "--help"]}, {"help_option_names": ["--help"]}, {}):
    version = click.Option(["--version"], is_flag=True, is_eager=True, expose_value=False, callback=show_version)
    command = click.Command("prog", params=[version], callback=lambda: click.echo("ran"), context_settings=settings)
    first = settings.get("help_option_names", ["--help"])[0]
    assert says(command, first, "--version").startswith("Usage:"), f"report 4: {settings}"
    assert says(command, "--version", first) == "version 1\n" and says(command) == "ran\n", f"{settings}: the order is lost"
assert "-h, --help" in says(click.Command("prog", context_settings={"help_option_names": ["-h", "--help"]}), "--help")
changed = [p for p in Path("tests").rglob("*.py") if '[default: \\"\\"]' in p.read_text() or '[default: ""]' in p.read_text()]
assert changed, "no test for report 1"
