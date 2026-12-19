// The deadline rules against the clinic app's own golden fixtures.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { addWorkingDays, incidentDeadlines, caseDeadlines, caseSla, toIst, istText } from '../extension/rules.js';

const load = (f) => JSON.parse(readFileSync(new URL(`./fixtures/${f}`, import.meta.url)));
const rights = load('rights-clocks.json');
const incidents = load('incident-clocks.json');
const iso = (d) => (Number.isNaN(d.getTime()) ? 'invalid' : d.toISOString());

test('working days: Sundays in India are skipped', () => {
  for (const c of rights.workingDays) assert.equal(iso(addWorkingDays(new Date(c.from), c.days)), c.want, JSON.stringify(c));
});

test('privacy request deadlines', () => {
  for (const c of rights.deadlines) {
    const d = caseDeadlines(new Date(c.received), c.publishedResponseDays);
    assert.deepEqual({ ackDueAt: iso(d.ackDueAt), targetAt: iso(d.targetAt), dueAt: iso(d.dueAt) }, c.want, JSON.stringify(c));
  }
});

test('privacy request state', () => {
  for (const c of rights.sla) assert.equal(caseSla(c.case, new Date(c.now)), c.want, JSON.stringify(c));
});

test('incident deadlines: 6, 24 and 72 hours', () => {
  for (const c of incidents.deadlines) {
    const d = incidentDeadlines(new Date(c.awareAt));
    assert.deepEqual({ certInDue: iso(d.certInDue), boardInitialDue: iso(d.boardInitialDue), boardReportDue: iso(d.boardReportDue) }, c.want);
  }
});

test('Indian time formatting', () => {
  const d = new Date('2026-12-19T18:29:00Z');
  assert.equal(toIst(d), '2026-12-19T23:59:00+05:30');
  assert.equal(istText(d), 'Sat 19 Dec 2026, 23:59 IST');
  assert.equal(toIst(new Date('2026-12-19T18:30:00Z')), '2026-12-20T00:00:00+05:30');
});
