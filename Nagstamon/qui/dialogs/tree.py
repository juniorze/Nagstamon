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

from Nagstamon.agent_api import snapshot
from Nagstamon.catalog import load
from Nagstamon.config import conf
from Nagstamon.monitor_inventory import inventory
from Nagstamon.qui.dialogs.dialog import Dialog
from Nagstamon.qui.qt import (QLabel,
                              Qt,
                              QTimer,
                              QTreeWidget,
                              QTreeWidgetItem,
                              Slot)
from Nagstamon.servers import servers
from Nagstamon.service_tree import build

REFRESH = 10000
LEVELS = {'customer': 'Customer', 'environment': 'Environment', 'system': 'System', 'host': 'Host',
          'service': 'Service', 'source': 'Monitor'}


class DialogTree(Dialog):
    """
    the current alerts by customer, environment, system and host - a view beside the table, which stays as it is
    """

    def __init__(self):
        Dialog.__init__(self, 'dialog_tree')
        layout = self.window.layout()
        self.state = QLabel()
        self.state.setTextFormat(Qt.TextFormat.PlainText)
        self.state.setWordWrap(True)
        layout.insertWidget(0, self.state)
        self.tree = QTreeWidget()
        self.tree.setAccessibleName('Tree of alerts')
        self.tree.setHeaderLabels(('Name', 'Level', 'Worst', 'Alerts', 'Note'))
        layout.insertWidget(1, self.tree, 1)
        self.window.resize(900, 640)
        self.timer = QTimer(self)
        self.timer.setInterval(REFRESH)
        self.timer.timeout.connect(self.refresh)
        self.window.finished.connect(self.timer.stop)

    @Slot()
    def show_all(self):
        self.show()
        self.refresh()
        self.tree.expandToDepth(1)
        self.timer.start()

    @Slot()
    def refresh(self):
        if not self.window.isVisible():
            return
        problems = snapshot(servers)['problems']
        sources = {name: server.source_state for name, server in servers.items() if server.enabled}
        root = build([(problem['server'], problem['host'], problem['service'], problem['status'])
                      for problem in problems], load(conf.configdir), sources)
        # what is open stays open
        opened = set()
        for number in range(self.tree.topLevelItemCount()):
            self.collect_open(self.tree.topLevelItem(number), (), opened)
        self.tree.clear()
        for child in root['children']:
            self.tree.addTopLevelItem(self.make_item(child, (), opened))
        for column in range(4):
            self.tree.resizeColumnToContents(column)
        fine = 'Fine, as the monitors tell it: ' + '; '.join(inventory.describe(name) for name in sorted(sources)) \
            if conf.inventory_enabled is True else 'How much is fine is not read (see Integrations in the settings).'
        self.state.setText(f'{root["count"]} alerts, worst: {root["status"] or "none"}. Only what the monitors report '
                           f'as a problem is in the tree; nothing here is healthy because it is missing.\n{fine}')

    def collect_open(self, item, path, opened):
        path = path + (item.text(1), item.text(0))
        if item.isExpanded():
            opened.add(path)
        for number in range(item.childCount()):
            self.collect_open(item.child(number), path, opened)

    def make_item(self, node, path, opened):
        level = LEVELS.get(node['level'], node['level'])
        item = QTreeWidgetItem([node['name'], level, node['status'], str(node['count']), node['note']])
        path = path + (level, node['name'])
        for child in node['children']:
            item.addChild(self.make_item(child, path, opened))
        item.setExpanded(path in opened)
        return item
