"""
B-140 contract of ticket systems, B-142 confirmed writes, B-157 health of the integrations - all with a simulated system
"""

from datetime import datetime, timedelta
import threading

import pytest

from Nagstamon import integration_health
from Nagstamon.integration_health import MIN_CHECK_SECONDS, Tracker
from Nagstamon.itsm import CAPABILITIES, COMMENT, CREATE, Draft, ItsmError, Policy, READ, Ticket, TicketRef, \
    WRITES, normalize
from Nagstamon.itsm_writes import CONFIRMED, FAILED, UNKNOWN, WriteError, Writes
from tests.itsm_fake import FakeItsm, contract_suite

ALL = Policy(frozenset(WRITES))


@pytest.fixture
def writes(tmp_path):
    found = Writes(tmp_path)
    yield found
    found.close()


# --- B-140

def test_full_and_partial_adapters_pass_the_same_contract():
    full = FakeItsm()
    contract_suite(full, full.add())
    partial = FakeItsm(capabilities=(READ, COMMENT))
    contract_suite(partial, partial.add())


def test_unknown_native_state_is_never_resolved():
    assert normalize('Solucionado', FakeItsm.states) == 'resolved'
    assert normalize('aguardando terceiro', FakeItsm.states) == 'unknown'
    fake = FakeItsm()
    ticket = fake.read(fake.add(native='aguardando terceiro'))
    assert (ticket.state, ticket.native_state) == ('unknown', 'aguardando terceiro')


def test_tickets_are_known_by_platform_instance_and_id():
    one, other = TicketRef('glpi', 'a', '7'), TicketRef('glpi', 'b', '7')
    assert one != other and one.key == 'glpi:a:7'
    assert TicketRef.from_key('jira:x:OPS-1:2') == TicketRef('jira', 'x', 'OPS-1:2')
    with pytest.raises(ValueError):
        TicketRef('gl:pi', 'a', '1')
    with pytest.raises(ValueError):
        Ticket(one, state='done')


def test_errors_never_carry_secrets():
    error = ItsmError('auth', 'https://user:s3cret@itsm.example/api Authorization: Bearer abcdefghijklmnop')
    assert 's3cret' not in str(error) and 'abcdefghijklmnop' not in str(error)
    assert error.permanent and not ItsmError('unavailable').permanent
    with pytest.raises(ValueError):
        ItsmError('whatever')


def test_nothing_is_allowed_by_default(writes):
    fake = FakeItsm()
    with pytest.raises(ItsmError) as error:
        writes.write(fake, Policy(), CREATE, 'k', payload=Draft('t', 'x'))
    assert error.value.kind == 'forbidden' and fake.calls == []
    Policy().check(READ)


# --- B-142

def create(writes, fake, key='create:alert:1', title='disk full'):
    return writes.write(fake, ALL, CREATE, key, payload=Draft(title, 'text'), actor='op', origin='test')


def test_create_is_confirmed_by_reading_again(writes):
    fake = FakeItsm()
    result = create(writes, fake)
    assert result.ok and result.ticket == fake.ref('1')
    assert [state for _, state, _ in writes.steps(writes.get('create:alert:1')['id'])] == \
        ['stored', 'sending', 'sending', 'sending', 'confirmed']


def test_same_key_is_written_once(writes):
    fake = FakeItsm()
    first, second = create(writes, fake), create(writes, fake)
    assert first == second and fake.calls == [CREATE] and len(fake.tickets) == 1
    with pytest.raises(WriteError):
        create(writes, fake, title='other')


def test_lost_answer_after_create_makes_no_second_ticket(writes):
    fake = FakeItsm()
    fake.trouble = ['lost']
    assert create(writes, fake).state == UNKNOWN
    again = create(writes, fake)
    assert again.ok and again.ticket == fake.ref('1')
    assert fake.calls == [CREATE] and len(fake.tickets) == 1


def test_not_done_is_sent_again_once(writes):
    fake = FakeItsm()
    fake.trouble = [500]
    assert create(writes, fake).state == UNKNOWN
    assert create(writes, fake).ok
    assert fake.calls == [CREATE, CREATE] and len(fake.tickets) == 1


def test_restart_in_the_middle(tmp_path):
    fake = FakeItsm()
    first = Writes(tmp_path)
    first.send = lambda adapter, row: (_ for _ in ()).throw(SystemExit)
    with pytest.raises(SystemExit):
        create(first, fake)
    first.close()
    assert fake.calls == []
    second = Writes(tmp_path)
    assert second.get('create:alert:1')['state'] == 'sending'
    assert create(second, fake).ok and len(fake.tickets) == 1
    second.close()


def test_accepted_without_change_is_not_success(writes):
    fake = FakeItsm()
    ref = fake.add()
    fake.trouble = ['ignored']
    assert writes.write(fake, ALL, 'resolve', 'resolve:1', target=ref, payload='fixed').state == UNKNOWN
    fake.trouble = ['ignored']
    assert writes.write(fake, ALL, COMMENT, 'comment:1', target=ref, payload='hello').state == UNKNOWN
    # the comment is certainly not there, so it is sent once more, the transition waits for a person
    assert writes.write(fake, ALL, COMMENT, 'comment:1', target=ref, payload='hello').ok
    assert writes.write(fake, ALL, 'resolve', 'resolve:1', target=ref, payload='fixed').state == UNKNOWN
    assert fake.calls == ['resolve', COMMENT, COMMENT]
    assert writes.cancel('resolve:1', 'op') and writes.get('resolve:1')['state'] == 'cancelled'


def test_refusals_are_never_repeated(writes):
    for code in (401, 403):
        fake = FakeItsm()
        fake.trouble = [code]
        assert create(writes, fake, key=f'k{code}').state == FAILED
        assert create(writes, fake, key=f'k{code}').state == FAILED
        assert fake.calls == [CREATE]


def test_too_many_requests_is_unknown_not_failed(writes):
    fake = FakeItsm()
    fake.trouble = [429]
    assert create(writes, fake).state == UNKNOWN


def test_two_at_the_same_time_make_one_ticket(writes):
    fake = FakeItsm()
    results = []
    threads = [threading.Thread(target=lambda: results.append(create(writes, fake))) for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert len(fake.tickets) == 1 and fake.calls == [CREATE] and all(result.ok for result in results)


def test_transitions_and_relations(writes):
    fake = FakeItsm()
    ref, other = fake.add(), fake.add()
    assert writes.write(fake, ALL, 'close', 'close:1', target=ref, payload='').ok
    assert writes.write(fake, ALL, 'reopen', 'reopen:1', target=ref, payload='again').ok
    assert writes.write(fake, ALL, 'relate', 'relate:1', target=ref, payload=other).state == UNKNOWN
    with pytest.raises(ItsmError):
        writes.write(fake, ALL, COMMENT, 'x', target=TicketRef('other', 'lab', '1'), payload='x')


def test_without_search_a_lost_create_waits_for_a_person(writes):
    fake = FakeItsm(capabilities=(CREATE, READ))
    fake.trouble = ['lost']
    assert create(writes, fake).state == UNKNOWN
    assert create(writes, fake).state == UNKNOWN and fake.calls == [CREATE]


def test_unknown_ones_are_looked_at_later(writes):
    fake = FakeItsm()
    fake.trouble = ['lost']
    create(writes, fake)
    assert writes.check_unknown({('fake', 'lab'): fake}) == 1
    assert writes.get('create:alert:1')['state'] == CONFIRMED


def test_old_finished_writes_are_forgotten(tmp_path):
    now = [1_000_000.0]
    writes = Writes(tmp_path, clock=lambda: now[0])
    fake = FakeItsm()
    fake.trouble = ['lost']
    create(writes, fake, key='open')
    create(writes, fake, key='done')
    now[0] += 91 * 86400
    assert writes.forget_old() == 1 and writes.get('open') and not writes.get('done')
    writes.close()


def test_writes_need_a_local_disk(tmp_path, monkeypatch):
    monkeypatch.setattr('Nagstamon.itsm_writes.is_on_network', lambda folder: True)
    with pytest.raises(WriteError):
        create(Writes(tmp_path), FakeItsm())


# --- B-157

def test_each_failure_shows_only_in_its_integration():
    tracker = Tracker()
    tracker.register('GLPI lab', 'itsm')
    tracker.register('Webhook', 'channel')
    tracker.register('Telegram', 'channel', enabled=False)
    tracker.success('Webhook', 'channel', 0.25)
    tracker.failure('GLPI lab', 'itsm', 'HTTP 401 for https://u:pw@glpi.example/apirest.php')
    tracker.failure('Telegram', 'channel', 'down')
    states = {entry['name']: entry for entry in tracker.snapshot()}
    assert states['GLPI lab']['state'] == 'failing' and 'pw@' not in states['GLPI lab']['error']
    assert states['Webhook']['state'] == 'ok' and states['Webhook']['latency_ms'] == 250
    assert states['Telegram']['state'] == 'off' and states['Telegram']['error'] == ''
    assert tracker.summary() == (1, 2)


def test_check_on_demand_is_limited():
    ticks = [100.0]
    tracker = Tracker(ticks=lambda: ticks[0])
    calls = []
    tracker.register('Store', 'storage', checker=lambda: calls.append(1) or (_ for _ in ()).throw(OSError('read only')))
    assert tracker.check('Store') and not tracker.check('Store')
    ticks[0] += MIN_CHECK_SECONDS
    assert tracker.check('Store') and len(calls) == 2
    assert tracker.snapshot()[0]['error'] == 'read only'
    assert not tracker.check('nothing')


def test_probes_follow_the_problem_text():
    tracker = Tracker()
    problem = ['']
    tracker.register('History', 'storage', probe=lambda: problem[0])
    assert tracker.snapshot()[0]['state'] == 'ok'
    problem[0] = 'disk full'
    assert tracker.snapshot()[0]['state'] == 'failing'


def test_age_is_told():
    now = [datetime(2026, 12, 17, 10)]
    tracker = Tracker(clock=lambda: now[0])
    tracker.success('Webhook', 'channel')
    now[0] += timedelta(minutes=5)
    assert tracker.snapshot()[0]['age_seconds'] == 300


def test_itsm_writes_are_counted(writes):
    integration_health.tracker.forget('fake lab')
    fake = FakeItsm()
    fake.trouble = [401]
    create(writes, fake)
    entry = [one for one in integration_health.tracker.snapshot() if one['name'] == 'fake lab'][0]
    assert entry['state'] == 'failing' and entry['kind'] == 'itsm'
    integration_health.tracker.forget('fake lab')


def test_capabilities_are_known():
    assert set(WRITES) < set(CAPABILITIES)


def test_health_tells_integrations_apart_from_status(tmp_path):
    from Nagstamon import agent_api, health
    integration_health.tracker.failure('Webhook test', 'channel', 'HTTP 500')
    try:
        api = agent_api.AgentApi({}, tmp_path, {}, '3.x')
        data = api.get_health()
        assert data['status'] == 'ok'
        assert any(entry['name'] == 'Webhook test' and entry['state'] == 'failing' for entry in data['integrations'])
        assert 'integrations' in health.heartbeat_data({}, None)
        assert 'Webhook test: failing - HTTP 500' in integration_health.describe_all()
    finally:
        integration_health.tracker.forget('Webhook test')


def test_delivery_failures_reach_the_tracker(tmp_path):
    from Nagstamon.deliveries import Deliveries, DeliveryError

    class Broken:
        edits, single = False, True

        def fit(self, entries, previous):
            return 1

        def send(self, target, entries, previous):
            raise DeliveryError('HTTP 503')

    integration_health.tracker.forget('Webhook')
    queue = Deliveries(tmp_path)
    queue.add('webhook', 'https://x.example', [{'id': '1', 'summary': 's', 'urgent': False, 'payload': {}}])
    queue.senders['webhook'] = Broken()
    queue.deliver('webhook')
    entry = [one for one in integration_health.tracker.snapshot() if one['name'] == 'Webhook'][0]
    assert entry['state'] == 'failing' and entry['error'] == 'HTTP 503'
    integration_health.tracker.forget('Webhook')
    queue.stop(0)


# --- a ticket which was not created does not block its alert

@pytest.fixture
def desk(tmp_path, monkeypatch):
    from types import SimpleNamespace
    from Nagstamon import itsm_writes, ticket_links, tickets
    fake = FakeItsm()
    monkeypatch.setattr(tickets, 'get_adapter', lambda *_, **__: fake)
    conf = SimpleNamespace(configdir=str(tmp_path))
    yield fake, lambda text='text': tickets.create(conf, ('m', 'web1', 'HTTP'), 'title', text, 'ana', 'fake')
    itsm_writes.stop_writes()
    ticket_links._links.clear()


@pytest.mark.parametrize('text', ['text', 'other text'])
def test_refused_ticket_can_be_asked_for_again(desk, text):
    fake, ask = desk
    fake.trouble = [401, 403]
    assert ask().state == FAILED and ask().state == FAILED
    assert ask(text).ok and len(fake.tickets) == 1


def test_changed_text_after_no_answer_is_sent_if_nothing_was_created(desk):
    fake, ask = desk
    fake.trouble = [500]
    assert ask('since 5m').state == UNKNOWN
    result = ask('since 9m')
    assert result.ok and len(fake.tickets) == 1 and 'since 9m' in str(fake.tickets)


def test_changed_text_after_a_lost_answer_finds_the_first_ticket(desk):
    fake, ask = desk
    fake.trouble = ['lost']
    assert ask('since 5m').state == UNKNOWN
    assert ask('since 9m').ok and fake.calls == [CREATE] and len(fake.tickets) == 1


def test_created_ticket_is_linked_even_if_it_can_not_be_read(desk, tmp_path, monkeypatch):
    from Nagstamon.ticket_links import get_links
    fake, ask = desk

    def read(ref):
        raise ItsmError('unavailable', 'down')
    monkeypatch.setattr(fake, 'read', read)
    assert ask().ok
    assert [link['ticket'] for link in get_links(str(tmp_path)).get(('m', 'web1', 'HTTP'))] == ['fake:lab:1']
