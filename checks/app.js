'use strict';
const $ = id => document.getElementById(id);
function node(type, text = '') {
  const el = document.createElement(type);
  el.textContent = text;
  return el;
}
const pretty = obj => JSON.stringify(obj, null, 2);
let data, plan, state, receipt;
async function send(body) {
  const res = await fetch('/action', {method: 'POST', headers: {'Content-Type': 'application/json'},
    body: JSON.stringify(body)});
  const result = await res.json();
  if (!res.ok) throw Error(result.error);
  return result;
}
async function run(fn) {
  const root = document.querySelector('main');
  if (root.inert) return;
  root.inert = true;
  $('error').textContent = $('reopened').textContent = '';
  try { await fn(); }
  catch (e) {
    $('error').textContent = e.message;
    $('error').scrollIntoView({block: 'nearest'});
  } finally { root.inert = false; }
}
function save(name, content, type = 'application/json') {
  const a = node('a');
  a.href = URL.createObjectURL(new Blob([content], {type}));
  a.download = name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 5000);
}
function show(guard) {
  $('plans').hidden = guard;
  $('guards').hidden = !guard;
  $('handoff').setAttribute('aria-pressed', String(guard));
  $('economics').setAttribute('aria-pressed', String(!guard));
  $('error').textContent = $('reopened').textContent = '';
}
function field(parent, id, label, value, numeric = false) {
  const wrap = node('label', label);
  const input = node('input');
  input.id = id;
  input.value = value;
  if (numeric) input.inputMode = 'decimal';
  wrap.append(input);
  parent.append(wrap);
}
function invalidate() {
  $('result').replaceChildren(node('p', 'Calculate to update the comparison.'));
  $('files').hidden = true;
  plan = undefined;
}
function fillPlan(key, inputs = data.plans[key]) {
  $('study').value = key;
  $('jobs').value = inputs.jobs;
  $('rate').value = inputs.rate;
  $('methods').replaceChildren();
  inputs.options.forEach((o, i) => {
    const row = node('div');
    row.className = 'line';
    row.append(node('strong', data.examples[key].options[i].id));
    field(row, 'fee' + i, 'Fee USD', o.fee, true);
    field(row, 'minutes' + i, 'Review min', o.minutes, true);
    field(row, 'percent' + i, 'Usable %', o.percent, true);
    $('methods').append(row);
  });
  invalidate();
}
async function calculate() {
  invalidate();
  const key = $('study').value;
  const inputs = {jobs: $('jobs').value, rate: $('rate').value,
    options: data.plans[key].options.map((_, i) => ({
      fee: $('fee' + i).value, minutes: $('minutes' + i).value, percent: $('percent' + i).value
    }))};
  const baseline = await send({op: 'plan', case: key, inputs: data.plans[key]});
  plan = await send({op: 'plan', case: key, inputs});
  const table = node('table');
  for (const [key, title] of Object.entries({name: 'Method', usd_per_attempt: 'Cost per try',
    attempts: 'Expected tries', review_minutes: 'Review minutes', fees_usd: 'Fees',
    review_usd: 'Paid review', usd_per_accepted: 'Cost per accepted job', total_usd: 'Total'})) {
    const tr = node('tr');
    tr.append(node('th', title));
    for (const r of plan.rows) {
      const value = r[key] ?? '—';
      const formatted = key.includes('usd') && value !== '—' ? '$' + value : value;
      tr.append(node(key === 'name' ? 'th' : 'td', formatted));
    }
    table.append(tr);
  }
  const output = $('result');
  output.replaceChildren(node('h2', plan.decision), table);
  for (const r of plan.rows) if (r.reason) output.append(node('p', r.name + ' · ' + r.reason));
  if (pretty(plan.inputs) !== pretty(baseline.inputs)) {
    output.append(node('p', 'Original assumptions · ' + baseline.decision));
  }
  output.append(node('p', plan.basis));
  $('files').hidden = false;
}
function spreadsheet() {
  // Only fixed method names, validated numeric text and controlled formulas are exported.
  const lines = ['Method,Jobs,USD per hour,Fee USD,Minutes per try,Usable percent,Expected tries,Review minutes,Fees USD,Review USD,USD per accepted,Total USD'];
  plan.inputs.options.forEach((o, i) => {
    const r = i + 2;
    const expressions = ['B#/F#*100', 'G#*E#', 'D#*G#', 'C#*H#/60', '(I#+J#)/B#', 'I#+J#'];
    lines.push([plan.rows[i].name, plan.inputs.jobs, plan.inputs.rate, o.fee, o.minutes, o.percent,
      ...expressions.map(x => '"=IF(F' + r + '=0,""Unavailable"",' + x.replaceAll('#', r) + ')"')].join(','));
  });
  save(plan.case + '-worksheet.csv', lines.join('\r\n') + '\r\n', 'text/csv');
}

function loadFiles(other) {
  const blobs = data.examples[state.workspace.case].test_blobs;
  $('variant').value = other ? 'other' : 'exact';
  $('work').value = (other && blobs.other_tree || blobs.candidate).utf8;
  $('proof').value = (other && blobs.other_evidence || blobs.evidence).utf8;
}
function clearResult() {
  $('outcome').replaceChildren();
  $('saveReceipt').hidden = true;
  receipt = undefined;
}
function drawWorkspace() {
  const key = state.workspace;
  const name = key.case + (key.initial === 'newer' ? '-newer' : '');
  $('project').value = name;
  $('workspace').replaceChildren(node('h2', 'Current work · ' + key.copy),
    node('pre', state.current['work.txt'].utf8 + 'Owner note · ' + state.current.owner_note.utf8),
    node('p', state.saved ? 'Saved request · ' + state.saved.request.id : 'No change has been applied.'));
  $('retry').hidden = !state.saved;
}
function configure(s, req) {
  state = s;
  clearResult();
  drawWorkspace();
  const item = data.examples[s.workspace.case];
  const b = item.test_blobs;
  $('proposal').hidden = false;
  $('rid').value = req?.id ?? 'change-01';
  $('variant').options[1].text = b.other_tree ? 'Alternate work.txt' : 'Alternate evidence';
  loadFiles(false);
  if (req) {
    $('work').value = req.work;
    $('proof').value = req.proof;
    if (req.work !== b.candidate.utf8 || req.proof !== b.evidence.utf8) {
      const alternate = req.work === (b.other_tree || b.candidate).utf8 &&
        req.proof === (b.other_evidence || b.evidence).utf8;
      $('variant').value = alternate ? 'other' : 'custom';
    }
  }
  $('pins').replaceChildren();
  for (const k of ['predecessor', 'candidate', 'tree', 'evidence']) {
    field($('pins'), k, 'Expected ' + k + ' SHA-256', req?.expected[k] ??
      (k === 'tree' ? item.tree_sha256 : b[k].sha256));
  }
  $('source').textContent = pretty(item);
}
async function start() {
  const [key, initial = 'predecessor'] = $('project').value.split('-');
  $('proposal').hidden = true;
  $('workspace').replaceChildren();
  clearResult();
  configure(await send({op: 'start', case: key, initial}));
}
function inspect(r) {
  receipt = r;
  const details = node('details');
  details.append(node('summary', 'Inspect identifiers, bytes and result'), node('pre', pretty(r)));
  $('outcome').replaceChildren(node('h2', r.status), node('p', r.reason), details);
  $('saveReceipt').hidden = false;
}
async function submit(request) {
  const result = await send({op: 'submit', workspace: state.workspace, request});
  const reopened = await send({op: 'open', file: pretty(result)});
  configure(reopened.state, request);
  inspect(result);
  $('outcome').scrollIntoView({block: 'nearest'});
}

$('cost').oninput = invalidate;
$('cost').onsubmit = e => { e.preventDefault(); run(calculate); };
$('study').onchange = $('reset').onclick = () => run(() => { fillPlan($('study').value); return calculate(); });
$('savePlan').onclick = () => save(plan.case + '-plan.json', pretty(plan));
$('sheet').onclick = spreadsheet;
$('economics').onclick = () => show(false);
$('handoff').onclick = () => { show(true); if (!state) run(start); };
$('project').onchange = $('fresh').onclick = () => run(start);
$('proposal').oninput = e => {
  if (['work', 'proof'].includes(e.target.id)) $('variant').value = 'custom';
  clearResult();
};
$('variant').onchange = () => loadFiles($('variant').value === 'other');
$('proposal').onsubmit = e => {
  e.preventDefault();
  const expected = Object.fromEntries(['predecessor', 'candidate', 'tree', 'evidence'].map(k => [k, $(k).value]));
  run(() => submit({id: $('rid').value, expected, work: $('work').value, proof: $('proof').value}));
};
$('retry').onclick = () => run(() => submit(state.saved.request));
$('saveReceipt').onclick = () => save(receipt.workspace.case + '-' + receipt.status + '.json', pretty(receipt));
$('file').onchange = () => run(async () => {
  const file = $('file').files[0];
  $('file').value = '';
  if (!file) return;
  if (file.size > 100000) throw Error('Choose a downloaded plan or receipt under 100 KB.');
  const result = await send({op: 'open', file: new TextDecoder('utf-8', {fatal: true}).decode(await file.arrayBuffer())});
  if (result.kind === 'plan') {
    show(false);
    fillPlan(result.case, result.inputs);
    await calculate();
    $('reopened').textContent = 'Plan recalculated. Edit the inputs above to try another scenario.';
  } else {
    show(true);
    const r = result.receipt;
    configure(result.state, r.request);
    inspect(r);
    const matches = pretty(result.state.current) === pretty(r.after);
    $('reopened').textContent = matches ? 'Receipt recalculated. Current file matches the result.' :
      'Historical receipt only. Current work differs or this state folder lacks the saved change.';
    if (!matches) $('outcome').prepend(node('strong', $('reopened').textContent));
  }
});
run(async () => {
  data = await (await fetch('/examples')).json();
  if (!data.persistent) $('storage').textContent =
    'Temporary session. Start with --state and a dedicated directory to keep applied changes after exit.';
  fillPlan($('study').value);
  await calculate();
});
