'use strict';
// texts of the monitors are never trusted: everything is shown by textContent, no HTML is made of data

const SECONDS = 5, HISTORY_SECONDS = 300, MAX_ROWS = 500;
const VIEWS = ['alerts', 'dashboard', 'shift', 'history', 'reports', 'settings', 'nagstamon'];
const STATES = ['DISASTER', 'DOWN', 'UNREACHABLE', 'CRITICAL', 'HIGH', 'AVERAGE', 'WARNING', 'UNKNOWN', 'INFORMATION'];
const CRITICAL = new Set(['DISASTER', 'DOWN', 'UNREACHABLE', 'CRITICAL']);
const WEEKDAYS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];
const FILTERS = {mine: 'Mine', nobody: 'Nobody', risk: 'SLA at risk', ticket: 'With ticket'};
const MENU = 'Choose "Open DashManage" in the menu of Nagstamon.';

const get = id => document.getElementById(id);
const chosen = {states: new Set(), stages: new Set(), filters: new Set()};
const folded = new Set();
let view = 'alerts', status = null, overview = null;
let timer = 0, historyAt = 0, historyNumber = 0;

function make(tag, text, className) {
  const element = document.createElement(tag);
  if (text !== undefined && text !== null) element.textContent = text;
  if (className) element.className = className;
  return element;
}

function count(items, key) {
  const numbers = {};
  for (const item of items) for (const value of [item[key]].flat()) numbers[value] = (numbers[value] || 0) + 1;
  return numbers;
}

function age(seconds) {
  if (seconds === null) return '';
  const days = Math.floor(seconds / 86400), hours = Math.floor(seconds % 86400 / 3600);
  return [days ? `${days}d` : '', hours ? `${hours}h` : '', `${Math.floor(seconds % 3600 / 60)}m`].filter(Boolean).join(' ');
}

function say(text) {
  // only when it changes, otherwise screen readers tell it again and again
  if (get('message').textContent !== text) get('message').textContent = text;
  get('message').hidden = !text;
  document.body.classList.toggle('old', Boolean(text));
}

// --- talking to Nagstamon

class Refused extends Error {}

async function ask(path) {
  const response = await fetch(path, {headers: {'X-DashManage': '1'}});
  const answer = await response.json();
  if (response.status === 401) throw new Refused();
  if (!response.ok) throw new Error(answer.error);
  return answer;
}

async function signIn() {
  const key = new URLSearchParams(location.hash.slice(1)).get('key');
  if (!key) return;
  // the key works only once, it has nothing to do in the history of the browser
  history.replaceState(null, '', '#alerts');
  // the answer sets a cookie which no script can read
  await fetch('session', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({key})});
}

async function refresh() {
  clearTimeout(timer);
  if (document.hidden) return;
  const first = !status;
  try {
    status = await ask('api/status');
    say('');
    get('content').hidden = false;
    show();
    if (view === 'dashboard' && Date.now() - historyAt > HISTORY_SECONDS * 1000) loadHistory();
    if (first) openView();
    else if (PAGES[view]) loadPage();
  } catch (error) {
    if (error instanceof Refused) {
      say(`This page is not connected. ${MENU}`);
      return;
    }
    const known = status ? ` What you see is from ${new Date(status.generated * 1000).toLocaleTimeString()}.` : '';
    say(error instanceof TypeError ? `Nagstamon does not answer, maybe it was closed.${known} After a new start: ${MENU}`
                                   : `No news from Nagstamon: ${error.message}.${known}`);
  }
  clearTimeout(timer);
  timer = setTimeout(refresh, SECONDS * 1000);
}

// --- parts of the page

function fillSelect(select, names) {
  const wanted = ['', ...names], known = [...select.options].map(option => option.value);
  if (wanted.length === known.length && wanted.every((name, index) => name === known[index])) return;
  const value = select.value;
  select.replaceChildren(...wanted.map(name => new Option(name || 'All monitors', name)));
  select.value = names.includes(value) ? value : '';
}

function fillButtons(box, group, items) {
  // kept as long as they are the same ones, so the focus stays
  const same = box.children.length === items.length && items.every(([name], index) => box.children[index].dataset.name === name);
  if (!same) {
    box.replaceChildren(...items.map(([name]) => {
      const button = make('button');
      button.type = 'button';
      button.dataset.name = name;
      button.addEventListener('click', () => {
        if (!group.delete(name)) group.add(name);
        show();
      });
      return button;
    }));
  }
  items.forEach(([name, text], index) => {
    box.children[index].textContent = text;
    box.children[index].setAttribute('aria-pressed', group.has(name));
  });
}

function fillRows(body, rows) {
  // whoever uses the keyboard stays at the same alert
  const focused = body.contains(document.activeElement) ? document.activeElement.closest('tr').dataset.key : null;
  const box = focused && document.activeElement.type === 'checkbox';
  body.replaceChildren(...rows);
  if (focused) rows.find(row => row.dataset.key === focused)?.querySelector(box ? 'input' : 'button')?.focus();
}

function makeRow(cells, className) {
  const row = make('tr', null, className);
  for (const cell of cells) {
    if (cell instanceof Node) {
      const td = make('td', null, cell.dataset.short ? 'short' : '');
      td.append(cell);
      row.append(td);
    } else row.append(make('td', cell.text ?? cell, cell.text === undefined ? 'short' : ''));
  }
  return row;
}

function makeState(text) {
  const state = make('span', text, 'state');
  state.dataset.short = 1;
  return state;
}

function makeAlertRow(alert, name, cells) {
  const button = make('button', name, 'link');
  button.type = 'button';
  const row = makeRow(cells(button), `alert ${alert.status} ${CRITICAL.has(alert.status) ? 'critical' : ''} ${alert.handled ? 'handled' : ''}`);
  row.dataset.key = JSON.stringify([alert.monitor, alert.host, alert.service]);
  row.addEventListener('click', event => {
    // text may be marked to copy it
    if (!getSelection().toString() && !event.target.closest('input')) showDetails(alert);
  });
  return row;
}

// title, pairs of name and value, a longer text and buttons
function openDetails(title, values, text, buttons) {
  get('details-title').textContent = title;
  get('details').querySelector('dl').replaceChildren(
    ...values.filter(([, value]) => value).flatMap(([name, value]) => [make('dt', name), make('dd', value)]));
  get('details-text').textContent = text;
  get('details-text').hidden = !text;
  get('details-actions').replaceChildren(...buttons);
  if (!get('details').open) get('details').showModal();
}

function showDetails(alert) {
  const names = Object.fromEntries(status.stages);
  const values = [['Status', alert.status], ['Information', alert.info], ['Monitor', alert.monitor],
    ['Priority', `P${alert.priority}`], ['Duration', alert.duration], ['Last check', alert.last_check],
    ['Attempt', alert.attempt], ['Handled', alert.handled ? 'Yes, acknowledged or in downtime' : 'No'],
    ['Stage', names[alert.stage]], ['Responsible', alert.responsible || 'Nobody'], ['SLA', alert.sla],
    ['Tickets', alert.tickets.join(', ')], ['Comment', alert.comment]];
  openDetails([alert.host, alert.service].filter(Boolean).join(' - '), values, '', makeActions(() => [alert]));
}

// --- views

function show() {
  if (!status) return;
  for (const name of VIEWS) get(name).hidden = name !== view;
  get('page').hidden = !PAGES[view];
  for (const link of document.querySelectorAll('nav a')) {
    if (link.hash === `#${view}`) link.setAttribute('aria-current', 'page');
    else link.removeAttribute('aria-current');
  }
  document.title = `${status.alerts.length} alerts - DashManage`;
  get('nav-alerts').textContent = status.alerts.length;
  get('nav-shift').textContent = status.alerts.filter(alert => alert.filters.includes('nobody')).length;
  // a list without alerts must not look fine if a monitor does not answer
  get('sources').replaceChildren(...status.monitors.filter(monitor => !monitor.current).map(monitor =>
    make('p', `${monitor.name}: ${monitor.known ? 'not up to date' : 'nothing is known yet'} - ${monitor.source}`, 'source')));
  const names = status.monitors.map(monitor => monitor.name).sort((a, b) => a.localeCompare(b));
  fillSelect(get('monitor'), names);
  for (const id of ['history-monitor', 'past-monitor', 'report-monitor']) fillSelect(get(id), names);
  showSelection();
  ({alerts: showAlerts, dashboard: showDashboard, shift: showShift, nagstamon: showEntries})[view]?.();
}

function describe(shown) {
  let text = `${shown === status.alerts.length ? '' : `${shown} of `}${status.alerts.length} alerts`;
  if (shown > MAX_ROWS) text += `, the first ${MAX_ROWS} are listed`;
  if (status.hidden) text += `, ${status.hidden} more hidden by triage rules`;
  const time = new Date(status.generated * 1000).toLocaleTimeString();
  return `${text}. Snoozed ones and those hidden by filters are not counted. Updated ${time}.`;
}

function noRows(columns, text) {
  const row = make('tr'), cell = make('td', text, 'muted');
  cell.colSpan = columns;
  row.append(cell);
  return [row];
}

function whyEmpty() {
  if (status.alerts.length) return 'No alert fits to what is chosen above.';
  return status.monitors.every(monitor => monitor.current) ? 'No alert is open.' : 'No alert is known, but not every monitor answers.';
}

function showAlerts() {
  const words = get('search').value.toLowerCase().split(/\s+/).filter(Boolean), monitor = get('monitor').value;
  const found = status.alerts.filter(alert => (!monitor || alert.monitor === monitor) &&
    !(get('unhandled').checked && alert.handled) && words.every(word =>
      [alert.host, alert.service, alert.info, alert.status, alert.comment, alert.responsible].join('\n').toLowerCase().includes(word)));
  const numbers = count(found, 'status');
  const states = [...STATES, ...Object.keys(numbers).filter(state => !STATES.includes(state)).sort()];
  fillButtons(get('states'), chosen.states, states.filter(state => numbers[state] || chosen.states.has(state))
    .map(state => [state, `${state}  ${numbers[state] || 0}`]));
  const listed = found.filter(alert => !chosen.states.size || chosen.states.has(alert.status));
  get('alerts-note').textContent = describe(listed.length);
  const rows = listed.slice(0, MAX_ROWS).map(alert => makeAlertRow(alert, alert.host, button => {
    const info = make('div', alert.info, 'info');
    return [makeCheck(alert), makeState(alert.status), `P${alert.priority}`, button, {text: alert.service}, alert.duration, info, alert.monitor];
  }));
  fillRows(get('alerts-table').tBodies[0], rows.length ? rows : noRows(8, whyEmpty()));
}

function showShift() {
  const numbers = {...count(status.alerts, 'stage'), ...count(status.alerts, 'filters')};
  fillButtons(get('stages'), chosen.stages, status.stages.map(([key, name]) => [key, `${name}  ${numbers[key] || 0}`]));
  fillButtons(get('filters'), chosen.filters, Object.entries(FILTERS).map(([key, name]) => [key, `${name}  ${numbers[key] || 0}`]));
  const found = status.alerts.filter(alert => (!chosen.stages.size || chosen.stages.has(alert.stage)) &&
    [...chosen.filters].every(name => alert.filters.includes(name)));
  get('shift-note').textContent = describe(found.length);
  // Nagstamon has sorted them, an incident stands at the place of its most important alert
  const groups = new Map();
  found.slice(0, MAX_ROWS).forEach((alert, index) => {
    const key = alert.incident ?? index;
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key).push(alert);
  });
  const names = Object.fromEntries(status.stages), rows = [];
  for (const [incident, alerts] of groups) {
    const grouped = alerts.length > 1;
    if (grouped) rows.push(makeGroupRow(incident, alerts));
    if (grouped && folded.has(incident)) continue;
    for (const alert of alerts) {
      const row = makeAlertRow(alert, [alert.host, alert.service].filter(Boolean).join(' '), button =>
        [makeCheck(alert), `P${alert.priority}`, button, makeState(alert.status), age(alert.seconds), alert.sla, {text: alert.responsible || '-'},
         names[alert.stage], {text: alert.tickets.join(', ')}, alert.monitor]);
      row.classList.toggle('member', grouped);
      rows.push(row);
    }
  }
  fillRows(get('shift-table').tBodies[0], rows.length ? rows : noRows(10, whyEmpty()));
}

function makeGroupRow(incident, alerts) {
  const row = make('tr', null, 'group'), cell = make('td'), open = !folded.has(incident);
  const button = make('button', `${open ? '\u25BE' : '\u25B8'} Incident of ${alerts.length} alerts`, 'link');
  button.type = 'button';
  button.setAttribute('aria-expanded', open);
  button.addEventListener('click', () => {
    if (!folded.delete(incident)) folded.add(incident);
    showShift();
  });
  row.dataset.key = `incident ${incident}`;
  cell.colSpan = 8;
  cell.append(button);
  row.append(makeGroupCheck(alerts), make('td', `P${Math.min(...alerts.map(alert => alert.priority))}`, 'short'), cell);
  return row;
}

function makeTile(name, value, className) {
  const tile = make('div', null, `tile ${className || ''}`);
  tile.append(make('b', value), make('span', name, 'muted'));
  return tile;
}

function showDashboard() {
  const alerts = status.alerts, states = count(alerts, 'status'), priorities = count(alerts, 'priority');
  const unattended = alerts.filter(alert => alert.stage === 'new' && !alert.handled);
  const oldest = Math.max(...unattended.map(alert => alert.seconds ?? 0), 0);
  get('tiles').replaceChildren(
    makeTile('Open alerts', alerts.length), makeTile('Not attended', unattended.length),
    makeTile('Oldest not attended', unattended.length ? age(oldest) : '-'),
    ...Object.keys(priorities).sort().map(priority => makeTile(`Priority P${priority}`, priorities[priority])),
    ...STATES.filter(state => states[state]).map(state => makeTile(state, states[state], state)));
  get('monitors-table').tBodies[0].replaceChildren(...status.monitors.map(monitor => {
    const own = alerts.filter(alert => alert.monitor === monitor.name);
    return makeRow([{text: monitor.name}, monitor.known ? own.length : '?',
                    monitor.known ? own.filter(alert => !alert.handled).length : '?', {text: monitor.source}]);
  }));
}

async function loadHistory() {
  const number = ++historyNumber;
  historyAt = Date.now();
  if (!overview) get('history-note').textContent = 'Reading the history...';
  const query = new URLSearchParams({period: get('period').value, monitor: get('history-monitor').value});
  try {
    const answer = await ask(`api/overview?${query}`);
    // only the latest question matters
    if (number !== historyNumber) return;
    overview = answer;
  } catch (error) {
    if (number !== historyNumber) return;
    overview = null;
    get('history-note').textContent = `The history is not available${error.message ? `: ${error.message}` : ''}.`;
  }
  showHistory();
}

function fillTable(id, data) {
  const head = make('tr');
  head.append(...data.headers.map(name => make('th', name)));
  get(id).tHead.replaceChildren(head);
  get(id).tBodies[0].replaceChildren(...(data.rows.length ? data.rows.map(row => makeRow(row.map(text => ({text})))) :
    noRows(data.headers.length, 'Nothing in this period.')));
}

function showHistory() {
  get('overview').hidden = !overview;
  if (!overview) return;
  get('history-note').textContent = `Observed: ${overview.coverage} of the period. ${overview.automation.replace(/\.$/, '')}. Updated every 5 minutes.` +
    (overview.enabled ? '' : ' The history is switched off in the settings, nothing new is added.');
  get('numbers').replaceChildren(...Object.entries(overview.numbers).map(([name, value]) => makeTile(name, value)));
  fillTable('response', overview.response);
  fillTable('ranking', overview.ranking);
  showHeatmap();
}

function showHeatmap() {
  const heatmap = overview.heatmaps[get('metric').value][get('zone').value];
  const highest = Math.max(...heatmap.cells.flat().map(cell => cell.number), 1);
  const head = make('tr');
  head.append(make('th'), ...Array.from({length: 24}, (_, hour) => make('th', String(hour).padStart(2, '0'))));
  get('heatmap').tHead.replaceChildren(head);
  get('heatmap').tBodies[0].replaceChildren(...heatmap.cells.map((hours, day) => {
    const row = make('tr');
    row.append(make('th', WEEKDAYS[day]), ...hours.map(({number, observed}, hour) => {
      const name = `${WEEKDAYS[day]} ${String(hour).padStart(2, '0')}:00`;
      let cell;
      if (observed === null) {
        cell = make('td', '');
        cell.title = `${name}: not part of the period`;
      } else if (!observed && !number) {
        cell = make('td', '-', 'unseen');
        cell.title = `${name}: not observed`;
      } else {
        cell = make('td', `${number}${observed >= 0.95 ? '' : '*'}`);
        cell.title = `${name}: ${number}, observed ${Math.floor(observed * 100)} % of the time`;
        if (number) {
          const part = 0.2 + 0.8 * number / highest;
          cell.style.backgroundColor = `color-mix(in srgb, #8AB4F8 ${part * 100}%, #16171A)`;
          cell.style.color = part > 0.55 ? '#000' : '#fff';
        }
      }
      return cell;
    }));
    return row;
  }));
  get('heatmap-note').textContent = '- means not observed, * observed only in part.' +
    (heatmap.unknown ? ` ${heatmap.unknown} more happened while nobody observed, their hour is not known.` : '');
}

// --- start

function choose() {
  const wanted = location.hash.slice(1);
  view = VIEWS.includes(wanted) || PAGES[wanted] ? wanted : 'alerts';
  tell('');
  show();
  openView();
  if (view === 'dashboard' && status && Date.now() - historyAt > HISTORY_SECONDS * 1000) loadHistory();
}

async function start() {
  try {
    await signIn();
  } catch {
    // refresh() tells it
  }
  choose();
  refresh();
}

for (const id of ['search', 'monitor', 'unhandled']) get(id).addEventListener('input', show);
for (const id of ['period', 'history-monitor']) get(id).addEventListener('change', loadHistory);
for (const id of ['metric', 'zone']) get(id).addEventListener('change', () => overview && showHeatmap());
get('details-close').addEventListener('click', () => get('details').close());
window.addEventListener('hashchange', () => location.hash.startsWith('#key=') ? start() : choose());
document.addEventListener('visibilitychange', refresh);
// the other scripts are needed for it
document.addEventListener('DOMContentLoaded', start);
