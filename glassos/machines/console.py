"""Het scherm van een machine: een websocket doorgegeven aan VNC op 127.0.0.1."""
import select
import socket
from . import vm
from ..core import log
from ..system import auth
from ..system.terminal import frame, read_frame, _buffered


def serve(handler, user, name):
    port = vm.vnc_port(name)
    ws, stream = handler.connection, handler.rfile
    vnc = socket.create_connection(("127.0.0.1", port), timeout=10)
    vnc.settimeout(None)
    log.add("machine", f"Scherm van {name} geopend door {user}")
    try:
        while True:
            ready, _, _ = select.select([ws, vnc], [], [], 30)
            if not ready:
                ws.sendall(frame(b"", 9))
                if not auth.user(handler.token()):
                    break
                continue
            if vnc in ready:
                data = vnc.recv(65536)
                if not data:
                    break
                ws.sendall(frame(data))
            if ws in ready:
                while True:
                    opcode, data = read_frame(stream)
                    if opcode == 8:
                        return
                    if opcode in (1, 2, 0):
                        vnc.sendall(data)
                    elif opcode == 9:
                        ws.sendall(frame(data, 10))
                    if not _buffered(stream, ws):
                        break
        ws.sendall(frame(b"", 8))
    except OSError:
        pass
    finally:
        vnc.close()
