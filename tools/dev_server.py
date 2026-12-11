import sys
sys.path.insert(0, '.')
from asmr_hub.main import ensure_database
from asmr_hub.server import create_server

ensure_database()
s, port = create_server(8791)
print(port, flush=True)
s.serve_forever()
