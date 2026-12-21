"""Private service owned by one desktop window. stdin EOF stops the service."""
import sys
from app.launcher import LocalService

if __name__ == '__main__':
    with LocalService(0) as service:
        print(service.url, flush=True)
        # The client owns this pipe. Its exit/close releases the service automatically.
        for line in sys.stdin:
            if line.strip() == 'stop':
                break
