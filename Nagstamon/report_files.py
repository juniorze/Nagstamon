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
Reports of Nagstamon/reports.py as CSV, JSON and HTML, which is also what is shown and printed as PDF

No GUI imports here: this module must stay importable without Qt.
"""

import csv
from html import escape
import io
import json
import os
from pathlib import Path

FACTS = (('period', 'Period'), ('time_zone', 'Time zone'), ('monitor', 'Monitor'), ('coverage', 'Observed'),
         ('generated', 'Generated'))
# a spreadsheet would calculate with a text which begins like this, also if it is written with wide characters
FORMULA = ('=', '+', '-', '@', '＝', '＋', '－', '＠')


def defuse(cell):
    # a single dash is how reports say that there is nothing
    if isinstance(cell, str) and cell != '-' and (cell.startswith(('\t', '\r', '\n')) or
                                                  cell.lstrip().startswith(FORMULA)):
        return f"'{cell}"
    return cell


def to_csv(report):
    """
    with a mark at the beginning, without it Excel breaks accents
    """
    text = io.StringIO(newline='')
    rows = [(report['title'],)] + [(name, report[key]) for key, name in FACTS] + \
        [('Note', note) for note in report['notes']]
    for table in report['tables']:
        rows += [(), (table['title'],), table['headers'], *table['rows']]
    csv.writer(text).writerows([defuse(cell) for cell in row] for row in rows)
    return text.getvalue().encode('utf-8-sig')


def to_text(report):
    """
    tab separated, for pasting into a spreadsheet or a chat - whole tables, not only what the window shows
    """
    def clean(cell):
        text = ' '.join(str(defuse(cell)).replace('\t', ' ').splitlines())
        # a spreadsheet takes quotes around a pasted cell away
        return f"'{text}" if text.startswith('"') and text.lstrip('" ').startswith(FORMULA) else text

    rows = [(report['title'],)] + [(name, report[key]) for key, name in FACTS] + \
        [('Note', note) for note in report['notes']]
    for table in report['tables']:
        rows += [(), (table['title'],), table['headers'], *table['rows']]
    return '\n'.join('\t'.join(clean(cell) for cell in row) for row in rows)


def to_json(report):
    tables = [{key: table[key] for key in ('title', 'headers', 'rows')} for table in report['tables']]
    return json.dumps({**report, 'tables': tables}, ensure_ascii=False, indent=1).encode('utf-8')


def to_html(report, limit=None, links=False):
    """
    links lead to alert:<number of table>:<number of row>
    """
    parts = [f'<h2>{escape(report["title"])}</h2><p>',
             '<br>'.join(f'<b>{name}:</b> {escape(str(report[key]))}' for key, name in FACTS), '</p>']
    parts.extend(f'<p>{escape(note)}</p>' for note in report['notes'])
    for number, table in enumerate(report['tables']):
        parts.append(f'<h3>{escape(table["title"])}</h3>')
        if not table['rows']:
            parts.append('<p>Nothing.</p>')
            continue
        parts.append('<table border="1" cellspacing="0" cellpadding="4"><thead><tr>')
        parts.extend(f'<th align="left">{escape(header)}</th>' for header in table['headers'])
        parts.append('</tr></thead><tbody>')
        linked = table['headers'].index('Host') if links and table['alerts'] else None
        for line, row in enumerate(table['rows'][:limit]):
            parts.append('<tr>')
            for column, cell in enumerate(row):
                text = escape(str(cell))
                if column == linked:
                    text = f'<a href="alert:{number}:{line}">{text}</a>'
                parts.append(f'<td align="right">{text}</td>' if isinstance(cell, int) else f'<td>{text}</td>')
            parts.append('</tr>')
        parts.append('</tbody></table>')
        if limit is not None and len(table['rows']) > limit:
            parts.append(f'<p>... and {len(table["rows"]) - limit} more, which are in the exported file.</p>')
    return ''.join(parts)


def write(path, data):
    """
    all or nothing
    """
    path = Path(path)
    temporary = path.with_name(f'{path.name}.new')
    try:
        with open(temporary, 'wb') as file:
            file.write(data)
            file.flush()
            os.fsync(file.fileno())
        os.replace(temporary, path)
    except OSError:
        temporary.unlink(missing_ok=True)
        raise
