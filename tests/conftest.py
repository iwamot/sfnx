"""What pytest collects here."""

import sys

# The tests of what a failing outside call leaves use footfault, which needs
# Python 3.12, one version past the oldest sfnx runs on.
collect_ignore_glob = ["test_*_failures.py"] if sys.version_info < (3, 12) else []
