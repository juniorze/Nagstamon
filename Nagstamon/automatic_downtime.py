"""Submit fixed service downtime for eligible warnings in a profile's allowed window."""

from dataclasses import asdict, dataclass
from datetime import datetime, time, timedelta
import json
from pathlib import Path

from Nagstamon.agent_api import ACTIONS_LOG, ActionError, append_action_log, conf_defaults, run_action

DEFAULT_COMMENT = 'Alertas comuns no turno noturno ou fins de semana, motivo: baixa movimentação.'
SOURCE = 'automatic_downtime'
GMUD_SOURCE = 'gmud_downtime'
MAX_GMUDS = 3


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


def window_attempts(config_dir, server_name, deadline, *, source=SOURCE):
    """Recover attempts already recorded before this poller or rule started."""
    attempts = set()
    try:
        log = (Path(config_dir) / ACTIONS_LOG).open(encoding='utf-8', errors='replace')
    except FileNotFoundError:
        return attempts
    with log:
        for line in log:
            try:
                entry = json.loads(line)
            except ValueError:
                continue
            if not isinstance(entry, dict) or entry.get('source') != source:
                continue
            request = entry.get('request')
            if isinstance(request, dict) and request.get('server') == server_name and request.get('window_end') == deadline:
                attempts.add((request.get('host'), request.get('service')))
    return attempts


def submit_downtime(server, config, target, deadline, comment, source, clock):
    host, service = target
    request = {'action': 'downtime', 'server': server.name, 'host': host, 'service': service,
               'fixed': True, 'window_end': deadline.isoformat(), 'comment': comment}
    append_action_log(config.configdir, request, source=source, pending=True)
    try:
        run_action({server.name: server}, request, conf_defaults(config), downtime_deadline=deadline, clock=clock)
    except ActionError as error:
        append_action_log(config.configdir, request, error=str(error), source=source)
    except Exception as error:
        append_action_log(config.configdir, request, error=type(error).__name__, source=source)
    else:
        append_action_log(config.configdir, request, source=source)


class AutomaticDowntime:
    def __init__(self):
        self.saved_rule = None
        self.rule = DowntimeRule()
        self.active_deadline = None
        self.previous_warnings = set()
        self.saved_gmuds = None
        self.gmud_rules = ()
        self.gmud_attempts = {}

    def process(self, server, config, *, clock=datetime.now):
        if server.TYPE != 'Nagios':
            return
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
            submit_downtime(server, config, (host, service), deadline, DEFAULT_COMMENT, SOURCE, clock)

    def process_gmuds(self, server, config, clock):
        saved = config.gmud_downtime_rules
        if saved != self.saved_gmuds:
            self.saved_gmuds = saved
            self.gmud_rules = tuple(rule for rule in load_gmud_rules(saved)
                                    if rule.enabled and rule.server == server.name and rule.validate())
        targets = set()
        if not self.gmud_rules:
            self.gmud_attempts.clear()
            return targets

        now = clock()
        active = [(rule.deadline, rule.number, tuple(word.casefold() for word in rule.keywords))
                  for rule in self.gmud_rules if rule.deadline > now]
        active.sort(key=lambda entry: entry[0], reverse=True)
        active_deadlines = {deadline for deadline, _, _ in active}
        self.gmud_attempts = {deadline: attempts for deadline, attempts in self.gmud_attempts.items()
                              if deadline in active_deadlines}
        if not active:
            return targets

        for host, host_item in server.hosts.items():
            for service, item in host_item.services.items():
                if item.status not in ('WARNING', 'CRITICAL'):
                    continue
                service_name = service.casefold()
                match = next((entry for entry in active if any(word in service_name for word in entry[2])), None)
                if match is None:
                    continue
                deadline, number, _ = match
                target = (host, service)
                targets.add(target)
                if item.scheduled_downtime or config.gmud_downtime_rules != saved or clock() >= deadline:
                    continue
                if deadline not in self.gmud_attempts:
                    self.gmud_attempts[deadline] = window_attempts(config.configdir, server.name,
                                                                  deadline.isoformat(), source=GMUD_SOURCE)
                attempts = self.gmud_attempts[deadline]
                if target not in attempts:
                    submit_downtime(server, config, target, deadline, number, GMUD_SOURCE, clock)
                    attempts.add(target)
        return targets
