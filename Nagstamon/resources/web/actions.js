'use strict';
// everything which changes something: each command is confirmed by the user and has a number which works only once

const COMMANDS = {
  acknowledge: ['Acknowledge', 'The monitor is told that somebody takes care of it, for everybody.'],
  downtime: ['Downtime', 'The monitor is told not to notify about it for a while, for everybody.'],
  recheck: ['Recheck', 'The monitor checks it again as soon as possible.'],
};
const NOTES = {
  take: ['Take over', 'You get responsible and the stage gets "Working on it". Only this Nagstamon knows it.'],
  responsible: ['Responsible', 'Without a name nobody is responsible anymore. Only this Nagstamon knows it.'],
  stage: ['Stage', 'Only this Nagstamon knows it, nothing is sent to the monitor.'],
  snooze: ['Snooze', 'Hidden for a while, only in this Nagstamon. You are not notified about it meanwhile, critical ones too.'],
  pin: ['Pin', 'Pinned alerts stay at the top, only in this Nagstamon.'],
  priority: ['Priority', 'Without an adjusted priority the rules decide again. Only this Nagstamon knows it.'],
};
const ENTRIES = {refresh: 'Refresh', recheck: 'Recheck all', control_room: 'Control room', dashboard: 'Dashboard window',
  shift_panel: 'Shift panel window', save_position: 'Save position', fork: 'Fork on GitHub', about: 'About', exit: 'Exit'};
const CONFIRM = {recheck: 'Every monitor checks all hosts and services of its alerts again. Go on?',
  exit: 'Nagstamon is closed. Nobody is told about alerts anymore, and this page stops working. Go on?'};
const MAX_LISTED = 12, MAX_TARGETS = 200;
const selected = new Set();
// what the open dialog sends, null if it is only read
let work = null, sending = false;

const getKey = alert => JSON.stringify([alert.monitor, alert.host, alert.service]);
const getName = alert => `${[alert.host, alert.service].filter(Boolean).join(' - ')} (${alert.monitor})`;

function tell(text) {
  get('news').textContent = text;
  get('news').hidden = !text;
}

async function send(path, body) {
  const response = await fetch(path, {method: 'POST', body: JSON.stringify(body),
    headers: {'Content-Type': 'application/json', 'X-DashManage': '1', 'X-Request-Id': crypto.randomUUID()}});
  const answer = await response.json();
  if (response.status === 401) throw new Error(`this page is not connected. ${MENU}`);
  if (!response.ok) throw new Error(answer.error);
  return answer;
}

// --- choosing alerts

function makeCheck(alert) {
  const box = make('input');
  box.type = 'checkbox';
  box.checked = selected.has(getKey(alert));
  box.dataset.short = 1;
  box.setAttribute('aria-label', `Select ${getName(alert)}`);
  box.addEventListener('change', () => {
    if (box.checked) selected.add(getKey(alert));
    else selected.delete(getKey(alert));
    show();
  });
  return box;
}

function makeGroupCheck(alerts) {
  const cell = make('td', null, 'short'), box = make('input'), chosenOnes = alerts.filter(alert => selected.has(getKey(alert)));
  box.type = 'checkbox';
  box.checked = chosenOnes.length === alerts.length;
  box.indeterminate = chosenOnes.length > 0 && !box.checked;
  box.setAttribute('aria-label', 'Select all alerts of the incident');
  box.addEventListener('change', () => {
    for (const alert of alerts) {
      if (box.checked) selected.add(getKey(alert));
      else selected.delete(getKey(alert));
    }
    show();
  });
  cell.append(box);
  return cell;
}

function getSelected() {
  return status.alerts.filter(alert => selected.has(getKey(alert)));
}

function showSelection() {
  const known = new Set(status.alerts.map(getKey));
  // what is over can not be chosen anymore
  for (const key of selected) if (!known.has(key)) selected.delete(key);
  get('selection').hidden = !selected.size || !['alerts', 'shift'].includes(view);
  get('selection-count').textContent = `${selected.size} selected`;
  if (!get('selection-actions').children.length) get('selection-actions').append(...makeActions(getSelected));
}

function makeButton(text, method) {
  const button = make('button', text);
  button.type = 'button';
  button.addEventListener('click', method);
  return button;
}

function makeActions(getAlerts) {
  return [...Object.entries(COMMANDS), ...Object.entries(NOTES)].map(([name, [title]]) =>
    makeButton(title, () => openAction(name, getAlerts())));
}

// --- the dialog

function addField(name, title, element, value) {
  const label = make('label', null, element.type === 'checkbox' ? 'line' : 'field');
  element.id = `field-${name}`;
  element.name = name;
  if (element.type === 'checkbox') {
    element.checked = value;
    label.append(element, title);
  } else {
    element.value = value;
    label.append(make('span', title), element);
  }
  get('action-fields').append(label);
  return element;
}

function addSelect(title, choices) {
  const select = make('select');
  select.append(...choices.map(([key, text]) => new Option(text, key)));
  return addField('value', title, select, choices[0][0]);
}

function makeInput(type, values = {}) {
  return Object.assign(make('input'), {type, ...values});
}

function openDialog(title, text, targets, button) {
  get('action-title').textContent = title;
  get('action-text').textContent = text;
  get('action-targets').replaceChildren(...targets.slice(0, MAX_LISTED).map(target => make('li', target)));
  if (targets.length > MAX_LISTED) get('action-targets').append(make('li', `and ${targets.length - MAX_LISTED} more`));
  get('action-fields').replaceChildren();
  get('action-result').textContent = '';
  get('action-send').textContent = button;
  get('action-send').hidden = false;
  get('action-close').textContent = 'Cancel';
  get('details').close();
  get('action').showModal();
}

function openAction(name, alerts) {
  const [title, text] = COMMANDS[name] || NOTES[name], defaults = status.defaults;
  const supported = new Map(status.monitors.map(monitor => [monitor.name, monitor.actions || []]));
  const possible = COMMANDS[name] ? alerts.filter(alert => supported.get(alert.monitor)?.includes(name)) : alerts;
  const without = alerts.length - possible.length;
  openDialog(title, without ? `${text} ${without} left out, their monitor does not offer it.` : text,
             possible.map(getName), possible.length > 1 ? `${title} (${possible.length})` : title);
  if (!possible.length || possible.length > MAX_TARGETS) {
    get('action-result').textContent = possible.length ? `At most ${MAX_TARGETS} at once.` : 'There is nothing to do.';
    get('action-send').hidden = true;
    return;
  }
  if (name === 'acknowledge') {
    addField('comment', 'Comment', makeInput('text', {maxLength: 1000}), defaults.acknowledge_comment || '');
    addField('sticky', 'Sticky, until it is solved', makeInput('checkbox'), defaults.acknowledge_sticky === true);
    addField('notify', 'Send notification', makeInput('checkbox'), defaults.acknowledge_notify === true);
    addField('persistent', 'Persistent comment', makeInput('checkbox'), defaults.acknowledge_persistent === true);
  } else if (name === 'downtime') {
    addField('comment', 'Comment', makeInput('text', {maxLength: 1000}), defaults.downtime_comment || '');
    addField('hours', 'Hours from now on', makeInput('number', {min: 0, max: 8760, required: true}), defaults.downtime_hours ?? 2);
    addField('minutes', 'Minutes', makeInput('number', {min: 0, max: 59, required: true}), defaults.downtime_minutes ?? 0);
  } else if (name === 'responsible') {
    addField('value', 'Name', makeInput('text', {maxLength: 100}), possible.length === 1 ? possible[0].responsible : status.user);
  } else if (name === 'stage') {
    const select = make('select');
    select.append(...status.stages.map(([key, text]) => new Option(text, key)));
    addField('value', 'Stage', select, possible[0].stage);
  } else if (name === 'pin') addSelect('Pinned', [['yes', 'yes, at the top'], ['no', 'no']]);
  else if (name === 'priority') {
    addSelect('Priority', [['automatic', 'by the rules'], ...[1, 2, 3, 4, 5].map(number => [`P${number}`, `P${number}`])]);
    addField('reason', 'Reason, needed for an adjusted one', makeInput('text', {maxLength: 300}), '');
  } else if (name === 'snooze') {
    addField('hours', 'Hours, up to 7 days', makeInput('number', {min: 0, max: 168, required: true}), 1);
    addField('minutes', 'Minutes', makeInput('number', {min: 0, max: 59, required: true}), 0);
    addField('reason', 'Reason', makeInput('text', {maxLength: 300}), '');
  }
  work = COMMANDS[name] ? () => sendCommands(name, possible) : async () => {
    const {reason, hours, minutes} = readFields();
    await send('api/do', {do: name, value: get('field-value')?.value || '', reason, minutes: hours * 60 + minutes,
                          alerts: possible.map(alert => [alert.monitor, alert.host, alert.service])});
    return `${title}: done for ${possible.length}.`;
  };
}

function readFields() {
  return Object.fromEntries([...get('action-fields').querySelectorAll('input')].map(field =>
    [field.name, field.type === 'checkbox' ? field.checked : field.type === 'number' ? Number(field.value) : field.value]));
}

async function sendCommands(name, alerts) {
  // one after the other, a monitor must not be overrun and every answer counts for its own alert
  const values = readFields(), problems = [];
  let done = 0;
  for (const alert of alerts) {
    get('action-result').textContent = `${done + problems.length + 1} of ${alerts.length}...`;
    try {
      const answer = await send('api/action', {...values, action: name, server: alert.monitor, host: alert.host, service: alert.service});
      if (answer.ok) done += 1;
      else problems.push(`${getName(alert)}: the result is not known, ${answer.message || 'look at the monitor before you repeat it'}`);
    } catch (error) {
      problems.push(error instanceof TypeError ? `${getName(alert)}: no answer, look at the monitor before you repeat it`
                                               : `${getName(alert)}: ${error.message}`);
    }
  }
  if (problems.length) {
    get('action-targets').replaceChildren(...problems.map(problem => make('li', problem)));
    throw new Error(`${done} sent, ${problems.length} not:`);
  }
  return `${COMMANDS[name][0]}: sent for ${done}. It is seen here after the next refresh of the monitor.`;
}

// a question before something is done
function confirmFirst(title, text, method) {
  openDialog(title, text, [], title);
  work = method;
}

async function submitAction() {
  if (!work || sending) return;
  sending = true;
  get('action-send').disabled = true;
  try {
    const text = await work();
    get('action').close();
    selected.clear();
    tell(text);
    refresh();
  } catch (error) {
    // nothing is sent twice by mistake
    get('action-result').textContent = error instanceof TypeError ? 'Nagstamon does not answer.' : error.message;
    get('action-send').hidden = true;
    get('action-close').textContent = 'Close';
  }
  sending = false;
  work = null;
  get('action-send').disabled = false;
}

// --- entries of the menu

function runEntry(name, title) {
  const method = async () => {
    await send('api/entry', {name});
    return `${title}: Nagstamon does it on this computer.`;
  };
  if (CONFIRM[name]) confirmFirst(title, CONFIRM[name], method);
  else method().then(tell, error => tell(error instanceof TypeError ? 'Nagstamon does not answer.' : error.message));
}

function showEntries() {
  if (get('entries').children.length) return;
  get('entries').append(...Object.entries(ENTRIES).filter(([name]) => status.entries.includes(name))
    .map(([name, title]) => makeButton(title, () => runEntry(name, title))));
}

get('action-form').addEventListener('submit', event => {
  event.preventDefault();
  submitAction();
});
get('action').addEventListener('cancel', event => sending && event.preventDefault());
get('action').addEventListener('close', () => { if (!sending) work = null; });
get('action-close').addEventListener('click', () => sending || get('action').close());
get('selection-clear').addEventListener('click', () => {
  selected.clear();
  show();
});
for (const button of document.querySelectorAll('.open')) {
  button.addEventListener('click', () => runEntry(button.dataset.entry, 'Open the window'));
}
