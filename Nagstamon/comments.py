# encoding: utf-8

# Nagstamon - Nagios status monitor for your desktop
# Copyright (C) 2008-2026 Henri Wahl <henri@nagstamon.de> et al.
#
# This program is free software; you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation; either version 2 of the License, or
# (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU General Public License for more details.
#
# You should have received a copy of the GNU General Public License
# along with this program; if not, write to the Free Software
# Foundation, Inc., 51 Franklin Street, Fifth Floor, Boston, MA  02110-1301, USA

"""
Comments which were written in the monitor about a host or service, only to be read

No GUI imports here: this module must stay importable without Qt.
"""

import time
from dataclasses import dataclass
from unicodedata import category

from packaging import version

# texts of the column if there is no comment to be shown
NO_COMMENT = '-'
UNAVAILABLE = '(unavailable)'
NOT_SUPPORTED = '(not supported)'
# a monitor does not always tell who it was
UNKNOWN_AUTHOR = '(unknown)'


@dataclass(frozen=True)
class Comment:
    # as written by the monitor, which may be in another timezone
    date: str
    author: str
    text: str


def clean(text):
    """
    one line without invisible characters, which could pretend something else when pasted somewhere
    """
    return ''.join(character for character in ' '.join(str(text or '').split()) if category(character)[0] != 'C')


def author_of(comment):
    return clean(comment.author) or UNKNOWN_AUTHOR


def plain_text(comments):
    """
    comments to be copied, one per line
    """
    return '\n'.join(f'{clean(comment.date)}  {author_of(comment)}: {clean(comment.text)}'.strip()
                     for comment in comments)


def latest_comment(server, item):
    """
    text of the column for one host or service
    """
    if not server.HAS_COMMENTS:
        return NOT_SUPPORTED
    if server.comments_failed:
        return UNAVAILABLE
    if server.comments is None:
        # not asked for yet
        return ''
    comments = server.comments.get(server.comment_key(item))
    return f'{author_of(comments[0])}: {clean(comments[0].text)}' if comments else NO_COMMENT


def nagios_comments(page):
    """
    comments of hosts and services in the parsed page extinfo.cgi?type=3, newest first
    """
    tables = page.find_all('table', class_='comment')
    if not tables:
        raise ValueError('the monitor shows no table of comments')
    found = {}
    for table in tables:
        rows = table.find_all('tr')
        names = [cell.get_text(strip=True) for cell in rows[0].find_all(['th', 'td'])]
        for row in rows[1:]:
            cells = dict(zip(names, (cell.get_text() for cell in row.find_all('td', recursive=False))))
            # there is only one cell if there are no comments
            if 'Comment ID' in cells:
                key = cells['Host Name'].strip(), cells.get('Service', '').strip()
                found.setdefault(key, []).append((int(cells['Comment ID']), Comment(
                    date=cells['Entry Time'], author=cells['Author'], text=cells['Comment'])))
    # the format of dates depends on the configuration of Nagios, its numbers always grow
    return {key: [comment for _, comment in sorted(entries, key=lambda entry: entry[0], reverse=True)]
            for key, entries in found.items()}


def zabbix_comments(items, api_version, request, chunk_size=200):
    """
    comments by event id, request(method, parameters) asks the API
    """
    eventids = sorted({str(item.eventid) for item in items} - {'', '0', '-1'})
    select = 'selectAcknowledges' if version.parse(api_version) >= version.parse('7.0') else 'select_acknowledges'
    found = {}
    for start in range(0, len(eventids), chunk_size):
        for event in request('event.get', {'output': ['eventid'], select: 'extend',
                                           'eventids': eventids[start:start + chunk_size]}):
            entries = sorted(event['acknowledges'], key=lambda entry: int(entry['clock']), reverse=True)
            found[event['eventid']] = [
                Comment(date=time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(int(entry['clock']))),
                        author=entry.get('username') or entry.get('alias') or
                        f"{entry.get('name', '')} {entry.get('surname', '')}".strip(),
                        text=entry['message'])
                for entry in entries if entry['message']]
    return found
