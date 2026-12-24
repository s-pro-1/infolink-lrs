"""Protocol check of our ClamAV client against a tiny fake clamd on a real TCP socket.

This proves the framing (zINSTREAM, 4-byte big-endian chunk sizes, zero terminator, NUL-terminated
replies) and the handling of OK / FOUND / error replies. It is NOT a scan by a real ClamAV:
that still has to be tried against a real daemon (see docs/DEPLOY.md)."""
import io
import socket
import struct
import threading

from django.test import SimpleTestCase

from apps.resources.models import Resource
from apps.resources.scanning import ClamAVScanner

EICAR = b"X5O!P%@AP[4\\PZX54(P^)7CC)7}$EICAR-STANDARD-ANTIVIRUS-TEST-FILE!$H+H*"


class FakeClamd:
    def __init__(self, reply=None):
        self.reply, self.received, self.chunks = reply, b"", []
        self.sock = socket.socket()
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen(1)
        self.port = self.sock.getsockname()[1]
        self.thread = threading.Thread(target=self.serve, daemon=True)
        self.thread.start()

    def _read(self, conn, n):
        data = b""
        while len(data) < n:
            part = conn.recv(n - len(data))
            if not part:
                raise EOFError
            data += part
        return data

    def serve(self):
        conn, _ = self.sock.accept()
        with conn:
            command = self._read(conn, len(b"zINSTREAM\0"))
            assert command == b"zINSTREAM\0", command
            while True:
                size = struct.unpack("!I", self._read(conn, 4))[0]
                if size == 0:
                    break
                self.chunks.append(size)
                self.received += self._read(conn, size)
            reply = self.reply or (b"stream: Eicar-Test-Signature FOUND\0" if EICAR in self.received
                                   else b"stream: OK\0")
            conn.sendall(reply)
        self.sock.close()


class ClamdProtocolTests(SimpleTestCase):
    def scan(self, data, reply=None):
        server = FakeClamd(reply)
        result = ClamAVScanner(host="127.0.0.1", port=server.port, timeout=5).scan(io.BytesIO(data))
        server.thread.join(5)
        return result, server

    def test_clean_file_is_clean_and_sent_in_order(self):
        data = bytes(range(256)) * 200  # 51,200 bytes: several chunks
        result, server = self.scan(data)
        self.assertEqual(result.status, Resource.ScanStatus.CLEAN)
        self.assertEqual(server.received, data)
        self.assertGreater(len(server.chunks), 1)
        self.assertTrue(all(size <= ClamAVScanner.CHUNK for size in server.chunks))

    def test_test_virus_is_reported_as_infected(self):
        result, _ = self.scan(b"%PDF-1.4\n" + EICAR)
        self.assertEqual(result.status, Resource.ScanStatus.INFECTED)
        self.assertIn("Eicar", result.detail)

    def test_error_reply_is_never_treated_as_clean(self):
        result, _ = self.scan(b"data", reply=b"INSTREAM size limit exceeded. ERROR\0")
        self.assertEqual(result.status, Resource.ScanStatus.UNAVAILABLE)
