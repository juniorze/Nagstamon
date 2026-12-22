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

from Nagstamon.config import (conf,
                              OS,
                              OS_MACOS)
from Nagstamon.qui.dialogs.about import DialogAbout
from Nagstamon.qui.dialogs.acknowledge import DialogAcknowledge
from Nagstamon.qui.dialogs.action import DialogAction
from Nagstamon.qui.dialogs.authentication import DialogAuthentication
from Nagstamon.qui.dialogs.comments import DialogComments
from Nagstamon.qui.dialogs.dialog import Dialog
from Nagstamon.qui.dialogs.downtime import DialogDowntime
from Nagstamon.qui.dialogs.server import DialogServer
from Nagstamon.qui.dialogs.server_missing import DialogServerMissing
from Nagstamon.qui.dialogs.settings import DialogSettings
from Nagstamon.qui.dialogs.history import DialogHistory
from Nagstamon.qui.dialogs.automation_runs import DialogAutomationRuns
from Nagstamon.qui.dialogs.deliveries import DialogDeliveries
from Nagstamon.qui.dialogs.handover import DialogHandover
from Nagstamon.qui.dialogs.incidents import DialogIncidents
from Nagstamon.qui.dialogs.responsible import DialogResponsible
from Nagstamon.qui.dialogs.ruled_out import DialogRuledOut
from Nagstamon.qui.dialogs.stage import DialogStage
from Nagstamon.qui.dialogs.shift_panel import DialogShiftPanel
from Nagstamon.qui.dialogs.triage import DialogTriage
from Nagstamon.qui.dialogs.maps import DialogMaps
from Nagstamon.qui.dialogs.control_room import ControlRoom
from Nagstamon.qui.dialogs.tree import DialogTree
from Nagstamon.qui.dialogs.oncall import DialogOncall
from Nagstamon.qui.dialogs.rules import DialogRules
from Nagstamon.qui.dialogs.runbooks import DialogRunbooks
from Nagstamon.qui.dialogs.systems import DialogSystems
from Nagstamon.qui.dialogs.dashboard import DialogDashboard
from Nagstamon.qui.dialogs.priority import DialogPriority
from Nagstamon.qui.dialogs.reports import DialogReports
from Nagstamon.qui.dialogs.snooze import DialogSnooze, DialogSnoozed
from Nagstamon.qui.dialogs.submit import DialogSubmit
from Nagstamon.qui.dialogs.weblogin import DialogWebLogin
from Nagstamon.qui.helpers import hide_macos_dock_icon
from Nagstamon.qui.qt import (QObject,
                              Slot)


class Dialogs(QObject):
    """
    class for accessing all dialogs
    """
    about = None
    acknowledge = None
    action = None
    authentication = None
    comments = None
    downtime = None
    submit = None
    server = None
    server_missing = None
    settings = None
    snooze = None
    snoozed = None
    history = None
    priority = None
    reports = None
    dashboard = None
    automation_runs = None
    deliveries = None
    handover = None
    responsible = None
    stage = None
    ruled_out = None
    triage = None
    maps = None
    tree = None
    control_room = None
    shift_panel = None
    incidents = None
    systems = None
    runbooks = None
    oncall = None
    rules = None
    weblogin = None
    windows = list()

    def initialize_dialog_settings(self, dialog):
        """
        initialize settings dialog
        """
        self.settings = dialog
        self.settings.initialize()
        self.windows.append(self.settings.window)

    def initialize_dialog_server(self, dialog):
        """
        initialize settings dialog
        """
        self.server = dialog
        self.server.initialize()
        self.windows.append(self.server.window)
        # check if special widgets have to be shown
        self.server.edited.connect(self.settings.toggle_zabbix_widgets)
        self.server.edited.connect(self.settings.toggle_op5monitor_widgets)
        self.server.edited.connect(self.settings.toggle_expire_time_widgets)

    def initialize_dialog_action(self, dialog):
        self.action = dialog
        self.action.initialize()
        self.windows.append(self.action.window)

    def initialize_dialog_acknowledge(self, dialog):
        self.acknowledge = dialog
        self.acknowledge.initialize()
        self.windows.append(self.acknowledge.window)
        # close first - settings must not become a child window of the closing dialog
        self.acknowledge.window.button_change_defaults_acknowledge.clicked.connect(self.acknowledge.window.close)
        self.acknowledge.window.button_change_defaults_acknowledge.clicked.connect(self.settings.show_defaults)

    def initialize_dialog_comments(self, dialog):
        self.comments = dialog
        self.windows.append(self.comments.window)

    def initialize_dialog_downtime(self, dialog):
        self.downtime = dialog
        self.downtime.initialize()
        self.windows.append(self.downtime.window)
        # close first - settings must not become a child window of the closing dialog
        self.downtime.window.button_change_defaults_downtime.clicked.connect(self.downtime.window.close)
        self.downtime.window.button_change_defaults_downtime.clicked.connect(self.settings.show_defaults)

    def initialize_dialog_history(self, dialog):
        self.history = dialog
        self.windows.append(self.history.window)

    def initialize_dialog_priority(self, dialog):
        self.priority = dialog
        self.windows.append(self.priority.window)

    def initialize_dialog_reports(self, dialog):
        self.reports = dialog
        self.windows.append(self.reports.window)
        # one modal window after the other
        self.reports.alert_wanted.connect(self.show_alert_history)

    def initialize_dialog_dashboard(self, dialog):
        # blocks nothing, so it is not one of the windows which keep the popup from being shown
        self.dashboard = dialog
        self.dashboard.alert_wanted.connect(self.show_dashboard_alert)
        self.priority.changed.connect(self.dashboard.expect_news)
        self.settings.changed.connect(self.dashboard.refresh)

    def initialize_dialog_automation_runs(self, dialog):
        self.automation_runs = dialog
        self.windows.append(self.automation_runs.window)
        # one modal window after the other
        self.automation_runs.alert_wanted.connect(self.show_run_alert)
        self.dashboard.runs_wanted.connect(self.show_dashboard_runs)

    def initialize_dialog_deliveries(self, dialog):
        self.deliveries = dialog
        self.windows.append(self.deliveries.window)

    def initialize_dialog_responsible(self, dialog):
        self.responsible = dialog
        self.windows.append(self.responsible.window)

    def initialize_dialog_stage(self, dialog):
        self.stage = dialog
        self.windows.append(self.stage.window)

    def initialize_dialog_ruled_out(self, dialog):
        self.ruled_out = dialog
        self.windows.append(self.ruled_out.window)

    def initialize_dialog_tree(self, dialog):
        self.tree = dialog
        self.windows.append(self.tree.window)

    def initialize_control_room(self, room):
        self.control_room = room
        self.windows.append(self.control_room.window)

    def initialize_dialog_shift_panel(self, dialog):
        # blocks nothing, so it is not one of the windows which keep the popup from being shown
        self.shift_panel = dialog
        self.shift_panel.responsible, self.shift_panel.stage = self.responsible, self.stage
        self.shift_panel.alert_wanted.connect(self.show_shift_alert)
        for signal in (self.priority.changed, self.responsible.changed, self.stage.changed, self.settings.changed):
            signal.connect(self.shift_panel.expect_news)

    @Slot(str, str, str)
    def show_shift_alert(self, monitor, host, service):
        self.history.opener = self.shift_panel.window
        self.show_alert_history(monitor, host, service)
        self.history.opener = None

    def initialize_dialog_maps(self, dialog):
        self.maps = dialog
        self.windows.append(self.maps.window)

    def initialize_dialog_triage(self, dialog):
        self.triage = dialog
        self.windows.append(self.triage.window)

    def initialize_dialog_incidents(self, dialog):
        self.incidents = dialog
        self.windows.append(self.incidents.window)

    def initialize_dialog_systems(self, dialog):
        self.systems = dialog
        self.windows.append(self.systems.window)

    def initialize_dialog_runbooks(self, dialog):
        self.runbooks = dialog
        self.windows.append(self.runbooks.window)

    def initialize_dialog_oncall(self, dialog):
        self.oncall = dialog
        self.windows.append(self.oncall.window)

    def initialize_dialog_rules(self, dialog):
        self.rules = dialog
        self.windows.append(self.rules.window)
        self.settings.integrations.edit_rules.clicked.connect(self.show_rules)

    @Slot()
    def show_rules(self):
        self.rules.opener = self.settings.window
        self.rules.show_all()
        self.rules.opener = None

    def initialize_dialog_handover(self, dialog):
        self.handover = dialog
        self.windows.append(self.handover.window)
        self.reports.handover_wanted.connect(self.show_handover)

    @Slot(float, str)
    def show_handover(self, since, monitor):
        self.handover.opener = self.reports.window
        self.handover.initialize(since, monitor)
        self.handover.show()
        self.handover.opener = None

    @Slot(str, str, str)
    def show_run_alert(self, monitor, host, service):
        self.history.opener = self.automation_runs.window
        self.show_alert_history(monitor, host, service)
        self.history.opener = None

    @Slot()
    def show_dashboard_runs(self):
        self.automation_runs.opener = self.dashboard.window
        self.automation_runs.show_all()
        self.automation_runs.opener = None

    @Slot(str, str, str)
    def show_dashboard_alert(self, monitor, host, service):
        self.history.opener = self.dashboard.window
        self.show_alert_history(monitor, host, service)
        self.history.opener = None

    @Slot(str, str, str)
    def show_alert_history(self, monitor, host, service):
        self.history.initialize(monitor, host, service)
        self.history.show()

    def initialize_dialog_snooze(self, dialog):
        self.snooze = dialog
        self.windows.append(self.snooze.window)

    def initialize_dialog_snoozed(self, dialog):
        self.snoozed = dialog
        self.windows.append(self.snoozed.window)

    def initialize_dialog_submit(self, dialog):
        self.submit = dialog
        self.submit.initialize()
        self.windows.append(self.submit.window)

    def initialize_dialog_authentication(self, dialog):
        self.authentication = dialog
        self.authentication.initialize()
        self.windows.append(self.authentication.window)

    def initialize_dialog_server_missing(self, dialog):
        self.server_missing = dialog
        self.server_missing.initialize()
        self.windows.append(self.server_missing.window)
        # open server creation dialog
        self.server_missing.window.button_create_server.clicked.connect(self.settings.show_new_server)
        self.server_missing.window.button_enable_server.clicked.connect(self.settings.show)

    def initialize_dialog_about(self, dialog):
        self.about = dialog
        self.windows.append(self.about.window)

    def initialize_dialog_weblogin(self, dialog):
        """
        initialize web login dialog
        """
        self.weblogin = dialog
        self.weblogin.initialize()
        self.windows.append(self.weblogin.window)

    def get_shown_dialogs(self):
        """
        get a list of currently show dialog windows - needed for macOS hide dock icon stuff
        """
        return [x for x in self.windows if x.isVisible()]

    @Slot()
    def show_macos_dock_icon_if_necessary(self):
        """
        show macOS dock icon again if it is configured to be hidden
        was only necessary to show up to let dialog get keyboard focus
        """
        if OS == OS_MACOS and \
                conf.icon_in_systray and \
                conf.hide_macos_dock_icon:
            # if no window is shown already show dock icon
            if not len(self.get_shown_dialogs()):
                hide_macos_dock_icon(False)

    @Slot()
    def hide_macos_dock_icon_if_necessary(self):
        """
        hide macOS dock icon again if it is configured to be hidden
        was only necessary to show up to let the dialog get keyboard focus
        """
        if OS == OS_MACOS and \
                conf.icon_in_systray and \
                conf.hide_macos_dock_icon:
            # if no window is shown anymore hide dock icon
            if not len(self.get_shown_dialogs()):
                hide_macos_dock_icon(True)


dialogs = Dialogs()
dialogs.initialize_dialog_settings(DialogSettings())
dialogs.initialize_dialog_about(DialogAbout())
dialogs.initialize_dialog_acknowledge(DialogAcknowledge())
dialogs.initialize_dialog_action(DialogAction())
dialogs.initialize_dialog_comments(DialogComments())
dialogs.initialize_dialog_downtime(DialogDowntime())
dialogs.initialize_dialog_history(DialogHistory())
dialogs.initialize_dialog_priority(DialogPriority())
dialogs.initialize_dialog_reports(DialogReports())
dialogs.initialize_dialog_dashboard(DialogDashboard())
dialogs.initialize_dialog_automation_runs(DialogAutomationRuns())
dialogs.initialize_dialog_deliveries(DialogDeliveries())
dialogs.initialize_dialog_responsible(DialogResponsible())
dialogs.initialize_dialog_stage(DialogStage())
dialogs.initialize_dialog_ruled_out(DialogRuledOut())
dialogs.initialize_dialog_triage(DialogTriage())
dialogs.initialize_dialog_maps(DialogMaps())
dialogs.initialize_dialog_tree(DialogTree())
dialogs.initialize_control_room(ControlRoom())
dialogs.initialize_dialog_shift_panel(DialogShiftPanel())
dialogs.initialize_dialog_handover(DialogHandover())
dialogs.initialize_dialog_incidents(DialogIncidents())
dialogs.initialize_dialog_systems(DialogSystems())
dialogs.initialize_dialog_runbooks(DialogRunbooks())
dialogs.initialize_dialog_rules(DialogRules())
dialogs.initialize_dialog_oncall(DialogOncall())
dialogs.initialize_dialog_snooze(DialogSnooze())
dialogs.initialize_dialog_snoozed(DialogSnoozed())
dialogs.initialize_dialog_submit(DialogSubmit())
dialogs.initialize_dialog_authentication(DialogAuthentication())
dialogs.initialize_dialog_server_missing(DialogServerMissing())
dialogs.initialize_dialog_server(DialogServer())
dialogs.initialize_dialog_weblogin(DialogWebLogin())

# signals and slots between dialogs
# settings -> server
dialogs.settings.server_created.connect(dialogs.server.new)
dialogs.settings.server_edited.connect(dialogs.server.edit)
dialogs.settings.server_copied.connect(dialogs.server.copy)
# settings -> action
dialogs.settings.action_created.connect(dialogs.action.new)
dialogs.settings.action_edited.connect(dialogs.action.edit)
dialogs.settings.action_copied.connect(dialogs.action.copy)
# action -> settings refresh_list
dialogs.action.edited_update_list.connect(dialogs.settings.refresh_list)
# server -> settings refresh_list
dialogs.server.edited_update_list.connect(dialogs.settings.refresh_list)
# servers and actions list update
dialogs.settings.update_list.connect(dialogs.settings.refresh_list)
# macOS dock icon fix
dialogs.action.check_macos_dock_icon_fix_show.connect(dialogs.show_macos_dock_icon_if_necessary)
dialogs.action.check_macos_dock_icon_fix_hide.connect(dialogs.hide_macos_dock_icon_if_necessary)
dialogs.authentication.check_macos_dock_icon_fix_show.connect(dialogs.show_macos_dock_icon_if_necessary)
dialogs.authentication.check_macos_dock_icon_fix_hide.connect(dialogs.hide_macos_dock_icon_if_necessary)
dialogs.server.check_macos_dock_icon_fix_show.connect(dialogs.show_macos_dock_icon_if_necessary)
dialogs.server.check_macos_dock_icon_fix_hide.connect(dialogs.hide_macos_dock_icon_if_necessary)