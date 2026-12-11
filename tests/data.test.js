// Checks on the committed lists in updated_data/ (what the site actually serves).

const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { loadApp, plain } = require('./helpers');

const root = path.join(__dirname, '..');

// Minimal CSV reader (quoted fields, doubled quotes, CRLF): Papa is only loaded in the browser.
function parseCsv(text) {
  const rows = [[]];
  let field = '';
  let quoted = false;
  for (let i = 0; i < text.length; i += 1) {
    const c = text[i];
    if (quoted) {
      if (c !== '"') field += c;
      else if (text[i + 1] === '"') { field += '"'; i += 1; }
      else quoted = false;
    } else if (c === '"') quoted = true;
    else if (c === ',') { rows.at(-1).push(field); field = ''; }
    else if (c === '\n') { rows.at(-1).push(field); field = ''; rows.push([]); }
    else if (c !== '\r') field += c;
  }
  if (field || rows.at(-1).length) rows.at(-1).push(field);
  else rows.pop();
  const [header, ...body] = rows;
  return { header, rows: body.map(r => Object.fromEntries(header.map((h, i) => [h, r[i]]))), widths: body.map(r => r.length) };
}

const app = loadApp();
const owners = plain(app.run('OWNER_KEYS'));
const lists = Object.fromEntries(owners.map(key => {
  const file = path.join(root, 'updated_data', `${key}-connections_updated.csv`);
  return [key, fs.existsSync(file) ? parseCsv(fs.readFileSync(file, 'utf8')) : null];
}));

test('Sudarshan has a list: a full network, not a close-connections one', () => {
  assert.ok(owners.includes('sudarshan'), 'sudarshan is missing from OWNERS');
  assert.equal(app.run(`ownerKind('sudarshan')`), 'all');
  assert.ok(lists.sudarshan, 'updated_data/sudarshan-connections_updated.csv is missing');
  assert.ok(lists.sudarshan.rows.length > 1000);
});

test('Every list file in updated_data/ is shown by the app', () => {
  const onDisk = fs.readdirSync(path.join(root, 'updated_data'))
    .map(f => /^(.+)-connections_updated\.csv$/.exec(f)?.[1])
    .filter(Boolean);
  assert.deepEqual(onDisk.filter(k => !owners.includes(k)), []);
});

for (const key of owners) {
  test(`${key}: well-formed, trimmed, no emails, no blank or repeated people`, () => {
    const list = lists[key];
    assert.ok(list, 'CSV missing');
    for (const column of ['First Name', 'Last Name', 'URL', 'Company', 'Position']) {
      assert.ok(list.header.includes(column), `missing column ${column}`);
    }
    assert.ok(!list.header.some(h => /email/i.test(h)), 'no email column');
    assert.ok(list.widths.every(n => n === list.header.length), 'every row has every column');

    const problems = [];
    const urls = new Set();
    list.rows.forEach((row, i) => {
      const line = `line ${i + 2}`;
      for (const [column, value] of Object.entries(row)) {
        if (value !== value.trim()) problems.push(`${line}: untrimmed ${column}`);
        if (/[\w.%+-]+@[\w-]+\.[a-z]{2,}/i.test(value)) problems.push(`${line}: email in ${column}`);
      }
      if (!`${row['First Name']}${row['Last Name']}`) problems.push(`${line}: no name`);
      const url = row.URL.toLowerCase().replace(/\/+$/, '');
      if (url && urls.has(url)) problems.push(`${line}: repeated URL`);
      urls.add(url);
    });
    assert.deepEqual(problems, []);
  });
}
