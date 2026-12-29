# Compatibility for developer QA; implementation shared with product.
from services import roughtime_chain as _implementation
import sys

if __name__ == "__main__":
    raise SystemExit(0)
else:
    sys.modules[__name__] = _implementation
