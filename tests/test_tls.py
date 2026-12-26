"""
every request of a server follows the same TLS policy - checked against local HTTPS servers with made-up certificates
"""
import datetime
import http.server
import ipaddress
import os
import ssl
import subprocess
import sys
import threading
from pathlib import Path

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID

from Nagstamon.config import Server, conf
from Nagstamon.servers import create_server

NOW = datetime.datetime.now(datetime.timezone.utc)
DAY = datetime.timedelta(days=1)


def make_certificate(name, issuer=None, address='127.0.0.1', end=NOW + 30 * DAY):
    key = ec.generate_private_key(ec.SECP256R1())
    subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, name)])
    issuer_name, issuer_key = (issuer[0].subject, issuer[1]) if issuer else (subject, key)
    builder = (x509.CertificateBuilder().subject_name(subject).issuer_name(issuer_name).public_key(key.public_key())
               .serial_number(x509.random_serial_number()).not_valid_before(NOW - 60 * DAY).not_valid_after(end)
               .add_extension(x509.BasicConstraints(ca=issuer is None, path_length=None), critical=True)
               .add_extension(x509.SubjectKeyIdentifier.from_public_key(key.public_key()), critical=False)
               .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(issuer_key.public_key()),
                              critical=False))
    if issuer:
        builder = (builder
                   .add_extension(x509.SubjectAlternativeName([x509.IPAddress(ipaddress.ip_address(address))]),
                                  critical=False)
                   .add_extension(x509.ExtendedKeyUsage([x509.oid.ExtendedKeyUsageOID.SERVER_AUTH]), critical=False))
    else:
        builder = builder.add_extension(x509.KeyUsage(False, False, False, False, False, True, True, False, False),
                                        critical=True)
    return builder.sign(issuer_key, hashes.SHA256()), key


def write_pem(path, certificate, key=None):
    data = certificate.public_bytes(serialization.Encoding.PEM)
    if key:
        data += key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                  serialization.NoEncryption())
    path.write_bytes(data)
    return str(path)


class Handler(http.server.BaseHTTPRequestHandler):
    def answer(self):
        request = self.rfile.read(int(self.headers.get('Content-Length') or 0))
        self.server.requests.append(self.command)
        result = b'[]' if b'problem.get' in request else b'"7.0.0"'
        body = b'{"jsonrpc": "2.0", "result": ' + result + b', "id": 0}'
        self.send_response(200)
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    do_GET = do_POST = do_DELETE = answer

    def log_message(self, *args):
        pass


class QuietServer(http.server.ThreadingHTTPServer):
    def handle_error(self, request, client_address):
        # refused handshakes are expected here
        pass


@pytest.fixture(scope='module')
def tls(tmp_path_factory):
    folder = tmp_path_factory.mktemp('tls')
    ca, other_ca = make_certificate('Made-up CA'), make_certificate('Other made-up CA')
    files = {'ca': write_pem(folder / 'ca.pem', ca[0]), 'other_ca': write_pem(folder / 'other_ca.pem', other_ca[0])}
    servers = {}
    for name, options in {'good': {}, 'expired': {'end': NOW - DAY}, 'wrong_host': {'address': '127.0.0.2'}}.items():
        pem = write_pem(folder / f'{name}.pem', *make_certificate(name, ca, **options))
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.minimum_version = ssl.TLSVersion.TLSv1_2
        context.load_cert_chain(pem)
        server = QuietServer(('127.0.0.1', 0), Handler)
        server.socket = context.wrap_socket(server.socket, server_side=True, do_handshake_on_connect=False)
        server.requests = []
        server.url = f'https://127.0.0.1:{server.server_address[1]}'
        threading.Thread(target=server.serve_forever, daemon=True).start()
        servers[name] = server
    yield {**files, **servers}
    for server in servers.values():
        server.shutdown()
        server.server_close()


def monitor(url, server_type='Nagios', **settings):
    server_conf = Server()
    server_conf.name, server_conf.type, server_conf.enabled = 'fake', server_type, True
    server_conf.monitor_url = server_conf.monitor_cgi_url = url
    server_conf.username, server_conf.password = 'bob', 'fictitious'
    server_conf.authentication = 'basic'
    for key, value in settings.items():
        setattr(server_conf, key, value)
    conf.servers['fake'] = server_conf
    return create_server(server_conf)


@pytest.fixture(autouse=True)
def clean_up(monkeypatch):
    # a bundle in the environment would be a policy of its own
    for variable in ('REQUESTS_CA_BUNDLE', 'CURL_CA_BUNDLE'):
        monkeypatch.delenv(variable, raising=False)
    yield
    conf.servers.pop('fake', None)


# (arguments of fetch_url(), is a new login pending)
REQUESTS = {
    'session get': ({}, False),
    'session post': ({'cgi_data': {'a': 'b'}}, False),
    'session method': ({'method': 'DELETE'}, False),
    'session multipart': ({'cgi_data': {'a': 'b'}, 'multipart': True}, False),
    'login get': ({}, True),
    'login post': ({'cgi_data': {'a': 'b'}}, True),
    'login method': ({'method': 'DELETE'}, True),
    'login multipart': ({'cgi_data': {'a': 'b'}, 'multipart': True}, True),
}

# settings, server, accepted
POLICIES = {
    'unknown CA': ({}, 'good', False),
    'custom CA': ({'custom_cert_use': True, 'custom_cert_ca_file': 'ca'}, 'good', True),
    'wrong custom CA': ({'custom_cert_use': True, 'custom_cert_ca_file': 'other_ca'}, 'good', False),
    'custom CA without file': ({'custom_cert_use': True, 'custom_cert_ca_file': ''}, 'good', False),
    'custom CA with missing file': ({'custom_cert_use': True, 'custom_cert_ca_file': 'missing.pem'}, 'good', False),
    'custom CA, expired': ({'custom_cert_use': True, 'custom_cert_ca_file': 'ca'}, 'expired', False),
    'custom CA, wrong host': ({'custom_cert_use': True, 'custom_cert_ca_file': 'ca'}, 'wrong_host', False),
    'ignored': ({'ignore_cert': True}, 'good', True),
    'ignored, expired': ({'ignore_cert': True}, 'expired', True),
    'file of disabled custom CA': ({'custom_cert_use': False, 'custom_cert_ca_file': 'ca'}, 'good', False),
}


def settings_with_files(settings, tls):
    return {key: tls.get(value, value) if key == 'custom_cert_ca_file' else value for key, value in settings.items()}


@pytest.mark.parametrize('request_name', REQUESTS)
@pytest.mark.parametrize('policy', POLICIES)
def test_every_request_follows_the_policy(tls, policy, request_name):
    settings, target, accepted = POLICIES[policy]
    arguments, login_pending = REQUESTS[request_name]
    server = monitor(tls[target].url, **settings_with_files(settings, tls))
    server.refresh_authentication = login_pending
    tls[target].requests.clear()
    result = server.fetch_url(tls[target].url, giveback='raw', **arguments)
    assert len(tls[target].requests) == (1 if accepted else 0)
    assert (result.error == '') is accepted
    assert server.tls_error is not accepted


@pytest.mark.parametrize('policy', POLICIES)
def test_zabbix_problem_based_follows_the_policy(tls, policy):
    settings, target, accepted = POLICIES[policy]
    server = monitor(tls[target].url, 'ZabbixProblemBased', **settings_with_files(settings, tls))
    tls[target].requests.clear()
    server.get_status()
    assert bool(tls[target].requests) is accepted
    assert server.tls_error is not accepted


def test_default_accepts_a_certificate_of_a_trusted_ca(tls, monkeypatch):
    monkeypatch.setattr('requests.adapters.DEFAULT_CA_BUNDLE_PATH', tls['ca'])
    for login_pending in (False, True):
        server = monitor(tls['good'].url)
        server.refresh_authentication = login_pending
        assert server.fetch_url(tls['good'].url, giveback='raw').error == ''


def test_exception_for_a_monitor_is_not_valid_for_other_sites(tls):
    """
    looking for updates goes to a public website
    """
    server = monitor('https://monitor', ignore_cert=True)
    tls['good'].requests.clear()
    assert server.fetch_url(tls['good'].url, giveback='raw', no_auth=True, public=True).error != ''
    assert tls['good'].requests == []


@pytest.mark.parametrize('policy', POLICIES)
def test_zabbix_login_follows_the_policy(tls, policy):
    settings, target, accepted = POLICIES[policy]
    server = monitor(tls[target].url, 'Zabbix', **settings_with_files(settings, tls))
    server.init_config()
    tls[target].requests.clear()
    server.init_http()
    assert bool(tls[target].requests) is accepted


SCRIPT = '''
import sys
import truststore
truststore.inject_into_ssl()
from Nagstamon.config import Server, conf
from Nagstamon.servers import create_server
url, ca = sys.argv[2:4]
for settings, accepted in (({}, False), ({'custom_cert_use': True, 'custom_cert_ca_file': ca}, True),
                           ({'ignore_cert': True}, True)):
    for pending in (False, True):
        server_conf = Server()
        server_conf.name, server_conf.type, server_conf.enabled = 'fake', 'Nagios', True
        server_conf.monitor_url = server_conf.monitor_cgi_url = url
        server_conf.authentication = 'basic'
        server_conf.__dict__.update(settings)
        server = create_server(server_conf)
        server.refresh_authentication = pending
        result = server.fetch_url(url, giveback='raw')
        assert (result.error == '') is accepted, (settings, pending, result.error)
        assert server.tls_error is not accepted, (settings, pending, result.error)
print('PASSED')
'''


def test_policy_with_the_certificate_store_of_the_system(tls, tmp_path):
    """
    nagstamon.py injects truststore, which must not be done in the test process
    """
    pytest.importorskip('truststore')
    root = str(Path(__file__).parent.parent)
    # argv[2:] would be taken as more arguments of Nagstamon, so hide them until the configuration is loaded
    script = SCRIPT.replace('url, ca = sys.argv[2:4]', f'url, ca = {tls["good"].url!r}, {tls["ca"]!r}')
    environment = dict(os.environ, PYTHONPATH=root)
    result = subprocess.run([sys.executable, '-c', script, str(tmp_path)], cwd=root, env=environment,
                            capture_output=True, text=True, timeout=60)
    assert 'PASSED' in result.stdout, result.stdout + result.stderr


DIALOG_SCRIPT = '''
import os, sys
from Nagstamon.config import conf
assert conf.configdir == sys.argv[1]
conf.use_system_keyring = conf.check_for_new_version = False
from Nagstamon.qui import dialogs
option = dialogs.server.window.input_checkbox_ignore_cert
option.setChecked(False)
plain = option.text()
option.setChecked(True)
assert 'insecure' in option.text() and option.text().startswith(plain)
option.setChecked(False)
assert option.text() == plain and 'insecure' not in plain
# B-079 the fields of the client certificate are there and named like the settings
assert dialogs.server.window.input_lineedit_client_cert_file.placeholderText().startswith('PEM')
assert dialogs.server.window.input_lineedit_client_key_file is not None
if os.environ.get('SHOT'):
    option.setChecked(True)
    dialogs.server.window.input_checkbox_show_options.setChecked(True)
    dialogs.server.window.resize(dialogs.server.window.sizeHint())
    dialogs.server.window.grab().save(os.environ['SHOT'])
print('PASSED', flush=True)
from Nagstamon.helpers import quit_process
quit_process(0)
'''


@pytest.mark.skipif(os.name != 'nt', reason='needs the Qt platform of the main target Windows')
def test_dialog_warns_about_ignored_certificates(tmp_path):
    root = str(Path(__file__).parent.parent)
    environment = dict(os.environ, QT_QPA_PLATFORM='offscreen', PYTHONPATH=root)
    result = subprocess.run([sys.executable, '-c', DIALOG_SCRIPT, str(tmp_path)], cwd=root, env=environment,
                            capture_output=True, text=True, timeout=60)
    assert 'PASSED' in result.stdout, f'exit code {result.returncode}: {result.stdout}{result.stderr}'
