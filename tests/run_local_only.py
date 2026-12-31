"""Run tests while preventing any network I/O to external hosts."""
import ipaddress
import socket
import sys
import os

def local(host):
    if host in (None, "", "localhost", b"localhost"):
        return True
    try:
        return ipaddress.ip_address(host.decode() if isinstance(host, bytes) else str(host)).is_loopback
    except ValueError:
        return False

original_resolve = socket.getaddrinfo
original_connect = socket.socket.connect
original_connect_ex = socket.socket.connect_ex
original_sendto = socket.socket.sendto

def getaddrinfo(host, *args, **kwargs):
    if not local(host):
        raise socket.gaierror(socket.EAI_NONAME, "External networking disabled in test run")
    return original_resolve(host, *args, **kwargs)

def connect(sock, addr):
    if sock.family in (socket.AF_INET, socket.AF_INET6) and not local(addr[0]):
        raise OSError("External networking disabled in test run")
    return original_connect(sock, addr)

def connect_ex(sock, addr):
    if sock.family in (socket.AF_INET, socket.AF_INET6) and not local(addr[0]):
        return 101
    return original_connect_ex(sock, addr)

def sendto(sock, data, *args):
    addr = args[-1]
    if sock.family in (socket.AF_INET, socket.AF_INET6) and not local(addr[0]):
        raise OSError("External networking disabled in test run")
    return original_sendto(sock, data, *args)

socket.getaddrinfo = getaddrinfo
socket.socket.connect = connect
socket.socket.connect_ex = connect_ex
socket.socket.sendto = sendto
for name in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "https_proxy", "all_proxy"):
    os.environ.pop(name, None)
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import pytest
raise SystemExit(pytest.main(sys.argv[1:]))
