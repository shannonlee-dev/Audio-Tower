"""The platform's own words for what the screens name: Windows and VB-CABLE as written, or
what another desktop calls them.

The screens are written once, in the Windows build's words. A platform whose words differ
gives its replacements before any screen module is imported (use(), from __main__ through the
platform's desktop); say() then rewrites a text as it is defined. With no replacements (the
Windows build, and every test) say() returns its text unchanged.
"""

_pairs: list[tuple[str, str]] = []


def use(pairs) -> None:
    """Replace each (written, said) from now on; longer phrases first, so a phrase wins over
    the words inside it."""
    _pairs[:] = sorted(pairs, key=lambda pair: -len(pair[0]))


def say(text: str) -> str:
    for written, said in _pairs:
        if written in text:
            text = text.replace(written, said)
    return text
