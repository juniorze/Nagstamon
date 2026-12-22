'use strict';
// fields of every kind, for the settings and for the dialog with a form

const same = (one, other) => JSON.stringify(one) === JSON.stringify(other);
const INPUTS = {check: 'checkbox', radio: 'radio', number: 'number', color: 'color', secret: 'password', time: 'time',
  datetime: 'datetime-local'};
let formAnswer = null, formRequest = null, formBusy = false;
const formChanges = new Map();

async function copyText(text, what) {
  try {
    await navigator.clipboard.writeText(text);
    return `${what} copied.`;
  } catch {
    return 'The browser did not allow to copy it.';
  }
}

function saveFile({name, text}) {
  // with a mark at the beginning, without it Excel breaks accents
  const link = make('a'), url = URL.createObjectURL(new Blob([name.endsWith('.csv') ? '\uFEFF' : '', text]));
  link.href = url;
  link.download = name;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 10000);
  return `${name} is in the downloads of the browser.`;
}

const explain = error => error instanceof TypeError ? 'Nagstamon does not answer.' : error.message;

// --- questions which need a yes

function askQuestion(text) {
  return new Promise(resolve => {
    const dialog = get('question');
    get('question-text').textContent = text;
    dialog.returnValue = '';
    dialog.addEventListener('close', () => resolve(dialog.returnValue === 'yes'), {once: true});
    dialog.showModal();
    get('question-no').focus();
  });
}

// null if the user did not confirm it, Nagstamon only goes on with exactly the text which was confirmed
async function sendConfirmed(path, body) {
  const confirmed = [];
  for (;;) {
    const answer = await send(path, {...body, confirmed});
    if (!answer.question) return answer;
    if (!await askQuestion(answer.question)) return null;
    confirmed.push(answer.question);
  }
}

async function useAnswer(answer, text) {
  const parts = [text, answer.note];
  if (answer.copy) parts.push(await copyText(answer.copy, 'The message was'));
  if (answer.file) parts.push(saveFile(answer.file));
  return parts.filter(Boolean).join(' ');
}

// --- one field: change(value) is called with what the user wants, undefined for nothing

function makeEntry(entry, value, change) {
  if (entry.kind === 'info') return makeInfo(entry);
  if (entry.kind === 'button') return makeEntryButton(entry);
  if (entry.kind === 'snippets') return makeSnippets(entry);
  if (entry.kind === 'rows') return makeRows(entry, value, change);
  if (entry.kind === 'order') return makeOrder(entry, value, change);
  const boxed = entry.kind === 'check' || entry.kind === 'radio';
  const label = make('label', null, boxed ? 'line' : 'field');
  const field = makeField(entry, value, change);
  const title = make('span', entry.label + (entry.unit ? ` (${entry.unit})` : ''));
  if (entry.help) label.title = entry.help;
  if (entry.kind === 'secret') label.append(title, makeSecret(entry, field, value, change));
  else label.append(...(boxed ? [field, title] : [title, field]));
  return label;
}

function makeField(entry, value, change) {
  const {kind} = entry;
  const field = kind === 'choice' ? make('select') : kind === 'lines' ? make('textarea') : makeInput(INPUTS[kind] || 'text');
  if (kind === 'choice') field.append(...entry.choices.map(([key, text]) => new Option(text, key)));
  if (kind === 'number') Object.assign(field, {min: entry.min ?? 0, max: entry.max ?? 1e9, required: true});
  if (kind === 'radio') field.name = entry.set;
  if (kind === 'lines') field.rows = 4;
  if (kind === 'datetime') field.step = 1;
  if (entry.hint) field.placeholder = entry.hint;
  if (kind === 'check' || kind === 'radio') field.checked = value;
  else if (kind !== 'secret') field.value = value;
  if (kind !== 'secret') {
    field.addEventListener('input', () => change(kind === 'check' || kind === 'radio' ? field.checked :
      kind === 'number' ? Number(field.value) : kind === 'datetime' && field.value.length === 16 ? `${field.value}:00` :
        field.value));
  }
  return field;
}

// it is never known here, only whether there is one - without a value it stays as it is, an empty one removes it
function makeSecret(entry, field, value, change) {
  const box = make('span', null, 'bar');
  field.autocomplete = 'new-password';
  const show = () => {
    field.placeholder = value === '' ? 'will be removed' : entry.stored ? 'stored, type to replace it' : entry.hint || '';
  };
  field.value = value || '';
  field.addEventListener('input', () => {
    change(value = field.value || undefined);
    show();
  });
  box.append(field);
  if (entry.generate) {
    box.append(makeButton('New, copied', async () => {
      const bytes = crypto.getRandomValues(new Uint8Array(32));
      field.value = value = [...bytes].map(byte => byte.toString(16).padStart(2, '0')).join('');
      change(value);
      tell(`${await copyText(value, `${entry.label} was`)} It works after saving.`);
    }));
  }
  if (entry.stored) {
    box.append(makeButton('Remove', () => {
      field.value = value = '';
      show();
      change('');
    }));
  }
  show();
  return box;
}

function makeInfo(entry) {
  const text = make('p', entry.label ? `${entry.label}: ${entry.value}` : entry.value, 'muted info-text');
  return text;
}

function makeEntryButton(entry) {
  const button = makeButton(entry.label, async () => {
    const run = async () => {
      if (entry.do === 'test') {
        if (changes.size) throw new Error('Save the settings first, the stored ones are used.');
        tell('Asking...');
        return (await send('api/test', {kind: entry.value})).text;
      }
      await send(entry.do === 'entry' ? 'api/entry' : 'api/do', entry.do === 'entry' ? {name: entry.value} : {do: entry.value});
      return `${entry.label}: done.`;
    };
    if (entry.confirm && !await askQuestion(entry.confirm)) return;
    button.disabled = true;
    try {
      openDetails(entry.label, [], await run(), []);
      tell('');
    } catch (error) {
      tell(explain(error));
    }
    button.disabled = false;
  });
  const box = make('div', null, 'bar');
  box.append(button);
  return box;
}

function makeSnippets(entry) {
  const box = make('div'), bar = make('div', null, 'bar'), select = make('select'), text = make('pre');
  select.append(...Object.keys(entry.value).map(name => new Option(name, name)));
  select.setAttribute('aria-label', entry.label);
  const show = () => { text.textContent = entry.value[select.value]; };
  select.addEventListener('input', show);
  bar.append(make('span', entry.label), select, makeButton('Copy', async () => tell(await copyText(text.textContent, 'It was'))));
  box.append(bar, text);
  show();
  return box;
}

function makeMoves(items, index, move) {
  return [[-1, '↑', 'Move up'], [1, '↓', 'Move down']].map(([step, sign, title]) => {
    const button = makeButton(sign, () => {
      [items[index], items[index + step]] = [items[index + step], items[index]];
      move();
    });
    button.title = title;
    button.setAttribute('aria-label', title);
    button.disabled = !items[index + step];
    return button;
  });
}

function makeOrder(entry, value, change) {
  const items = structuredClone(value), box = make('div'), list = make('ul', null, 'order');
  const show = () => list.replaceChildren(...items.map((item, index) => {
    const line = make('li', null, 'bar'), label = make('label', null, 'line'), check = makeInput('checkbox', {checked: item[1]});
    check.addEventListener('input', () => {
      item[1] = check.checked;
      change(structuredClone(items));
    });
    label.append(check, entry.titles[item[0]]);
    line.append(...makeMoves(items, index, () => {
      show();
      change(structuredClone(items));
    }), label);
    return line;
  }));
  show();
  box.append(make('p', entry.label), list);
  return box;
}

function makeRows(entry, value, change) {
  const items = structuredClone(value), box = make('div', null, 'rows'), scroll = make('div', null, 'scroll');
  const table = make('table'), head = make('tr'), body = table.createTBody();
  const tellChange = () => change(structuredClone(items));
  head.append(...entry.columns.map(column => make('th', column.label)), ...(entry.closed ? [] : [make('th')]));
  table.createTHead().append(head);
  const show = () => body.replaceChildren(...items.map((item, index) => {
    const row = make('tr');
    for (const column of entry.columns) {
      const cell = make('td');
      if (column.fixed) cell.textContent = item[column.name];
      else {
        const field = makeField(column, item[column.name], changed => {
          item[column.name] = changed;
          tellChange();
        });
        field.setAttribute('aria-label', `${column.label}, line ${index + 1}`);
        cell.append(field);
      }
      row.append(cell);
    }
    if (!entry.closed) {
      const cell = make('td', null, 'short');
      const again = () => {
        show();
        tellChange();
      };
      const remove = makeButton('Remove', () => {
        items.splice(index, 1);
        again();
      });
      cell.append(...(entry.ordered ? makeMoves(items, index, again) : []), remove);
      row.append(cell);
    }
    return row;
  }));
  scroll.append(table);
  box.append(make('p', entry.label), scroll);
  if (!entry.closed) {
    box.append(makeButton('Add line', () => {
      if (items.length >= entry.limit) return;
      items.push(Object.fromEntries(entry.columns.map(column => [column.name,
        column.kind === 'check' ? false : column.kind === 'number' ? 0 : column.kind === 'choice' ? column.choices[0][0] : ''])));
      show();
      tellChange();
      body.lastElementChild.querySelector('input, select')?.focus();
    }));
  }
  show();
  return box;
}

// entries in boxes with the name of their group
function fillGroups(box, entries, makeOne) {
  const groups = new Map();
  for (const entry of entries) {
    if (!groups.has(entry.group)) {
      groups.set(entry.group, make('fieldset'));
      if (entry.group) groups.get(entry.group).append(make('legend', entry.group));
    }
    groups.get(entry.group).append(makeOne(entry));
  }
  box.replaceChildren(...groups.values());
}

// --- the dialog with a form

async function openForm(kind, id, copied) {
  try {
    const query = new URLSearchParams({id: id ?? '', copy: copied ? '1' : ''});
    const answer = await ask(`api/form/${kind}?${query}`);
    formAnswer = answer;
  } catch (error) {
    get('details').close();
    tell(error instanceof Refused ? `This page is not connected. ${MENU}` : explain(error));
    return;
  }
  formRequest = {kind, id: id ?? '', copy: Boolean(copied)};
  formChanges.clear();
  get('form-title').textContent = formAnswer.title;
  get('form-note').textContent = formAnswer.note;
  get('form-result').textContent = '';
  const parts = [];
  fillGroups(get('form-fields'), formAnswer.fields, entry => {
    const part = makeEntry(entry, entry.kind === 'secret' ? undefined : entry.value, value => {
      // of radio buttons only the chosen one is sent
      if (entry.kind === 'radio') for (const other of formAnswer.fields) if (other.set === entry.set) formChanges.delete(other.name);
      if (value === undefined || entry.kind !== 'secret' && same(value, entry.value)) formChanges.delete(entry.name);
      else formChanges.set(entry.name, value);
      showNeeded(parts);
    });
    parts.push([entry, part]);
    return part;
  });
  showNeeded(parts);
  get('details').close();
  get('form').showModal();
}

// some fields only make sense together with others
function showNeeded(parts) {
  const values = Object.fromEntries(formAnswer.fields.map(entry => [entry.name, formChanges.has(entry.name) ?
    formChanges.get(entry.name) : entry.value]));
  for (const [entry, part] of parts) {
    part.hidden = !Object.entries(entry.needs || {}).every(([name, wanted]) => wanted.includes(values[name]));
  }
  for (const box of get('form-fields').children) box.hidden = ![...box.children].some(part => part.tagName !== 'LEGEND' && !part.hidden);
}

async function saveForm() {
  if (formBusy) return;
  formBusy = true;
  get('form-save').disabled = true;
  get('form-result').textContent = '';
  try {
    const answer = await sendConfirmed('api/form', {...formRequest, values: Object.fromEntries(formChanges)});
    if (answer) {
      const text = await useAnswer(answer, `${formAnswer.title}: saved.`);
      formChanges.clear();
      get('form').close();
      tell(text);
      refresh();
    }
  } catch (error) {
    get('form-result').textContent = `Nothing was saved. ${explain(error)}`;
  }
  formBusy = false;
  get('form-save').disabled = false;
}

async function closeForm() {
  if (formBusy || formChanges.size && !await askQuestion('Forget what you have changed?')) return;
  formChanges.clear();
  get('form').close();
}

async function deleteEntry(kind, id, text) {
  if (!await askQuestion(text)) return;
  try {
    await send('api/delete', {kind, id});
    get('details').close();
    tell('Deleted.');
    refresh();
  } catch (error) {
    get('details').close();
    tell(explain(error));
  }
}

async function openText(kind, id, title) {
  try {
    openDetails(title, [], (await ask(`api/text?${new URLSearchParams({kind, id: id ?? ''})}`)).text, []);
  } catch (error) {
    tell(explain(error));
  }
}

get('form-form').addEventListener('submit', event => {
  event.preventDefault();
  saveForm();
});
get('form').addEventListener('cancel', event => {
  event.preventDefault();
  closeForm();
});
get('form-close').addEventListener('click', closeForm);
for (const answer of ['yes', 'no']) get(`question-${answer}`).addEventListener('click', () => get('question').close(answer));
