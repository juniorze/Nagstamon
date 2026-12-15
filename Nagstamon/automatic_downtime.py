"""Submit fixed service downtime for eligible warnings in a profile's allowed window."""

from collections import Counter
from dataclasses import asdict, dataclass
from datetime import datetime, time, timedelta
import json
from pathlib import Path

from Nagstamon.agent_api import ACTIONS_LOG, ActionError, append_action_log, conf_defaults, run_action

DEFAULT_COMMENT = 'Alertas comuns no turno noturno ou fins de semana, motivo: baixa movimentação.'
SOURCE = 'automatic_downtime'
GMUD_SOURCE = 'gmud_downtime'
MAX_GMUDS = 3
# commands which never reached the monitor are tried again, but not forever
MAX_NOT_SENT = 3


@dataclass(frozen=True)
class DowntimeRule:
    enabled: bool = False
    server: str = ''
    services: tuple[str, ...] = ()
    start: str = '22:00'
    end: str = '06:00'

    @classmethod
    def from_config(cls, value):
        try:
            data = json.loads(value)
            if not isinstance(data, dict):
                return cls()
            services = data.get('services', [])
            if not isinstance(services, list) or not all(isinstance(name, str) for name in services):
                return cls()
            rule = cls(enabled=data.get('enabled') is True,
                       server=data.get('server', ''),
                       services=tuple(dict.fromkeys(name.strip() for name in services if name.strip())),
                       start=time.fromisoformat(data.get('start', '22:00')).strftime('%H:%M'),
                       end=time.fromisoformat(data.get('end', '06:00')).strftime('%H:%M'))
            if not isinstance(rule.server, str):
                return cls()
            return rule
        except (TypeError, ValueError):
            return cls()

    def to_config(self):
        return json.dumps(asdict(self), ensure_ascii=False)

    def in_window(self, now):
        current = now.strftime('%H:%M')
        if self.start <= self.end:
            return self.start <= current < self.end
        return current >= self.start or current < self.end

    def window_end(self, now):
        if not self.in_window(now):
            return None
        end = datetime.combine(now.date(), time.fromisoformat(self.end), tzinfo=now.tzinfo)
        return end + timedelta(days=1) if end <= now else end


@dataclass(frozen=True)
class GmudRule:
    enabled: bool = False
    server: str = ''
    number: str = ''
    keywords: tuple[str, ...] = ()
    end: str = ''

    @property
    def deadline(self):
        try:
            value = datetime.fromisoformat(self.end)
            return value if value.tzinfo is None else None
        except (ValueError, TypeError):
            return None

    def validate(self):
        return (bool(self.server and self.number and self.keywords)
                and not any(char in self.number for char in '\r\n;') and self.deadline is not None)


def load_gmud_rules(value):
    try:
        data = json.loads(value)
    except (ValueError, TypeError):
        return ()
    if not isinstance(data, list):
        return ()

    rules = []
    for item in data[:MAX_GMUDS]:
        if not isinstance(item, dict):
            rules.append(GmudRule())
            continue
        keywords = item.get('keywords', [])
        if not isinstance(keywords, list) or not all(isinstance(word, str) for word in keywords):
            rules.append(GmudRule())
            continue
        fields = (item.get('server', ''), item.get('number', ''), item.get('end', ''))
        if not all(isinstance(field, str) for field in fields):
            rules.append(GmudRule())
            continue
        server, number, end = fields
        rules.append(GmudRule(enabled=item.get('enabled') is True, server=server, number=number.strip(),
                              keywords=tuple(dict.fromkeys(word.strip() for word in keywords if word.strip())), end=end))
    return tuple(rules)


def save_gmud_rules(rules):
    return json.dumps([asdict(rule) for rule in rules[:MAX_GMUDS]])


def longest_gmud(rules, service, now):
    """the active GMUD with the latest end which covers this service"""
    service = service.casefold()
    matching = [rule for rule in rules if rule.deadline > now and
                any(word.casefold() in service for word in rule.keywords)]
    return max(matching, key=lambda rule: rule.deadline, default=None)


def matching_alerts(rule, servers):
    """current alerts a GMUD would apply to, shown before it gets enabled"""
    server = servers.get(rule.server)
    if server is None:
        return []
    words = [word.casefold() for word in rule.keywords]
    return sorted((host, service, item.status) for host, host_item in server.hosts.items()
                  for service, item in host_item.services.items()
                  if item.status in ('WARNING', 'CRITICAL') and any(word in service.casefold() for word in words))


def recorded_entries(config_dir, server_name, source):
    try:
        log = (Path(config_dir) / ACTIONS_LOG).open(encoding='utf-8', errors='replace')
    except FileNotFoundError:
        return
    with log:
        for line in log:
            try:
                entry = json.loads(line)
            except ValueError:
                continue
            if not isinstance(entry, dict) or entry.get('source') != source:
                continue
            request = entry.get('request')
            if isinstance(request, dict) and request.get('server') == server_name:
                yield entry, (request.get('host'), request.get('service')), request.get('window_end')


def window_attempts(config_dir, server_name, deadline, *, source=SOURCE):
    """
    Recover attempts already recorded before this poller or rule started.
    Only an attempt which certainly never reached the monitor may be repeated.
    """
    attempts = set()
    not_sent = Counter()
    for entry, target, window_end in recorded_entries(config_dir, server_name, source):
        if window_end != deadline:
            continue
        if entry.get('sent') is False:
            not_sent[target] += 1
            if not_sent[target] < MAX_NOT_SENT:
                attempts.discard(target)
                continue
        attempts.add(target)
    return attempts


def silenced_services(config_dir, server_name, now):
    """services with a downtime of the nightly rule which has not ended yet, with its end"""
    silenced = {}
    for entry, target, window_end in recorded_entries(config_dir, server_name, SOURCE):
        try:
            end = datetime.fromisoformat(window_end)
            if end <= now:
                continue
        except (TypeError, ValueError):
            continue
        if entry.get('ok') is False:
            silenced.pop(target, None)
        else:
            silenced[target] = end
    return silenced


def submit_downtime(server, config, target, deadline, comment, source, clock):
    """
    Returns the recorded attempts if this one never reached the monitor, otherwise None.
    """
    host, service = target
    request = {'action': 'downtime', 'server': server.name, 'host': host, 'service': service,
               'fixed': True, 'window_end': deadline.isoformat(), 'comment': comment}
    append_action_log(config.configdir, request, source=source, pending=True)
    try:
        result = run_action({server.name: server}, request, conf_defaults(config), downtime_deadline=deadline,
                            clock=clock, source=source, config_dir=config.configdir)
    except ActionError as error:
        append_action_log(config.configdir, request, error=str(error), source=source, sent=error.sent)
        if not error.sent:
            return window_attempts(config.configdir, server.name, deadline.isoformat(), source=source)
    except Exception as error:
        append_action_log(config.configdir, request, error=type(error).__name__, source=source)
    else:
        append_action_log(config.configdir, request, result=result, source=source)
    return None


class AutomaticDowntime:
    def __init__(self):
        self.saved_rule = None
        self.rule = DowntimeRule()
        self.active_deadline = None
        self.previous_warnings = set()
        self.saved_gmuds = None
        self.gmud_rules = ()
        self.gmud_attempts = {}
        self.silenced = None
        self.clock = datetime.now

    def is_escalation(self, server, config, host, service):
        """
        tell if a service became critical while the downtime for its warning keeps the monitor
        silent - a GMUD covers critical services on purpose
        """
        if server.TYPE != 'Nagios' or service.status != 'CRITICAL' or not service.scheduled_downtime:
            return False
        now = self.clock()
        if self.silenced is None:
            self.silenced = silenced_services(config.configdir, server.name, now)
        end = self.silenced.get((host, service.name))
        if end is None or end <= now:
            return False
        self.load_gmuds(server, config)
        return longest_gmud(self.gmud_rules, service.name, now) is None

    def process(self, server, config, *, clock=None):
        if server.TYPE != 'Nagios':
            return
        clock = clock or self.clock
        gmud_targets = self.process_gmuds(server, config, clock)
        saved_rule = config.automatic_downtime_rule
        if saved_rule != self.saved_rule:
            self.saved_rule = saved_rule
            self.rule = DowntimeRule.from_config(saved_rule)
            self.active_deadline = None

        rule = self.rule
        if not rule.enabled or server.name != rule.server or not rule.services or rule.start == rule.end:
            return

        deadline = rule.window_end(clock())
        if deadline is None:
            self.active_deadline = None
            return

        services = set(rule.services)
        warnings = {(host_name, service_name): item
                    for host_name, host in server.hosts.items()
                    for service_name, item in host.services.items()
                    if service_name in services and item.status == 'WARNING'}
        window_end = deadline.isoformat()
        if deadline != self.active_deadline:
            previous = window_attempts(config.configdir, server.name, window_end)
            self.active_deadline = deadline
        else:
            previous = self.previous_warnings
        self.previous_warnings = set(warnings)

        for (host, service), item in warnings.items():
            if (host, service) in previous or (host, service) in gmud_targets or item.scheduled_downtime:
                continue
            if self.saved_rule != config.automatic_downtime_rule or rule.window_end(clock()) != deadline:
                break
            # known from the log, including its result
            self.silenced = None
            attempts = submit_downtime(server, config, (host, service), deadline, DEFAULT_COMMENT, SOURCE, clock)
            if attempts is not None and (host, service) not in attempts:
                self.previous_warnings.discard((host, service))

    def load_gmuds(self, server, config):
        saved = config.gmud_downtime_rules
        if saved != self.saved_gmuds:
            self.saved_gmuds = saved
            self.gmud_rules = tuple(rule for rule in load_gmud_rules(saved)
                                    if rule.enabled and rule.server == server.name and rule.validate())

    def process_gmuds(self, server, config, clock):
        self.load_gmuds(server, config)
        targets = set()
        if not self.gmud_rules:
            self.gmud_attempts.clear()
            return targets

        now = clock()
        active_deadlines = {rule.deadline for rule in self.gmud_rules if rule.deadline > now}
        self.gmud_attempts = {deadline: attempts for deadline, attempts in self.gmud_attempts.items()
                              if deadline in active_deadlines}
        if not active_deadlines:
            return targets

        for host, host_item in server.hosts.items():
            for service, item in host_item.services.items():
                if item.status not in ('WARNING', 'CRITICAL'):
                    continue
                match = longest_gmud(self.gmud_rules, service, now)
                if match is None:
                    continue
                deadline = match.deadline
                target = (host, service)
                targets.add(target)
                if item.scheduled_downtime or config.gmud_downtime_rules != self.saved_gmuds or clock() >= deadline:
                    continue
                if deadline not in self.gmud_attempts:
                    self.gmud_attempts[deadline] = window_attempts(config.configdir, server.name,
                                                                  deadline.isoformat(), source=GMUD_SOURCE)
                attempts = self.gmud_attempts[deadline]
                if target not in attempts:
                    recorded = submit_downtime(server, config, target, deadline, match.number, GMUD_SOURCE, clock)
                    if recorded is None or target in recorded:
                        attempts.add(target)
        return targets
