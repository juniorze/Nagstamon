"""
incidents: alerts of one system from several monitors, storms, changes, inhibited and similar ones
"""

from datetime import datetime
from threading import Thread

import pytest

from Nagstamon.catalog import Catalog, check
from Nagstamon.deploys import get_deploys
from Nagstamon.incidents import IncidentError, Incidents, INCIDENTS_FILE

from test_history import alerts, Clock

MINUTE = 60


class Conf:
    incidents_enabled = True
    incident_minutes = 15
    storm_alerts = 0
    inhibit_enabled = False
    priority_rules = ''
    gmud_downtime_rules = '[]'

    def __init__(self, **others):
        self.__dict__.update(others)


def system(name, host, environment='production', **others):
    return {'id': name.lower(), 'name': name, 'environment': environment,
            'match': [{'monitor': '', 'host': host, 'service': ''}], **others}


SYSTEMS = (system('Shop', '^shop', depends_on=[{'system': 'db', 'verified': True}]), system('Db', '^db'),
           system('Shop', '^qa', 'test') | {'id': 'qa'})


class Lab:
    def __init__(self, folder, systems=SYSTEMS, conf=None, **others):
        self.clock, self.conf, self.folder = Clock(), conf or Conf(), folder
        self.catalog = Catalog(check({'schema': 1, 'systems': list(systems), **others}))
        self.incidents = Incidents(folder, self.clock)
        for monitor in 'm', 'n':
            self.see(monitor)

    def see(self, monitor, *found, after=MINUTE):
        self.clock.now += after
        self.incidents.observe(monitor, alerts(*found), self.conf, self.catalog)
        return self.incidents.all()


def alert(host, status='CRITICAL', service='', message='text'):
    return host, service, status, message


@pytest.fixture
def lab(tmp_path):
    return Lab(tmp_path)


def names(incident):
    return sorted(f'{member["monitor"]}:{member["host"]}' for member in incident['members'])


def test_two_monitors_one_incident(lab):
    lab.see('m', alert('shop1'))
    found, = lab.see('n', alert('shop2'))
    assert names(found) == ['m:shop1', 'n:shop2'] and found['state'] == 'new'
    assert 'Shop (production)' in found['members'][0]['reason'] and '15 minutes' in found['members'][1]['reason']


def test_environments_systems_and_unknown_ones_stay_apart(lab):
    found = lab.see('m', alert('shop1'), alert('qa1'), alert('db'), alert('other'))
    assert sorted(map(names, found)) == [['m:db'], ['m:qa1'], ['m:shop1']]


def test_too_late_for_the_same_incident(lab):
    lab.see('m', alert('shop1'))
    assert len(lab.see('m', alert('shop1'), alert('shop2'), after=16 * MINUTE)) == 2


def test_repetition_counts_and_return_is_new(lab):
    lab.see('m', alert('shop1'))
    found, = lab.see('m', alert('shop1'))
    member, = found['members']
    assert member['count'] == 2 and member['seen'] == lab.clock.now
    found, = lab.see('m')
    assert found['state'] == 'resolved'
    # soon after it, so it belongs to the same incident, but it is another occurrence
    found, = lab.see('m', alert('shop1'))
    assert found['state'] != 'resolved' and [member['count'] for member in found['members']] == [2, 1]


def test_replay_changes_nothing(lab, tmp_path):
    lab.see('m', alert('shop1'), alert('shop1', service='disk'))
    before = lab.incidents.all()
    again = Incidents(tmp_path, lab.clock)
    again.observe('m', alerts(alert('shop1'), alert('shop1', service='disk')), lab.conf, lab.catalog)
    after = again.all()
    assert [entry['id'] for entry in after] == [entry['id'] for entry in before]
    assert len(after[0]['members']) == 2


def test_order_of_monitors_does_not_matter(tmp_path):
    results = []
    for order in ('mn', 'nm'):
        folder = tmp_path / order
        folder.mkdir()
        lab = Lab(folder)
        for monitor in order:
            found = lab.see(monitor, alert('shop-' + monitor))
        results.append(list(map(names, found)))
    assert results[0] == results[1]


def test_concurrent_monitors(lab):
    threads = [Thread(target=lab.incidents.observe, args=(f'm{number}', alerts(), lab.conf, lab.catalog))
               for number in range(8)]
    for hosts in ((), ('shop1',)):
        threads = [Thread(target=lab.incidents.observe, args=(
            f'm{number}', alerts(*map(alert, hosts)), lab.conf, lab.catalog)) for number in range(8)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
    found, = lab.incidents.all()
    assert len(found['members']) == 8


def test_split_and_merge_stay(lab):
    found, = lab.see('m', alert('shop1'), alert('shop2'))
    lab.incidents.split(found['id'], [found['members'][0]['id']])
    assert len(lab.see('m', alert('shop1'), alert('shop2'))) == 2
    newest = max(lab.incidents.all(), key=lambda entry: entry['created'])['id']
    lab.incidents.change(newest, diagnosis={'runbook': 'Disk'})
    lab.incidents.merge([entry['id'] for entry in lab.incidents.all()])
    found, = lab.see('m', alert('shop1'), alert('shop2'))
    assert found['diagnosis'] == {'runbook': 'Disk'}
    assert len(found['members']) == 2 and 'by hand' in ' '.join(member['reason'] for member in found['members'])
    lab.see('m', alert('db'), alert('qa1'))
    with pytest.raises(IncidentError, match='environment'):
        lab.incidents.merge([entry['id'] for entry in lab.incidents.all()])


def test_life_cycle(lab):
    found, = lab.see('m', alert('shop1'))
    lab.incidents.look_at(found['id'])
    assert lab.incidents.get(found['id'])['state'] == 'open'
    found, = lab.see('m', (*alert('shop1'), {'acknowledged': True}))
    assert found['state'] == 'acknowledged'
    lab.incidents.change(found['id'], working=True)
    assert lab.incidents.get(found['id'])['state'] == 'in treatment'
    lab.incidents.close(found['id'])
    assert lab.incidents.get(found['id'])['state'] == 'closed'


def test_nothing_is_stored_while_it_is_off(tmp_path):
    lab = Lab(tmp_path, conf=Conf(incidents_enabled=False))
    assert lab.see('m', alert('shop1')) == [] and not (tmp_path / INCIDENTS_FILE).exists()


def test_broken_file_is_kept(lab, tmp_path):
    lab.see('m', alert('shop1'))
    (tmp_path / INCIDENTS_FILE).write_text('{', encoding='utf-8')
    assert Incidents(tmp_path, lab.clock).all() == []
    assert (tmp_path / 'incidents.broken.json').exists()


def test_storm_begins_and_ends_once(tmp_path):
    lab = Lab(tmp_path, conf=Conf(storm_alerts=4))
    shops = [alert(f'shop{number}') for number in range(4)]
    lab.see('m', *shops[:1])
    assert lab.incidents.storms() == []
    lab.see('m', *shops)
    storm, = lab.incidents.storms()
    assert storm['scope'] == 'Shop (production)' and storm['alerts'] == 4
    # one less is no end
    lab.see('m', *shops, after=3 * MINUTE)
    lab.see('m', *shops, after=1.5 * MINUTE)
    assert len(lab.incidents.storms()) == 1
    lab.see('m', *shops, after=10 * MINUTE)
    assert lab.incidents.storms() == []


def test_no_storm_out_of_what_was_there_before(tmp_path):
    lab = Lab(tmp_path, conf=Conf(storm_alerts=2))
    lab.see('new', *(alert(f'shop{number}') for number in range(5)))
    assert lab.incidents.storms() == []


def minute(seconds):
    return datetime.fromtimestamp(seconds).strftime('%Y-%m-%d %H:%M')


@pytest.mark.parametrize('start, end, text', [
    (-10, 10, 'during'), (-60, -30, 'after the end'), (-300, -121, None), (5, 10, None), (0, 5, 'during')])
def test_changes(tmp_path, start, end, text):
    # a full minute
    begin = Clock.now // 60 * 60 + 600
    change = {'number': 'CHG1', 'start': minute(begin + start * 60), 'end': minute(begin + end * 60),
              'systems': ['db'], 'note': ''}
    lab = Lab(tmp_path, changes=[change])
    lab.clock.now = begin - MINUTE
    found, = lab.see('m', alert('shop1'))
    evidence = lab.incidents.find_changes(found['id'], lab.conf, lab.catalog)
    if text:
        assert text in evidence[0] and 'CHG1' in evidence[0] and 'Db' in evidence[0] and 'no proof' in evidence[0]
    else:
        assert evidence == []


@pytest.mark.parametrize('minutes, environment, found', [
    (30, 'production', True), (121, 'production', False), (-5, 'production', False), (30, 'test', False)])
def test_deploys(tmp_path, minutes, environment, found):
    lab = Lab(tmp_path)
    incident, = lab.see('m', alert('shop1'))
    deploys = get_deploys(tmp_path)
    deploys.add({'id': '1', 'source': 'ci', 'service': 'Db', 'version': '7', 'environment': environment, 'url': '',
                 'time': lab.clock.now - minutes * 60, 'digest': ''})
    evidence = lab.incidents.find_changes(incident['id'], lab.conf, lab.catalog)
    assert bool(evidence) == found
    if found:
        assert 'Deploy of Db 7' in evidence[0] and 'told by ci' in evidence[0] and 'no proof' in evidence[0]


# --- inhibited notifications

@pytest.fixture
def quiet(tmp_path):
    return Lab(tmp_path, conf=Conf(inhibit_enabled=True))


def reason(lab, host='shop1'):
    return lab.incidents.why_inhibited('m', host, '')


def test_secondary_alert_waits_for_the_cause(quiet):
    quiet.see('m', alert('db'), alert('shop1'))
    assert 'Db (production)' in reason(quiet) and reason(quiet, 'db') == ''
    quiet.see('m', alert('shop1'))
    assert reason(quiet) == ''


def test_inhibition_ends(quiet):
    both = alert('db'), alert('shop1', 'WARNING')
    quiet.see('m', *both)
    assert reason(quiet)
    quiet.see('m', both[0], alert('shop1', 'CRITICAL'))
    assert reason(quiet) == ''
    # it has been told, so it stays so
    quiet.see('m', *both)
    assert reason(quiet) == ''


def test_inhibition_expires_or_is_overruled(quiet):
    both = alert('db'), alert('shop1'), alert('shop2')
    quiet.see('m', *both)
    quiet.incidents.overrule('m', 'shop1', '')
    quiet.see('m', *both)
    assert reason(quiet) == '' and reason(quiet, 'shop2')
    quiet.see('m', *both, after=61 * MINUTE)
    assert reason(quiet, 'shop2') == ''


def test_what_is_never_inhibited(tmp_path):
    import json
    for number, (conf, systems) in enumerate((
            (Conf(), SYSTEMS),
            # P1
            (Conf(inhibit_enabled=True, priority_rules=json.dumps(
                [{'monitor': '', 'host': 'shop', 'service': '', 'impact': 'high'}])), SYSTEMS),
            # only a suggestion
            (Conf(inhibit_enabled=True), (system('Shop', '^shop', depends_on=[{'system': 'db', 'verified': False}]),
                                          SYSTEMS[1])),
            # nobody knows which one is the cause
            (Conf(inhibit_enabled=True), (SYSTEMS[0], system('Db', '^db', depends_on=[
                {'system': 'shop', 'verified': True}]))))):
        folder = tmp_path / str(number)
        folder.mkdir()
        lab = Lab(folder, systems, conf)
        lab.see('m', alert('db'), alert('shop1'))
        assert reason(lab) == reason(lab, 'db') == '', number


def test_cause_of_a_silent_monitor_does_not_count(quiet):
    quiet.see('n', alert('db'))
    quiet.see('m', alert('shop1'))
    assert reason(quiet)
    quiet.see('m', alert('shop1'), after=11 * MINUTE)
    assert reason(quiet) == ''


# --- similar ones

def test_similar_incidents(lab):
    first, = lab.see('m', alert('shop1', message='connection pool exhausted'))
    lab.incidents.change(first['id'], review={'cause': 'too few connections', 'solution': 'raise the limit'})
    lab.see('m', alert('db', message='disk full'))
    found = {names(entry)[0]: entry for entry in lab.see('m', alert('shop9', message='connection pool exhausted'),
                                                         after=100 * MINUTE)}
    similar = lab.incidents.find_similar(found['m:shop9']['id'], lab.catalog)
    assert [entry['id'] for entry in similar] == [first['id']]
    assert similar[0]['solution'] == 'raise the limit' and 0 < similar[0]['relevance'] <= 100
    assert 'same system' in similar[0]['why'] and 'message' in similar[0]['why']


# --- what it means for notifications

def test_inhibited_alert_is_told_when_the_cause_is_over(tmp_path, monkeypatch):
    from Nagstamon import incidents as module, notifier
    from Nagstamon.deliveries import Deliveries
    from test_deliveries import settings
    conf = settings(tmp_path, incidents_enabled=True, inhibit_enabled=True)
    lab = Lab(tmp_path, conf=conf)
    monkeypatch.setitem(module._incidents, conf.configdir, lab.incidents)
    queue = Deliveries(tmp_path, lab.clock)

    def collect(*found):
        lab.see('m', *found)
        before = len(queue.latest(1000))
        notifier.observe('m', alerts(*found), conf, queue)
        queue.persist()
        rows = queue.latest(1000)
        return [(row['payload']['event'], row['payload']['host']) for row in rows[:len(rows) - before]]
    try:
        collect()
        assert collect(alert('db'), alert('shop1')) == [('opened', 'db')]
        assert sorted(collect(alert('shop1'))) == [('opened', 'shop1'), ('resolved', 'db')]
        # in a storm only P1 does not wait
        conf.storm_alerts = 2
        collect(alert('shop1'), alert('shop2'), alert('shop3'))
        assert queue.window == 60 and not any(row['urgent'] for row in queue.latest(2))
    finally:
        queue.stop(0)


def test_stage_of_the_incident_stays_beside_its_state(lab):
    found, = lab.see('m', alert('shop1'))
    assert found['stage'] == 'new'
    lab.incidents.set_stage(found['id'], 'waiting')
    changed = lab.incidents.get(found['id'])
    assert (changed['stage'], changed['state']) == ('waiting', 'new')
    with pytest.raises(IncidentError):
        lab.incidents.set_stage(found['id'], 'nonsense')
    assert lab.incidents.get(found['id'])['stage'] == 'waiting'


def test_hypotheses_known_cause(lab):
    lab.see('m', alert('db'))
    found = lab.see('m', alert('db'), alert('shop1'))
    shop = next(entry for entry in found if entry['system'] == 'shop')
    hypotheses = lab.incidents.hypotheses(shop['id'], lab.conf, lab.catalog)
    assert hypotheses[0]['strength'] == 'likely' and 'Db' in hypotheses[0]['cause']
    assert any('min before' in signal for signal in hypotheses[0]['signals'])


def test_hypotheses_say_when_there_is_no_evidence(lab):
    found, = lab.see('m', alert('shop1', 'WARNING'))
    hypotheses = lab.incidents.hypotheses(found['id'], lab.conf, lab.catalog)
    assert hypotheses[-1]['strength'] == 'no evidence' and hypotheses[-1]['against']
    assert all(entry['strength'] != 'likely' for entry in hypotheses)


def test_hypothesis_corrected_by_the_analyst(lab):
    lab.see('m', alert('db'))
    found = lab.see('m', alert('db'), alert('shop1'))
    shop = next(entry for entry in found if entry['system'] == 'shop')
    cause = lab.incidents.hypotheses(shop['id'], lab.conf, lab.catalog)[0]['cause']
    lab.incidents.judge_hypothesis(shop['id'], cause, False, 'ana', 'db was fine')
    again = lab.incidents.hypotheses(shop['id'], lab.conf, lab.catalog)
    judged = next(entry for entry in again if entry['cause'] == cause)
    assert judged['verdict'] == {'right': False, 'by': 'ana', 'note': 'db was fine', 'at': judged['verdict']['at']}
    # a wrong one goes to the end
    assert again[0]['cause'] != cause
