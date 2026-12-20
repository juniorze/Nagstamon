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
B-079 client certificates for monitors which want mutual TLS - PEM files, the key without password

- certificate and key are files the user chooses; Nagstamon never copies, converts or keeps their content
- checked before they are used: a missing, ended or wrong one is not sent, so the monitor tells why it refuses
- a certificate ending within WARN_DAYS is a warning, so it can be renewed in time
- a key with a password is refused, it would need a new dependency to be opened

No GUI imports here.
"""

import datetime
from pathlib import Path
import ssl

WARN_DAYS = 30


def read_end(cert):
    """
    end of the validity of the first certificate in the file
    """
    decoded = ssl._ssl._test_decode_cert(cert)
    return datetime.datetime.fromtimestamp(ssl.cert_time_to_seconds(decoded['notAfter']), datetime.timezone.utc)


def check(cert, key):
    """
    (problem, warning) - problem means it can not be used, both are empty without a certificate
    """
    cert, key = str(cert or '').strip(), str(key or '').strip()
    if not cert and not key:
        return '', ''
    for name, path in (('certificate', cert), ('key', key)):
        if not path or not Path(path).is_file():
            return f'The file of the client {name} is not found.', ''
    head = Path(key).read_bytes()[:4000]
    if b'ENCRYPTED' in head:
        return 'The client key has a password, which is not supported: use a key without password.', ''
    if b'PRIVATE KEY-----' not in head:
        return 'The key file has no private key in PEM.', ''
    try:
        end = read_end(cert)
    except (ssl.SSLError, ValueError, KeyError, OSError):
        return 'The certificate file has no client certificate in PEM.', ''
    days = (end - datetime.datetime.now(datetime.timezone.utc)).days
    if days < 0:
        return f'The client certificate ended on {end:%Y-%m-%d}.', ''
    if days < WARN_DAYS:
        return '', f'The client certificate ends in {days} days, on {end:%Y-%m-%d}.'
    return '', ''


def session_cert(cert, key):
    """
    what requests gets as cert - None if there is none or it can not be used
    """
    cert, key = str(cert or '').strip(), str(key or '').strip()
    if not cert or check(cert, key)[0]:
        return None
    return cert, key
