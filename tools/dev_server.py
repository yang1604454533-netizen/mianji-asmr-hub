import sys
import threading
import time

sys.path.insert(0, '.')
from asmr_hub.main import ensure_database
from asmr_hub.server import SYNC, create_server

ensure_database()
SYNC.start()
s, port = create_server(8791)
print(port, flush=True)
threading.Thread(target=s.serve_forever, daemon=True).start()
try:
    while True:
        time.sleep(3600)
except KeyboardInterrupt:
    pass
