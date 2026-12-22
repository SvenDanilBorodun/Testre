# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""A school's network on 127.0.0.1: a proxy that every call must take and that opens the TLS traffic with a certificate
of the school's own authority, and a certificate store that holds that authority (spec C, P17).

``SchoolNetwork`` runs in the test's process. The engine's side runs in a child (``engine_child``), because trusting a
store changes the whole interpreter: the child gets a stand-in for the operating system's own judgement of a chain, the
one thing a test cannot fill (Windows asks the user before it takes an authority, macOS for a password). The stand-in
knows the school's authority and nothing else, and says whom it was asked about. Everything above it is real: truststore,
the libraries, the handshake, the CONNECT.
"""

from __future__ import annotations

import datetime
import json
import os
from pathlib import Path
import socket
import ssl
import subprocess
import sys
import threading

HOSTS = ("huggingface.co", "*.xethub.hf.co", "*.eu-west.modal.direct", "*.up.railway.app")
CHILD_S = 120.0


class Listener:
    """A listener on 127.0.0.1 whose connections ``serve(client)`` gets, each on a thread of its own. Its end waits for
    the accepting thread: one that still sat in ``accept`` would take the next listener's connections, whose descriptor
    has the closed one's number."""

    def __init__(self, serve) -> None:
        self._serve = serve
        self._ending = threading.Event()

    def __enter__(self) -> str:
        self._socket = socket.create_server(("127.0.0.1", 0))
        self._socket.settimeout(0.05)
        self._thread = threading.Thread(target=self._accept, daemon=True)
        self._thread.start()
        return f"127.0.0.1:{self._socket.getsockname()[1]}"

    def __exit__(self, *exc) -> None:
        self._ending.set()
        self._thread.join()
        self._socket.close()

    def _accept(self) -> None:
        while not self._ending.is_set():
            try:
                client, _ = self._socket.accept()
            except TimeoutError:
                continue
            client.settimeout(CHILD_S)
            threading.Thread(target=self._serve, args=(client,), daemon=True).start()

# In front of the child's own code: the store holds the school's authority, however truststore asks for it here.
_STORE = """
import contextlib, json, ssl, sys
from cryptography import x509
from cryptography.x509.oid import NameOID
import truststore._api as _api
judged = []
def _store(context, chain, server_hostname=None):
    leaf = x509.load_der_x509_certificate(chain[0])
    if context.verify_mode == ssl.CERT_NONE:        # as Windows' own: such a call asks for no judgement
        return
    judged.append(server_hostname)
    issuer = leaf.issuer.get_attributes_for_oid(NameOID.COMMON_NAME)[0].value
    if issuer != "Die Schule":
        raise ssl.SSLCertVerificationError("not in this store")
@contextlib.contextmanager
def _handshake_without_a_judgement(context):        # truststore's own on Windows and macOS; on Linux OpenSSL judges
    from truststore._ssl_constants import _set_ssl_context_verify_mode as set_mode
    before = context.check_hostname, context.verify_mode
    context.check_hostname = False
    set_mode(context, ssl.CERT_NONE)
    try:
        yield
    finally:
        context.check_hostname = before[0]
        set_mode(context, before[1])
_api._verify_peercerts_impl, _api._configure_context = _store, _handshake_without_a_judgement
def say(**fields):
    print("@@" + json.dumps(fields), flush=True)
"""


def _authority_and_certificate(folder: Path, names=HOSTS, authority="Die Schule") -> tuple[Path, Path]:
    """The authority's certificate, and a server certificate with its key for ``names``, both PEM."""
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import NameOID

    def named(name):
        return x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, name)])
    now = datetime.datetime.now(datetime.timezone.utc)
    root_key, key = ec.generate_private_key(ec.SECP256R1()), ec.generate_private_key(ec.SECP256R1())

    def certificate(subject, public_key):
        return (x509.CertificateBuilder().subject_name(named(subject)).issuer_name(named(authority))
                .public_key(public_key).serial_number(x509.random_serial_number())
                .not_valid_before(now - datetime.timedelta(days=1)).not_valid_after(now + datetime.timedelta(days=1)))
    usage = dict.fromkeys(("digital_signature", "content_commitment", "key_encipherment", "data_encipherment",
                           "key_agreement", "crl_sign", "encipher_only", "decipher_only"), False)
    root = (certificate(authority, root_key.public_key())
            .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
            .add_extension(x509.KeyUsage(key_cert_sign=True, **usage), critical=True)
            .add_extension(x509.SubjectKeyIdentifier.from_public_key(root_key.public_key()), critical=False)
            .sign(root_key, hashes.SHA256()))
    leaf = (certificate("the filter", key.public_key())
            .add_extension(x509.SubjectAlternativeName([x509.DNSName(name) for name in names]), critical=False)
            .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(root_key.public_key()), critical=False)
            .sign(root_key, hashes.SHA256()))
    pem = serialization.Encoding.PEM
    (folder / "authority.pem").write_bytes(root.public_bytes(pem))
    (folder / "server.pem").write_bytes(leaf.public_bytes(pem) + key.private_bytes(
        pem, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    return folder / "authority.pem", folder / "server.pem"


class SchoolNetwork:
    """The proxy, ``address`` ``127.0.0.1:<port>``: each CONNECT is ``connected`` (whole in ``heads``) and then served
    here, behind the school's own certificate, as a filter that inspects TLS does; each request read is in ``requests``,
    and what each connection agreed to speak in ``protocols``."""

    def __init__(self, folder: Path) -> None:
        self.authority, certificate = _authority_and_certificate(folder)
        self._tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        self._tls.load_cert_chain(certificate)
        self._tls.set_alpn_protocols(["h2", "http/1.1"])
        self.heads: list[str] = []
        self.protocols: list = []
        self.connected: list[str] = []
        self.requests: list[str] = []

    def __enter__(self) -> "SchoolNetwork":
        self._listener = Listener(self._serve)
        self.address = self._listener.__enter__()
        return self

    def __exit__(self, *exc) -> None:
        self._listener.__exit__()

    def _serve(self, client: socket.socket) -> None:
        try:
            with client:
                self.heads.append(self._head(client))
                self.connected.append(self.heads[-1].split()[1])
                client.sendall(b"HTTP/1.1 200 Connection established\r\n\r\n")
                with self._tls.wrap_socket(client, server_side=True) as inside:
                    self.protocols.append(inside.selected_alpn_protocol())
                    while head := self._head(inside):
                        self.requests.append(head.splitlines()[0])
                        body = json.dumps({"id": "lena/omx", "sha": "a" * 40, "siblings": []}).encode()
                        inside.sendall(b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: %d\r\n\r\n"
                                       % len(body) + body)
        except (OSError, IndexError):
            pass

    @staticmethod
    def _head(line) -> str:
        head = b""
        while b"\r\n\r\n" not in head:
            chunk = line.recv(65536)
            if not chunk:
                return ""
            head += chunk
        return head.decode("latin-1")


def engine_child(python: str, paths, code: str, env=None, store: bool = True) -> dict:
    """What ``code`` says in a child with ``paths`` in front: its ``say(...)`` fields, joined."""
    source = "import sys\nsys.path[:0] = " + repr([str(path) for path in paths]) + "\n" + (_STORE if store else
             "import json\ndef say(**fields):\n    print('@@' + json.dumps(fields), flush=True)\n") + code
    environment = {name: value for name, value in os.environ.items() if not name.upper().endswith("_PROXY")
                   and name.upper() not in ("SSL_CERT_FILE", "SSL_CERT_DIR")}
    done = subprocess.run([python, "-X", "utf8", "-c", source], env={**environment, **(env or {})}, text=True,
                          capture_output=True, encoding="utf-8", timeout=CHILD_S, stdin=subprocess.DEVNULL)
    said: dict = {}
    for line in done.stdout.splitlines():
        if line.startswith("@@"):
            said.update(json.loads(line[2:]))
    assert done.returncode == 0 and said, done.stdout + done.stderr
    return said


if __name__ == "__main__":
    sys.exit("a test tool: import it")
