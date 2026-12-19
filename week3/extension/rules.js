// The clinic app's deadline rules, as pure functions: no network and no clock but the
// dates passed in. They are the same rules the clinic app uses, and test/rules.test.mjs
// checks them against the app's own golden fixtures.

const HOUR = 3_600_000;
const DAY = 86_400_000;
const IST = 330 * 60_000; // India Standard Time is UTC+05:30
export const ACK_WORKING_DAYS = 2;
export const TARGET_DAYS = 30;

/** Adds working days (Monday to Saturday: clinics open on Saturdays). Public holidays are not counted. */
export function addWorkingDays(from, days) {
  let t = from.getTime();
  let left = days;
  while (left > 0) {
    t += DAY;
    if (new Date(t + IST).getUTCDay() !== 0) left--;
  }
  return new Date(t);
}

/** Incident clocks run from when the clinic became aware: CERT-In 6 h, the Board 24 h, the Board's report 72 h. */
export function incidentDeadlines(awareAt) {
  const t = awareAt.getTime();
  return { certInDue: new Date(t + 6 * HOUR), boardInitialDue: new Date(t + 24 * HOUR), boardReportDue: new Date(t + 72 * HOUR) };
}

/** A privacy request: acknowledge in 2 working days, target 30 days, hard stop at the clinic's published period. */
export function caseDeadlines(received, publishedResponseDays) {
  const dueAt = new Date(received.getTime() + publishedResponseDays * DAY);
  const targetAt = new Date(Math.min(received.getTime() + TARGET_DAYS * DAY, dueAt.getTime()));
  return { ackDueAt: addWorkingDays(received, ACK_WORKING_DAYS), targetAt, dueAt };
}

/** Where an open request stands at `now`; the worst state wins. */
export function caseSla(c, now) {
  if (c.status === 'closed') return 'closed';
  const at = now.getTime();
  if (at > Date.parse(c.dueAt)) return 'overdue';
  if (at > Date.parse(c.targetAt)) return 'past_target';
  if (!c.acknowledgedAt && at > Date.parse(c.ackDueAt)) return 'ack_overdue';
  return 'on_track';
}

/** An instant written in Indian time with its offset, e.g. 2026-12-19T15:40:00+05:30. */
export function toIst(date) {
  return new Date(date.getTime() + IST).toISOString().slice(0, 19) + '+05:30';
}

/** An instant as people read it, e.g. "Sat 19 Dec 2026, 15:40 IST". */
export function istText(date) {
  const d = new Date(date.getTime() + IST);
  const day = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'][d.getUTCDay()];
  const mon = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'][d.getUTCMonth()];
  const hm = d.toISOString().slice(11, 16);
  return `${day} ${d.getUTCDate()} ${mon} ${d.getUTCFullYear()}, ${hm} IST`;
}

/** Hours from `now` to `due`, to one decimal; negative when past. */
export function hoursBetween(now, due) {
  return Math.round((due.getTime() - now.getTime()) / HOUR * 10) / 10;
}
