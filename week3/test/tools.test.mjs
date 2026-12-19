// The tools: results, privacy (no patient names), and the error messages the LLM sees.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { TOOLS, runTool, ToolError } from '../extension/tools.js';

const NOW = new Date('2026-12-19T06:00:00Z'); // 11:30 IST
const fakeEnv = (routes, extra = {}) => ({
  now: () => NOW,
  clinicGet: async (path) => routes[path] ?? { status: 404, body: '{}' },
  saveReport: async (f) => `Downloads/clinic-agent/${f}`,
  ...extra,
});
const ok = (v) => ({ status: 200, body: JSON.stringify(v) });

test('every tool has a name, a description and a described schema', () => {
  assert.ok(TOOLS.length >= 3);
  for (const t of TOOLS) {
    assert.match(t.name, /^[a-z_]+$/);
    assert.ok(t.description.length > 40, t.name);
    assert.equal(t.parameters.type, 'object');
    for (const [k, p] of Object.entries(t.parameters.properties)) assert.ok(p.description, `${t.name}.${k}`);
  }
});

test('deadline_calculator: CERT-In, 6 hours from 09:40 IST', async () => {
  const r = await runTool('deadline_calculator', { rule: 'cert_in_6h', start: '2026-12-19T09:40:00+05:30' }, fakeEnv({}));
  assert.equal(r.ok, true);
  assert.equal(r.data.due, '2026-12-19T15:40:00+05:30');
  assert.equal(r.data.hours_left, 4.2);
  assert.equal(r.data.overdue, false);
});

test('deadline_calculator: acknowledging skips Sunday', async () => {
  const r = await runTool('deadline_calculator', { rule: 'rights_ack_2_working_days', start: '2026-12-19T10:00:00+05:30' }, fakeEnv({}));
  assert.equal(r.data.due, '2026-12-22T10:00:00+05:30'); // Sat → Mon, Tue (Sunday 20 Dec skipped)
});

test('deadline_calculator: a shorter published period caps the target', async () => {
  const r = await runTool('deadline_calculator', { rule: 'rights_target_30_days', start: '2026-12-01T10:00:00+05:30', response_days: 15 }, fakeEnv({}));
  assert.equal(r.data.due, '2026-12-16T10:00:00+05:30');
  assert.equal(r.data.overdue, true);
});

test('deadline_calculator: helpful errors', async () => {
  const env = fakeEnv({});
  const err = async (args) => (await runTool('deadline_calculator', args, env)).error;
  assert.match(await err({ rule: 'cert_in_6h', start: '19 Dec 9:40' }), /ISO 8601.*\+05:30/);
  assert.match(await err({ rule: 'cert_in_6h', start: '2026-12-19T09:40:00' }), /with an offset/);
  assert.match(await err({ rule: 'cert_in_6h', start: '2026-13-45T09:40:00+05:30' }), /not a real date/);
  assert.match(await err({ rule: 'gdpr_72h', start: '2026-12-19T09:40:00+05:30' }), /Unknown rule.*cert_in_6h/);
  assert.match(await err({ rule: 'cert_in_6h', start: '2026-12-19T09:40:00+05:30', response_days: 10 }), /only for rights_target_30_days/);
  assert.match(await err({ rule: 'rights_target_30_days', start: '2026-12-19T09:40:00+05:30', response_days: 120 }), /1 to 90/);
});

test('get_readiness_gaps: only the gaps, with owners', async () => {
  const items = [
    { rule: 'rule3', label: 'Rule 3', ready: false, gaps: ['No notice in Marathi'], owner: { id: 'x', name: 'Ravi' } },
    { rule: 'rule9', label: 'Rule 9', ready: true, gaps: [], owner: null },
    { rule: 'rule8', label: 'Rule 8', ready: false, gaps: ['2 proposals'], owner: null },
  ];
  const r = await runTool('get_readiness_gaps', { only_gaps: true }, fakeEnv({ '/api/governance/readiness': ok(items) }));
  assert.deepEqual(r.data.rules.map((x) => [x.rule, x.owner]), [['rule3', 'Ravi'], ['rule8', 'nobody assigned']]);
  assert.equal(r.data.not_ready, 2);
  assert.equal(r.data.rules[0].owner_id, undefined);
});

test('clinic errors say what to do', async () => {
  const env401 = fakeEnv({ '/api/governance/readiness': { status: 401, body: '{}' } });
  assert.match((await runTool('get_readiness_gaps', { only_gaps: true }, env401)).error, /Not signed in.*sign in/);
  const env403 = fakeEnv({ '/api/governance/readiness': { status: 403, body: '{}' } });
  assert.match((await runTool('get_readiness_gaps', { only_gaps: true }, env403)).error, /owner or the privacy contact/);
  const envHtml = fakeEnv({ '/api/governance/readiness': { status: 200, body: '<html>' } });
  assert.match((await runTool('get_readiness_gaps', { only_gaps: true }, envHtml)).error, /isn't JSON/);
  const envDown = fakeEnv({}, { clinicGet: async () => { throw new ToolError("The clinic app isn't open."); } });
  assert.match((await runTool('get_readiness_gaps', { only_gaps: true }, envDown)).error, /isn't open/);
  assert.match((await runTool('get_readiness_gaps', {}, envDown)).error, /only_gaps must be true or false/);
});

test('list_open_deadlines: no patient names or ids reach the LLM', async () => {
  const cases = [{
    id: 'c1', number: 'R-1', patientId: 'p1', patientName: 'Asha Demo-Patil', type: 'access', receivedAt: '2026-12-18T05:00:00Z',
    verification: 'pending', status: 'open', acknowledgedAt: null, ackDueAt: '2026-12-21T05:00:00Z', targetAt: '2027-01-17T05:00:00Z', dueAt: '2027-02-01T05:00:00Z', sla: 'on_track',
  }];
  const incidents = [
    { id: 'i1', number: 'INC-1', scenario: 'lost_device', awareAt: '2026-12-19T01:30:00Z', status: 'open', isCyber: true, personalData: 'yes',
      clocks: [{ key: 'cert_in', label: 'Report to CERT-In (6 hours)', dueAt: '2026-12-19T07:30:00Z', applies: true, doneAt: null, state: 'due_soon' },
        { key: 'board_initial', label: 'Board', dueAt: '2026-12-20T01:30:00Z', applies: false, doneAt: null, state: 'not_needed' }] },
    { id: 'i0', number: 'INC-0', status: 'closed', clocks: [] },
  ];
  const r = await runTool('list_open_deadlines', { kind: 'both' }, fakeEnv({ '/api/rights-cases?status=open': ok(cases), '/api/incidents': ok(incidents) }));
  const text = JSON.stringify(r);
  for (const secret of ['Asha', 'p1', '"c1"', '"i1"']) assert.ok(!text.includes(secret), secret);
  assert.equal(r.data.requests[0].acknowledge_by, '2026-12-21T10:30:00+05:30');
  assert.equal(r.data.incidents.length, 1);
  assert.deepEqual(r.data.incidents[0].clocks, [{ clock: 'Report to CERT-In (6 hours)', due: '2026-12-19T13:00:00+05:30', state: 'due_soon', hours_left: 1.5 }]);
  assert.match((await runTool('list_open_deadlines', { kind: 'all' }, fakeEnv({}))).error, /requests, incidents, both/);
});

test('save_report: checks the file name and the text', async () => {
  const env = fakeEnv({});
  assert.equal((await runTool('save_report', { filename: 'dpdp-todo.md', markdown: '# To do' }, env)).data.saved_as, 'Downloads/clinic-agent/dpdp-todo.md');
  for (const filename of ['../x.md', 'a/b.md', 'todo.txt', '.md']) assert.match((await runTool('save_report', { filename, markdown: 'x' }, env)).error, /end in \.md/, filename);
  assert.match((await runTool('save_report', { filename: 'a.md', markdown: '  ' }, env)).error, /empty/);
});

test('an unknown tool and an unexpected failure come back as errors, not exceptions', async () => {
  assert.match((await runTool('send_email', {}, fakeEnv({}))).error, /no tool called "send_email".*deadline_calculator/);
  const boom = fakeEnv({}, { clinicGet: async () => { throw new TypeError('boom'); } });
  assert.match((await runTool('get_readiness_gaps', { only_gaps: false }, boom)).error, /failed unexpectedly \(boom\)/);
});
