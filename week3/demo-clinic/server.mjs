// A stand-in for the clinic app, with fictional data, so the agent can be tried without
// the real (private) clinic app. It answers the three read-only API paths the tools use,
// in the same shapes as the clinic app, and needs a sign-in like the real one: a session
// cookie that is HttpOnly and SameSite=Strict.
//
//   node demo-clinic/server.mjs          → http://127.0.0.1:8795
//   PORT=9000 node demo-clinic/server.mjs
//
// Dates are set relative to when the server starts, so there is always something due soon.
// Every name below is made up.

import { createServer } from 'node:http';
import { randomBytes } from 'node:crypto';
import { caseDeadlines, caseSla, incidentDeadlines } from '../extension/rules.js';

const PORT = Number(process.env.PORT ?? 8795);
const HOUR = 3_600_000;
const DAY = 24 * HOUR;
const started = Math.floor(Date.now() / 60_000) * 60_000; // whole minutes, so times read cleanly
const ago = (ms) => new Date(started - ms);
const iso = (d) => d.toISOString();
const sessions = new Set();
const RESPONSE_DAYS = 45; // the clinic's published response period

// ---- Fictional data --------------------------------------------------------------------

const staff = { owner: { id: 's1', name: 'Dr Meera Rao' }, contact: { id: 's2', name: 'Ravi Kumar' } };

const readiness = [
  ['rule3', 'Rule 3: notice before consent, in the patient’s language', staff.contact, ['No notice in Marathi']],
  ['rule6', 'Rule 6: reasonable security safeguards', staff.owner, ['3 security checklist item(s) not answered', 'Lab partner: no security clause']],
  ['rule7', 'Rule 7: breach intimation (CERT-In, Board, patients)', staff.contact, []],
  ['rule8', 'Rule 8: erase when no longer needed; keep logs a year', null, ['2 deletion proposal(s) waiting more than 14 days']],
  ['rule9', 'Rule 9: published privacy contact, in every response', staff.contact, []],
  ['rule10', 'Rule 10: verifiable parental consent for children', staff.contact, ['4 child record(s) with a guardian not yet verified']],
  ['rule11', 'Rule 11: consent from the lawful guardian of a person with disability', null, []],
  ['rule12', 'Rule 12: children’s health-care exemption, and no promotion to children', staff.owner, []],
  ['rule13', 'Rule 13: Significant Data Fiduciary duties (only if the clinic is notified)', null, []],
  ['rule14', 'Rule 14: how to exercise rights, response period, nominee', staff.owner, ['How to nominate someone']],
].map(([rule, label, owner, gaps]) => ({ rule, label, owner, ready: gaps.length === 0, gaps }));

function rightsCase(number, patientName, type, receivedAt, { acknowledgedAt = null, verification = 'pending', status = 'open' } = {}) {
  const d = caseDeadlines(receivedAt, RESPONSE_DAYS);
  const c = {
    id: randomBytes(8).toString('hex'),
    number,
    patientId: randomBytes(8).toString('hex'),
    patientName,
    type,
    channel: 'desk',
    requester: 'patient',
    receivedAt: iso(receivedAt),
    verification,
    status,
    outcome: null,
    ackDueAt: iso(d.ackDueAt),
    acknowledgedAt: acknowledgedAt && iso(acknowledgedAt),
    targetAt: iso(d.targetAt),
    dueAt: iso(d.dueAt),
    closedAt: null,
  };
  return c;
}

const cases = [
  rightsCase('R-2026-0007', 'Asha Demo-Patil', 'access', ago(1 * DAY)),
  rightsCase('R-2026-0005', 'Kiran Sample', 'erasure', ago(27 * DAY + 2 * HOUR), { acknowledgedAt: ago(26 * DAY), verification: 'verified' }),
  rightsCase('R-2026-0004', 'Neel Testwala', 'correction', ago(4 * DAY + 3 * HOUR)),
  rightsCase('R-2026-0002', 'Farah Example', 'withdrawal', ago(40 * DAY), { acknowledgedAt: ago(39 * DAY), verification: 'verified', status: 'closed' }),
];

const LABELS = {
  cert_in: 'Report to CERT-In (6 hours)',
  board_initial: 'Tell the Board and affected patients (without delay)',
  board_report: 'Detailed report to the Board (72 hours)',
};

function incident(number, scenario, awareAt, { isCyber, personalData, sent = {}, status = 'open' }) {
  const d = incidentDeadlines(awareAt);
  const due = { cert_in: d.certInDue, board_initial: d.boardInitialDue, board_report: d.boardReportDue };
  const applies = { cert_in: isCyber, board_initial: personalData !== 'no', board_report: personalData !== 'no' };
  return {
    id: randomBytes(8).toString('hex'),
    number,
    scenario,
    source: 'staff',
    awareAt: iso(awareAt),
    reportedAt: iso(awareAt),
    status,
    isCyber,
    personalData,
    // The clock states are worked out when the list is read (see clocksNow).
    _due: due,
    _applies: applies,
    _sent: sent,
  };
}

const incidents = [
  incident('INC-2026-0003', 'lost_device', ago(4.5 * HOUR), { isCyber: true, personalData: 'yes' }),
  incident('INC-2026-0002', 'wrong_recipient', ago(30 * HOUR), { isCyber: false, personalData: 'yes', sent: { board_initial: ago(10 * HOUR) } }),
  incident('INC-2026-0001', 'suspicious_login', ago(20 * DAY), { isCyber: true, personalData: 'no', sent: { cert_in: ago(20 * DAY - 3 * HOUR) }, status: 'closed' }),
];

/** Each clock's state now, as the clinic app words it: due soon is under 2 hours to go. */
function clocksNow(i, now) {
  return Object.keys(LABELS).map((key) => {
    const due = i._due[key];
    const doneAt = i._sent[key] ?? null;
    const applies = i._applies[key];
    const state = !applies ? 'not_needed' : doneAt ? (doneAt <= due ? 'done' : 'done_late') : now > due ? 'overdue' : due - now < 2 * HOUR ? 'due_soon' : 'on_time';
    return { key, label: LABELS[key], dueAt: iso(due), applies, doneAt: doneAt && iso(doneAt), state };
  });
}

// ---- HTTP ------------------------------------------------------------------------------

const page = (signedIn) => `<!doctype html><meta charset="utf-8"><title>Demo clinic</title>
<style>body{font:15px system-ui;max-width:640px;margin:40px auto;padding:0 16px;color:#1d2430}code{background:#eef1f5;padding:1px 4px}</style>
<h1>Sunrise Family Clinic <small>(demo)</small></h1>
<p>A stand-in for the clinic app, with <b>fictional data</b>, for the Clinic Compliance Agent.</p>
${signedIn
    ? `<p>✅ Signed in as <b>${staff.owner.name}</b> (owner).</p><form method="post" action="/signout"><button>Sign out</button></form>`
    : `<p>Not signed in.</p><form method="post" action="/signin"><button>Sign in as the owner</button></form>`}
<p>Read-only API used by the agent: <code>/api/governance/readiness</code>, <code>/api/rights-cases?status=open</code>, <code>/api/incidents</code>.</p>`;

function cookie(req) {
  const m = /(?:^|;\s*)demo_session=([a-f0-9]+)/.exec(req.headers.cookie ?? '');
  return m && sessions.has(m[1]) ? m[1] : null;
}

const json = (res, status, body) => {
  res.writeHead(status, { 'content-type': 'application/json; charset=utf-8', 'cache-control': 'no-store' });
  res.end(JSON.stringify(body));
};

const strip = ({ _due, _applies, _sent, ...rest }) => rest;

const server = createServer((req, res) => {
  const url = new URL(req.url, `http://${req.headers.host}`);
  const session = cookie(req);
  console.log(`${new Date().toISOString()} ${req.method} ${url.pathname}${url.search} ${session ? '(signed in)' : '(not signed in)'}`);

  if (req.method === 'GET' && url.pathname === '/') {
    res.writeHead(200, { 'content-type': 'text/html; charset=utf-8' });
    return res.end(page(!!session));
  }
  if (req.method === 'POST' && url.pathname === '/signin') {
    const id = randomBytes(16).toString('hex');
    sessions.add(id);
    res.writeHead(303, { location: '/', 'set-cookie': `demo_session=${id}; Path=/; HttpOnly; SameSite=Strict` });
    return res.end();
  }
  if (req.method === 'POST' && url.pathname === '/signout') {
    if (session) sessions.delete(session);
    res.writeHead(303, { location: '/', 'set-cookie': 'demo_session=; Path=/; HttpOnly; SameSite=Strict; Max-Age=0' });
    return res.end();
  }
  if (url.pathname.startsWith('/api/')) {
    if (req.method !== 'GET') return json(res, 405, { error: 'This demo is read-only.' });
    if (!session) return json(res, 401, { error: 'Sign in first.' });
    const now = new Date();
    if (url.pathname === '/api/governance/readiness') return json(res, 200, readiness);
    if (url.pathname === '/api/rights-cases') {
      const status = url.searchParams.get('status');
      if (status && !['open', 'closed'].includes(status)) return json(res, 400, { error: 'status must be open or closed' });
      const list = cases.filter((c) => !status || c.status === status).map((c) => ({ ...c, sla: caseSla(c, now) }));
      return json(res, 200, list);
    }
    if (url.pathname === '/api/incidents') return json(res, 200, incidents.map((i) => ({ ...strip(i), clocks: clocksNow(i, now) })));
    return json(res, 404, { error: 'Not found.' });
  }
  res.writeHead(404).end();
});

server.listen(PORT, '127.0.0.1', () => console.log(`Demo clinic (fictional data) on http://127.0.0.1:${PORT}`));
