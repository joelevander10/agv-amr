import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, "vendor"))        # bundled pyserial 3.5

from .server import main                                 # noqa: E402

main()
