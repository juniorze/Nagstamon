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


class ZabbixError(Exception):

    def __init__(self, terminate, result):
        self.terminate = terminate
        self.result = result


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

    def login(self):
        if conf.servers[self.get_name()].authentication == 'bearer':
            # In bearer mode the GUI stores the API token in the password field
            token = self.password
            if token:
                self.session.auth = BearerAuth(token)
                self.refresh_authentication = False
                return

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
            # Build request depending on configured auth method
            if conf.servers[self.get_name()].authentication == 'bearer':
                obj = self.generate_cgi_data('user.checkAuthentication', {'token': self.auth_token}, no_auth=True)
            else:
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

        # =========================================
        # Service
        # =========================================
        try:
            # Get a list of all issues (AKA tripped triggers)
            # add Pagination
            chunk_size = 200
            # services_ids will contain all trigger ids of active services
            results = self.api_request(
                self.generate_cgi_data('trigger.get',
                                       {
                                           'only_true': True,
                                           'skipDependent': True,
                                           'monitored': True,
                                           'active': True,
                                           'output': ['triggerid']
                                       }) )
            services_ids = results['result']
            services = []
            for i in range(0, len(services_ids), chunk_size):
                results = self.api_request(
                    self.generate_cgi_data('trigger.get',
                                           {
                                               'only_true': True,
                                               'skipDependent': True,
                                               'monitored': True,
                                               'active': True,
                                               'output': ['triggerid', 'description', 'lastchange', 'manual_close'],
                                               # 'expandDescription': True,
                                               # 'expandComment': True,
                                               'triggerids': [trigger['triggerid'] for trigger in services_ids[i:i + chunk_size]],
                                               'selectLastEvent': ['eventid', 'name', 'ns', 'clock', 'acknowledged',
                                                                   'value', 'severity'],
                                               'selectHosts': ["hostid", "host", "name", "status", "available",
                                                               "active_available", "maintenance_status", "maintenance_from"],
                                               'selectItems': ['name', 'lastvalue', 'state', 'lastclock']
                                           }))
                services.extend(results['result'])
            suppressed = self.get_suppressed_events([service['lastEvent']['eventid'] for service in services
                                                      if service['lastEvent']])
            for service in services:
                status_information = ", ".join(
                    [f"{item['name']}: {item['lastvalue']}" for item in service['items']])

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
                
                # Last event can be missing, for example if it was too old and got cleaned up by Zabbix.
                # In such cases, we create a placeholder lastEvent instead of dropping the service.
                if not service['lastEvent']:
                    service['lastEvent'] = {
                        'name': 'Trigger without event: ' + service['description'],
                        'severity': '5',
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
                service_obj.scheduled_downtime = scheduled_downtime if suppressed is None else \
                    service_obj.eventid in suppressed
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
                    if eventid == -1:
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

    def get_suppressed_events(self, eventids):
        """
        ids of the events which are suppressed, by hand or by a maintenance - None if Zabbix does not tell
        """
        if not eventids:
            return set()
        answer = self.api_request(self.generate_cgi_data('problem.get', {'output': ['eventid'], 'eventids': eventids,
                                                                         'suppressed': True}))
        return {problem['eventid'] for problem in answer['result']} if 'result' in answer else None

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

    def nagiosify_service(self, service):
        """
            next dirty workaround to get Zabbix events to look Nagios-esque
        """
        if ' on ' in service or ' is ' in service:
            for separator in [' on ', ' is ']:
                service = service.split(separator)[0]
        return service
