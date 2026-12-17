"""
steps of a runbook one after the other: conditions, failures, undoing and safe stops
"""

import pytest

from Nagstamon import chains
from Nagstamon.catalog import CatalogError
from Nagstamon.chains import Chain
from Nagstamon.runbooks import check_parameters, check_runbook, get_content, RunbookError
from test_runbooks import lab, runbook, TARGET  # noqa: F401 - a fixture


def ack(**others):
    return {'kind': 'acknowledge', 'comment': 'seen', **others}


def script(rule='restart', **others):
    return {'kind': 'script', 'rule': rule, **others}


def make(lab, *steps, start=0, **values):  # noqa: F811
    stored = lab.library.save({**lab.library.get(lab.id), 'steps': list(steps)})
    lab.library.release(stored['id'], 'ana')
    now = [0]

    def sleep(seconds):
        now[0] += seconds
    chain = Chain(lab.runner, lab.id, start, TARGET, values, 'ana', sleep, lambda: now[0])
    chain.now = now
    return chain


def go(chain, *results):
    """
    results are those of the monitor or script, one for every executed step
    """
    waiting, executed = list(results), []
    validate, execute = chain.runner.validate, chain.runner.execute

    def note(approval, identifier, number, *others, **more):
        answer = execute(approval, identifier, number, *others, **more)
        executed.append(number + 1)
        return answer
    chain.runner.validate = lambda result: waiting[len(executed) - 1] if waiting else validate(result)
    chain.runner.execute = note
    try:
        chain.approve()
        chain.run()
    finally:
        del chain.runner.validate, chain.runner.execute
    return executed


def states(chain):
    return [chain.states[number] for number in sorted(chain.states)]


@pytest.mark.parametrize('steps, text', (
    ([ack(needs='1')], 'step before'), ([ack(), ack(needs='x')], 'numbers'), ([ack(), ack(when='maybe')], 'when'),
    ([{'kind': 'manual', 'text': 'x'}, ack(needs='1')], 'step before'), ([ack(), ack(undoes=2)], 'step before'),
    ([ack(), ack(undoes=1), ack(undoes=1)], 'only one'), ([ack(), ack(undoes=1, needs='1')], 'other conditions'),
    ([ack(), ack(when='failure')], '"needs"'), ([ack(), ack(when='failure', needs='1')], 'continue'),
    ([ack(wait=0)], 'wait'), ([ack(on_failure='hope')], 'on_failure')))
def test_wrong_order_is_refused(steps, text):
    with pytest.raises(CatalogError, match=text):
        check_runbook(runbook(steps=steps))


def test_usual_steps_stay_the_same():
    """
    otherwise what was released before would have to be released again
    """
    content = get_content(check_runbook(runbook()))
    known = {'kind', 'text', 'comment', 'hours', 'minutes', 'rule'}
    assert all(set(step) <= known for step in content['steps'])
    assert set(content['parameters'][0]) == {'name', 'default', 'pattern'}


def test_typed_parameters():
    book = check_runbook(runbook(parameters=[{'name': 'n', 'type': 'number', 'default': '1'},
                                             {'name': 'b', 'type': 'yes/no', 'default': 'no'}]))
    assert check_parameters(book, {'n': '-2.5', 'b': 'yes'}) == {'n': '-2.5', 'b': 'yes'}
    for wrong in ({'n': '1;2'}, {'n': '٣'}, {'b': 'maybe'}):
        with pytest.raises(RunbookError):
            check_parameters(book, wrong)
    with pytest.raises(CatalogError, match='type'):
        check_runbook(runbook(parameters=[{'name': 'n', 'type': 'date'}]))


def test_everything_works(lab):  # noqa: F811
    chain = make(lab, ack(), script(), {'kind': 'recheck'}, ticket='42')
    text = chain.describe()
    assert 'Step 1' in text and "'42'" not in text and '42' in text and 'Only if step 2 succeeded' in text
    assert lab.monitor.sent == []
    assert go(chain, 'confirmed', 'succeeded', 'alert still exists') == [1, 2, 3]
    assert states(chain) == ['ok'] * 3 and chain.outcome == 'All steps are done.' and not chains.active
    assert [entry['outcome'] for entry in lab.log] == ['approved'] * 3 + ['confirmed', 'started', 'confirmed']


def test_ends_before_something_by_hand(lab):  # noqa: F811
    steps = [ack(), {'kind': 'manual', 'text': 'x'}, {'kind': 'recheck'}]
    assert make(lab, *steps).numbers == [0] and make(lab, *steps, start=2).numbers == [2]
    with pytest.raises(RunbookError, match='Begin with'):
        make(lab, *steps, start=1)
    with pytest.raises(RunbookError, match='begin earlier'):
        make(lab, ack(), script(), {'kind': 'recheck', 'needs': '1'}, start=1)


def test_failure_at_the_beginning_stops(lab):  # noqa: F811
    chain = make(lab, script(), ack())
    assert go(chain, 'failed') == [1] and states(chain) == ['failed', 'skipped']
    assert 'after a failure' in chain.outcome and lab.monitor.sent == []


def test_failure_in_the_middle_is_undone(lab):  # noqa: F811
    undo = {'kind': 'recheck', 'undoes': 1}
    chain = make(lab, script(), ack(), script(on_failure='undo'), {'kind': 'recheck'}, undo)
    assert 'Can be undone by step 5' in chain.describe()
    assert go(chain, 'succeeded', 'confirmed', 'not_recovered', 'alert still exists') == [1, 2, 3, 5]
    assert states(chain) == ['undone', 'ok', 'failed', 'skipped'] and 'except 2' in chain.outcome


def test_failure_while_undoing(lab):  # noqa: F811
    chain = make(lab, script(), script(undoes=1), script(on_failure='undo'))
    assert go(chain, 'succeeded', 'failed', 'failed') == [1, 3, 2]
    assert 'could not be undone' in chain.outcome and states(chain) == ['ok', 'failed']


def test_nothing_is_undone_without_a_failure(lab):  # noqa: F811
    chain = make(lab, script(), script(undoes=1))
    assert go(chain, 'succeeded') == [1] and states(chain) == ['ok']


def test_other_way_after_a_failure(lab):  # noqa: F811
    steps = script(on_failure='continue'), {'kind': 'recheck'}, ack(needs='1', when='failure'), script(needs='3')
    chain = make(lab, *steps)
    assert go(chain, 'failed', 'confirmed', 'succeeded') == [1, 3, 4]
    assert states(chain) == ['failed', 'skipped', 'ok', 'ok']
    chain = make(lab, *steps)
    assert go(chain, 'succeeded', 'alert still exists') == [1, 2] and states(chain) == ['ok', 'ok', 'skipped', 'skipped']


@pytest.mark.parametrize('result', ('unknown', 'unverifiable', 'checking'))
def test_what_is_not_known_never_goes_on(lab, result):  # noqa: F811
    chain = make(lab, script(on_failure='continue', wait=30), ack())
    assert go(chain, result) == [1] and states(chain) == ['unknown', 'skipped'] and 'have a look' in chain.outcome
    assert chain.now[0] == (30 if result == 'checking' else 0)


def test_recovered_alert_ends_it(lab):  # noqa: F811
    chain = make(lab, ack(), script())
    chain.sleep = lambda seconds: lab.monitor.hosts['web1'].services.pop('HTTP', None)
    validate = lab.runner.validate
    lab.runner.validate = lambda result: 'checking' if 'HTTP' in lab.monitor.hosts['web1'].services else 'recovered'
    chain.approve()
    assert 'alert is over' in chain.run() and states(chain) == ['ok', 'skipped']
    lab.runner.validate = validate


@pytest.mark.parametrize('change', (
    lambda lab: setattr(lab.service, 'status', 'WARNING'), lambda lab: lab.script.write_text('other'),
    lambda lab: setattr(lab.conf, 'runbooks_access', 'read'), lambda lab: setattr(lab.monitor, 'source_state', 'ERROR')))
def test_change_between_two_steps_is_denied(lab, change):  # noqa: F811
    chain = make(lab, ack(), script(on_failure='continue'), {'kind': 'recheck', 'needs': '1'})
    chain.runner.validate = lambda result: (change(lab), 'confirmed')[1]
    chain.approve()
    assert 'not what was approved' in chain.run()
    del chain.runner.validate
    assert states(chain) == ['ok', 'denied', 'skipped'] and len(lab.monitor.sent) == 1


def test_own_acknowledgement_is_no_change(lab):  # noqa: F811
    chain = make(lab, ack(), script())
    chain.runner.validate = lambda result: setattr(lab.service, 'acknowledged', True) or 'confirmed'
    chain.approve()
    assert chain.run() == 'All steps are done.'
    del chain.runner.validate


def test_stop_and_only_one_at_a_time(lab):  # noqa: F811
    chain, other = make(lab, ack(), script()), make(lab, ack(), script())

    def sleep(seconds):
        with pytest.raises(RunbookError, match='already executed'):
            other.run()
        chains.stop_chains()
    chain.sleep = sleep
    assert go(chain, 'checking') == [1]
    assert states(chain) == ['unknown', 'skipped'] and chains.get_active(TARGET) is None


def test_not_approved(lab):  # noqa: F811
    chain = make(lab, ack())
    assert 'not what was approved' in chain.run() and lab.monitor.sent == []
    lab.conf.runbooks_access = 'read'
    with pytest.raises(Exception, match='only be read'):
        chain.approve()
