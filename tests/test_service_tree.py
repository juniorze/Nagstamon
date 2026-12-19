"""
B-090 tree of the current alerts: worst state on top, not mapped and stale sources stay visible
"""

from Nagstamon.catalog import Catalog, check
from Nagstamon.service_tree import build, NOT_MAPPED

CATALOG = Catalog(check({'schema': 1, 'customers': [{'id': 'a', 'name': 'Alpha'}], 'systems': [
    {'id': 'shop', 'name': 'Shop', 'environment': 'production', 'customer': 'a', 'match': [{'host': '^web'}]}]}))


def names(node):
    return [child['name'] for child in node['children']]


def test_tree_levels_and_worst_state():
    root = build([('zbx', 'web1', 'disk', 'WARNING'), ('zbx', 'web1', 'cpu', 'CRITICAL'),
                  ('zbx', 'db9', '', 'DOWN')], CATALOG, {'zbx': 'OK'})
    assert root['status'] == 'DOWN' and root['count'] == 3
    alpha = root['children'][1]
    assert alpha['name'] == 'Alpha' and alpha['status'] == 'CRITICAL'
    host = alpha['children'][0]['children'][0]['children'][0]
    assert host['name'] == 'web1 (zbx)' and names(host) == ['cpu', 'disk']


def test_not_mapped_stays_visible():
    root = build([('zbx', 'db9', '', 'DOWN')], CATALOG, {})
    environment = root['children'][0]['children'][0]
    assert environment['name'] == NOT_MAPPED and environment['children'][0]['name'] == NOT_MAPPED


def test_stale_source_is_never_fine():
    root = build([], CATALOG, {'zbx': 'STALE', 'nag': 'OK'})
    assert names(root) == ['zbx'] and root['status'] == 'UNKNOWN'
    assert 'not current' in root['children'][0]['note'] and root['count'] == 0
