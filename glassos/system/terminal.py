"""Webterminal: een websocket gekoppeld aan een pseudo-terminal."""
import base64
import fcntl
import hashlib
import json
import os
import pty
import pwd
import select
import signal
import struct
import termios
from . import auth
from ..core import log, validate
from ..core.errors import Fout

GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"


def accept_key(key):
    return base64.b64encode(hashlib.sha1((key + GUID).encode()).digest()).decode()


def frame(data, opcode=2):
    head = bytes([0x80 | opcode])
    size = len(data)
    if size < 126:
        head += bytes([size])
    elif size < 65536:
        head += bytes([126]) + struct.pack(">H", size)
    else:
        head += bytes([127]) + struct.pack(">Q", size)
    return head + data


def read_frame(stream):
    head = stream.read(2)
    if len(head) < 2:
        return 8, b""
    opcode, size = head[0] & 0x0F, head[1] & 0x7F
    if size == 126:
        size = struct.unpack(">H", stream.read(2))[0]
    elif size == 127:
        size = struct.unpack(">Q", stream.read(8))[0]
    if size > 1 << 20 or not head[1] & 0x80:
        return 8, b""
    mask = stream.read(4)
    data = stream.read(size)
    return opcode, bytes(b ^ mask[i % 4] for i, b in enumerate(data))


def spawn(container=None, user=None):
    pid, fd = pty.fork()
    if pid:
        return pid, fd
    try:
        env = {"TERM": "xterm-256color", "PATH": os.environ.get("PATH", "/usr/bin:/bin"), "LANG": "C.UTF-8"}
        if container:
            os.execvpe("docker", ["docker", "exec", "-it", "-e", "TERM=xterm-256color", container, "sh", "-c",
                                  "command -v bash >/dev/null && exec bash || exec sh"], env)
        account = pwd.getpwnam(user)
        if os.getuid() == 0:
            os.initgroups(user, account.pw_gid)
            os.setgid(account.pw_gid)
            os.setuid(account.pw_uid)
        os.chdir(account.pw_dir if os.path.isdir(account.pw_dir) else "/")
        shell = account.pw_shell or "/bin/sh"
        env.update(HOME=account.pw_dir, USER=user, LOGNAME=user, SHELL=shell)
        os.execve(shell, ["-" + os.path.basename(shell)], env)
    finally:
        os._exit(127)


def resize(fd, size):
    cols, rows = (max(1, min(int(v), 1000)) for v in size)
    fcntl.ioctl(fd, termios.TIOCSWINSZ, struct.pack("HHHH", rows, cols, 0, 0))


def serve(handler, user, container):
    """Verzorg de verbinding tot een van beide kanten sluit."""
    sock, stream = handler.connection, handler.rfile

    def say(text):
        sock.sendall(frame(text.encode()))

    if container:
        validate.check("container", container)
        log.add("terminal", f"Terminal in container {container}")
    size = None
    if not container:  # eerst het wachtwoord, gebruiker is al bekend
        say(f"Wachtwoord voor {user}: ")
        typed = b""
        while True:
            opcode, data = read_frame(stream)
            if opcode == 8:
                return
            message = json.loads(data) if opcode == 1 else {}
            size = message.get("size", size)
            typed += message.get("in", "").encode()
            while b"\x7f" in typed:
                index = typed.index(b"\x7f")
                typed = typed[:max(index - 1, 0)] + typed[index + 1:]
            if b"\r" in typed or len(typed) > 512:
                break
        try:
            auth.checked(user, typed.split(b"\r")[0].decode(errors="replace"), handler.client_address[0])
        except Fout as error:
            say(f"\r\n{error}\r\n")
            sock.sendall(frame(b"", 8))
            return
        say("\r\n")
        log.add("terminal", f"Terminal geopend door {user}")
    pid, fd = spawn(container, user)
    if size:
        resize(fd, size)
    try:
        while True:
            ready, _, _ = select.select([sock, fd], [], [], 30)
            if not ready:
                sock.sendall(frame(b"", 9))
                if not container and not auth.user(handler.token()):
                    break
                continue
            if fd in ready:
                try:
                    output = os.read(fd, 4096)
                except OSError:
                    break
                if not output:
                    break
                sock.sendall(frame(output))
            if sock in ready:
                while True:
                    opcode, data = read_frame(stream)
                    if opcode == 8:
                        return
                    if opcode == 1:
                        message = json.loads(data)
                        if "in" in message:
                            os.write(fd, message["in"].encode())
                        elif "size" in message:
                            resize(fd, message["size"])
                    if not _buffered(stream, sock):
                        break
        sock.sendall(frame(b"", 8))
    except (OSError, ValueError):
        pass
    finally:
        try:
            os.kill(pid, signal.SIGHUP)
            os.close(fd)
            os.waitpid(pid, 0)
        except OSError:
            pass


def _buffered(stream, sock):
    """Staan er nog frames in de leesbuffer die select niet ziet?"""
    sock.setblocking(False)
    try:
        return bool(stream.peek(1))
    except (BlockingIOError, OSError):
        return False
    finally:
        sock.setblocking(True)
