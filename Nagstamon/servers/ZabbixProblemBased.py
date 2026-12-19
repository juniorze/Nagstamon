# encoding: utf-8

import sys
import time
import traceback
import logging
import requests
from packaging import version

from Nagstamon.helpers import human_readable_duration_from_timestamp
from Nagstamon.comments import zabbix_comments
from Nagstamon.config import conf
from Nagstamon.http_session import MonitorSession
from Nagstamon.log_sanitizer import SanitizingFilter
from Nagstamon.objects import GenericHost, GenericService, Result
from Nagstamon.servers.Generic import BearerAuth, GenericServer, TLS_ERRORS
from Nagstamon.monitor_inventory import parse_zabbix as parse_inventory, parse_zabbix_list
from Nagstamon.monitor_relations import parse_zabbix
from Nagstamon.metric_series import read_zabbix
from Nagstamon.zabbix_api import (chunks, describe_error, find_token_problem, get_problems, HEADER_VERSION,
                                  is_older, read_tags, wanted_tags)

class ZabbixLightApi():

    logger = None
    server_name = "Zabbix"
    monitor_url = "http://127.0.0.1/api_jsonrpc.php"
    validate_certs = False
    r_session = None

    zbx_auth = None
    # the authentication is an API token, which needs no login
    uses_token = False
    login_problem = ''
    zbx_req_id = 0
    zbx_version = ''

    def __init__(self, server_name, monitor_url, validate_certs, monitor=None):

        self.server_name = server_name
        self.monitor_url = monitor_url + "/api_jsonrpc.php"
        self.validate_certs = validate_certs

        #persistent connections
        self.r_session = MonitorSession(monitor)
        self.timeout = getattr(monitor, 'timeout', 30)

        #configure logging
        self.logger = logging.getLogger('ZabbixLightApi_'+server_name)
        console_logger = logging.StreamHandler()
        console_logger_formatter = logging.Formatter('[%(name)s] %(levelname)s - %(message)s')
        console_logger.setFormatter(console_logger_formatter)
        console_logger.addFilter(SanitizingFilter())
        self.logger.addHandler(console_logger)
        if conf.debug_mode is True:
            self.logger.setLevel(logging.DEBUG)
        else:
            self.logger.setLevel(logging.INFO)
        self.logger.debug("ZabbixLightApi START!")
        self.logger.debug("monitor_url = " + self.monitor_url)

    def do_request(self, method, params={}, no_auth=False):
        zabbix_rpc_obj = {
            "jsonrpc": "2.0",
            "method": method,
            "params": params,
            "id": self.zbx_req_id
        }

        auth = None
        if not no_auth:
            # the field auth is deprecated since 6.4 and refused by 7.4
            if self.zbx_version and not is_older(self.zbx_version, HEADER_VERSION):
                auth = BearerAuth(self.zbx_auth) if self.zbx_auth else None
            else:
                zabbix_rpc_obj["auth"] = self.zbx_auth

        self.zbx_req_id += 1

        self.logger.debug("ZBX: > " + str(zabbix_rpc_obj))

        try:

            response = self.r_session.post(self.monitor_url, json=zabbix_rpc_obj, verify=self.validate_certs,
                                           timeout=self.timeout, auth=auth)

            #we didnt get HTTP code 200
            if response.status_code != 200:
                raise ZabbixLightApiException("Got return code - " + str(response.status_code),
                                              status_code=response.status_code)

            #parse response json
            response_json = response.json()
            if method == 'user.login':
                # the result is the session token itself
                self.logger.debug("ZBX: < response of user.login not logged")
            else:
                self.logger.debug("ZBX: < " + str(response_json))

            #there was some kind of error during processing our request
            if "error" in response_json.keys():
                error = response_json['error']
                text, login_problem = describe_error(str(error.get('data') or error.get('message')), self.uses_token)
                if login_problem:
                    self.login_problem = text
                raise ZabbixLightApiException(text, status_code=401 if login_problem else 0, refused=True)

            #zabbix returned garbage
            if "result" not in response_json.keys():
                raise ZabbixLightApiException("ZBX: < no result object in response")

        except ZabbixLightApiException:
            raise
        #all other network related errors
        except Exception as e:
            raise ZabbixLightApiException(e, status_code=getattr(e, 'status_code', 0)) from e

        if method == 'apiinfo.version':
            self.zbx_version = response_json['result']

        return response_json['result']

    def api_version(self, **options):
        obj = self.do_request('apiinfo.version', options, no_auth=True)
        return obj

    def logged_in(self):
        if self.zbx_auth is None:
            return False
        else:
            try:
                is_auth=self.do_request("user.checkAuthentication", {"sessionid": self.zbx_auth}, no_auth=True)
            except ZabbixLightApiException as exception:
                if not exception.refused:
                    raise
                #this is the way to tell that the session has ended
                is_auth = False
            if is_auth:
                return True
            else:
                self.zbx_auth = None
                return False

    def login(self, username, password):
        self.logger.debug("Login in as " + username)
        # see issue https://github.com/HenriWahl/Nagstamon/issues/1018
        if version.parse(self.api_version()) < version.parse('6.4'):
            self.zbx_auth = self.do_request('user.login', {'user': username, 'password': password})
        else:
            self.zbx_auth = self.do_request('user.login', {'username': username, 'password': password})

class ZabbixLightApiException(Exception):
    def __init__(self, *args, status_code=0, refused=False):
        super().__init__(*args)
        self.status_code = status_code
        # the API itself answered with an error
        self.refused = refused

class ZabbixProblemBasedServer(GenericServer):

    TYPE = 'ZabbixProblemBased'
    HAS_ATTEMPTS = False
    HAS_COMMENTS = True
    zlapi = None
    zbx_version = ""

    def __init__(self, **kwds):
        GenericServer.__init__(self, **kwds)

        self.statemap = {
            '0': 'OK',
            '1': 'INFORMATION',
            '2': 'WARNING',
            '3': 'AVERAGE',
            '4': 'HIGH',
            '5': 'DISASTER'}

        # Entries for monitor default actions in context menu
        self.MENU_ACTIONS = []
        # URLs for browser shortlinks/buttons on popup window
        self.BROWSER_URLS = {'monitor': '$MONITOR$',
                             'hosts': '$MONITOR-CGI$/hosts.php?ddreset=1',
                             'services': '$MONITOR-CGI$/zabbix.php?action=problem.view&fullscreen=0&page=1&filter_show=3&filter_set=1',
                             'history':  '$MONITOR-CGI$/zabbix.php?action=problem.view&fullscreen=0&page=1&filter_show=2&filter_set=1'}

        self.username = conf.servers[self.get_name()].username
        self.password = conf.servers[self.get_name()].password

    def read_inventory(self):
        """
        how many triggers are fine - Zabbix has no state for hosts - only read
        """
        wanted = {'countOutput': True, 'monitored': True, 'active': True}
        return parse_inventory(self.zlapi.do_request('trigger.get', {**wanted, 'filter': {'value': 0}}),
                               self.zlapi.do_request('trigger.get', wanted))

    def read_healthy(self):
        """
        which triggers are OK, with their hosts - only read, only when asked
        """
        return parse_zabbix_list(self.zlapi.do_request('trigger.get', {'output': ['description'], 'selectHosts': ['host'], 'expandDescription': True, 'monitored': True, 'active': True, 'filter': {'value': 0}}))

    def read_series(self, host, service, hours):
        """
        values of the items behind one alert - only read, only when asked
        """
        return read_zabbix(self.zlapi.do_request, host, service, hours)

    def read_relations(self):
        """
        dependencies between triggers as dependencies between their hosts - only read
        """
        return parse_zabbix(self.zlapi.do_request('trigger.get', {'output': ['triggerid'], 'selectHosts': ['host'],
                                                                  'selectDependencies': ['triggerid']}))

    def _get_status(self):
        """
            Get status from Zabbix Server
        """
        # =========================================
        # problems
        # =========================================
        problems = []
        try:
            #Are we logged in?
            if self.zlapi is None:
                self.zlapi = ZabbixLightApi(server_name=self.name, monitor_url=self.monitor_url, validate_certs=self.tls_verify(),
                                            monitor=self)
            self.zlapi.timeout = self.timeout

            #zabbix could get an upgrade between checks, we need to check version each time
            self.zbx_version = self.zlapi.do_request("apiinfo.version", {}, no_auth=True)

            if conf.servers[self.get_name()].authentication == 'bearer':
                if self.refresh_authentication and self.login_problem:
                    # asking again needs another token or some time
                    raise ZabbixLightApiException(self.login_problem, status_code=401, refused=True)
                self.login_problem = find_token_problem(self.password, self.zbx_version)
                if self.login_problem:
                    raise ZabbixLightApiException(self.login_problem, status_code=401, refused=True)
                self.zlapi.uses_token, self.zlapi.zbx_auth = True, self.password
            elif self.zlapi.uses_token:
                self.zlapi.uses_token, self.zlapi.zbx_auth = False, None

            #check are we still logged in, if not, relogin
            if not self.zlapi.uses_token and not self.zlapi.logged_in():
                self.zlapi.login(self.username, self.password)

            #Get all current problems (trigger based), no need to check acknowledged problems if they are filtered out (load reduce)
            parameters = {'recent': False}
            if conf.filter_acknowledged_hosts_services:
                parameters['acknowledged'] = False
                # old versions doesnt support suppressed problems
                if not is_older(self.zbx_version, '6.2.0'):
                    parameters['suppressed'] = False
            problems = get_problems(self.zlapi.do_request, parameters)

            #get the triggers which rose the problems, if a part of them fails the last valid status is kept
            triggers = {}
            for part in chunks(list(dict.fromkeys(problem['objectid'] for problem in problems)), 'trigger.get'):
                for trigger in self.zlapi.do_request("trigger.get", {'triggerids': part,
                                                                     'monitored': True,
                                                                     'active': True,
                                                                     'skipDependent': True,
                                                                     'output': ['triggerid'],
                                                                     'selectHosts': ['hostid', 'name', 'maintenance_status',
                                                                                     'available', 'error', 'errors_from',
                                                                                     'ipmi_available', 'ipmi_error', 'ipmi_errors_from',
                                                                                     'jmx_available', 'jmx_error', 'jmx_errors_from',
                                                                                     'snmp_available', 'snmp_error', 'snmp_errors_from'],
                                                                     'selectItems': ['key_', 'lastclock'],
                                                                     **wanted_tags()}):
                    triggers[trigger['triggerid']] = trigger

            #new api shows host interfaces status in hostinterfaces object
            interfaces = {}
            if not is_older(self.zbx_version, '5.4.0'):
                hostids = list(dict.fromkeys(trigger['hosts'][0]['hostid'] for trigger in triggers.values() if trigger['hosts']))
                for part in chunks(hostids, 'hostinterface.get'):
                    for hostinterface in self.zlapi.do_request("hostinterface.get", {"hostids": part}):
                        interfaces.setdefault(hostinterface['hostid'], []).append(hostinterface)

            for problem in problems:
                trigger = triggers.get(problem['objectid'])

                #problems on disabled/maintenance/deleted hosts don't have triggers
                #have to do that because of how zabbix housekeeping service work
                #API reports past problems for hosts that no longer exist
                if not trigger or not trigger['hosts']:
                    continue

                service_id = problem['eventid']
                host_id = trigger['hosts'][0]['hostid']

                #new host to report, we only need to do that at first problem for that host
                if host_id not in self.new_hosts:
                    self.new_hosts[host_id] = GenericHost()
                    self.new_hosts[host_id].name = trigger['hosts'][0]['name']

                    #host has active maintenance period
                    if trigger['hosts'][0]['maintenance_status'] == "1":
                        self.new_hosts[host_id].scheduled_downtime = True

                    #old api shows host interfaces status in host object
                    if is_older(self.zbx_version, '5.4.0'):

                        #host not available via agent
                        if trigger['hosts'][0].get('available', '0') == "2":
                            self.new_hosts[host_id].status = "DOWN"
                            self.new_hosts[host_id].status_information = trigger['hosts'][0]['error']
                            self.new_hosts[host_id].duration = human_readable_duration_from_timestamp(trigger['hosts'][0]['errors_from'])

                        #host not available via ipmi
                        if trigger['hosts'][0].get('ipmi_available', '0') == "2":
                            self.new_hosts[host_id].status = "DOWN"
                            self.new_hosts[host_id].status_information = trigger['hosts'][0]['ipmi_error']
                            self.new_hosts[host_id].duration = human_readable_duration_from_timestamp(trigger['hosts'][0]['ipmi_errors_from'])

                        #host not available via jmx
                        if trigger['hosts'][0].get('jmx_available', '0') == "2":
                            self.new_hosts[host_id].status = "DOWN"
                            self.new_hosts[host_id].status_information = trigger['hosts'][0]['jmx_error']
                            self.new_hosts[host_id].duration = human_readable_duration_from_timestamp(trigger['hosts'][0]['jmx_errors_from'])

                        #host not available via snmp
                        if trigger['hosts'][0].get('snmp_available', '0') == "2":
                            self.new_hosts[host_id].status = "DOWN"
                            self.new_hosts[host_id].status_information = trigger['hosts'][0]['snmp_error']
                            self.new_hosts[host_id].duration = human_readable_duration_from_timestamp(trigger['hosts'][0]['snmp_errors_from'])

                    #new api shows host interfaces status in hostinterfaces object
                    else:

                        #check them all and mark host as DOWN on first not available interface
                        for hostinterface in interfaces.get(host_id, ()):
                            if hostinterface.get('available', '0') == "2":
                                self.new_hosts[host_id].status = "DOWN"
                                self.new_hosts[host_id].status_information = hostinterface['error']
                                self.new_hosts[host_id].duration = human_readable_duration_from_timestamp(hostinterface['errors_from'])
                                #we stop checking rest of interfaces
                                break

                #service to report, its trigger may come without items
                items = trigger['items']
                self.new_hosts[host_id].services[service_id] = GenericService()
                self.new_hosts[host_id].services[service_id].eventid = service_id
                self.new_hosts[host_id].services[service_id].native_tags = read_tags(trigger)
                self.new_hosts[host_id].services[service_id].host = trigger['hosts'][0]['name']
                self.new_hosts[host_id].services[service_id].status = self.statemap.get(problem['severity'], problem['severity'])
                self.new_hosts[host_id].services[service_id].duration = human_readable_duration_from_timestamp(problem['clock'])
                self.new_hosts[host_id].services[service_id].name = items[0]['key_'] if items else problem['name']
                self.new_hosts[host_id].services[service_id].last_check = time.strftime("%d/%m/%Y %H:%M:%S", time.localtime(int(items[0]['lastclock'] if items else problem['clock'])))

                #we add opdata to status information just like in zabbix GUI
                if problem["opdata"] != "":
                    self.new_hosts[host_id].services[service_id].status_information = problem['name'] + " (" + problem["opdata"] + ")"
                else:
                    self.new_hosts[host_id].services[service_id].status_information = problem['name']

                #service is acknowledged
                if problem['acknowledged'] == "1":
                    self.new_hosts[host_id].services[service_id].acknowledged = True

        except ZabbixLightApiException as exception:
            # set checking flag back to False
            self.isChecking = False
            result, error = self.error(sys.exc_info())
            status_code = exception.status_code
            if exception.refused:
                # made for the user
                error = str(exception)
            self.login_problem = self.zlapi.login_problem or self.login_problem
            self.zlapi.login_problem = ''
            # tell problems of the connection from others like the other servers do
            cause = exception.__cause__
            if cause is not None:
                cause_text = traceback.format_exception_only(type(cause), cause)[0]
                if isinstance(cause, requests.exceptions.RequestException) or cause_text.startswith(TLS_ERRORS):
                    error, status_code = cause_text, status_code or -1
            return Result(result=result, error=error, status_code=status_code)

        return Result()

    def comment_key(self, item):
        return str(getattr(item, 'eventid', ''))

    def _get_comments(self, items):
        # hosts have no events
        return zabbix_comments([item for item in items if not item.is_host()], self.zbx_version,
                               self.zlapi.do_request)

    # Disable set_recheck (nosense in Zabbix)
    def set_recheck(self, info_dict):
        pass
