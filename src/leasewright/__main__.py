"""`python -m leasewright` runs the same program as the installed script.

The console script and the module are two doors into one entry point. They were not: the
package had no `__main__`, so the module door did not open at all, and nothing noticed
because every test called the Click function directly instead of starting the program.
"""

from __future__ import annotations

import sys

from leasewright.cli import main

if __name__ == "__main__":
    sys.exit(main())
