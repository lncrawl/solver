"""A browser that passes the check of a site for another program.

The program asks over HTTP, in the interface FlareSolverr made common, and gets back the
cookies and the User-Agent that the pass is bound to, or the page itself. The browser
is the one ``lncrawl-scraper`` drives; this package is the door in front of it.
"""

from importlib.metadata import PackageNotFoundError, version

try:
    __version__ = version("lncrawl-solver")
except PackageNotFoundError:  # run from a checkout that was never installed
    __version__ = "0.0.0"

__all__ = ["__version__"]
