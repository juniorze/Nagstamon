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

from collections import OrderedDict
import copy
import datetime
import json
from pathlib import Path
import platform
import random
import socket
import sys
import threading
from time import monotonic
import traceback
import urllib.parse
from typing import Optional
from urllib.request import getproxies

from bs4 import BeautifulSoup
import requests
from urllib3.exceptions import LocationParseError
from urllib3.util import parse_url

from Nagstamon import cmdb, ticket_sync
from Nagstamon.client_cert import session_cert
from Nagstamon.auto_tickets import get_auto_tickets
from Nagstamon.alert_evidence import find_origins
from Nagstamon.catalog import load as load_catalog
from Nagstamon.alert_marks import get_marks, is_worse
from Nagstamon.alert_occurrences import NON_ALERT_STATES, record_alert_occurrences
from Nagstamon import flapping
from Nagstamon.automation import get_engine as get_automation_engine
from Nagstamon.automatic_downtime import AutomaticDowntime
from Nagstamon.cookies import (cookie_data_to_jar,
                               load_cookies)

from Nagstamon.history import GAP_SECONDS, get_history
from Nagstamon.incidents import get_incidents
from Nagstamon import notifier
from Nagstamon.status_files import update_status_files
from Nagstamon.http_session import (MonitorSession,
                                    polling,
                                    RetryLater)

# check ECP authentication support availability
try:
    from requests_ecp import HTTPECPAuth
    ECP_AVAILABLE = True
except ImportError:
    ECP_AVAILABLE = False


from Nagstamon.helpers import (attempt_is_filtered_out_by_re,
                               criticality_is_filtered_out_by_re,
                               duration_is_filtered_out_by_re,
                               attempt_is_filtered_out_by_re,
                               groups_is_filtered_out_by_re,
                               host_is_filtered_out_by_re,
                               not_empty,
                               service_is_filtered_out_by_re,
                               status_information_is_filtered_out_by_re,
                               STATES,
                               USER_AGENT,
                               webbrowser_open)
from Nagstamon.log_sanitizer import print_exc, sanitize
from Nagstamon.numeric_filters import attempt_is_hidden, duration_is_hidden
from Nagstamon.objects import (GenericService,
                               GenericHost,
                               Result)

from Nagstamon.config import (AppInfo,
                              conf,
                              debug_queue,
                              OS,
                              OS_MACOS,
                              RESOURCES)

# from Nagstamon.qui.qt import (QObject,
#                               Signal)


# flag to keep track of Kerberos availability
KERBEROS_AVAILABLE = False
if OS == OS_MACOS:
    # requests_gssapi is newer but not available everywhere
    try:
        # extra imports needed to get it compiled on macOS
        import numbers
        import gssapi.raw.cython_converters
        from requests_gssapi import HTTPSPNEGOAuth as HTTPSKerberos
        KERBEROS_AVAILABLE = True
    except ImportError as error:
        print(error)
else:
    # requests_gssapi is newer but not available everywhere
    try:
        # requests_gssapi needs installation of KfW - Kerberos for Windows
        # requests_kerberoes doesn't
        from requests_kerberos import HTTPKerberosAuth as HTTPSKerberos
        KERBEROS_AVAILABLE = True
    except ImportError as error:
        print(error)

# disable annoying SubjectAltNameWarning warnings
try:
    from requests.packages.urllib3.exceptions import SubjectAltNameWarning
    requests.packages.urllib3.disable_warnings(SubjectAltNameWarning)
except ImportError:
    # older requests version might not have the packages submodule
    # for example the one in Ubuntu 14.04
    pass

# avoid flooding logs with InsecureRequestWarnings for connections with 'no_auth' set
# interestingly this is not available in requests.packages.urllib3.exceptions
try:
    import urllib3
    urllib3.disable_warnings()
except ImportError:
    pass


# add possibility for bearer auth to requests
# longest time in seconds between two polls of a failing monitor, unless the configured interval is longer
MAX_BACKOFF = 300
# seconds until the login is tried again with the known password - often enough to recover without the user,
# rarely enough not to lock an account because of a wrong password
LOGIN_RETRY = 900

# everything which tells about the last valid status, has to be changed completely or not at all
STATUS_ATTRIBUTES = ('nagitems_filtered', 'nagitems_filtered_list', 'hosts', 'all_ok', 'last_success', 'down',
                     'unreachable', 'unknown', 'critical', 'warning', 'information', 'average', 'high', 'disaster',
                     'worst_status_diff', 'worst_status_last', 'worst_status_current', 'events_current',
                     'events_history', 'events_notification')

# beginnings of the error messages which tell that a certificate could not be validated
TLS_ERRORS = ('requests.exceptions.SSLError:',
              'OSError: Could not find a suitable TLS CA certificate bundle')


# answer of Nagios since 4.5.12 to a command without its cookie
CSRF_REFUSAL = 'Invalid or missing CSRF cookie'
PASSIVE_ONLY = 'recheck is not possible for passive checks'


class BearerAuth(requests.auth.AuthBase):
    def __init__(self, token):
        self.token = token
    def __call__(self, r):
        r.headers["Authorization"] = "Bearer " + self.token
        return r


class GenericServer:
    """
    Abstract server which serves as template for all other types
    Default values are for Nagios servers
    """

    TYPE = 'Generic'

    # dictionary to translate status bitmaps on webinterface into status flags
    # this are defaults from Nagios
    # 'disabled.gif' is in Nagios for hosts the same as 'passiveonly.gif' for services
    STATUS_MAPPING = {'ack.gif': 'acknowledged',
                      'passiveonly.gif': 'passiveonly',
                      'disabled.gif': 'passiveonly',
                      'ndisabled.gif': 'notifications_disabled',
                      'downtime.gif': 'scheduled_downtime',
                      'flapping.gif': 'flapping'}

    # False if the monitor knows no attempts, the ones shown are made up then
    HAS_ATTEMPTS = True

    # True if the connector is able to read the comments of hosts and services
    HAS_COMMENTS = False

    # Entries for monitor default actions in context menu
    MENU_ACTIONS = ['Monitor', 'Recheck', 'Acknowledge', 'Submit check result', 'Downtime']

    # Arguments available for submitting check results
    SUBMIT_CHECK_RESULT_ARGS = ['check_output', 'performance_data']

    # URLs for browser shortlinks/buttons on popup window
    BROWSER_URLS = {'monitor': '$MONITOR$',
                    'hosts': '$MONITOR-CGI$/status.cgi?hostgroup=all&style=hostdetail&hoststatustypes=12',
                    'services': '$MONITOR-CGI$/status.cgi?host=all&servicestatustypes=253',
                    'history': '$MONITOR-CGI$/history.cgi?host=all'}

    # needed to check return code of monitor server in case of false authentication
    STATUS_CODES_NO_AUTH = [401, 403]
    # what is wrong with the login if the monitor tells it, made for the user
    login_problem = ''

    # default parser for BeautifulSoup - the rediscovered lxml causes trouble for Centreon so there should be choice
    # see https://github.com/HenriWahl/Nagstamon/issues/431
    PARSER = 'lxml'

    def __init__(self, **kwds):
        # add all keywords to object, every mode searchs inside for its favorite arguments/keywords
        for k in kwds:
            self.__dict__[k] = kwds[k]

        self.enabled = False
        self.type = ''
        self.monitor_url = ''
        self.monitor_cgi_url = ''
        self.username = ''
        self.password = ''
        self.use_proxy = False
        self.use_proxy_from_os = False
        self.proxy_address = ''
        self.proxy_username = ''
        self.proxy_password = ''
        self.encoding = 'utf-8'
        self.hosts = dict()
        self.automatic_downtime = AutomaticDowntime()
        self.new_hosts = dict()
        self.isChecking = False
        self.CheckingForNewVersion = False
        # store current, last and difference of worst state for notification
        self.worst_status_diff = self.worst_status_current = self.worst_status_last = 'UP'
        # comments of the last collection, None if there are none
        self.comments = None
        self.comments_failed = False
        self.nagitems_filtered_list = list()
        self.nagitems_filtered = {'services': {'DISASTER': [], 'CRITICAL': [], 'HIGH': [],
            'AVERAGE': [], 'WARNING': [], 'INFORMATION': [], 'UNKNOWN': []},
            'hosts': {'DOWN': [], 'UNREACHABLE': [], 'UNKNOWN': []}}
        # number of filtered items
        # the complete ones of the last collection, None before the first one
        self.published_items = None
        self.nagitems_filtered_count = 0
        self.down = 0
        self.unreachable = 0
        self.unknown = 0
        self.critical = 0
        self.warning = 0
        # zabbix support
        self.information = 0
        self.average = 0
        self.high = 0
        self.disaster = 0

        self.all_ok = True
        self.status = ''
        self.status_description = ''
        self.status_code = 0
        self.has_error = False
        # what is known about the last attempts to get the status, see source_state
        self.last_success = None
        self.last_failed = False
        self.authentication_failed = False
        self.glitch_ignored = False
        self.timeout = 30
        # failed polls in a row and the seconds to wait because of them, see schedule_poll()
        self.failed_polls = 0
        self.poll_wait = 0
        # when the monitor wants to be asked again and when the login may be tried again
        self.retry_at = None
        self.login_retry_at = None
        # an edited monitor may still be asked by its old worker
        self.poll_lock = threading.Lock()
        # for the watchdog and the heartbeat: monotonic start of the running poll, wall time of the last one
        self.poll_started = None
        self.last_attempt = None

        # The events_* are recycled from GUI.py
        # history of events to track status changes for notifications
        # events that came in
        self.events_current = {}
        # events that had been already displayed in popwin and need no extra mark
        self.events_history = {}
        # events to be given to custom notification, maybe to desktop notification too
        self.events_notification = {}

        # needed for looping server thread
        self.poll_requested = self.poll_began = 0
        self.thread_counter = 0
        # needed for RecheckAll - save start_time once for not having to get it for every recheck
        self.start_time = None

        # Requests-based connections
        self.session = None

        # flag which decides if authentication has to be renewed
        self.refresh_authentication = False
        # flag which tells GUI if there is an TLS problem
        self.tls_error = False

        # counter for login attempts - have to be treatened differently by every monitoring server type
        self.login_count = 0

        # to handle Icinga versions this information is necessary, might be of future use for others too
        self.version = ''

        # macOS pyinstaller onefile conglomerate tends to lose cacert.pem due to macOS temp folder cleaning
        self.cacert_path = self.cacert_content = False
        if OS == OS_MACOS:
            # trying to find root path when run by pyinstaller onefile, must be something like
            # /var/folders/7w/hfvrg7v92x3gjt95cqh974240000gn/T/_MEIQ3l3u3
            root_path = Path(RESOURCES).parent.parent
            if root_path.joinpath('certifi').is_dir() and root_path.joinpath('certifi', 'cacert.pem').is_file():
                # store path of cacert...
                self.cacert_path = root_path.joinpath('certifi', 'cacert.pem')
                # ...and its content
                with open(self.cacert_path, mode='rb') as file:
                    self.cacert_content = file.read()

        # Special FX
        # Centreon
        self.use_autologin = False
        self.autologin_key = ''
        # Icinga
        self.use_display_name_host = False
        self.use_display_name_service = False
        # Checkmk Multisite
        self.force_authuser = False

        # OP5 api filters
        self.host_filter = 'state !=0'
        self.service_filter = 'state !=0 or host.state != 0'

        # Opsview hashtag filter
        self.hashtag_filter = ''

        # Opsview can_change_only option
        self.can_change_only = False

        # Sensu/Uchiwa/??? Datacenter/Site config
        self.monitor_site = 'Site 1'

        # Zabbix
        self.use_description_name_service = None

        # IcingaDBWebNotifications
        self.notification_filter = None
        self.notification_lookback = None

        # IcingaDBWeb custom filter
        self.custom_filter = ''

        # Thruk
        self.disabled_backends = None

        # Browser login
        #self.bridge_to_qt = BridgeToQt()

        pass

    def init_config(self):
        """
        set URLs for CGI - they are static and there is no need to set them with every cycle
        """
        # create filters like described in
        # http://www.nagios-wiki.de/nagios/tips/host-_und_serviceproperties_fuer_status.cgi?s=servicestatustypes
        #
        # the following variables are not necessary anymore as with 'new' filtering
        #
        # hoststatus
        # hoststatustypes = 12
        # servicestatus
        # servicestatustypes = 253
        # serviceprops & hostprops both have the same values for the same states so I
        # group them together
        # hostserviceprops = 0

        # services (unknown, warning or critical?) as dictionary, sorted by hard and soft state type
        self.cgiurl_services = {
            'hard': self.monitor_cgi_url + '/status.cgi?host=all&servicestatustypes=253&serviceprops=262144&limit=0',
            'soft': self.monitor_cgi_url + '/status.cgi?host=all&servicestatustypes=253&serviceprops=524288&limit=0'}
        # hosts (up or down or unreachable)
        self.cgiurl_hosts = {
            'hard': self.monitor_cgi_url + '/status.cgi?hostgroup=all&style=hostdetail&hoststatustypes=12&hostprops=262144&limit=0',
            'soft': self.monitor_cgi_url + '/status.cgi?hostgroup=all&style=hostdetail&hoststatustypes=12&hostprops=524288&limit=0'}

    def init_http(self):
        """
        initialize HTTP connection
        should return a valid session if none exists yet
        when reauthentication is needed the session should be removed
        """
        if self.authentication != 'web':
            if self.refresh_authentication:
                self.session = None
                return False
            elif self.session is None:
                self.session = self.create_session()
                return True
        elif not self.session:
            self.session = self.create_session()
            return True

    def create_session(self):
        """
        reusable session creation
        partly not constantly working Basic Authorization requires extra Authorization headers,
        different between various server types
        """
        session = MonitorSession(self)
        session.headers['User-Agent'] = USER_AGENT

        # support for different authentication types
        if self.authentication == 'basic':
            # basic authentication
            # not encoding as 'utf-8' causes trouble with special characters
            # https://github.com/HenriWahl/Nagstamon/issues/1126
            # https://github.com/psf/requests/issues/4564#issuecomment-670771785
            session.auth = (self.username.encode('utf-8'), self.password.encode('utf-8'))
        elif self.authentication == 'digest':
            session.auth = requests.auth.HTTPDigestAuth(self.username, self.password)
        elif self.authentication == 'ecp' and ECP_AVAILABLE:
            session.auth = HTTPECPAuth(self.idp_ecp_endpoint, username=self.username, password=self.password)
        elif self.authentication == 'kerberos' and KERBEROS_AVAILABLE:
            session.auth = HTTPSKerberos()
        elif self.authentication == 'bearer':
            session.auth = BearerAuth(self.password)
        elif self.authentication == 'web':
            session.auth = None
            cookies = load_cookies()
            session.cookies = cookie_data_to_jar(self.name, cookies)

        session.verify = self.tls_verify()
        # B-079 only a certificate which can be used, else the monitor tells why it refuses
        session.cert = session_cert(getattr(self, 'client_cert_file', ''), getattr(self, 'client_key_file', ''))

        # add proxy information
        self.proxify(session)

        return session

    def tls_verify(self, public=False):
        """
        the one and only TLS policy, to be used as 'verify' of requests by every connection
        public sites are no monitors, so the exception made for a monitor is not valid for them
        """
        if self.ignore_cert and not public:
            return False
        # without file requests would silently skip the validation
        if self.custom_cert_use and self.custom_cert_ca_file.strip():
            return self.custom_cert_ca_file
        return True

    def proxify(self, session):
        """
        add proxy information to session or single request
        """
        # check if proxies have to be used
        if self.use_proxy is True:
            if self.use_proxy_from_os is True:
                # get proxies from system directly instead of via trust_env
                session.proxies = getproxies()
                # check for missing '/' to make proxies work
                for scheme, proxy_url in session.proxies.items():
                    if not proxy_url.endswith('/'):
                        session.proxies[scheme] = proxy_url + '/'
                pass
            else:
                # check if username and password are given and provide credentials if needed
                if self.proxy_username == self.proxy_password == '':
                    user_pass = ''
                else:
                    user_pass = '{0}:{1}'.format(self.proxy_username, self.proxy_password)

                # split and analyze proxy URL
                proxy_address_parts = self.proxy_address.split('//')
                scheme = proxy_address_parts[0]
                host_port = ''.join(proxy_address_parts[1:])

                # use only valid schemes
                if scheme.lower() in ('http:', 'https:', 'socks5:', 'socks5h:'):
                    # merge proxy URL
                    proxy_url = f'{scheme}//{user_pass}@{host_port}/'
                    # fill session.proxies for both protocols
                    session.proxies = {'http': proxy_url, 'https': proxy_url}
        else:
            session.proxies = None
            session.trust_env = False

    def reset_http(self):
        """
        if authentication fails try to reset any HTTP session stuff - might be different for different monitors
        """
        if self.authentication != 'web':
            self.session = None

    def get_name(self):
        """
        return stringified name
        """
        return str(self.name)

    def get_username(self):
        """
        return stringified username
        """
        return str(self.username)

    def get_password(self):
        """
        return stringified password
        """
        return str(self.password)

    def get_server_version(self):
        """
        dummy function, at the moment only used by Icinga
        """
        pass

    def set_recheck(self, info_dict):
        return self._set_recheck(info_dict['host'], info_dict['service'])

    def action_confirmed(self, response):
        """
        tell if the monitor accepted a command - every type of monitor says that in its own way
        """
        return not response.error and 200 <= response.status_code < 300 and \
            'successfully submitted' in str(response.result)

    def action_refused(self, response):
        """
        reason why the monitor did not accept a command, empty if it did not give one
        """
        text = str(response.result)
        if 'not authorized' in text.lower():
            return 'not authorized'
        if CSRF_REFUSAL in text:
            return 'invalid or missing CSRF cookie'
        return 'command rejected' if 'errorMessage' in text else ''

    def csrf_form_id(self):
        """
        Nagios since 4.5.12 sets a cookie whose value has to be part of every command, older ones do not care
        """
        return next((cookie.value for cookie in getattr(self.session, 'cookies', None) or ()
                     if cookie.name == 'NagFormId'), None)

    def send_command(self, host, cgi_data):
        """
        commit a command, cgi_data is a dictionary or a list of pairs - their order is kept
        """
        url = self.monitor_cgi_url + '/cmd.cgi'

        def commit():
            data = OrderedDict(cgi_data)
            form_id = self.csrf_form_id()
            if form_id:
                data['nagFormId'] = form_id
            return self.fetch_url(url, giveback='raw', cgi_data=data)

        response = commit()
        if CSRF_REFUSAL in str(response.result if response else ''):
            # certainly not executed, so it may be sent again after any form brought the cookie
            self.fetch_url(url + '?' + urllib.parse.urlencode({'cmd_typ': '96', 'host': host}), giveback='raw')
            if self.csrf_form_id():
                response = commit()
        return response

    def _set_recheck(self, host, service):
        if service != '':
            # the alert may have recovered while its menu was open, the monitor still knows the service
            known = self.hosts.get(host)
            known = known.services.get(service) if known else None
            if known and known.is_passive_only():
                # Do not check passive only checks
                return Result(result='ERROR', error=PASSIVE_ONLY)
        try:
            # get start time from Nagios as HTML to use same timezone setting like the locally installed Nagios
            result = self.fetch_url(
                self.monitor_cgi_url + '/cmd.cgi?' + urllib.parse.urlencode({'cmd_typ': '96', 'host': host}))
            start_time_element = result.result.find(attrs={'name': 'start_time'})
            if start_time_element is None:
                # element missing usually means the user lacks permission to schedule rechecks
                return Result(result='Recheck not permitted: missing start_time element (insufficient role permissions?)',
                              error='the monitor offers no recheck, maybe the user is not permitted to')
            self.start_time = dict(start_time_element.attrs)['value']
            # decision about host or service - they have different URLs
            if service == '':
                # host
                cmd_typ = '96'
            else:
                # service @ host
                cmd_typ = '7'
            # ignore empty service in case of rechecking a host
            cgi_data = [('cmd_typ', cmd_typ),
                        ('cmd_mod', '2'),
                        ('host', host),
                        ('service', service),
                        ('start_time', self.start_time),
                        ('force_check', 'on'),
                        ('btnSubmit', 'Commit')]
            # execute POST request
            return self.send_command(host, cgi_data)
        except Exception:
            # only the form was asked for until here
            print_exc(file=sys.stdout)
            return Result(result='ERROR', error='recheck form of the monitor is not available')

    def set_acknowledge(self, info_dict):
        """
        different monitors might have different implementations of _set_acknowledge
        """
        if info_dict['acknowledge_all_services'] is True:
            all_services = info_dict['all_services']
        else:
            all_services = []
        return self._set_acknowledge(info_dict['host'],
                              info_dict['service'],
                              info_dict['author'],
                              info_dict['comment'],
                              info_dict['sticky'],
                              info_dict['notify'],
                              info_dict['persistent'],
                              all_services)


    def _set_acknowledge(self, host, service, author, comment, sticky, notify, persistent, all_services=None):
        """
        send acknowledge to monitor server - might be different on every monitor type
        """

        # the following flags apply to hosts and services
        #
        # according to sf.net bug #3304098 (https://sourceforge.net/tracker/?func=detail&atid=1101370&aid=3304098&group_id=236865)
        # the send_notification-flag must not exist if it is set to 'off', otherwise
        # the Nagios core interpretes it as set, regardless its real value
        #
        # for whatever silly reason Icinga depends on the correct order of submitted form items...
        # see sf.net bug 3428844
        #
        # Thanks to Icinga ORDER OF ARGUMENTS IS IMPORTANT HERE!
        #
        cgi_data = OrderedDict()
        if service == '':
            cgi_data['cmd_typ'] = '33'
        else:
            cgi_data['cmd_typ'] = '34'
        cgi_data['cmd_mod'] = '2'
        cgi_data['host'] = host
        if service != '':
            cgi_data['service'] = service
        cgi_data['com_author'] = author
        cgi_data['com_data'] = comment
        cgi_data['btnSubmit'] = 'Commit'
        if notify is True:
            cgi_data['send_notification'] = 'on'
        if persistent is True:
            cgi_data['persistent'] = 'on'
        if sticky is True:
            cgi_data['sticky_ack'] = 'on'

        responses = [self.send_command(host, cgi_data)]

        # acknowledge all services on a host
        if all_services:
            for s in all_services:
                cgi_data['cmd_typ'] = '34'
                cgi_data['service'] = s
                responses.append(self.send_command(host, cgi_data))
        # one which was not accepted must not get lost between the others
        return next((response for response in responses if response is None or not self.action_confirmed(response)),
                    responses[0])

    def set_downtime(self, info_dict):
        """
        different monitors might have different implementations of _set_downtime
        """
        return self._set_downtime(info_dict['host'],
                                  info_dict['service'],
                                  info_dict['author'],
                                  info_dict['comment'],
                                  info_dict['fixed'],
                                  info_dict['start_time'],
                                  info_dict['end_time'],
                                  info_dict['hours'],
                                  info_dict['minutes'])

    def _set_downtime(self, host, service, author, comment, fixed, start_time, end_time, hours, minutes):
        """
        finally send downtime command to monitor server
        """
        # for some reason Icinga is very fastidiuos about the order of CGI arguments, so please
        # here we go... it took DAYS :-(
        cgi_data = OrderedDict()
        if service == '':
            cgi_data['cmd_typ'] = '55'
        else:
            cgi_data['cmd_typ'] = '56'
        cgi_data['cmd_mod'] = '2'
        cgi_data['trigger'] = '0'
        cgi_data['host'] = host
        if service != '':
            cgi_data['service'] = service
        cgi_data['com_author'] = author
        cgi_data['com_data'] = comment
        # Nagios parses this form field as a number; Python's True would be flexible downtime.
        cgi_data['fixed'] = int(fixed)
        cgi_data['start_time'] = start_time
        cgi_data['end_time'] = end_time
        cgi_data['hours'] = hours
        cgi_data['minutes'] = minutes
        cgi_data['btnSubmit'] = 'Commit'

        # running remote cgi command
        return self.send_command(host, cgi_data)

    def set_submit_check_result(self, info_dict):
        """
        start specific submission part
        """
        return self._set_submit_check_result(info_dict['host'],
                                             info_dict['service'],
                                             info_dict['state'],
                                             info_dict['comment'],
                                             info_dict['check_output'],
                                             info_dict['performance_data'])

    def _set_submit_check_result(self, host, service, state, comment, check_output, performance_data):
        """
        worker for submitting check result
        """
        # decision about host or service - they have different URLs
        if service == '':
            # host
            cgi_data = [('cmd_typ', '87'), ('cmd_mod', '2'), ('host', host),
                        ('plugin_state', {'up': '0', 'down': '1', 'unreachable': '2'}[state]),
                        ('plugin_output', check_output),
                        ('performance_data', performance_data), ('btnSubmit', 'Commit')]
            return self.send_command(host, cgi_data)

        if service != '':
            # service @ host
            cgi_data = [('cmd_typ', '30'), ('cmd_mod', '2'), ('host', host), ('service', service),
                        ('plugin_state', {'ok': '0', 'warning': '1', 'critical': '2', 'unknown': '3'}[state]),
                        ('plugin_output', check_output),
                        ('performance_data', performance_data), ('btnSubmit', 'Commit')]
            # running remote cgi command
            return self.send_command(host, cgi_data)

    def get_start_end(self, host):
        """
        for GUI to get actual downtime start and end from server - they may vary so it's better to get
        directly from web interface
        """

        try:
            result = self.fetch_url(
                self.monitor_cgi_url + '/cmd.cgi?' + urllib.parse.urlencode({'cmd_typ': '55', 'host': host}))
            start_time = dict(result.result.find(attrs={'name': 'start_time'}).attrs)['value']
            end_time = dict(result.result.find(attrs={'name': 'end_time'}).attrs)['value']
            # give values back as tuple
            return start_time, end_time
        except Exception:
            self.error(sys.exc_info())
            return 'n/a', 'n/a'

    def open_monitor(self, host, service=''):
        """
        open monitor from tablewidget context menu
        """
        # only type is important so do not care of service '' in case of host monitor
        if service == '':
            typ = 1
        else:
            typ = 2
        if conf.debug_mode:
            self.debug(server=self.get_name(), host=host, service=service,
                       debug='Open host/service monitor web page ' + self.monitor_cgi_url + '/extinfo.cgi?' + urllib.parse.urlencode(
                           {'type': typ, 'host': host, 'service': service}))
        webbrowser_open(self.monitor_cgi_url + '/extinfo.cgi?' + urllib.parse.urlencode(
            {'type': typ, 'host': host, 'service': service}))

    def open_monitor_webpage(self):
        """
        open monitor from systray/toparea context menu
        """

        if conf.debug_mode:
            self.debug(server=self.get_name(),
                       debug='Open monitor web page ' + self.monitor_cgi_url)
        webbrowser_open(self.monitor_url)

    def _get_status(self):
        """
        Get status from Nagios Server
        """
        # create Nagios items dictionary with to lists for services and hosts
        # every list will contain a dictionary for every failed service/host
        # this dictionary is only temporarily
        nagitems = {'services': [], 'hosts': []}

        # new_hosts dictionary
        self.new_hosts = dict()

        # hosts - mostly the down ones
        # unfortunately the hosts status page has a different structure so
        # hosts must be analyzed separately
        try:
            for status_type in 'hard', 'soft':
                result = self.fetch_url(self.cgiurl_hosts[status_type])
                htobj, error, status_code = result.result, result.error, result.status_code

                # check if any error occured
                errors_occured = self.check_for_error(htobj, error, status_code)
                # if there are errors return them
                if errors_occured is not None:
                    return errors_occured

                # put a copy of a part of htobj into table to be able to delete htobj
                # too mnuch copy.deepcopy()s here give recursion crashs
                table = htobj('table', {'class': 'status'})[0]

                # access table rows
                # some Icinga versions have a <tbody> tag in cgi output HTML which
                # omits the <tr> tags being found
                if len(table('tbody')) == 0:
                    trs = table('tr', recursive=False)
                else:
                    tbody = table('tbody')[0]
                    trs = tbody('tr', recursive=False)

                # do some cleanup
                del result, error

                # kick out table heads
                trs.pop(0)

                # dummy tds to be deleteable
                tds = []

                for tr in trs:
                    try:
                        # ignore empty <tr> rows
                        if len(tr('td', recursive=False)) > 1:
                            n = dict()
                            # get tds in one tr
                            tds = tr('td', recursive=False)
                            # host
                            try:
                                n['host'] = str(tds[0].table.tr.td.table.tr.td.a.text)
                            except Exception:
                                n['host'] = str(nagitems[len(nagitems) - 1]['host'])
                            # status
                            n['status'] = str(tds[1].text)
                            # last_check
                            n['last_check'] = str(tds[2].text)
                            # duration
                            n['duration'] = str(tds[3].text)
                            # division between Nagios and Icinga in real life... where
                            # Nagios has only 5 columns there are 7 in Icinga 1.3...
                            # ... and 6 in Icinga 1.2 :-)
                            if len(tds) < 7:
                                # the old Nagios table
                                # status_information
                                if len(tds[4](text=not_empty)) == 0:
                                    n['status_information'] = ''
                                else:
                                    n['status_information'] = str(tds[4].text).replace('\n', ' ').replace('\t', ' ').strip()
                                # attempts are not shown in case of hosts so it defaults to 'n/a'
                                n['attempt'] = 'n/a'
                            else:
                                # attempts are shown for hosts
                                # to fix http://sourceforge.net/tracker/?func=detail&atid=1101370&aid=3280961&group_id=236865 .attempt needs
                                # to be stripped
                                n['attempt'] = str(tds[4].text).strip()
                                # status_information
                                if len(tds[5](text=not_empty)) == 0:
                                    n['status_information'] = ''
                                else:
                                    n['status_information'] = str(tds[5].text).replace('\n', ' ').replace('\t', ' ').strip()
                            # status flags
                            n['passiveonly'] = False
                            n['notifications_disabled'] = False
                            n['flapping'] = False
                            n['acknowledged'] = False
                            n['scheduled_downtime'] = False

                            # map status icons to status flags
                            icons = tds[0].findAll('img')
                            for i in icons:
                                icon = i['src'].split('/')[-1]
                                if icon in self.STATUS_MAPPING:
                                    n[self.STATUS_MAPPING[icon]] = True
                            # cleaning
                            del icons

                            # add dictionary full of information about this host item to nagitems
                            nagitems['hosts'].append(n)
                            # after collection data in nagitems create objects from its informations
                            # host objects contain service objects
                            if n['host'] not in self.new_hosts:
                                new_host = n['host']
                                self.new_hosts[new_host] = GenericHost()
                                self.new_hosts[new_host].name = n['host']
                                self.new_hosts[new_host].server = self.name
                                self.new_hosts[new_host].status = n['status']
                                self.new_hosts[new_host].last_check = n['last_check']
                                self.new_hosts[new_host].duration = n['duration']
                                self.new_hosts[new_host].attempt = n['attempt']
                                # ##self.new_hosts[new_host].status_information = n['status_information'].encode('utf-8')
                                self.new_hosts[new_host].status_information = n['status_information']
                                self.new_hosts[new_host].passiveonly = n['passiveonly']
                                self.new_hosts[new_host].notifications_disabled = n['notifications_disabled']
                                self.new_hosts[new_host].flapping = n['flapping']
                                self.new_hosts[new_host].acknowledged = n['acknowledged']
                                self.new_hosts[new_host].scheduled_downtime = n['scheduled_downtime']
                                self.new_hosts[new_host].status_type = status_type
                            del tds, n
                    except Exception:
                        self.error(sys.exc_info())

                # do some cleanup
                htobj.decompose()
                del htobj, trs, table

        except Exception:
            # set checking flag back to False
            self.isChecking = False
            result, error = self.error(sys.exc_info())
            return Result(result=result, error=error)

        # services
        try:
            for status_type in 'hard', 'soft':
                result = self.fetch_url(self.cgiurl_services[status_type])
                htobj, error, status_code = result.result, result.error, result.status_code

                # check if any error occured
                errors_occured = self.check_for_error(htobj, error, status_code)
                # if there are errors return them
                if errors_occured is not None:
                    return errors_occured

                # too much copy.deepcopy()s here give recursion crashs
                table = htobj('table', {'class': 'status'})[0]

                # some Icinga versions have a <tbody> tag in cgi output HTML which
                # omits the <tr> tags being found
                if len(table('tbody')) == 0:
                    trs = table('tr', recursive=False)
                else:
                    tbody = table('tbody')[0]
                    trs = tbody('tr', recursive=False)

                del result, error

                # kick out table heads
                trs.pop(0)

                # dummy tds to be deleteable
                tds = []

                for tr in trs:
                    try:
                        # ignore empty <tr> rows - there are a lot of them - a Nagios bug?
                        tds = tr('td', recursive=False)
                        if len(tds) > 1:
                            n = dict()
                            # host
                            # the resulting table of Nagios status.cgi table omits the
                            # hostname of a failing service if there are more than one
                            # so if the hostname is empty the nagios status item should get
                            # its hostname from the previuos item - one reason to keep 'nagitems'
                            try:
                                n['host'] = str(tds[0](text=not_empty)[0])
                            except Exception:
                                n['host'] = str(nagitems['services'][len(nagitems['services']) - 1]['host'])
                            # service
                            n['service'] = str(tds[1](text=not_empty)[0])
                            # status
                            n['status'] = str(tds[2](text=not_empty)[0])
                            # last_check
                            n['last_check'] = str(tds[3](text=not_empty)[0])
                            # duration
                            n['duration'] = str(tds[4](text=not_empty)[0])
                            # attempt
                            # to fix http://sourceforge.net/tracker/?func=detail&atid=1101370&aid=3280961&group_id=236865 .attempt needs
                            # to be stripped
                            n['attempt'] = str(tds[5](text=not_empty)[0]).strip()
                            # status_information
                            if len(tds[6](text=not_empty)) == 0:
                                n['status_information'] = ''
                            else:
                                n['status_information'] = str(tds[6].text).replace('\n', ' ').replace('\t', ' ').strip()
                            # status flags
                            n['passiveonly'] = False
                            n['notifications_disabled'] = False
                            n['flapping'] = False
                            n['acknowledged'] = False
                            n['scheduled_downtime'] = False

                            # map status icons to status flags
                            icons = tds[1].findAll('img')
                            for i in icons:
                                icon = i['src'].split('/')[-1]
                                if icon in self.STATUS_MAPPING:
                                    n[self.STATUS_MAPPING[icon]] = True
                            # cleaning
                            del icons

                            # add dictionary full of information about this service item to nagitems - only if service
                            nagitems['services'].append(n)
                            # after collection data in nagitems create objects of its informations
                            # host objects contain service objects
                            if n['host'] not in self.new_hosts:
                                self.new_hosts[n['host']] = GenericHost()
                                self.new_hosts[n['host']].name = n['host']
                                self.new_hosts[n['host']].status = 'UP'
                                # trying to fix https://sourceforge.net/tracker/index.php?func=detail&aid=3299790&group_id=236865&atid=1101370
                                # if host is not down but in downtime or any other flag this should be evaluated too
                                # map status icons to status flags
                                icons = tds[0].findAll('img')
                                for i in icons:
                                    icon = i['src'].split('/')[-1]
                                    if icon in self.STATUS_MAPPING:
                                        self.new_hosts[n['host']].__dict__[self.STATUS_MAPPING[icon]] = True

                            # if a service does not exist create its object
                            if n['service'] not in self.new_hosts[n['host']].services:
                                new_service = n['service']
                                self.new_hosts[n['host']].services[new_service] = GenericService()
                                self.new_hosts[n['host']].services[new_service].host = n['host']
                                self.new_hosts[n['host']].services[new_service].name = n['service']
                                self.new_hosts[n['host']].services[new_service].server = self.name
                                self.new_hosts[n['host']].services[new_service].status = n['status']
                                self.new_hosts[n['host']].services[new_service].last_check = n['last_check']
                                self.new_hosts[n['host']].services[new_service].duration = n['duration']
                                self.new_hosts[n['host']].services[new_service].attempt = n['attempt']
                                self.new_hosts[n['host']].services[new_service].status_information = n['status_information']
                                self.new_hosts[n['host']].services[new_service].passiveonly = n['passiveonly']
                                self.new_hosts[n['host']].services[new_service].notifications_disabled = n[
                                    'notifications_disabled']
                                self.new_hosts[n['host']].services[new_service].flapping = n['flapping']
                                self.new_hosts[n['host']].services[new_service].acknowledged = n['acknowledged']
                                self.new_hosts[n['host']].services[new_service].scheduled_downtime = n['scheduled_downtime']
                                self.new_hosts[n['host']].services[new_service].status_type = status_type
                            del tds, n
                    except Exception:
                        self.error(sys.exc_info())

                # do some cleanup
                htobj.decompose()
                del htobj, trs, table

        except Exception:
            # set checking flag back to False
            self.isChecking = False
            result, error = self.error(sys.exc_info())
            return Result(result=result, error=error)

        # some cleanup
        del(nagitems)

        # dummy return in case all is OK
        return Result()

    @property
    def source_state(self):
        """
        tell how far the status of this monitor can be trusted - says nothing about the state of hosts and services
        """
        if self.last_failed:
            if self.authentication_failed:
                return 'AUTH ERROR'
            return 'STALE' if self.last_success else 'ERROR'
        return 'OK' if self.last_success else 'UNKNOWN'

    def get_last_success_text(self):
        """
        time of last valid status, with date if it was not today
        """
        if self.last_success is None:
            return ''
        return self.last_success.strftime('%X' if self.last_success.date() == datetime.date.today() else '%x %X')

    @staticmethod
    def collection_failed(status):
        return status.result == 'ERROR' or status.error != '' or status.status_code >= 400

    def is_authentication_error(self, status):
        error = status.error.lower()
        return 'http error 401' in error or 'http error 403' in error or \
            'bad session id' in error or 'login failed' in error or \
            status.status_code in self.STATUS_CODES_NO_AUTH

    def set_retry_after(self, seconds):
        """
        the monitor is overloaded and told how long it wants to be left alone
        """
        if seconds > 0:
            self.retry_at = monotonic() + seconds

    def get_retry_after(self):
        """
        seconds the monitor still wants to be left alone
        """
        return max(self.retry_at - monotonic(), 0) if self.retry_at is not None else 0

    def check_retry_after(self):
        seconds = self.get_retry_after()
        if seconds:
            raise RetryLater(f'The monitor is overloaded and asks to wait {round(seconds)} seconds')

    def schedule_poll(self):
        """
        start to wait for the next poll - the longer the monitor fails the less often it is asked
        a part of the time is random to avoid all clients coming back at the same moment
        """
        interval = conf.update_interval_seconds
        self.poll_wait = interval
        if self.failed_polls > 1:
            wait = min(interval * 2 ** min(self.failed_polls - 1, 10), MAX_BACKOFF)
            self.poll_wait = max(interval, wait * random.uniform(0.8, 1))
        self.thread_counter = 0
        if self.poll_requested > self.poll_began:
            # somebody asked while the last one was already running, so it might not know the latest
            self.request_poll()

    def request_poll(self):
        """
        the user does not want to wait - only a monitor which asked for it has to be waited for
        """
        self.poll_requested = monotonic()
        self.poll_wait = 0
        self.thread_counter = conf.update_interval_seconds

    def poll_due(self):
        return self.thread_counter >= max(self.poll_wait, conf.update_interval_seconds) and not self.get_retry_after()

    def collect_status(self):
        """
        ask the monitor - whatever goes wrong comes back as an error and never as an empty status
        """
        # nothing of an earlier failed attempt should be left
        self.new_hosts = dict()
        try:
            # initialize HTTP first
            self.init_http()
            # get all trouble hosts/services from server specific _get_status()
            status = self._get_status()
        except Exception:
            result, error = self.error(sys.exc_info())
            return Result(result=result, error=error)
        if status is None:
            return Result(result='ERROR', error='No status received from monitor')
        return status

    def keep_last_status(self):
        """
        nothing new to tell, so neither a problem nor a recovery should be announced again
        """
        self.new_hosts = dict()
        self.worst_status_diff = 'UP'
        self.worst_status_last = self.worst_status_current
        self.isChecking = False

    def keep_failure(self, status):
        """
        the last valid status stays as it is, because nobody knows what has changed meanwhile
        """
        self.last_failed = True
        self.failed_polls += 1
        self.authentication_failed = self.is_authentication_error(status)
        self.status = 'ERROR'
        self.status_description = status.error or f'HTTP status code {status.status_code}'
        self.status_code = status.status_code
        self.tls_error = self.status_description.startswith(TLS_ERRORS)
        # a monitor which is broken or not reachable does not need another password
        if self.tls_error or not self.authentication_failed and \
           (self.status_code in (-1, 429) or self.status_code >= 500):
            self.refresh_authentication = False
        self.keep_last_status()
        self.update_files()
        # B-144 the time of doubt never counts as OK
        try:
            get_auto_tickets(conf.configdir).observe(self.name, {}, conf, False)
        except Exception:
            pass
        return Result(result=self.status,
                      error=self.status_description,
                      status_code=self.status_code)

    def get_status(self, output=None, stopped=None):
        """
        get nagios status information from cgiurl and give it back
        as dictionary
        output parameter is needed in case authentication failed so that popwin might ask for credentials
        stopped() tells if nobody needs the status any more
        """
        started = monotonic()
        self.poll_began = started
        self.poll_started, self.last_attempt = started, datetime.datetime.now()
        try:
            with self.poll_lock:
                result = self.poll_status(output, stopped)
        finally:
            self.poll_started = None
        if self.source_state == 'OK' and self.last_success and self.last_success >= self.last_attempt:
            # what became of commands whose answer got lost
            try:
                from Nagstamon.agent_api import reconcile
                reconcile(self, started)
            except Exception:
                self.error(sys.exc_info())
        return result

    def poll_status(self, output=None, stopped=None):

        # set checking flag to be sure only one thread cares about this server
        self.isChecking = True

        # check if server is enabled, if not, do not get any status
        if self.enabled is False:
            self.worst_status_diff = 'UP'
            self.isChecking = False
            return Result()

        # the last login with the known password failed, maybe it was not because of the password
        if self.refresh_authentication and self.login_retry_at is not None and monotonic() >= self.login_retry_at:
            self.reset_http()
            self.refresh_authentication = False

        with polling(stopped):
            status = self.collect_status()

        # ask for password if authorization failed
        if self.collection_failed(status) and not (stopped and stopped()) and \
           ('HTTP Error 500' in status.error or self.is_authentication_error(status)) and \
           self.name in conf.servers and conf.servers[self.name].enabled is True:
            # needed to get valid credentials
            if not self.refresh_authentication:
                self.login_retry_at = monotonic() + LOGIN_RETRY
            self.refresh_authentication = True
            # clean existent authentication
            self.reset_http()
            with polling(stopped):
                status = self.collect_status()

        # nobody waits for the result, which may be broken by stopping
        if stopped and stopped():
            self.keep_last_status()
            return Result()

        # some monitor server seem to have a problem with too short intervals
        # and sometimes send a bad status line which would result in a misleading
        # ERROR display - it seems safe to ignore these errors
        # see https://github.com/HenriWahl/Nagstamon/issues/207
        # Update: Another strange error to ignore is ConnectionResetError
        # see https://github.com/HenriWahl/Nagstamon/issues/295
        # ...but only once, a monitor which does not stop doing so is not available
        if ('BadStatusLine' in status.error or 'ConnectionResetError' in status.error) and \
           self.source_state == 'OK' and not self.glitch_ignored:
            self.glitch_ignored = True
            self.keep_last_status()
            return Result()

        if self.collection_failed(status):
            return self.keep_failure(status)

        # copies, because some of these are changed in place
        last_valid = {name: copy.copy(getattr(self, name)) for name in STATUS_ATTRIBUTES}
        try:
            result = self.process_status(status)
            self.published_items = self.nagitems_filtered
            from Nagstamon import monitor_inventory, monitor_relations
            monitor_relations.refresh(self, conf)
            monitor_inventory.refresh(self, conf)
            return result
        except Exception:
            result, error = self.error(sys.exc_info())
            self.__dict__.update(last_valid)
            return self.keep_failure(Result(result=result, error=error))

    def comment_key(self, item):
        """
        what comments are sorted by in the result of _get_comments()
        """
        return item.get_host_name(), '' if item.is_host() else item.get_service_name()

    def _get_comments(self, items):
        """
        dictionary with lists of comments of at least these hosts and services, newest first - any exception means
        that they are not available
        """
        raise NotImplementedError

    def collect_comments(self):
        """
        get the comments of all displayed hosts and services - says nothing about the status of the monitor
        """
        if not self.HAS_COMMENTS:
            return
        try:
            self.comments = self._get_comments([item for category in self.nagitems_filtered.values()
                                                for state in category.values() for item in state])
            self.comments_failed = False
        except Exception:
            self.error(sys.exc_info())
            self.comments, self.comments_failed = None, True

    def get_comments(self, host, service=''):
        """
        all comments of one host or service by the names shown in the table, None if they are not available
        """
        if not self.HAS_COMMENTS:
            return None
        items = []
        for item in list(self.hosts.values()):
            if item.get_host_name() == host:
                items.extend([item] if service == '' else
                             [entry for entry in item.services.values() if entry.get_service_name() == service])
        try:
            comments = self._get_comments(items)
            return [comment for key in dict.fromkeys(self.comment_key(item) for item in items)
                    for comment in comments.get(key, ())]
        except Exception:
            self.error(sys.exc_info())
            return None

    def is_hidden_by_numbers(self, item):
        """
        compare duration and attempt of a host or service with the limits of the user
        """
        return duration_is_hidden(item.duration, conf) or \
            self.HAS_ATTEMPTS and attempt_is_hidden(item.attempt, conf)

    def is_snoozed(self, item):
        """
        the user does not want to see this alert for a while
        """
        return get_marks(conf.configdir).is_snoozed(self.name, item.get_host_name(),
                                                    '' if item.is_host() else item.get_service_name(), item.status)

    triage_hidden = 0

    def is_triaged_out(self, item):
        """
        a triage rule hides it - only asked for what would be shown, so the hidden ones can be counted
        """
        if not item.visible:
            return False
        from Nagstamon import triage
        rule = triage.suppresses(conf, 'display', self.name, item.get_host_name(),
                                 '' if item.is_host() else item.get_service_name(), item.status,
                                 getattr(item, 'groups', ''), getattr(item, 'duration', ''))
        if rule:
            self.triage_hidden += 1
        return bool(rule)

    def update_marks(self):
        """
        end the snoozes of alerts which are over or got worse
        """
        alerts = {}
        for host in self.new_hosts.values():
            for item in [host] + list(host.services.values()):
                if item.status in NON_ALERT_STATES:
                    continue
                key = item.get_host_name(), '' if item.is_host() else item.get_service_name()
                # the worst one counts if several have the same name
                if key not in alerts or is_worse(item.status, alerts[key]):
                    alerts[key] = item.status
        get_marks(conf.configdir).update(self.name, alerts)

    def update_files(self):
        """
        tell other programs what the collection brought, if the user wants it
        """
        try:
            update_status_files(self, conf)
        except Exception:
            self.error(sys.exc_info())

    def update_history(self):
        """
        tell the local history what was collected, returns the alerts with a changed message
        """
        history = get_history(conf.configdir)
        if conf.history_enabled is not True:
            history.pause()
            return []
        history.days, history.megabytes = conf.history_days, conf.history_megabytes
        # nobody is missed as long as it is just the next collection
        history.gap = max(GAP_SECONDS, 2.5 * int(conf.update_interval_seconds))
        catalog = load_catalog(conf.configdir)
        return history.observe(self.name, self.new_hosts,
                               explain=lambda *alert: find_origins(*alert, conf, catalog))

    def get_events_to_renew(self, revised):
        """
        hashes of displayed alerts whose changed message is worth a notification, which gets prepared
        """
        renewed = []
        if revised and conf.notify_message_change is True:
            revised = set(revised)
            for category in self.nagitems_filtered.values():
                for items in category.values():
                    for item in items:
                        if (str(item.site), item.get_host_name(),
                                '' if item.is_host() else item.get_service_name()) in revised:
                            renewed.append(item.get_hash())
                            if item.status in STATES and \
                                    STATES.index(item.status) > STATES.index(self.worst_status_diff):
                                self.worst_status_diff = item.status
        return renewed

    def process_status(self, status):
        """
        filter and count what has been collected
        """
        self.status = status.result
        self.status_description = ''
        self.status_code = status.status_code
        self.last_success = datetime.datetime.now()
        self.last_failed = self.authentication_failed = self.glitch_ignored = self.tls_error = False
        self.failed_polls = 0
        self.retry_at = self.login_retry_at = None
        # no new authentication needed
        self.refresh_authentication = False

        # this part has been before in GUI.RefreshDisplay() - wrong place, here it needs to be reset
        self.nagitems_filtered = {'services': {'DISASTER': [], 'CRITICAL': [], 'HIGH': [],
            'AVERAGE': [], 'WARNING': [], 'INFORMATION': [], 'UNKNOWN': []},
            'hosts': {'DOWN': [], 'UNREACHABLE': [], 'UNKNOWN': []}}

        # initialize counts for various service/hosts states
        # count them with every miserable host/service respective to their meaning
        self.down = 0
        self.unreachable = 0
        self.unknown = 0
        self.critical = 0
        self.warning = 0
        # zabbix support
        self.information = 0
        self.average = 0
        self.high = 0
        self.disaster = 0
        # hidden by triage rules, told in the dashboard
        self.triage_hidden = 0

        for host in self.new_hosts.values():
            # Don't enter the loop if we don't have a problem. Jump down to your problem services
            if not host.status == 'UP':
                # add hostname for sorting
                host.host = host.name
                # Some generic filters
                if host.acknowledged is True and conf.filter_acknowledged_hosts_services is True:
                    if conf.debug_mode:
                        self.debug(server=self.get_name(), debug='Filter: ACKNOWLEDGED ' + str(host.name))
                    host.visible = False

                if host.notifications_disabled is True and\
                        conf.filter_hosts_services_disabled_notifications is True:
                    if conf.debug_mode:
                        self.debug(server=self.get_name(), debug='Filter: NOTIFICATIONS ' + str(host.name))
                    host.visible = False

                if host.passiveonly is True and conf.filter_hosts_services_disabled_checks is True:
                    if conf.debug_mode:
                        self.debug(server=self.get_name(), debug='Filter: PASSIVEONLY ' + str(host.name))
                    host.visible = False

                if host.scheduled_downtime is True and conf.filter_hosts_services_maintenance is True:
                    if conf.debug_mode:
                        self.debug(server=self.get_name(), debug='Filter: DOWNTIME ' + str(host.name))
                    host.visible = False

                if host.flapping is True and conf.filter_all_flapping_hosts is True:
                    if conf.debug_mode:
                        self.debug(server=self.get_name(), debug='Filter: FLAPPING HOST ' + str(host.name))
                    host.visible = False

                # Checkmk and OP5 do not show the status_type so their host.status_type will be empty
                if host.status_type != '':
                    if conf.filter_hosts_in_soft_state is True and host.status_type == 'soft':
                        if conf.debug_mode:
                            self.debug(server=self.get_name(), debug='Filter: SOFT STATE ' + str(host.name))
                        host.visible = False

                if host_is_filtered_out_by_re(host.name, conf) is True:
                    if conf.debug_mode:
                        self.debug(server=self.get_name(), debug='Filter: REGEXP ' + str(host.name))
                    host.visible = False

                if status_information_is_filtered_out_by_re(host.status_information, conf) is True:
                    if conf.debug_mode:
                        self.debug(server=self.get_name(), debug='Filter: REGEXP ' + str(host.name))
                    host.visible = False

                if self.is_hidden_by_numbers(host):
                    if conf.debug_mode:
                        self.debug(server=self.get_name(), debug='Filter: DURATION OR ATTEMPT ' + str(host.name))
                    host.visible = False

                if self.is_snoozed(host):
                    if conf.debug_mode:
                        self.debug(server=self.get_name(), debug='Filter: SNOOZED ' + str(host.name))
                    host.visible = False

                if self.is_triaged_out(host):
                    if conf.debug_mode:
                        self.debug(server=self.get_name(), debug='Filter: TRIAGE ' + str(host.name))
                    host.visible = False

                # The Criticality filter can be used only with centreon objects. Other objects don't have the criticality attribute.
                if self.type == 'Centreon':
                    if criticality_is_filtered_out_by_re(host.criticality, conf):
                        if conf.debug_mode:
                            self.debug(server=self.get_name(), debug='Filter: REGEXP Criticality ' + str(host.name))
                        host.visible = False

                # Finegrain for the specific state
                if host.status == 'DOWN':
                    if conf.filter_all_down_hosts is True:
                        if conf.debug_mode:
                            self.debug(server=self.get_name(), debug='Filter: DOWN ' + str(host.name))
                        host.visible = False

                    if host.visible:
                        self.nagitems_filtered['hosts']['DOWN'].append(host)
                        self.down += 1

                if host.status == 'UNREACHABLE':
                    if conf.filter_all_unreachable_hosts is True:
                        if conf.debug_mode:
                            self.debug(server=self.get_name(), debug='Filter: UNREACHABLE ' + str(host.name))
                        host.visible = False

                    if host.visible:
                        self.nagitems_filtered['hosts']['UNREACHABLE'].append(host)
                        self.unreachable += 1

                if host.status == 'UNKNOWN':
                    if conf.filter_all_unknown_hosts is True:
                        if conf.debug_mode:
                            self.debug(server=self.get_name(), debug='Filter: UNKNOWN ' + str(host.name))
                        host.visible = False

                    if host.visible:
                        self.nagitems_filtered['hosts']['UNKNOWN'].append(host)
                        self.unknown += 1

                # Add host flags for status icons in treeview
                if host.acknowledged:
                    host.host_flags += 'A'
                if host.scheduled_downtime:
                    host.host_flags += 'D'
                if host.flapping:
                    host.host_flags += 'F'
                if host.passiveonly:
                    host.host_flags += 'P'

            for service in host.services.values():
                # add service name for sorting
                service.service = service.get_service_name()
                # Some generic filtering
                if service.acknowledged is True and conf.filter_acknowledged_hosts_services is True:
                    if conf.debug_mode:
                        self.debug(server=self.get_name(),
                                   debug='Filter: ACKNOWLEDGED ' + str(host.name) + ';' + str(service.name))
                    service.visible = False

                if service.notifications_disabled is True and\
                        conf.filter_hosts_services_disabled_notifications is True:
                    if conf.debug_mode:
                        self.debug(server=self.get_name(),
                                   debug='Filter: NOTIFICATIONS ' + str(host.name) + ';' + str(service.name))

                    service.visible = False

                if service.passiveonly is True and conf.filter_hosts_services_disabled_checks is True:
                    if conf.debug_mode:
                        self.debug(server=self.get_name(),
                                   debug='Filter: PASSIVEONLY ' + str(host.name) + ';' + str(service.name))
                    service.visible = False

                # an automatic downtime for a warning should not hide that it got worse
                service.escalated = self.automatic_downtime.is_escalation(self, conf, host.name, service)

                if service.scheduled_downtime is True and conf.filter_hosts_services_maintenance is True and \
                        not service.escalated:
                    if conf.debug_mode:
                        self.debug(server=self.get_name(),
                                   debug='Filter: DOWNTIME ' + str(host.name) + ';' + str(service.name))
                    service.visible = False

                if service.flapping is True and conf.filter_all_flapping_services is True:
                    if conf.debug_mode:
                        self.debug(server=self.get_name(),
                                   debug='Filter: FLAPPING SERVICE ' + str(host.name) + ';' + str(service.name))
                    service.visible = False

                if host.scheduled_downtime is True and conf.filter_services_on_hosts_in_maintenance is True:
                    if conf.debug_mode:
                        self.debug(server=self.get_name(),
                                   debug='Filter: Service on host in DOWNTIME ' + str(host.name) + ';' + str(
                                       service.name))
                    service.visible = False

                if host.acknowledged is True and conf.filter_services_on_acknowledged_hosts is True:
                    if conf.debug_mode:
                        self.debug(server=self.get_name(),
                                   debug='Filter: Service on acknowledged host' + str(host.name) + ';' + str(
                                       service.name))
                    service.visible = False

                if host.status == 'DOWN' and conf.filter_services_on_down_hosts is True:
                    if conf.debug_mode:
                        self.debug(server=self.get_name(),
                                   debug='Filter: Service on host in DOWN ' + str(host.name) + ';' + str(service.name))
                    service.visible = False

                if host.status == 'UNREACHABLE' and conf.filter_services_on_unreachable_hosts is True:
                    if conf.debug_mode:
                        self.debug(server=self.get_name(),
                                   debug='Filter: Service on host in UNREACHABLE ' + str(host.name) + ';' + str(
                                       service.name))
                    service.visible = False

                if conf.filter_all_unreachable_services is True and service.unreachable is True:
                    if conf.debug_mode:
                        self.debug(server=self.get_name(), debug='Filter: UNREACHABLE ' + str(host.name) + ';' + str(
                                       service.name))
                    service.visible = False

                # Checkmk and OP5 do not show the status_type so their host.status_type will be empty
                if service.status_type != '':
                    if conf.filter_services_in_soft_state is True and service.status_type == 'soft':
                        if conf.debug_mode:
                            self.debug(server=self.get_name(),
                                       debug='Filter: SOFT STATE ' + str(host.name) + ';' + str(service.name))
                        service.visible = False
                # fix for https://github.com/HenriWahl/Nagstamon/issues/654
                elif not self.TYPE.startswith("Zabbix"):
                    if len(service.attempt) < 3:
                        service.visible = True
                    elif len(service.attempt) == 3:
                        # fixing a bug introduced in 038fa34 for zabbix service name in attempt
                        if service.attempt.find("/") == -1:
                            service.visible = True
                        else:
                            # the old, actually wrong, behaviour
                            real_attempt, max_attempt = service.attempt.split('/')
                            if real_attempt != max_attempt and conf.filter_services_in_soft_state is True:
                                if conf.debug_mode:
                                    self.debug(server=self.get_name(),
                                               debug='Filter: SOFT STATE ' + str(host.name) + ';' + str(service.name))
                                service.visible = False

                if host_is_filtered_out_by_re(host.name, conf) is True:
                    if conf.debug_mode:
                        self.debug(server=self.get_name(),
                                   debug='Filter: REGEXP ' + str(host.name) + ';' + str(service.name))
                    service.visible = False

                if service_is_filtered_out_by_re(service.get_name(), conf) is True:
                    if conf.debug_mode:
                        self.debug(server=self.get_name(),
                                   debug='Filter: REGEXP ' + str(host.name) + ';' + str(service.name))
                    service.visible = False

                if status_information_is_filtered_out_by_re(service.status_information, conf) is True:
                    if conf.debug_mode:
                        self.debug(server=self.get_name(),
                                   debug='Filter: REGEXP ' + str(host.name) + ';' + str(service.name))
                    service.visible = False

                if duration_is_filtered_out_by_re(service.duration, conf) is True:
                    if conf.debug_mode:
                        self.debug(server=self.get_name(),
                                   debug='Filter: REGEXP ' + str(host.name) + ';' + str(service.name))
                    service.visible = False

                if attempt_is_filtered_out_by_re(service.attempt, conf) is True:
                    if conf.debug_mode:
                        self.debug(server=self.get_name(),
                                   debug='Filter: REGEXP ' + str(host.name) + ';' + str(service.name))
                    service.visible = False

                if groups_is_filtered_out_by_re(service.groups, conf) is True:
                    if conf.debug_mode:
                        self.debug(server=self.get_name(),
                                   debug='Filter: REGEXP ' + str(host.name) + ';' + str(service.name))
                    service.visible = False

                if self.is_hidden_by_numbers(service):
                    if conf.debug_mode:
                        self.debug(server=self.get_name(),
                                   debug='Filter: DURATION OR ATTEMPT ' + str(host.name) + ';' + str(service.name))
                    service.visible = False

                if self.is_snoozed(service):
                    if conf.debug_mode:
                        self.debug(server=self.get_name(),
                                   debug='Filter: SNOOZED ' + str(host.name) + ';' + str(service.name))
                    service.visible = False

                if self.is_triaged_out(service):
                    if conf.debug_mode:
                        self.debug(server=self.get_name(),
                                   debug='Filter: TRIAGE ' + str(host.name) + ';' + str(service.name))
                    service.visible = False

                # The Criticality filter can be used only with centreon objects. Other objects don't have the criticality attribute.
                if self.type == 'Centreon':
                    if criticality_is_filtered_out_by_re(service.criticality, conf):
                        if conf.debug_mode:
                            self.debug(server=self.get_name(), debug='Filter: REGEXP Criticality %s;%s %s' % (
                                (str(host.name), str(service.name), str(service.criticality))))
                        service.visible = False

                # Finegrain for the specific state
                if service.visible:
                    if service.status == 'DISASTER':
                        if conf.filter_all_disaster_services is True:
                            if conf.debug_mode:
                                self.debug(server=self.get_name(),
                                           debug='Filter: DISASTER ' + str(host.name) + ';' + str(service.name))
                            service.visible = False
                        else:
                            self.nagitems_filtered['services']['DISASTER'].append(service)
                            self.disaster += 1

                    if service.status == 'CRITICAL':
                        if conf.filter_all_critical_services is True:
                            if conf.debug_mode:
                                self.debug(server=self.get_name(),
                                           debug='Filter: CRITICAL ' + str(host.name) + ';' + str(service.name))
                            service.visible = False
                        else:
                            self.nagitems_filtered['services']['CRITICAL'].append(service)
                            self.critical += 1

                    if service.status == 'HIGH':
                        if conf.filter_all_high_services is True:
                            if conf.debug_mode:
                                self.debug(server=self.get_name(),
                                           debug='Filter: HIGH ' + str(host.name) + ';' + str(service.name))
                            service.visible = False
                        else:
                            self.nagitems_filtered['services']['HIGH'].append(service)
                            self.high += 1

                    if service.status == 'AVERAGE':
                        if conf.filter_all_average_services is True:
                            if conf.debug_mode:
                                self.debug(server=self.get_name(),
                                           debug='Filter: AVERAGE ' + str(host.name) + ';' + str(service.name))
                            service.visible = False
                        else:
                            self.nagitems_filtered['services']['AVERAGE'].append(service)
                            self.average += 1

                    if service.status == 'WARNING':
                        if conf.filter_all_warning_services is True:
                            if conf.debug_mode:
                                self.debug(server=self.get_name(),
                                           debug='Filter: WARNING ' + str(host.name) + ';' + str(service.name))
                            service.visible = False
                        else:
                            self.nagitems_filtered['services']['WARNING'].append(service)
                            self.warning += 1

                    if service.status == 'INFORMATION':
                        if conf.filter_all_information_services is True:
                            if conf.debug_mode:
                                self.debug(server=self.get_name(),
                                           debug='Filter: INFORMATION ' + str(host.name) + ';' + str(service.name))
                            service.visible = False
                        else:
                            self.nagitems_filtered['services']['INFORMATION'].append(service)
                            self.information += 1

                    if service.status == 'UNKNOWN':
                        if conf.filter_all_unknown_services is True:
                            if conf.debug_mode:
                                self.debug(server=self.get_name(),
                                           debug='Filter: UNKNOWN ' + str(host.name) + ';' + str(service.name))
                            service.visible = False
                        else:
                            self.nagitems_filtered['services']['UNKNOWN'].append(service)
                            self.unknown += 1

                # Add service flags for status icons in treeview
                if service.acknowledged:
                    service.service_flags += 'A'
                if service.scheduled_downtime:
                    service.service_flags += 'D'
                if service.flapping:
                    service.service_flags += 'F'
                if service.passiveonly:
                    service.service_flags += 'P'

                # Add host of service flags for status icons in treeview
                if host.acknowledged:
                    service.host_flags += 'A'
                if host.scheduled_downtime:
                    service.host_flags += 'D'
                if host.flapping:
                    service.host_flags += 'F'
                if host.passiveonly:
                    service.host_flags += 'P'

        # find out if there has been some status change to notify user
        # compare sorted lists of filtered nagios items
        new_nagitems_filtered_list = []

        for i in self.nagitems_filtered['hosts'].values():
            for h in i:
                new_nagitems_filtered_list.append((h.name, h.status))
        for i in self.nagitems_filtered['services'].values():
            for s in i:
                new_nagitems_filtered_list.append((s.host, s.name, s.status))

        # sort for better comparison
        new_nagitems_filtered_list.sort()

        # in the following lines worst_status_diff only changes from UP to another value if there was some change in the
        # worst status - if it is the same as before it will just keep UP
        # if both lists are identical, there was no status change
        if (self.nagitems_filtered_list == new_nagitems_filtered_list):
            self.worst_status_diff = 'UP'
        else:
            # if the new list is shorter than the first and there are no different hosts
            # there one host/service must have been recovered, which is not worth a notification
            diff = []
            for i in new_nagitems_filtered_list:
                if i not in self.nagitems_filtered_list:
                    # collect differences
                    diff.append(i)
            if len(diff) == 0:
                self.worst_status_diff = 'UP'
            else:
                # if there are different hosts/services in the list of new hosts there must be a notification
                # get list of states for comparison
                diff_states = []
                for d in diff:
                    diff_states.append(d[-1])
                # temporary worst state index
                worst = 0
                for d in diff_states:
                    # only check the worst state if it is valid
                    if d in STATES:
                        if STATES.index(d) > worst:
                            worst = STATES.index(d)

                # final worst state is one of the predefined states
                self.worst_status_diff = STATES[worst]
                del diff_states

        # get the current worst state, needed at least for systraystatusicon
        self.worst_status_last = self.worst_status_current
        self.worst_status_current = 'UP'
        if self.down > 0:
            self.worst_status_current = 'DOWN'
        elif self.unreachable > 0:
            self.worst_status_current = 'UNREACHABLE'
        elif self.disaster > 0:
            self.worst_status_current = 'DISASTER'
        elif self.critical > 0:
            self.worst_status_current = 'CRITICAL'
        elif self.high > 0:
            self.worst_status_current = 'HIGH'
        elif self.average > 0:
            self.worst_status_current = 'AVERAGE'
        elif self.warning > 0:
            self.worst_status_current = 'WARNING'
        elif self.information > 0:
            self.worst_status_current = 'INFORMATION'
        elif self.unknown > 0:
            self.worst_status_current = 'UNKNOWN'

        # when everything is OK set this flag for GUI to evaluate
        if self.down == 0 and\
           self.unreachable == 0 and\
           self.disaster == 0 and\
           self.unknown == 0 and\
           self.critical == 0 and\
           self.high == 0 and\
           self.average == 0 and\
           self.warning == 0 and\
           self.information == 0:
            self.all_ok = True
        else:
            self.all_ok = False

        # copy of listed nagitems for next comparison
        self.nagitems_filtered_list = copy.deepcopy(new_nagitems_filtered_list)
        del new_nagitems_filtered_list

        try:
            record_alert_occurrences(conf.configdir, self.name, self.new_hosts, conf.alert_occurrence_hours)
        except Exception:
            self.error(sys.exc_info())

        try:
            self.update_marks()
        except Exception:
            self.error(sys.exc_info())

        try:
            flapping.update(self.name, self.new_hosts, conf)
        except Exception:
            self.error(sys.exc_info())

        renewed_events = []
        try:
            renewed_events = self.get_events_to_renew(self.update_history())
        except Exception:
            self.error(sys.exc_info())

        self.update_files()

        # B-092 reads the CMDB in a thread of its own when due, never waits for it
        try:
            cmdb.refresh(conf)
        except Exception:
            self.error(sys.exc_info())
        # B-074 linked tickets are read again now and then, also in a thread of its own
        try:
            ticket_sync.refresh(conf, datetime.datetime.now().timestamp())
        except Exception:
            self.error(sys.exc_info())

        # decides which notifications wait for their cause
        try:
            if conf.incidents_enabled is True:
                get_incidents(conf.configdir).observe(self.name, self.new_hosts, conf)
        except Exception:
            self.error(sys.exc_info())

        try:
            notifier.observe(self.name, self.new_hosts, conf)
        except Exception:
            self.error(sys.exc_info())

        # B-143 and B-144 only with a valid collection, opening runs in a thread of its own
        try:
            get_auto_tickets(conf.configdir).observe(self.name, self.new_hosts, conf, self.source_state == 'OK')
        except Exception:
            self.error(sys.exc_info())

        # put new informations into respective dictionaries
        self.hosts = copy.deepcopy(self.new_hosts)
        self.new_hosts.clear()

        # taken from GUI.RefreshDisplay() - get event history for notification
        # first clear current events
        self.events_current.clear()
        # get all nagitems
        for host in self.hosts.values():
            if not host.status == 'UP':
                # only if host is not filtered out add it to current events
                # the boolean is meaningless for current events
                if host.visible:
                    self.events_current[host.get_hash()] = True
            for service in host.services.values():
                # same for services of host
                if service.visible:
                    self.events_current[service.get_hash()] = True

        # check if some cached event still is relevant - kick it out if not
        for event in list(self.events_history.keys()):
            if event not in self.events_current.keys():
                self.events_history.pop(event)
                self.events_notification.pop(event)

        # forget events with a changed message if they are worth a notification
        for event in renewed_events:
            self.events_history.pop(event, None)
            self.events_notification.pop(event, None)

        # if some current event is not yet in event cache add it and mark it as fresh (=True)
        for event in list(self.events_current.keys()):
            if event not in self.events_history.keys() and conf.highlight_new_events:
                self.events_history[event] = True
                self.events_notification[event] = True

        # hand the fresh state over to the script automation engine - it only compares and
        # queues, the scripts run in its own threads, and it must never break polling
        try:
            get_automation_engine().process(self.name, self.hosts, self.poll_started)
        except Exception:
            self.error(sys.exc_info())

        try:
            self.automatic_downtime.process(self, conf)
        except Exception:
            self.error(sys.exc_info())

        # after all checks are done unset checking flag
        self.isChecking = False

        # return True if all worked well
        return Result()

    def is_own_url(self, url):
        """
        True if the login of this monitor may be sent there: same host and not unencrypted instead of encrypted,
        like redirects in http_session.py. Read by the same parser which makes the connection
        """
        try:
            target = parse_url(url)
            own = [parse_url(address) for address in (self.monitor_url, self.monitor_cgi_url) if address]
        except LocationParseError:
            return False
        return bool(target.host) and any(target.host == one.host and (target.scheme == 'https' or one.scheme != 'https')
                                         for one in own)

    def fetch_url(self, url, giveback='obj', cgi_data=None, no_auth=False, multipart=False, headers=None,
                  method=None, public=False):
        """
        get content of given url, cgi_data only used if present
        'obj' fetch_url() gives back a dict full of miserable hosts/services,
        'xml' giving back as objectified xml
        'raw' it gives back pure HTML - useful for finding out IP or new version
        'json' gives back JSON data
        existence of cgi_data forces urllib to use POST instead of GET requests
        method allows any other HTTP method, for example DELETE
        public has to be set for sites which are not the monitor, like the one for looking for updates
        NEW: gives back a list containing result and, if necessary, a more clear error description
        """

        # assume TLS is OK when connecting
        self.tls_error = False

        if self.authentication == 'web' and \
           not self.session:
           return Result(result='',
                         status_code=401)

        # run this method which checks itself if there is some action to take for initializing connection
        # if no_auth is true do not use Auth headers, used by check for new version
        try:
            try:
                # debug
                if conf.debug_mode is True:
                    # unpasswordify CGI data
                    self.debug(server=self.get_name(),
                               debug='fetch_url: ' + url + ' CGI Data: ' + str(sanitize(cgi_data)))

                if OS == OS_MACOS and self.cacert_path and not self.cacert_path.is_file():
                    # pyinstaller temp folder seems to be emptied completely after a while
                    # so the directories containing the resources have to be recreated too
                    self.cacert_path.parent.mkdir(exist_ok=True)
                    # write cached content of cacert.pem file back onto disk
                    with self.cacert_path.open(mode='wb') as file:
                        file.write(self.cacert_content)

                # in case we know the server's encoding use it
                # servers which hand over an already serialized body, like the JSON of the
                # Alertmanager silences, pass a string - iterating over that as if it was
                # a dict raised a TypeError on every request and disabled the encoding
                if self.encoding and isinstance(cgi_data, dict):
                    try:
                        for k in cgi_data:
                            cgi_data[k] = cgi_data[k].encode(self.encoding)
                    except:
                        # set to false to mark it as invalid
                        self.encoding = False

                # use session only for connections to monitor servers, other requests like looking for updates
                # should go out without credentials
                if no_auth is False and \
                   not self.refresh_authentication or \
                   no_auth is False and self.authentication == 'web':
                    # check if there is really a session
                    if not self.session:
                        self.reset_http()
                        self.init_http()
                    # most requests come without multipart/form-data
                    if multipart is False:
                        if method:
                            response = self.session.request(method, url, data=cgi_data, timeout=self.timeout,
                                                            headers=headers)
                        elif cgi_data is None:
                            response = self.session.get(url, timeout=self.timeout, headers=headers)
                        else:
                            response = self.session.post(url, data=cgi_data, timeout=self.timeout, headers=headers)
                    else:
                        # Checkmk and Opsview need multipart/form-data encoding
                        # http://stackoverflow.com/questions/23120974/python-requests-post-multipart-form-data-without-filename-in-http-request#23131823
                        form_data = dict()
                        for key in cgi_data:
                            form_data[key] = (None, cgi_data[key])
                        # get response with cgi_data encodes as files
                        response = self.session.post(url, files=form_data, timeout=self.timeout)
                else:
                    # send request without authentication data
                    temporary_session = MonitorSession(self, any_host=public)
                    temporary_session.headers['User-Agent'] = USER_AGENT
                    temporary_session.verify = self.tls_verify(public=public)

                    # add proxy information if necessary
                    self.proxify(temporary_session)

                    # most requests come without multipart/form-data
                    if not multipart:
                        if method:
                            response = temporary_session.request(method, url, data=cgi_data, timeout=self.timeout,
                                                                 headers=headers)
                        elif cgi_data is None:
                            response = temporary_session.get(url, timeout=self.timeout, headers=headers)
                        else:
                            response = temporary_session.post(url, data=cgi_data, timeout=self.timeout, headers=headers)
                    else:
                        # Checkmk and Opsview need multipart/form-data encoding
                        # http://stackoverflow.com/questions/23120974/python-requests-post-multipart-form-data-without-filename-in-http-request#23131823
                        form_data = dict()
                        for key in cgi_data:
                            form_data[key] = (None, cgi_data[key])
                        # get response with cgi_data encodes as files
                        response = temporary_session.post(url, files=form_data, timeout=self.timeout)

                    # cleanup
                    del temporary_session

            except:
                if conf.debug_mode:
                    self.error(sys.exc_info())
                result, error = self.error(sys.exc_info())
                if error.startswith(TLS_ERRORS):
                    self.tls_error = True
                else:
                    self.tls_error = False
                return Result(result=result, error=error, status_code=-1)

            # store encoding in case it is not the server side encoding
            if self.encoding != response.encoding:
                self.encoding = response.encoding

            # Microsoft Authentication required - Required since mslogin returns 200
            if self.authentication == 'web' and \
                response.status_code == 200 and \
                response.url.startswith('https://login.microsoftonline.com/'):
                response.status_code = 401

            # give back pure HTML or XML in case giveback is 'raw'
            if giveback == 'raw':
                # .text gives content in unicode
                return Result(result=response.text,
                              status_code=response.status_code)

            # objectified HTML
            if giveback == 'obj':
                yummysoup = BeautifulSoup(response.text, self.PARSER)
                return Result(result=yummysoup, status_code=response.status_code)

            # objectified generic XML, valid at least for Opsview and Centreon
            elif giveback == 'xml':
                xmlobj = BeautifulSoup(response.text, self.PARSER)
                return Result(result=xmlobj,
                              status_code=response.status_code)

            # give back JSON giveback is 'raw'
            if giveback == 'json':
                # .text gives content in unicode
                return Result(result=json.loads(response.text),
                              status_code=response.status_code)
        except:
            self.error(sys.exc_info())
            result, error = self.error(sys.exc_info())
            return Result(result=result, error=error, status_code=response.status_code)

        result, error = self.error(sys.exc_info())
        return Result(result=result, error=error, status_code=response.status_code)

    def get_host(self, host):
        """
        find out ip or hostname of given host to access hosts/devices which do not appear in DNS but
        have their ip saved in Nagios
        """

        # the fasted method is taking hostname as used in monitor
        if conf.connect_by_host is True or host == '':
            return Result(result=host)

        # initialize ip string
        ip = ''

        # glue nagios cgi url and hostinfo
        cgiurl_host = self.monitor_cgi_url + '/extinfo.cgi?type=1&host=' + host

        # get host info
        result = self.fetch_url(cgiurl_host, giveback='obj')
        htobj = result.result

        try:
            # take ip from html soup
            ip = htobj.findAll(name='div', attrs={'class': 'data'})[-1].text

            # workaround for URL-ified IP as described in SF bug 2967416
            # https://sourceforge.net/tracker/?func=detail&aid=2967416&group_id=236865&atid=1101370
            if '://' in ip:
                ip = ip.split('://')[1]

            # last-minute-workaround for https://github.com/HenriWahl/Nagstamon/issues/48
            if ',' in ip:
                ip = ip.split(',')[0]

            # print IP in debug mode
            if conf.debug_mode is True:
                self.debug(server=self.get_name(), host=host, debug='IP of %s:' % (host) + ' ' + ip)
            # when connection by DNS is not configured do it by IP
            if conf.connect_by_dns is True:
                # try to get DNS name for ip, if not available use ip
                try:
                    address = socket.gethostbyaddr(ip)[0]
                except socket.error:
                    address = ip
            else:
                address = ip
        except Exception:
            result, error = self.error(sys.exc_info())
            return Result(result=result, error=error)

        # do some cleanup
        del htobj

        # give back host or ip
        return Result(result=address)

    def get_items_generator(self):
        """
        Generator for plain listing of all filtered items, used in qui for tableview
        """

        # reset number of filtered items
        self.nagitems_filtered_count = 0

        for state in self.nagitems_filtered['hosts'].values():
            for host in state:
                # increase number of items for use in table
                self.nagitems_filtered_count += 1
                yield (host)

        for state in self.nagitems_filtered['services'].values():
            for service in state:
                # increase number of items for use in table
                self.nagitems_filtered_count += 1
                yield (service)

    def hook(self):
        """
        allows to add some extra actions for a monitor server to be executed in RefreshLoop
        inspired by Centreon and its seemingly Alzheimer disease regarding session ID/Cookie/whatever
        """
        pass

    def error(self, error):
        """
        Handle errors somehow - print them or later log them into not yet existing log file
        """
        if conf.debug_mode:
            debug = ''
            for line in traceback.format_exception(error[0], error[1], error[2], 5):
                debug += line
            self.debug(server=self.get_name(), debug=debug, head='ERROR')

        return ['ERROR', traceback.format_exception_only(error[0], error[1])[0]]

    def debug(self, server='', host='', service='', debug='', head='DEBUG'):
        """
        centralized debugging
        """

        # initialize items in line to be logged
        log_line = [head + ':', str(datetime.datetime.now())]
        if server != '':
            log_line.append(server)
        if host != '':
            log_line.append(host)
        if service != '':
            log_line.append(service)
        if debug != '':
            log_line.append(debug)

        # put debug info into debug queue
        debug_queue.append(' '.join(log_line))

    def get_events_history_count(self):
        """
            return number of unseen events - those which are set True as unseen
        """
        # the worker thread changes the history meanwhile
        return list(self.events_history.values()).count(True)

    @staticmethod
    def check_for_error(result, error, status_code) -> Optional[Result]:
        """
            check if any error occured - if so, return error
        """
        if error != '' or status_code > 400:
            return Result(result=copy.deepcopy(result),
                          error=copy.deepcopy(error),
                          status_code=copy.deepcopy(status_code))
        else:
            return None

    def get_worst_status_current(self):
        """
            hand over the current worst status for get_worst_status()
        """
        # get the current worst state, needed at least for systraystatusicon
        self.worst_status_current = 'UP'
        if self.down > 0:
            self.worst_status_current = 'DOWN'
        elif self.unreachable > 0:
            self.worst_status_current = 'UNREACHABLE'
        elif self.disaster > 0:
            self.worst_status_current = 'DISASTER'
        elif self.critical > 0:
            self.worst_status_current = 'CRITICAL'
        elif self.high > 0:
            self.worst_status_current = 'HIGH'
        elif self.average > 0:
            self.worst_status_current = 'AVERAGE'
        elif self.warning > 0:
            self.worst_status_current = 'WARNING'
        elif self.information > 0:
            self.worst_status_current = 'INFORMATION'
        elif self.unknown > 0:
            self.worst_status_current = 'UNKNOWN'

        return self.worst_status_current

    def get_worst_status_diff(self):
        """
            hand over the current worst status difference for qui
        """
        return self.worst_status_diff
