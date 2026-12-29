# Compatibility for developer QA; implementation shared with product.
from services import roughtime_transport as _implementation
import sys

if __name__ == "__main__":
    _implementation.main()
else:
    sys.modules[__name__] = _implementation
