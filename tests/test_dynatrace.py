"""
Tests for the Dynatrace connector and for the reduced server registry
"""

import json
import unittest
from unittest import mock

from Nagstamon.config import Server
from Nagstamon.objects import Result
from Nagstamon.servers import (REMOVED_SERVER_TYPES,
                               SERVER_TYPES,
                               create_server)
from Nagstamon.servers.Dynatrace import DynatraceApiTokenAuth, DynatraceServer


def problem(problem_id, title, severity, entities, status='OPEN'):
    return {'problemId': problem_id, 'displayId': f'P-{problem_id}', 'title': title, 'status': status,
            'severityLevel': severity, 'impactLevel': 'INFRASTRUCTURE', 'startTime': 1700000000000,
            'endTime': -1, 'affectedEntities': entities, 'impactedEntities': [],
            'managementZones': [{'id': '1', 'name': 'Production'}]}


def entity(name, entity_type):
    return {'entityId': {'id': f'{entity_type}-1', 'type': entity_type}, 'name': name}


PAGE_1 = {'totalCount': 3, 'pageSize': 2, 'nextPageKey': 'abc',
          'problems': [problem('1', 'Host unavailable', 'AVAILABILITY', [entity('srv01', 'HOST')]),
                       problem('2', 'Response time degradation', 'PERFORMANCE', [entity('checkout', 'SERVICE')])]}
PAGE_2 = {'totalCount': 3, 'pageSize': 2, 'nextPageKey': None,
          'problems': [problem('3', 'Failure rate increase', 'ERROR', [entity('checkout', 'SERVICE')]),
                       problem('4', 'Old', 'ERROR', [entity('x', 'HOST')], status='CLOSED')]}


def make_conf(server_type='Dynatrace', authentication='basic'):
    server_conf = Server()
    server_conf.name = 'dt'
    server_conf.type = server_type
    server_conf.enabled = True
    server_conf.monitor_url = 'https://abc12345.live.dynatrace.com/'
    server_conf.authentication = authentication
    server_conf.username = ''
    server_conf.password = 'dt0c01.TOKEN'
    server_conf.use_autologin = False
    return server_conf


class test_registry(unittest.TestCase):

    def test_only_supported_types_are_registered(self):
        self.assertEqual(sorted(SERVER_TYPES), ['Dynatrace', 'External', 'Nagios', 'Nagios XI', 'Zabbix', 'ZabbixProblemBased'])
        self.assertFalse(REMOVED_SERVER_TYPES & set(SERVER_TYPES))

    def test_removed_type_in_config_is_skipped(self):
        self.assertIsNone(create_server(make_conf(server_type='Centreon')))


class test_dynatrace(unittest.TestCase):

    def setUp(self):
        self.server = create_server(make_conf())

    def test_token_is_sent_as_api_token(self):
        session = self.server.create_session()
        self.assertIsInstance(session.auth, DynatraceApiTokenAuth)
        request = mock.Mock(headers={})
        session.auth(request)
        self.assertEqual(request.headers['Authorization'], 'Api-Token dt0c01.TOKEN')

    def test_bearer_keeps_platform_token(self):
        server = create_server(make_conf(authentication='bearer'))
        self.assertNotIsInstance(server.create_session().auth, DynatraceApiTokenAuth)

    def test_problems_become_hosts_and_services(self):
        pages = [Result(result=json.dumps(PAGE_1), status_code=200),
                 Result(result=json.dumps(PAGE_2), status_code=200)]
        with mock.patch.object(DynatraceServer, 'fetch_url', side_effect=pages) as fetch:
            result = self.server._get_status()
        self.assertEqual(result.error, '')
        first_url, second_url = (call.args[0] for call in fetch.call_args_list)
        self.assertTrue(first_url.startswith('https://abc12345.live.dynatrace.com/api/v2/problems?'))
        self.assertIn('problemSelector=status%28%22open%22%29', first_url)
        self.assertTrue(second_url.endswith('problems?nextPageKey=abc'))

        hosts = self.server.new_hosts
        self.assertEqual(sorted(hosts), ['checkout', 'srv01'])
        self.assertEqual(hosts['srv01'].status, 'DOWN')
        self.assertEqual(hosts['srv01'].services['Host unavailable'].status, 'CRITICAL')
        self.assertEqual(hosts['checkout'].status, 'UP')
        self.assertEqual(hosts['checkout'].services['Response time degradation'].status, 'WARNING')
        self.assertEqual(hosts['checkout'].services['Failure rate increase'].status, 'CRITICAL')
        self.assertIn('MZ: Production', hosts['checkout'].services['Failure rate increase'].status_information)
        self.assertNotIn('x', hosts)
        self.assertEqual(self.server.problem_ids[('checkout', 'Failure rate increase')], '3')

    def test_http_error_is_reported(self):
        with mock.patch.object(DynatraceServer, 'fetch_url',
                               return_value=Result(result='{"error": {}}', status_code=401)):
            result = self.server._get_status()
        self.assertEqual(result.status_code, 401)

    def test_acknowledge_adds_comment(self):
        self.server.problem_ids = {('checkout', 'Failure rate increase'): '3'}
        with mock.patch.object(DynatraceServer, 'fetch_url', return_value=Result(status_code=201)) as fetch:
            self.server._set_acknowledge('checkout', 'Failure rate increase', 'me', 'looking', False, False, False)
        url = fetch.call_args.args[0]
        self.assertEqual(url, 'https://abc12345.live.dynatrace.com/api/v2/problems/3/comments')
        self.assertEqual(json.loads(fetch.call_args.kwargs['cgi_data'])['message'], 'looking (me)')


    def test_close_needs_a_message_and_tells_the_answer(self):
        self.server.problem_ids = {('checkout', 'Failure rate increase'): '3'}
        self.assertIn('message', self.server.close_problem('checkout', 'Failure rate increase', '  ', 'me'))
        with mock.patch.object(DynatraceServer, 'fetch_url', return_value=Result(status_code=200)) as fetch:
            text = self.server.close_problem('checkout', 'Failure rate increase', 'fixed', 'me')
        self.assertEqual(fetch.call_args.args[0], 'https://abc12345.live.dynatrace.com/api/v2/problems/3/close')
        self.assertEqual(json.loads(fetch.call_args.kwargs['cgi_data']), {'message': 'fixed (me)'})
        self.assertEqual(text, 'Closed in Dynatrace.')
        with mock.patch.object(DynatraceServer, 'fetch_url', return_value=Result(status_code=204)):
            self.assertIn('already closed', self.server.close_problem('checkout', 'Failure rate increase', 'x', 'me'))
        with mock.patch.object(DynatraceServer, 'fetch_url', return_value=Result(status_code=403, error='forbidden')):
            self.assertIn('problems.write', self.server.close_problem('checkout', 'Failure rate increase', 'x', 'me'))
        self.assertIn('unknown', self.server.close_problem('other', '', 'x', 'me'))


if __name__ == '__main__':
    unittest.main()
