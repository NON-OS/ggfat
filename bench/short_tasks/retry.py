"""Write a decorator factory `again(times, errors)`. The decorated function is called up to `times` times while it raises one of `errors` (a tuple of
exception classes). When the last call fails too, its exception is raised. Other exceptions are raised at once. The name and docstring of the function
stay."""
from answer import again

calls = []


@again(3, (KeyError, OSError))
def work(fail, error=KeyError):
    """does it"""
    calls.append(1)
    if len(calls) <= fail:
        raise error(len(calls))
    return len(calls)


assert work(2) == 3
assert (work.__name__, work.__doc__) == ("work", "does it")
for error, tries in ((KeyError, 3), (TypeError, 1)):
    calls.clear()
    try:
        work(9, error=error)
    except error as e:
        assert len(calls) == tries == e.args[0], calls
    else:
        raise AssertionError("no error came out")
