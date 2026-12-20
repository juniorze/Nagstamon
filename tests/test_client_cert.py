# encoding: utf-8

# Nagstamon - Nagios status monitor for your desktop
# Copyright (C) 2008-2026 Henri Wahl <henri@nagstamon.de> et al.
#
# This program is free software; you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation; either version 2 of the License, or
# (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU General Public License for more details.
#
# You should have received a copy of the GNU General Public License
# along with this program; if not, write to the Free Software
# Foundation, Inc., 51 Franklin Street, Fifth Floor, Boston, MA  02110-1301, USA

"""
B-079 a client certificate in PEM per monitor: checked before it is used, warned before it ends
"""

import datetime

import pytest

from Nagstamon.client_cert import check, session_cert

crypto = pytest.importorskip('cryptography')


def make(tmp_path, days, name='client'):
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import NameOID
    key = ec.generate_private_key(ec.SECP256R1())
    subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, 'nagstamon-test')])
    now = datetime.datetime.now(datetime.timezone.utc)
    cert = x509.CertificateBuilder().subject_name(subject).issuer_name(subject).public_key(key.public_key()) \
        .serial_number(1).not_valid_before(now - datetime.timedelta(days=400)) \
        .not_valid_after(now + datetime.timedelta(days=days)).sign(key, hashes.SHA256())
    cert_file, key_file = tmp_path / f'{name}.crt', tmp_path / f'{name}.key'
    cert_file.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    key_file.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                           serialization.NoEncryption()))
    return str(cert_file), str(key_file)


def test_valid_one_is_used(tmp_path):
    cert, key = make(tmp_path, 200)
    problem, warning = check(cert, key)
    assert problem == '' and warning == ''
    assert session_cert(cert, key) == (cert, key)


def test_ending_soon_is_a_warning_and_ended_is_refused(tmp_path):
    cert, key = make(tmp_path, 10, 'soon')
    problem, warning = check(cert, key)
    assert problem == '' and ('ends in 9 days' in warning or 'ends in 10 days' in warning)
    cert, key = make(tmp_path, -1, 'old')
    assert 'ended' in check(cert, key)[0]
    assert session_cert(cert, key) is None


def test_wrong_files(tmp_path):
    cert, key = make(tmp_path, 200)
    assert 'not found' in check(str(tmp_path / 'missing.crt'), key)[0]
    assert 'certificate' in check(key, key)[0]
    protected = tmp_path / 'protected.key'
    protected.write_text('-----BEGIN ENCRYPTED PRIVATE KEY-----\nxx\n-----END ENCRYPTED PRIVATE KEY-----\n')
    assert 'password' in check(cert, str(protected))[0]
    assert check('', '') == ('', '') and session_cert('', '') is None


def test_a_monitor_which_wants_the_certificate_gets_it(tmp_path):
    """
    real handshake on 127.0.0.1: without the certificate refused, with it answered
    """
    import http.server
    import ssl
    import threading
    import requests
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import NameOID
    import ipaddress
    cert, key = make(tmp_path, 200)
    server_key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, '127.0.0.1')])
    now = datetime.datetime.now(datetime.timezone.utc)
    server_cert = x509.CertificateBuilder().subject_name(name).issuer_name(name) \
        .public_key(server_key.public_key()).serial_number(2).not_valid_before(now - datetime.timedelta(days=1)) \
        .not_valid_after(now + datetime.timedelta(days=10)) \
        .add_extension(x509.SubjectAlternativeName([x509.IPAddress(ipaddress.ip_address('127.0.0.1'))]), False) \
        .add_extension(x509.BasicConstraints(ca=True, path_length=None), True).sign(server_key, hashes.SHA256())
    (tmp_path / 'server.crt').write_bytes(server_cert.public_bytes(serialization.Encoding.PEM))
    (tmp_path / 'server.key').write_bytes(server_key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))

    class Answer(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b'ok')

        def log_message(self, *arguments):
            pass
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(tmp_path / 'server.crt', tmp_path / 'server.key')
    context.verify_mode = ssl.CERT_REQUIRED
    context.load_verify_locations(cert)
    server = http.server.HTTPServer(('127.0.0.1', 0), Answer)
    server.socket = context.wrap_socket(server.socket, server_side=True)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f'https://127.0.0.1:{server.server_address[1]}/'
    try:
        with requests.Session() as session:
            session.trust_env = False
            with pytest.raises(requests.exceptions.RequestException):
                session.get(url, verify=str(tmp_path / 'server.crt'), timeout=5)
            session.cert = session_cert(cert, key)
            assert session.get(url, verify=str(tmp_path / 'server.crt'), timeout=5).text == 'ok'
    finally:
        server.shutdown()
