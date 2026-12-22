"""Launch KeyClack (the .pyw extension runs it without a console window)."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from keyclack.app import main  # noqa: E402

main()
