"""Single source of truth for the package version.

The build backend reads this module, the CLI reports it, and the release
workflow refuses a tag that disagrees with it, so the string exists once.
"""

__version__ = "0.15.92"
