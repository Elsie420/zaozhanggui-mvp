import sys
from urllib.request import urlopen

try:
    with urlopen("http://127.0.0.1:7860/health/ready", timeout=4) as response:
        sys.exit(0 if response.status == 200 else 1)
except Exception:
    sys.exit(1)
