'use strict';
// pages which are only a note and some tables, the history, the reports and the settings

// title and the entry of the menu which opens its window
const PAGES = {incidents: ['Incidents', 'incidents'], tree: ['Tree of alerts', 'tree'], maps: ['Maps', 'maps'],
  systems: ['Systems', 'systems'], oncall: ['On call', 'oncall'], runbooks: ['Runbooks', 'runbooks'],
  triage: ['Triage rules', 'triage'], runs: ['Automation runs', 'automation_runs'],
  deliveries: ['Sent notifications', 'deliveries'], monitors: ['Monitors', 'settings'],
  actions: ['Custom actions', 'settings 3'], snoozed: ['Snoozed alerts', ''], relations: ['Relations', 'incidents']};
const TYPING = 300;
// number of the question whose answer is wanted, for every kind of question
const asked = {};
let older = null, typing = 0, settings = null, tab = 0, shownButtons = [];
const changes = new Map();

// the answer, or null if something else was asked in the meantime
async function askLatest(kind, path, note) {
  const number = asked[kind] = (asked[kind] || 0) + 1;
  try {
    const answer = await ask(path);
    return number === asked[kind] ? answer : null;
  } catch (error) {
    if (number === asked[kind]) {
      get(note).textContent = error instanceof Refused ? `This page is not connected. ${MENU}` :
        error instanceof TypeError ? 'Nagstamon does not answer.' : `This is not available: ${error.message}.`;
    }
    return null;
  }
}

function openView() {
  if (!status) return;
  if (PAGES[view]) {
    const [title, entry] = PAGES[view];
    if (get('title-page').textContent !== title) {
      get('title-page').textContent = title;
      get('page-open').dataset.entry = entry;
      get('page-open').hidden = !entry;
      get('page-note').textContent = 'Reading...';
      get('page-tables').replaceChildren();
      get('page-new').replaceChildren();
      shownButtons = [];
    }
    loadPage();
  }
  if (view === 'history') searchPast();
  if (view === 'reports') loadReport();
  if (view === 'settings' && !changes.size) loadSettings();
}

// --- tables

function doButton(button, id) {
  if (button.do === 'form' || button.do === 'copy') return openForm(button.value, id, button.do === 'copy');
  if (button.do === 'delete') return deleteEntry(button.value, id, button.confirm);
  if (button.do === 'text') return openText(button.value, id, button.label);
  const method = async () => {
    await send(button.do === 'entry' ? 'api/entry' : 'api/do',
               button.do === 'entry' ? {name: button.value} : {do: button.do, id, value: button.value});
    return `${button.label}: done.`;
  };
  if (button.confirm) confirmFirst(button.label, button.confirm, method);
  else {
    method().then(text => {
      tell(text);
      refresh();
    }, error => tell(error instanceof TypeError ? 'Nagstamon does not answer.' : error.message));
    get('details').close();
  }
}

function makeTableRow(table, index, open) {
  const cells = table.rows[index], id = table.ids?.[index], buttons = table.buttons?.[index] || [];
  // many buttons have their place in the details
  const inside = buttons.length < 2, row = make('tr', null, table.headers.some(name => /^(Status|Worst)/.test(name)) ?
    cells.find(cell => STATES.includes(cell)) || '' : '');
  const elements = () => buttons.map(button => makeButton(button.label, () => doButton(button, id)));
  cells.forEach((text, column) => {
    const cell = make('td');
    if (column === 0 && open) {
      const button = make('button', text || '-', 'link');
      button.type = 'button';
      button.addEventListener('click', () => open(id, cells, table.details?.[index] || '', inside ? [] : elements(), table));
      cell.append(button);
    } else if (STATES.includes(text)) cell.append(make('span', text, 'state'));
    else cell.textContent = text;
    if (column === 0 && table.indents) cell.classList.add(`level-${Math.min(table.indents[index], 5)}`);
    row.append(cell);
  });
  if (table.buttons) {
    const cell = make('td', null, 'short');
    if (inside) cell.append(...elements());
    row.append(cell);
  }
  row.dataset.key = JSON.stringify(id ?? [index, cells[0]]);
  return row;
}

function openRow(id, cells, text, buttons, table) {
  openDetails(cells[0] || table.title, table.headers.map((name, column) => [name, cells[column]]).slice(1), text, buttons);
  if (view === 'incidents') send('api/do', {do: 'incident_seen', id}).catch(() => {});
}

function fillTables(box, tables, open) {
  // the same tables are filled again, so whoever scrolls or uses the keyboard stays where they are
  const names = tables.map(table => table.title + table.headers).join();
  if (box.dataset.names !== names) {
    box.dataset.names = names;
    box.replaceChildren(...tables.flatMap(table => {
      const scroll = make('div', null, 'scroll'), element = make('table'), head = make('tr');
      head.append(...table.headers.map(name => make('th', name)));
      if (table.buttons) head.append(make('th'));
      element.createTHead().append(head);
      element.createTBody();
      scroll.append(element);
      return [make('h3', table.title), scroll];
    }));
  }
  tables.forEach((table, number) => {
    const rows = table.rows.map((_, index) => makeTableRow(table, index, table.details || table.buttons?.[index].length > 1 || open !== openRow ? open : null));
    fillRows(box.querySelectorAll('tbody')[number], rows.length ? rows : noRows(table.headers.length + 1, 'Nothing.'));
  });
}

async function loadPage() {
  const answer = await askLatest('page', `api/page/${view}`, 'page-note');
  if (!answer || !PAGES[view]) return;
  get('page-note').textContent = answer.note;
  if (!same(answer.new || [], shownButtons)) {
    shownButtons = answer.new || [];
    get('page-new').replaceChildren(...shownButtons.map(button => makeButton(button.label, () => doButton(button))));
  }
  fillTables(get('page-tables'), answer.tables, openRow);
}

// --- history

let past = null;

async function searchPast(more) {
  const query = new URLSearchParams({text: get('past-text').value, monitor: get('past-monitor').value, period: get('past-period').value});
  if (more === true && older) for (const [key, value] of Object.entries(older)) query.set(key, value);
  else past = null;
  if (!past) get('past-note').textContent = 'Searching...';
  const answer = await askLatest('past', `api/history?${query}`, 'past-note');
  if (!answer) return;
  const [table] = answer.tables;
  if (past) {
    past.rows.push(...table.rows);
    past.ids.push(...table.ids);
  } else past = table;
  older = answer.next;
  get('past-more').hidden = !older;
  get('past-note').textContent = `${past.rows.length} alerts${older ? ' shown, there are older ones' : ''}. ${answer.note}`;
  fillTables(get('past-tables'), [past], openPast);
}

async function openPast(id, cells, _text, _buttons, table) {
  const answer = await askLatest('events', `api/events?${new URLSearchParams({id})}`, 'past-note');
  if (answer) openDetails([cells[3], cells[4]].filter(Boolean).join(' - '), table.headers.map((name, column) => [name, cells[column]]), answer.text, []);
}

// --- reports

function getReportQuery() {
  const query = new URLSearchParams({kind: get('report-kind').value, monitor: get('report-monitor').value, period: get('report-period').value});
  if (!get('report-period').value) {
    for (const key of ['since', 'until']) query.set(key, new Date(get(`report-${key}`).value).getTime() / 1000);
  }
  return query;
}

async function loadReport() {
  const own = !get('report-period').value;
  get('report-range').hidden = !own;
  get('report-handover').hidden = own || get('report-kind').value !== 'shift';
  if (own && !(get('report-since').value && get('report-until').value)) {
    get('report-note').textContent = 'Choose when it begins and ends.';
    get('report-tables').replaceChildren();
    get('report-tables').dataset.names = '';
    return;
  }
  get('report-note').textContent = 'Reading the history...';
  const answer = await askLatest('report', `api/report?${getReportQuery()}`, 'report-note');
  if (!answer) return;
  get('report-note').textContent = [answer.note, ...answer.notes].join(' ');
  fillTables(get('report-tables'), answer.tables, openRow);
}

async function exportReport(format) {
  const query = getReportQuery();
  query.set('format', format);
  const answer = await askLatest('export', `api/report?${query}`, 'report-note');
  if (!answer) return;
  if (format === 'txt') {
    try {
      await navigator.clipboard.writeText(answer.text);
      tell('The whole report was copied.');
    } catch {
      tell('The browser did not allow to copy it.');
    }
    return;
  }
  tell(saveFile(answer));
}

// --- settings

async function loadSettings() {
  get('settings-note').textContent = 'Reading...';
  const answer = await askLatest('settings', 'api/settings', 'settings-note');
  if (!answer) return;
  settings = answer;
  changes.clear();
  get('settings-note').textContent = '';
  showSettings();
}

function showSettings() {
  get('settings-tabs').replaceChildren(...settings.tabs.map(({title}, number) => {
    const button = makeButton(title, () => {
      tab = number;
      showSettings();
      get('settings-tabs').children[number].focus();
    });
    button.setAttribute('aria-pressed', number === tab);
    return button;
  }));
  fillGroups(get('settings-fields'), settings.tabs[tab].entries, makeSetting);
  get('settings-links').replaceChildren(...makeSettingsLinks(settings.tabs[tab]));
  countChanges();
}

function makeSetting(entry) {
  return makeEntry(entry, changes.has(entry.name) || entry.kind === 'secret' ? changes.get(entry.name) : entry.value, value => {
    if (entry.kind === 'radio') {
      // only the chosen one is sent, Nagstamon switches the others off
      for (const other of settings.tabs[tab].entries) if (other.set === entry.set) changes.set(other.name, false);
    }
    if (value === undefined || entry.kind !== 'secret' && entry.kind !== 'radio' && same(value, entry.value)) {
      changes.delete(entry.name);
    } else changes.set(entry.name, value);
    if (entry.kind === 'radio' && entry.value) {
      for (const other of settings.tabs[tab].entries) if (other.set === entry.set) changes.delete(other.name);
    }
    countChanges();
  });
}

// what is changed somewhere else, and defaults of this tab
function makeSettingsLinks({title, entries, only}) {
  const parts = [], page = {Servers: ['Monitors', 'monitors'], Actions: ['Custom actions', 'actions']}[title];
  if (page) parts.push(makeButton(page[0], () => { location.hash = page[1]; }));
  const known = entries.filter(entry => entry.default !== undefined);
  if (known.length) {
    parts.push(makeButton('Restore defaults', () => {
      for (const entry of known) {
        if (same(entry.default, entry.value)) changes.delete(entry.name);
        else changes.set(entry.name, entry.default);
      }
      showSettings();
    }));
  }
  if (only.length) {
    parts.push(makeButton('Open the window', () => runEntry(`settings ${tab}`, 'Settings')), make('span',
      `Only there, because it starts programs or needs files of this computer: ${only.join(', ')}.`, 'muted'));
  }
  return parts;
}

function getChanges() {
  const radios = new Set(settings.tabs.flatMap(({entries}) => entries).filter(entry => entry.kind === 'radio').map(entry => entry.name));
  return Object.fromEntries([...changes].filter(([name, value]) => value || !radios.has(name)));
}

function countChanges() {
  const number = Object.keys(getChanges()).length;
  get('settings-save').disabled = get('settings-undo').disabled = !number;
  get('settings-changes').textContent = number ? `${number} not saved` : '';
}

async function saveSettings() {
  get('settings-save').disabled = true;
  try {
    const answer = await sendConfirmed('api/settings', {values: getChanges()});
    if (!answer) {
      countChanges();
      return;
    }
    await loadSettings();
    get('settings-note').textContent = `Saved. ${answer.note}`;
    refresh();
  } catch (error) {
    get('settings-note').textContent = `Nothing was saved. ${explain(error)}`;
    countChanges();
  }
}

for (const id of ['past-monitor', 'past-period']) get(id).addEventListener('change', searchPast);
get('past-text').addEventListener('input', () => {
  clearTimeout(typing);
  typing = setTimeout(searchPast, TYPING);
});
get('past-more').addEventListener('click', () => searchPast(true));
for (const id of ['kind', 'monitor', 'period', 'since', 'until']) get(`report-${id}`).addEventListener('change', loadReport);
for (const button of document.querySelectorAll('.export')) button.addEventListener('click', () => exportReport(button.dataset.format));
get('settings-undo').addEventListener('click', () => {
  changes.clear();
  showSettings();
});
get('settings-form').addEventListener('submit', event => {
  event.preventDefault();
  saveSettings();
});
get('report-handover').addEventListener('click', () =>
  openForm('handover', `${get('report-period').value} ${get('report-monitor').value}`));
window.addEventListener('beforeunload', event => (changes.size || formChanges.size) && event.preventDefault());
