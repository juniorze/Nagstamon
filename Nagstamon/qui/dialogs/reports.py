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

from datetime import datetime
from pathlib import Path

from Nagstamon.config import conf
from Nagstamon.history import get_history
from Nagstamon.qui.dialogs.dialog import Dialog
from Nagstamon.qui.globals import clipboard
from Nagstamon.qui.qt import (QBuffer,
                              QMimeData,
                              QByteArray,
                              QDateTime,
                              QFileDialog,
                              QMessageBox,
                              QPdfWriter,
                              QTextDocument,
                              QTimer,
                              QUrl,
                              Signal,
                              Slot)
from Nagstamon.qui.widgets.history_reader import HistoryReader
from Nagstamon.report_files import to_csv, to_html, to_json, to_text, write
from Nagstamon.reports import make_report

KINDS = (('Shift report', 'shift'), ('Recurrence', 'recurrence'), ('Response times', 'response'),
         ('Availability', 'availability'))
HOUR, DAY = 3600, 86400
PERIODS = (('Last 8 hours', 8 * HOUR), ('Last 12 hours', 12 * HOUR), ('Last 24 hours', DAY), ('Last 7 days', 7 * DAY),
           ('Last 30 days', 30 * DAY), ('From ... to ...', None))
# rows of every table in the preview
MAX_ROWS = 200
# milliseconds to wait while typing
TYPING = 500


def to_pdf(report):
    data = QByteArray()
    buffer = QBuffer(data)
    buffer.open(QBuffer.OpenModeFlag.WriteOnly if hasattr(QBuffer, 'OpenModeFlag') else QBuffer.WriteOnly)
    writer = QPdfWriter(buffer)
    writer.setTitle(report['title'])
    document = QTextDocument()
    # paper is white, whatever theme is used
    document.setDefaultStyleSheet('* { color: black; }')
    font = document.defaultFont()
    font.setPointSize(8)
    document.setDefaultFont(font)
    document.setHtml(to_html(report))
    document.print(writer)
    del writer
    buffer.close()
    return bytes(data)


FORMATS = (('CSV (*.csv)', '.csv', to_csv), ('JSON (*.json)', '.json', to_json), ('PDF (*.pdf)', '.pdf', to_pdf))


def export_report(window, report):
    """
    ask for a file and write it, returns its path or None
    """
    name = f'nagstamon-{report["title"].lower().replace(" ", "-")}-{report["period"][:10]}'
    path, chosen = QFileDialog.getSaveFileName(window, 'Export report', name,
                                               ';;'.join(text for text, _, _ in FORMATS))
    if not path:
        return None
    endings = {ending: convert for _, ending, convert in FORMATS}
    ending = Path(path).suffix.lower()
    if ending not in endings:
        ending = next((ending for text, ending, _ in FORMATS if text == chosen), FORMATS[0][1])
        path += ending
        if Path(path).exists() and QMessageBox.question(
                window, 'Export report', f'{Path(path).name} exists already. Replace it?') \
                != QMessageBox.StandardButton.Yes:
            return None
    try:
        data = endings[ending](report)
        if not data:
            raise OSError('nothing could be written')
        write(path, data)
    except OSError as error:
        QMessageBox.warning(window, 'Export report', f'The report could not be exported: {error}')
        return None
    return path


class DialogReports(Dialog):
    """
    reports out of the local history, what is shown can be exported
    """
    # monitor, host and service whose events should be shown
    alert_wanted = Signal(str, str, str)
    # beginning of the shift and monitor
    handover_wanted = Signal(float, str)

    def __init__(self):
        Dialog.__init__(self, 'dialog_reports')
        self.report = None
        # number of the report which is wanted
        self.number = 0
        for widget, items in ((self.window.combobox_kind, KINDS), (self.window.combobox_period, PERIODS)):
            for text, value in items:
                widget.addItem(text, value)
            widget.currentIndexChanged.connect(self.load)
        self.window.combobox_monitor.currentIndexChanged.connect(self.load)
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.load)
        for field in (self.window.datetime_from, self.window.datetime_to):
            # older times are no times for Windows
            field.setMinimumDateTime(QDateTime.fromString('2000-01-01 00:00', 'yyyy-MM-dd HH:mm'))
            field.dateTimeChanged.connect(lambda: self.timer.start(TYPING))
        self.reader = HistoryReader(self)
        self.reader.answered.connect(self.show_report)
        self.window.text_report.setOpenLinks(False)
        self.window.text_report.anchorClicked.connect(self.show_alert)
        self.window.button_export.clicked.connect(self.export)
        self.window.button_copy.clicked.connect(self.copy)
        self.window.button_handover.clicked.connect(self.hand_over)

    @Slot()
    def show_all(self):
        combobox = self.window.combobox_monitor
        selected = combobox.currentData()
        combobox.blockSignals(True)
        combobox.clear()
        combobox.addItem('All monitors', '')
        for name in conf.servers:
            combobox.addItem(name, name)
        combobox.setCurrentIndex(max(0, combobox.findData(selected)))
        combobox.blockSignals(False)
        self.load()
        self.show()

    def get_period(self):
        """
        begin and end, the fields always show what is used
        """
        period = self.window.combobox_period.currentData()
        fields = self.window.datetime_from, self.window.datetime_to
        for field in fields:
            field.setEnabled(period is None)
        if period is not None:
            now = datetime.now().timestamp()
            for field, moment in zip(fields, (now - period, now)):
                field.blockSignals(True)
                field.setDateTime(QDateTime.fromSecsSinceEpoch(int(moment)))
                field.blockSignals(False)
            return now - period, now
        return tuple(float(field.dateTime().toSecsSinceEpoch()) for field in fields)

    @Slot()
    def load(self):
        self.timer.stop()
        self.number += 1
        self.report = None
        self.window.button_export.setEnabled(False)
        self.window.button_copy.setEnabled(False)
        since, until = self.get_period()
        self.window.button_handover.setVisible(self.window.combobox_kind.currentData() == 'shift')
        self.window.button_handover.setEnabled(since < until)
        if since >= until:
            self.set_state('The end has to be later than the beginning.')
            self.window.text_report.clear()
            return
        self.set_state('Reading the history...')
        kind, monitor = self.window.combobox_kind.currentData(), self.window.combobox_monitor.currentData() or ''
        self.reader.ask(self.number, lambda history: make_report(history, kind, since, until, monitor, conf))

    @Slot(object, object)
    def show_report(self, number, answer):
        if number != self.number:
            return
        if isinstance(answer, Exception):
            self.window.text_report.clear()
            self.set_state(f'The history is not available: {answer}')
            return
        self.report = answer
        self.window.text_report.setHtml(to_html(answer, MAX_ROWS, links=True))
        self.window.button_export.setEnabled(True)
        self.window.button_copy.setEnabled(True)
        self.set_state(f'Observed: {answer["coverage"]}. Click on a host to see the events of an alert.')

    def set_state(self, text):
        history = get_history(conf.configdir)
        if conf.history_enabled is not True:
            text += ' The history is switched off in the settings, nothing new is added.'
        elif history.problem:
            text += f' {history.problem}'
        self.window.label_state.setText(text)

    @Slot(QUrl)
    def show_alert(self, url):
        scheme, *numbers = url.toString().split(':')
        if scheme == 'alert' and self.report:
            table, row = map(int, numbers)
            self.alert_wanted.emit(*self.report['tables'][table]['alerts'][row])

    @Slot()
    def export(self):
        path = export_report(self.window, self.report)
        if path:
            self.set_state(f'Exported to {path}.')

    @Slot()
    def copy(self):
        """
        the whole report, not only the rows the window shows - a table where it can be pasted, text elsewhere
        """
        if not self.report:
            return
        data = QMimeData()
        data.setHtml(to_html(self.report))
        data.setText(to_text(self.report))
        clipboard.setMimeData(data)
        self.set_state('The whole report was copied.')

    @Slot()
    def hand_over(self):
        self.handover_wanted.emit(self.get_period()[0], self.window.combobox_monitor.currentData() or '')
