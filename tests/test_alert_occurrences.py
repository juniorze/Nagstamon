from Nagstamon.alert_occurrences import record_alert_occurrences
from Nagstamon.config import Server, conf
from Nagstamon.objects import GenericHost, GenericService, Result
from Nagstamon.servers import create_server


def test_alert_occurrences_age_out_and_expand_with_the_window(tmp_path):
    host = GenericHost()
    host.status = 'UP'
    service = GenericService()
    service.status = 'WARNING'
    host.services['HTTP'] = service
    hosts = {'web': host}

    record_alert_occurrences(tmp_path, 'nagios', hosts, 5, now=1)
    assert service.alert_occurrences == 1
    record_alert_occurrences(tmp_path, 'nagios', hosts, 5, now=3600)
    assert service.alert_occurrences == 1
    record_alert_occurrences(tmp_path, 'nagios', {}, 5, now=7200)
    record_alert_occurrences(tmp_path, 'nagios', hosts, 5, now=10_800)
    assert service.alert_occurrences == 2
    record_alert_occurrences(tmp_path, 'nagios', hosts, 5, now=18_001)
    assert service.alert_occurrences == 1
    record_alert_occurrences(tmp_path, 'nagios', hosts, 6, now=18_001)
    assert service.alert_occurrences == 2
    record_alert_occurrences(tmp_path, 'nagios', hosts, 1, now=18_001)
    assert service.alert_occurrences == 0


def test_occurrences_are_separate_by_monitor_and_severity(tmp_path):
    host = GenericHost()
    host.status = 'UP'
    service = GenericService()
    service.status = 'WARNING'
    host.services['HTTP'] = service
    hosts = {'web': host}

    record_alert_occurrences(tmp_path, 'nagios', hosts, 5, now=1)
    service.visible = False
    record_alert_occurrences(tmp_path, 'nagios', hosts, 5, now=2)
    assert service.alert_occurrences == 1
    service.status = 'CRITICAL'
    record_alert_occurrences(tmp_path, 'nagios', hosts, 5, now=3)
    assert service.alert_occurrences == 1
    service.status = 'WARNING'
    record_alert_occurrences(tmp_path, 'nagios', hosts, 5, now=4)
    assert service.alert_occurrences == 2
    record_alert_occurrences(tmp_path, 'zabbix', hosts, 5, now=5)
    assert service.alert_occurrences == 1


def test_failed_monitor_poll_does_not_count_a_reappearance(tmp_path, monkeypatch):
    monkeypatch.setattr(conf, 'configdir', str(tmp_path))
    server_config = Server()
    server_config.name = 'nagios-test'
    server_config.type = 'Nagios'
    server_config.enabled = True
    server = create_server(server_config)
    server.init_http = lambda: None

    host = GenericHost()
    host.name, host.server, host.status = 'web', server.name, 'UP'
    item = GenericService()
    item.server, item.host, item.name, item.status = server.name, host.name, 'HTTP', 'WARNING'
    host.services[item.name] = item

    def collect():
        server.new_hosts = {'web': host}
        return Result()

    server._get_status = collect
    server.get_status()
    assert server.nagitems_filtered['services']['WARNING'][0].alert_occurrences == 1
    server._get_status = lambda: Result(result='ERROR', error='monitor unavailable', status_code=502)
    server.get_status()
    server._get_status = collect
    server.get_status()
    assert server.nagitems_filtered['services']['WARNING'][0].alert_occurrences == 1
