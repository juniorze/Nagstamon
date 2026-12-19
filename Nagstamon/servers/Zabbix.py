# -*- encoding: utf-8; py-indent-offset: 4 -*-
#
# Zabbix.py based on Checkmk Multisite.py
import base64
import json
import sys
import time
import datetime
import socket
from packaging import version

from Nagstamon.helpers import (human_readable_duration_from_timestamp,
                               webbrowser_open)
from Nagstamon.comments import zabbix_comments
from Nagstamon.config import conf
from Nagstamon.objects import (GenericHost,
                               GenericService,
                               Result)
from Nagstamon.servers.Generic import GenericServer, BearerAuth
from Nagstamon.monitor_inventory import parse_zabbix as parse_inventory, parse_zabbix_list
from Nagstamon.monitor_relations import parse_zabbix
from Nagstamon.metric_series import read_zabbix
from Nagstamon.zabbix_api import (choose_problem, chunks, describe_error, find_token_problem, get_problems, HEADER_VERSION,
                                   is_missing_permission, is_older, read_tags, wanted_tags)


class ZabbixError(Exception):

    def __init__(self, terminate, result, permission_missing=False):
        self.terminate = terminate
        self.result = result
        self.permission_missing = permission_missing


class ZabbixServer(GenericServer):
    """
       special treatment for Zabbix, taken from Check_MK Multisite JSON API
    """
    TYPE = 'Zabbix'
    HAS_ATTEMPTS = False
    HAS_COMMENTS = True

    def __init__(self, **kwds):
        GenericServer.__init__(self, **kwds)

        # Prepare all urls needed by nagstamon -
        self.authentication = conf.servers[self.get_name()].authentication
        self.urls = {}
        # self.statemap = {}
        self.statemap = {
            'UNREACH': 'UNREACHABLE',
            'CRIT': 'CRITICAL',
            'WARN': 'WARNING',
            'UNKN': 'UNKNOWN',
            'PEND': 'PENDING',
            '0': 'OK',
            '1': 'INFORMATION',
            '2': 'WARNING',
            '3': 'AVERAGE',
            '4': 'HIGH',
            '5': 'DISASTER'}

        # Entries for monitor default actions in context menu
        self.MENU_ACTIONS = ['Monitor', 'Acknowledge', 'Downtime']
        # URLs for browser shortlinks/buttons on popup window
        self.BROWSER_URLS = {'monitor': '$MONITOR$',
                             'hosts': '$MONITOR$/zabbix.php?action=host.view',
                             'services': '$MONITOR$/zabbix.php?action=problem.view&fullscreen=0&page=1&filter_show=3&filter_set=1',
                             'history': '$MONITOR$/zabbix.php?action=problem.view&fullscreen=0&page=1&filter_show=2&filter_set=1'}

        self.username = conf.servers[self.get_name()].username
        self.password = conf.servers[self.get_name()].password
        self.timeout = conf.servers[self.get_name()].timeout
        self.ignore_cert = conf.servers[self.get_name()].ignore_cert
        self.use_description_name_service = conf.servers[self.get_name()].use_description_name_service
        self.api_version = ''
        self.auth_token = ''
        self.monitor_path = '/api_jsonrpc.php'

    def init_config(self):
        super().init_config()
        self.monitor_url = self.monitor_url.split(self.monitor_path)[0]
        self.monitor_cgi_url = f"{self.monitor_url}{self.monitor_path}"

    def init_http(self):
        """
        things to do if HTTP is not initialized
        Ensure a valid HTTP session exists before using it and handle re-auth flows.
        """
        # Let GenericServer manage refresh/session lifecycle
        super().init_http()

        # If refresh was requested, GenericServer cleared the session and returned False.
        # Create a fresh session explicitly so we can proceed with headers, version and auth checks.
        if self.session is None:
            self.session = self.create_session()

        # prepare for JSON
        if not hasattr(self.session, 'headers') or self.session.headers is None:
            # extremely defensive, but keeps AttributeError away
            self.session.headers = {}
        self.session.headers.update({'Accept': 'application/json',
                                     'Content-Type': 'application/json-rpc'})
        try:
            self.set_zabbix_version()
            if not self.api_version:
                raise RuntimeError('Failed to determine Zabbix API version. Please verify the server URL and API endpoint are correct. Also check your network connectivity and authentication credentials.')
            if self.uses_token():
                self.use_token()
                return
            self.check_authentication()
            if self.refresh_authentication:
                self.login()
        except Exception:
            self.error(sys.exc_info())
            return

    def api_request(self, cgi_data, no_auth=False):
        """
            Make a request to the Zabbix API
            Returns the response as a dictionary
        """
        url = self.monitor_cgi_url
        result = self.fetch_url(url,
                                  headers=self.session.headers,
                                  cgi_data=cgi_data,
                                  giveback='json',
                                  no_auth=no_auth)
        # Check if the result is a valid JSON response
        data = result.result
        error = result.error
        status_code = result.status_code
        if error:
            raise ZabbixError(terminate=True, result=Result(result=False, error=error, status_code=status_code))
        return data

    def read_inventory(self):
        """
        how many triggers are fine - Zabbix has no state for hosts - only read
        """
        wanted = {'countOutput': True, 'monitored': True, 'active': True}
        return parse_inventory(self.query('trigger.get', {**wanted, 'filter': {'value': 0}}),
                               self.query('trigger.get', wanted))

    def read_healthy(self):
        """
        which triggers are OK, with their hosts - only read, only when asked
        """
        return parse_zabbix_list(self.query('trigger.get', {'output': ['description'], 'selectHosts': ['host'], 'expandDescription': True, 'monitored': True, 'active': True, 'filter': {'value': 0}}))

    def read_series(self, host, service, hours):
        """
        values of the items behind one alert - only read, only when asked
        """
        return read_zabbix(self.query, host, service, hours)

    def read_relations(self):
        """
        dependencies between triggers as dependencies between their hosts - only read
        """
        return parse_zabbix(self.query('trigger.get', {'output': ['triggerid'], 'selectHosts': ['host'],
                                                       'selectDependencies': ['triggerid']}))

    def query(self, method, params):
        """
        ask the API for something which is needed, whatever goes wrong ends as ZabbixError with a text for the user
        """
        answer = self.api_request(self.generate_cgi_data(method, params))
        if isinstance(answer, dict) and 'result' in answer:
            return answer['result']
        error = answer.get('error') if isinstance(answer, dict) else None
        if not isinstance(error, dict):
            raise ZabbixError(terminate=True, result=Result(result=False, error='No valid answer from Zabbix'))
        told = str(error.get('data') or error.get('message'))
        text, login_problem = describe_error(told, self.uses_token())
        if login_problem:
            self.login_problem = text
        raise ZabbixError(terminate=True, result=Result(result=False, error=text,
                                                        status_code=401 if login_problem else 0),
                          permission_missing=is_missing_permission(told))

    def uses_token(self):
        return conf.servers[self.get_name()].authentication == 'bearer'

    def use_token(self):
        """
        the password field has the API token, which needs no login - if it is valid turns out with the first question
        """
        if is_older(self.api_version, HEADER_VERSION):
            self.auth_token, self.session.auth = self.password, None
        else:
            self.auth_token, self.session.auth = '', BearerAuth(self.password)

    def login(self):
        # check version to use the correct keyword for username which changed since 6.4
        if version.parse(self.api_version) < version.parse("6.4"):
            username_keyword = 'user'
        else:
            username_keyword = 'username'

        obj = self.generate_cgi_data('user.login', {username_keyword: self.username, 'password': self.password}, no_auth=True)
        result = self.api_request(obj)
        self.auth_token = result['result']  # Store the auth token for later use
        # For Zabbix >= 6.4 the server expects HTTP Bearer and no JSON-RPC auth field
        if version.parse(self.api_version) >= version.parse("6.4"):
            self.session.auth = BearerAuth(self.auth_token)
        self.refresh_authentication = False  # Reset the flag after successful login

    def check_authentication(self):
        try:
            obj = self.generate_cgi_data('user.checkAuthentication', {'sessionid': self.auth_token}, no_auth=True)

            result = self.api_request(obj, no_auth=True)

            # Zabbix JSON-RPC: success responses contain 'result', errors contain 'error'.
            # Safely handle both without raising KeyError.
            if isinstance(result, dict) and result.get('error'):
                # Server explicitly reported an auth error
                self.refresh_authentication = True
                return

            res = result.get('result') if isinstance(result, dict) else None

            # Interpret common variants:
            # - {'result': True/False}
            # - {'result': {'authenticated': True/False}}
            if isinstance(res, bool):
                self.refresh_authentication = not res
            elif isinstance(res, dict) and 'authenticated' in res:
                self.refresh_authentication = not bool(res.get('authenticated'))
            else:
                # Unable to determine -> force refresh to be safe
                self.refresh_authentication = True
        except ZabbixError:
            # Treat any transport/API error as needing re-authentication
            self.refresh_authentication = True
        except Exception as e:
            raise RuntimeError(f"Authentication check failed: {str(e)}")

    def generate_cgi_data(self, method, params=None, no_auth=False):
        """
            Generate data for Zabbix API requests
        """
        if params is None:
            params = {}
        data = {
            'jsonrpc': '2.0',
            'method': method,
            'params': params,
            'id': 1
        }
        # Only include auth parameter for Zabbix versions before 6.4
        if not no_auth and self.auth_token and version.parse(self.api_version) < version.parse("6.4"):
            data['auth'] = self.auth_token
        return json.dumps(data)

    def set_zabbix_version(self):
        """
            Set the Zabbix API version and other related attributes
        """
        try:
            obj = self.generate_cgi_data('apiinfo.version', no_auth=True)
            result = self.api_request(obj, no_auth=True)
            self.api_version = result['result']
        except Exception as e:
            raise RuntimeError(f"Failed to set Zabbix version: {str(e)}")

    def _get_status(self):
        """
            Get status from Zabbix Server
        """
        ret = Result()
        # create Nagios items dictionary with to lists for services and hosts
        # every list will contain a dictionary for every failed service/host
        # this dictionary is only temporarily

        if self.uses_token() and self.refresh_authentication and self.login_problem:
            # asking again needs another token or some time
            return Result(result='ERROR', error=self.login_problem, status_code=401)
        self.login_problem = ''
        problem = find_token_problem(self.password, self.api_version) if self.uses_token() and self.api_version else ''
        if problem:
            self.login_problem = problem
            return Result(result='ERROR', error=problem, status_code=401)

        # =========================================
        # Service
        # =========================================
        try:
            # Get a list of all issues (AKA tripped triggers)
            # only the ids of all active triggers, the details come in parts - if one of them fails the last valid
            # status is kept, so nothing looks like being resolved
            services_ids = self.query('trigger.get', {'only_true': True,
                                                      'skipDependent': True,
                                                      'monitored': True,
                                                      'active': True,
                                                      'output': ['triggerid']})
            services = []
            for part in chunks(services_ids, 'trigger.get'):
                services.extend(self.query('trigger.get', {
                                               'only_true': True,
                                               'skipDependent': True,
                                               'monitored': True,
                                               'active': True,
                                               'output': ['triggerid', 'description', 'lastchange', 'manual_close', 'priority'],
                                               # 'expandDescription': True,
                                               # 'expandComment': True,
                                               'triggerids': [trigger['triggerid'] for trigger in part],
                                               'selectLastEvent': ['eventid', 'name', 'ns', 'clock', 'acknowledged',
                                                                   'value', 'severity'],
                                               'selectHosts': ["hostid", "host", "name", "status", "available",
                                                               "active_available", "maintenance_status", "maintenance_from"],
                                               'selectItems': ['name', 'lastvalue', 'state', 'lastclock'],
                                               **wanted_tags()
                                           }))
            open_problems = self.get_open_problems([service['triggerid'] for service in services])
            for service in services:
                status_information = ", ".join(
                    [f"{item['name']}: {item['lastvalue']}" for item in service['items']])

                # the last event may be the recovery of one of several problems, the others are still there
                problems = (open_problems or {}).get(service['triggerid'], ())
                if problems:
                    service['lastEvent'] = choose_problem(problems)

                # Add opdata to status information if available (from problem API)
                if 'opdata' in service['lastEvent']:
                    if service['lastEvent']['opdata'] != "":
                        status_information = service['lastEvent']['name'] + " (" + service['lastEvent'][
                            'opdata'] + ")"

                service_obj = GenericService()

                # lastclock can be 0 if the item has never been checked, so we fall back to the
                # service's last change time to avoid showing 1970-01-01 00:00:00.
                last_check = max((int(item['lastclock']) for item in service['items']), default=0)
                last_check = last_check if last_check > 0 else int(service['lastchange'])
                
                if len(problems) > 1:
                    status_information += f" ({len(problems) - 1} more open " \
                                          f"{'problem' if len(problems) == 2 else 'problems'} of this trigger)"

                # Last event can be missing, for example if it was too old and got cleaned up by Zabbix.
                # In such cases, we create a placeholder lastEvent instead of dropping the service.
                if not service['lastEvent']:
                    service['lastEvent'] = {
                        'name': 'Trigger without event: ' + service['description'],
                        # the severity every problem of this trigger begins with
                        'severity': service.get('priority') or '5',
                        'clock': service['lastchange'],
                        'acknowledged': '0',
                        'eventid': '0'
                    }

                service_obj.name = service['lastEvent']['name']
                service_obj.status = self.statemap.get(service['lastEvent']['severity'], service['lastEvent']['severity'])
                service_obj.last_check = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(last_check))
                service_obj.duration = human_readable_duration_from_timestamp(service['lastEvent']['clock'])
                service_obj.status_information = status_information
                service_obj.acknowledged = False if service['lastEvent']['acknowledged'] == '0' else True
                #service_obj.address = ''  # Todo: check if address is available
                service_obj.triggerid = service['triggerid']
                service_obj.native_tags = read_tags(service)
                service_obj.eventid = service['lastEvent']['eventid']
                service_obj.allow_manual_close = False if str(service['manual_close']) == '0' else True
                scheduled_downtime = False
                if service['hosts']:
                    for host in service['hosts']:
                        if host['maintenance_status'] == '1':
                            scheduled_downtime = True
                        if host['name'] not in self.new_hosts:
                            self.new_hosts[host['name']] = GenericHost()
                            self.new_hosts[host['name']].name = host['name']
                            self.new_hosts[host['name']].server = self.name
                            self.new_hosts[host['name']].hostid = host['hostid']
                            self.new_hosts[host['name']].status = 'UP'
                            self.new_hosts[host['name']].scheduled_downtime = host['maintenance_status'] == '1'
                        # Map Stuff from Service to Host
                        self.new_hosts[host['name']].services[service['triggerid']] = service_obj
                        self.new_hosts[host['name']].services[service['triggerid']].host = host['name']
                        self.new_hosts[host['name']].services[service['triggerid']].hostid = host['hostid']
                # a maintenance may cover only some problems of its host
                suppressed = service['lastEvent'].get('suppressed')
                service_obj.scheduled_downtime = scheduled_downtime if open_problems is None else suppressed == '1'
        except ZabbixError as e:
            return Result(result='ERROR', error=e.result.error, status_code=e.result.status_code)
        except Exception:
            self.isChecking = False
            result, error = self.error(sys.exc_info())
            return Result(result=result, error=error)
        return ret

    def open_monitor(self, host, service_str=""):
        """
            open monitor from treeview context menu
        """
        try:
            host = self.hosts.get(host, None)
            triggerid = None
            for service_obj in host.services.values():
                if service_obj.name == service_str:
                    triggerid = service_obj.triggerid
                    break
            url = f'{self.monitor_url}/zabbix.php?action=problem.view&triggerids%5B%5D={triggerid}&filter_set=1&show_suppressed=1'
            webbrowser_open(url)
        except Exception as e:
            if conf.debug_mode is True:
                self.debug(server=self.get_name(),
                           debug=f'Error while opening monitor page: {e}')
            return

    # Disable set_recheck (nosense in Zabbix)
    def set_recheck(self, info_dict):
        pass

    def action_confirmed(self, response):
        return not response.error and isinstance(response.result, dict) and 'result' in response.result

    def action_refused(self, response):
        # the API answers with HTTP 200 even if it refuses something
        error = response.result.get('error') if isinstance(response.result, dict) else None
        return str(error.get('data') or error.get('message') or 'rejected') if isinstance(error, dict) else ''

    def _set_acknowledge(self, host, service, author, comment, sticky, notify, persistent, all_services=None):
        if conf.debug_mode is True:
            self.debug(server=self.get_name(), debug=f'Set Acknowledge Host: {host} Service: {service} Sticky: {sticky} persistent: {persistent} All services: {all_services}')
        eventids = set()
        unclosable_events = set()
        if all_services is None:
            all_services = []
        all_services.append(service)
        get_host = self.hosts[host]
        # Through all Services
        for s in all_services:
            # find Trigger ID
            for host_service in get_host.services.values():
                if host_service.name == s:
                    eventid = host_service.eventid
                    # https://github.com/HenriWahl/Nagstamon/issues/826 we may have set eventid = -1 earlier if there was no associated event
                    if eventid in (-1, '', '0'):
                        continue
                    eventids.add(eventid)
                    if not host_service.allow_manual_close:
                        unclosable_events.add(eventid)

        # If events pending of acknowledge, execute ack
        if not eventids:
            return Result(result='ERROR', error='this problem has no event which could be acknowledged')
        else:
            # actions is a bitmask with values:
            # 1 - close problem
            # 2 - acknowledge event
            # 4 - add message
            # 8 - change severity
            # 16 - unacknowledge event
            # 32 - suppress event;
            # 64 - unsuppress event;
            # 128 - change event rank to cause;
            # 256 - change event rank to symptom.
            # sticky = close problem  # TODO: make visible in GUI
            actions = 2
            if comment:
                actions |= 4
            if conf.debug_mode:
                self.debug(server=self.get_name(),
                           debug="Events to acknowledge: " + str(eventids) + " Close: " + str(actions))
            # If some events are not closable, we need to make 2 requests, 1 for the closable and one for the not closable
            if sticky and unclosable_events:
                closable_actions = actions | 1
                closable_events = set(e for e in eventids if e not in unclosable_events)
                self.api_request(
                    self.generate_cgi_data('event.acknowledge',
                                           {
                                               'eventids': list(closable_events),
                                               'message': comment,
                                               'action': closable_actions
                                           }),
                )
                data = self.api_request(
                    self.generate_cgi_data('event.acknowledge',
                                           {
                                               'eventids': list(unclosable_events),
                                               'message': comment,
                                               'action': actions
                                           }),
                )
            else:
                if sticky:
                    actions |= 1
                try:
                    data = self.api_request(
                        self.generate_cgi_data('event.acknowledge',
                                               {
                                                   'eventids': list(eventids),
                                                   'message': comment,
                                                   'action': actions
                                               }),
                    )
                except RuntimeError as e:
                    if "Incorrect user name or password or account is temporarily blocked" in str(e):
                        return Result(result='ERROR', error=str(e))
                    else:
                        raise e
            return Result(result=data, status_code=200)

    def _set_downtime(self, hostname, service, author, comment, fixed, start_time, end_time, hours, minutes):
        if fixed:
            start_date = datetime.datetime.strptime(start_time, "%Y-%m-%d %H:%M")
            end_date = datetime.datetime.strptime(end_time, "%Y-%m-%d %H:%M")
        else:
            start_date = datetime.datetime.now()
            end_date = start_date + datetime.timedelta(hours=hours, minutes=minutes)
        stime, etime = int(start_date.timestamp()), int(end_date.timestamp())
        if etime <= max(stime, time.time()):
            return Result(result='ERROR', error='the end of the downtime has to be after its start and after now')

        if conf.debug_mode is True:
            self.debug(server=self.get_name(), host=hostname, service=service,
                       debug=f'Downtime stime: {stime} etime: {etime}')
        if service:
            return self.suppress_problem(hostname, service, comment, stime, etime)

        hostid = self.hosts[hostname].hostid
        if not hostid:
            return Result(result='ERROR', error='host id is unknown for ' + hostname)
        # Zabbix 7.4 does not know hostids any more, older versions than 7.0 keep getting what they always got
        if version.parse(self.api_version) >= version.parse('7.0'):
            hosts = {'hosts': [{'hostid': hostid}]}
        else:
            hosts = {'hostids': [hostid]}
        data = self.api_request(self.generate_cgi_data('maintenance.create', {
            **hosts, 'name': comment, 'description': author, 'active_since': stime, 'active_till': etime,
            'maintenance_type': 0,
            'timeperiods': [{'timeperiod_type': 0, 'start_date': stime, 'period': etime - stime}]}))
        return Result(result=data, status_code=200)

    def comment_key(self, item):
        return str(getattr(item, 'eventid', ''))

    def _get_comments(self, items):
        # hosts have no events
        return zabbix_comments([item for item in items if not item.is_host()], self.api_version,
                               lambda method, params: self.api_request(self.generate_cgi_data(method, params))['result'])

    def suppress_problem(self, hostname, service, comment, stime, etime):
        """
        a maintenance covers the whole host, so a single problem gets suppressed instead
        """
        if version.parse(self.api_version) < version.parse('6.2'):
            return Result(result='ERROR', error='downtime of a single problem needs Zabbix 6.2 or newer')
        if stime > time.time() + 60:
            return Result(result='ERROR', error='Zabbix suppresses a problem at once, the downtime can not start later')
        eventids = [item.eventid for item in self.hosts[hostname].services.values()
                    if item.name == service and item.eventid not in (-1, '', '0')]
        if not eventids:
            return Result(result='ERROR', error='this problem has no event which could be suppressed')
        # 4 - add message, 32 - suppress event
        params = {'eventids': eventids, 'action': 32, 'suppress_until': etime}
        if comment:
            params.update(action=32 | 4, message=comment)
        return Result(result=self.api_request(self.generate_cgi_data('event.acknowledge', params)), status_code=200)

    def get_open_problems(self, triggerids):
        """
        lists of all open problems by trigger, None if this Zabbix does not tell them
        """
        if is_older(self.api_version, '4.0'):
            return None
        found = {}
        for part in chunks(triggerids, 'trigger.get'):
            try:
                problems = get_problems(self.query, {'output': ['eventid', 'objectid', 'name', 'clock', 'severity',
                                                                'acknowledged', 'suppressed'],
                                                     'objectids': part})
            except ZabbixError as error:
                if error.permission_missing:
                    return None
                raise
            for problem in problems:
                found.setdefault(problem['objectid'], []).append(problem)
        return found

    def get_start_end(self, host):
        return time.strftime("%Y-%m-%d %H:%M"), time.strftime("%Y-%m-%d %H:%M", time.localtime(time.time() + 7200))

    def get_host(self, host):
        """
            find out ip or hostname of given host to access hosts/devices which do not appear in DNS but
            have their ip saved in Nagios
        """

        # the fasted method is taking hostname as used in monitor
        if conf.connect_by_host is True:
            return Result(result=host)

        ip = ""
        address = host

        try:
            if host in self.hosts:
                ip = self.hosts[host].address
            if conf.debug_mode is True:
                self.debug(server=self.get_name(), host=host, debug=f'IP of {host}: {ip}')

            if conf.connect_by_dns is True:
                try:
                    address = socket.gethostbyaddr(ip)[0]
                except socket.herror:
                    address = ip
            else:
                address = ip
        except ZabbixError:
            result, error = self.error(sys.exc_info())
            return Result(result=result, error=error)

        return Result(result=address)
