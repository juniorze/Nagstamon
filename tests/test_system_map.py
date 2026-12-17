"""
places of the systems on the map, without a window
"""

from Nagstamon.catalog import Catalog, check
from Nagstamon.system_map import get_states, make_map


def make(*relations, names='abcdef', suggested=()):
    systems = [{'id': name, 'name': name.upper(), 'match': [{'host': f'^{name}'}],
                'environment': 'test' if name == 'f' else 'production',
                'depends_on': [{'system': target, 'verified': (source, target) not in suggested}
                               for source, target in relations if source == name]} for name in names]
    return Catalog(check({'schema': 1, 'systems': systems}))


def heights(found):
    return {name: node['y'] for name, node in found['nodes'].items()}


def test_what_is_needed_stands_below():
    found = make_map(make('ab', 'bc', 'ac', 'dc', suggested=[('a', 'c')]), environment='production')
    assert heights(found) == {'a': 0, 'd': 0, 'b': 1, 'c': 2, 'e': 3}
    spots = [(node['x'], node['y']) for node in found['nodes'].values()]
    assert len(set(spots)) == len(spots)
    assert {(edge['from'], edge['to']): edge['verified'] for edge in found['edges']} == {
        ('a', 'b'): True, ('b', 'c'): True, ('a', 'c'): False, ('d', 'c'): True}


def test_circle_and_missing_system():
    found = make_map(make('ab', 'bc', 'cb', 'cx'))
    levels = heights(found)
    assert levels['a'] < levels['b'] == levels['c'] < levels['x']
    assert found['nodes']['x']['missing'] and not found['nodes']['a']['missing']
    assert {(edge['from'], edge['to']) for edge in found['edges'] if edge['circle']} == {('b', 'c'), ('c', 'b')}


def test_only_around_one_system():
    catalog = make('ab', 'bc', 'db', 'ef')
    assert set(make_map(catalog, 'b')['nodes']) == {'a', 'b', 'c', 'd'}
    # its neighbours only, and not what else needs the same
    assert set(make_map(catalog, 'a')['nodes']) == {'a', 'b', 'c'}
    assert set(make_map(catalog, 'e')['nodes']) == {'e', 'f'}
    # something missing which only a system above needs does not belong here
    catalog = make('ab', 'ax', 'by')
    assert set(make_map(catalog, 'b')['nodes']) == {'a', 'b', 'y'}
    assert set(make_map(catalog, 'unknown')['nodes']) == set('abcdefxy')


def test_empty_one_and_long_chain():
    assert make_map(Catalog()) == {'nodes': {}, 'edges': []}
    names = [f's{number}' for number in range(1000)]
    systems = [{'id': name, 'name': name, 'depends_on': [{'system': other, 'verified': True}]}
               for name, other in zip(names, names[1:] + ['s0'])]
    found = make_map(Catalog(check({'schema': 1, 'systems': systems})))
    assert len(found['nodes']) == 1000 and all(edge['circle'] for edge in found['edges'])


def test_state_is_the_own_one():
    alerts = [('m', 'b1', '', 'DOWN'), ('m', 'b1', 'x', 'WARNING'), ('m', 'c1', 'x', 'WARNING'), ('m', 'z', '', 'DOWN')]
    assert get_states(make('ab'), alerts) == {'b': 'not working', 'c': 'has alerts'}
