import errno
import socket


def bind_port(port: int, auto: bool, host: str = "0.0.0.0") -> socket.socket:
    """Keep the port reserved until Uvicorn takes over."""
    sock = socket.socket()
    try:
        try:
            sock.bind((host, port))
        except OSError as error:
            if not auto or error.errno not in (errno.EADDRINUSE, errno.EACCES):
                raise
            sock.bind((host, 0))
        return sock
    except OSError:
        sock.close()
        raise
