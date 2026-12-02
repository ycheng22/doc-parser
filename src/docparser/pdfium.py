"""PDFium is not safe to use from two threads at once; every use takes this lock."""

import threading

LOCK = threading.Lock()
