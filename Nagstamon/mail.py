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
Changes of alerts by e-mail, by SMTP with TLS or by Microsoft Graph - the user chooses in the settings

- only the allowed recipients get them; one e-mail for a group of changes, never extended
- SMTP: STARTTLS or TLS from the start, never in plain text; user and password in the keyring
- Graph: an app registered in Entra ID with the application permission Mail.Send, client secret in the keyring,
  sending as the given mailbox; 202 means accepted by Graph
- texts of alerts are masked like in the other channels; the password never appears in an error

No GUI imports here.
"""

from email.message import EmailMessage
from email.utils import formatdate, make_msgid
import json
import re
import smtplib
import socket
import ssl
import threading
import time
from urllib.parse import quote

import requests

from Nagstamon.deliveries import DeliveryError
from Nagstamon.log_sanitizer import sanitize

TIMEOUT = 20
MAX_EVENTS = 50
ADDRESS = re.compile(r'[^@\s,;<>"]+@[^@\s,;<>"]+\.[^@\s,;<>"]+')
SECURITY = ('starttls', 'tls')


def parse_recipients(text):
    found = []
    for part in re.split(r'[,;]', str(text or '')):
        part = part.strip()
        if ADDRESS.fullmatch(part) and part.lower() not in (known.lower() for known in found):
            found.append(part)
    return found


def compose(entries):
    """
    (subject, text)
    """
    events = [entry['payload'] for entry in entries]
    first = events[0]
    target = first['host'] + (f' / {first["service"]}' if first.get('service') else '')
    subject = f'Nagstamon: {first.get("status", "")} {target}' + (f' and {len(events) - 1} more' if len(events) > 1
                                                                  else '')
    if len(events) > 1:
        subject += f' ({len(events)} changes)'
    lines = []
    for event in events:
        target = event['host'] + (f' / {event["service"]}' if event.get('service') else '')
        lines += [f'{event.get("status", "")} {target}',
                  f'  {event.get("event", "")}, {event.get("priority", "")}, {event.get("monitor", "")}, '
                  f'{str(event.get("time", ""))[:19].replace("T", " ")}',
                  f'  {sanitize(str(event.get("text") or ""))[:500]}', '']
    return subject[:200], '\n'.join(lines + ['Sent by Nagstamon.'])


class SmtpMail:
    def __init__(self, host, port, security, sender, user, password):
        if security not in SECURITY:
            raise ValueError('E-mail is only sent with TLS.')
        self.host, self.port, self.security = host, int(port), security
        self.sender, self.user, self.password = sender, user, password

    def deliver(self, recipients, subject, text):
        message = EmailMessage()
        message['From'], message['To'], message['Subject'] = self.sender, ', '.join(recipients), subject
        message['Date'], message['Message-ID'] = formatdate(localtime=True), make_msgid(domain='nagstamon')
        message.set_content(text)
        context = ssl.create_default_context()
        try:
            if self.security == 'tls':
                connection = smtplib.SMTP_SSL(self.host, self.port, timeout=TIMEOUT, context=context)
            else:
                connection = smtplib.SMTP(self.host, self.port, timeout=TIMEOUT)
            with connection:
                if self.security == 'starttls':
                    connection.starttls(context=context)
                if self.user:
                    connection.login(self.user, self.password)
                connection.send_message(message)
        except smtplib.SMTPAuthenticationError:
            raise DeliveryError('The mail server refused the login', permanent=True) from None
        except smtplib.SMTPRecipientsRefused:
            raise DeliveryError('The mail server refused the recipients', permanent=True) from None
        except smtplib.SMTPResponseException as error:
            raise DeliveryError(f'The mail server answered {error.smtp_code}',
                                permanent=500 <= error.smtp_code < 600) from None
        except (smtplib.SMTPException, ssl.SSLError, socket.timeout, OSError) as error:
            raise DeliveryError(f'Not reachable: {type(error).__name__}') from None


def post_form(url, headers, data):
    try:
        with requests.Session() as session:
            session.trust_env = False
            if isinstance(data, dict):
                response = session.post(url, data=data, headers=headers, timeout=TIMEOUT, allow_redirects=False)
            else:
                response = session.post(url, data=data, headers={**headers, 'Content-Type': 'application/json'},
                                        timeout=TIMEOUT, allow_redirects=False)
            try:
                answer = response.json()
            except ValueError:
                answer = {}
            return response.status_code, answer if isinstance(answer, dict) else {}
    except requests.exceptions.Timeout:
        raise DeliveryError('No answer in time') from None
    except (requests.exceptions.RequestException, OSError, ValueError) as error:
        raise DeliveryError(f'Not reachable: {type(error).__name__}') from None


class GraphMail:
    def __init__(self, tenant, client, secret, mailbox, post=None):
        self.tenant, self.client, self.secret, self.mailbox = tenant, client, secret, mailbox
        self.post = post or post_form
        self.token, self.until = '', 0
        self.lock = threading.Lock()

    def get_token(self):
        with self.lock:
            if self.token and time.monotonic() < self.until:
                return self.token
            url = f'https://login.microsoftonline.com/{quote(self.tenant, safe="")}/oauth2/v2.0/token'
            status, answer = self.post(url, {}, {'client_id': self.client, 'client_secret': self.secret,
                                                 'scope': 'https://graph.microsoft.com/.default',
                                                 'grant_type': 'client_credentials'})
            if status != 200 or not answer.get('access_token'):
                raise DeliveryError(f'Entra ID refused the app: {str(answer.get("error", status))[:80]}',
                                    permanent=400 <= status < 500)
            self.token = answer['access_token']
            self.until = time.monotonic() + max(60, int(answer.get('expires_in', 3600)) - 300)
            return self.token

    def deliver(self, recipients, subject, text):
        body = {'message': {'subject': subject, 'body': {'contentType': 'Text', 'content': text},
                            'toRecipients': [{'emailAddress': {'address': address}} for address in recipients]},
                'saveToSentItems': False}
        status, answer = self.post(f'https://graph.microsoft.com/v1.0/users/{quote(self.mailbox, safe="")}/sendMail',
                                   {'Authorization': f'Bearer {self.get_token()}'}, json.dumps(body))
        if status == 401:
            with self.lock:
                self.token = ''
        if status != 202:
            error = str((answer.get('error') or {}).get('code', '') or status)[:80]
            raise DeliveryError(f'Graph answered {error}', permanent=400 <= status < 500 and status not in (401, 429))


class MailSender:
    edits, single = False, True

    def __init__(self, transport, recipients):
        self.transport, self.recipients = transport, list(recipients)

    @staticmethod
    def fit(entries, previous):
        return min(len(entries), MAX_EVENTS)

    def send(self, target, entries, previous):
        if not self.recipients:
            raise DeliveryError('No allowed recipient', permanent=True)
        self.transport.deliver(self.recipients, *compose(entries))
        return None


def get_transport(conf):
    if conf.mail_method == 'graph':
        return GraphMail(conf.mail_graph_tenant, conf.mail_graph_client, conf.mail_graph_secret, conf.mail_from)
    return SmtpMail(conf.mail_smtp_host, conf.mail_smtp_port or 587, conf.mail_smtp_security or 'starttls',
                    conf.mail_from, conf.mail_smtp_user, conf.mail_smtp_password)


def is_set_up(conf):
    if not parse_recipients(conf.mail_recipients) or not ADDRESS.fullmatch(str(conf.mail_from or '')):
        return False
    if conf.mail_method == 'graph':
        return all(str(value).strip() for value in (conf.mail_graph_tenant, conf.mail_graph_client,
                                                    conf.mail_graph_secret))
    return bool(str(conf.mail_smtp_host).strip())


def send_test(conf):
    if not is_set_up(conf):
        return 'Sender, at least one recipient and the server or the app are needed.'
    try:
        test = {'event': 'test', 'monitor': 'Nagstamon', 'host': 'Test message', 'status': 'OK',
                'text': 'Nagstamon can send e-mails.'}
        MailSender(get_transport(conf), parse_recipients(conf.mail_recipients)).send(
            'mail', [{'id': 'test', 'payload': test}], None)
    except (DeliveryError, ValueError) as error:
        return str(error)
    return None
