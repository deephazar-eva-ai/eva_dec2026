// The agent's four tools: each has a name, a description and a JSON schema the LLM sees,
// and an implementation that returns { ok: true, data } or { ok: false, error }.
// An error is written for the LLM: it says what went wrong and what to do next.
//
// The tools never change anything in the clinic app (GET requests only), and nothing that
// identifies a patient leaves them: list_open_deadlines drops patient names and ids.
//
// `env` supplies what differs between Chrome and Node:
//   env.clinicGet(path) → { status, body }   (throws ToolError if the clinic can't be reached)
//   env.saveReport(filename, markdown) → where it was saved
//   env.now() → Date

import { caseDeadlines, addWorkingDays, incidentDeadlines, toIst, istText, hoursBetween } from './rules.js';

export class ToolError extends Error {}

export const TOOLS = [
  {
    name: 'get_readiness_gaps',
    description:
      "Reads the clinic's DPDP Rules readiness checklist from the clinic app: for each Rule (Rule 3 notice, Rule 6 security, Rule 7 breach intimation, and so on) whether the clinic is ready, what is missing, and which staff member owns it. Use it for any question about compliance status, gaps or owners.",
    parameters: {
      type: 'object',
      properties: {
        only_gaps: { type: 'boolean', description: 'true: return only the Rules that are not ready. false: return every Rule.' },
      },
      required: ['only_gaps'],
    },
  },
  {
    name: 'list_open_deadlines',
    description:
      "Lists the clinic's open privacy requests (access, correction, erasure, and so on) and open incidents, with every legal deadline and its state, from the clinic app. Patient names are removed. Use it to find what is due, late or close to a deadline.",
    parameters: {
      type: 'object',
      properties: {
        kind: { type: 'string', enum: ['requests', 'incidents', 'both'], description: 'Which list to read: privacy requests, incidents, or both.' },
      },
      required: ['kind'],
    },
  },
  {
    name: 'deadline_calculator',
    description:
      'Calculates a DPDP legal deadline exactly, in India Standard Time, and the hours left from now. Use it for every deadline: never work one out yourself. Rules: cert_in_6h (report a cyber incident to CERT-In, 6 hours from when the clinic became aware), board_initial_24h (tell the Data Protection Board and affected patients, target 24 hours), board_report_72h (detailed report to the Board, 72 hours), rights_ack_2_working_days (acknowledge a privacy request in 2 working days; Sundays skipped), rights_target_30_days (answer a privacy request; 30 days, or the clinic\'s published period if shorter).',
    parameters: {
      type: 'object',
      properties: {
        rule: {
          type: 'string',
          enum: ['cert_in_6h', 'board_initial_24h', 'board_report_72h', 'rights_ack_2_working_days', 'rights_target_30_days'],
          description: 'Which deadline to calculate.',
        },
        start: {
          type: 'string',
          description: 'When the clock started (the clinic became aware of the incident, or the request arrived), as an ISO 8601 date-time with an offset, e.g. 2026-12-19T09:40:00+05:30.',
        },
        response_days: {
          type: 'integer',
          description: "Only for rights_target_30_days: the clinic's published response period in days (1 to 90). Leave it out to use 30.",
        },
      },
      required: ['rule', 'start'],
    },
  },
  {
    name: 'save_report',
    description:
      "Saves a Markdown report (for example a to-do list) to a file on this computer; the result says where it was saved. Nothing is sent anywhere. Use it when the user asks to save, keep or download something.",
    parameters: {
      type: 'object',
      properties: {
        filename: { type: 'string', description: 'A file name ending in .md, letters, digits, dots, dashes and underscores only, e.g. dpdp-todo.md.' },
        markdown: { type: 'string', description: 'The whole report, in Markdown.' },
      },
      required: ['filename', 'markdown'],
    },
  },
];

const RULE_LABEL = {
  cert_in_6h: 'Report to CERT-In (6 hours)',
  board_initial_24h: 'Tell the Board and affected patients (target 24 hours)',
  board_report_72h: 'Detailed report to the Board (72 hours)',
  rights_ack_2_working_days: 'Acknowledge the privacy request (2 working days)',
  rights_target_30_days: 'Answer the privacy request',
};

const fail = (error) => ({ ok: false, error });

/** Runs one tool. Never throws: every problem comes back as { ok: false, error }. */
export async function runTool(name, args, env) {
  const tool = IMPLEMENTATIONS[name];
  if (!tool) return fail(`There is no tool called "${name}". The tools are: ${TOOLS.map((t) => t.name).join(', ')}.`);
  try {
    return await tool(args ?? {}, env);
  } catch (e) {
    if (e instanceof ToolError) return fail(e.message);
    return fail(`The tool failed unexpectedly (${e?.message ?? e}). Tell the user; don't guess the answer.`);
  }
}

/** GET a clinic API path and parse the JSON, turning HTTP problems into messages for the LLM. */
async function clinicJson(env, path) {
  const { status, body } = await env.clinicGet(path);
  if (status === 401) throw new ToolError('Not signed in to the clinic app. Ask the user to sign in to the clinic app in its browser tab (as the owner or privacy contact), then try again.');
  if (status === 403) throw new ToolError('The signed-in user may not see this: it needs the owner or the privacy contact. Ask the user to sign in with one of those roles.');
  if (status !== 200) throw new ToolError(`The clinic app answered HTTP ${status} for ${path}. Tell the user the clinic app had a problem; don't guess the data.`);
  try {
    return JSON.parse(body);
  } catch {
    throw new ToolError(`The clinic app returned something that isn't JSON for ${path}. Check that the clinic address in Settings is the clinic app.`);
  }
}

const IMPLEMENTATIONS = {
  async get_readiness_gaps(args, env) {
    if (typeof args.only_gaps !== 'boolean') return fail('only_gaps must be true or false.');
    const items = await clinicJson(env, '/api/governance/readiness');
    if (!Array.isArray(items)) throw new ToolError('The clinic app returned an unexpected readiness answer (not a list).');
    const rules = items
      .filter((r) => !args.only_gaps || !r.ready)
      .map((r) => ({ rule: r.rule, label: r.label, ready: r.ready, gaps: r.gaps ?? [], owner: r.owner?.name ?? 'nobody assigned' }));
    return { ok: true, data: { rules_checked: items.length, not_ready: items.filter((r) => !r.ready).length, rules } };
  },

  async list_open_deadlines(args, env) {
    if (!['requests', 'incidents', 'both'].includes(args.kind)) return fail('kind must be one of: requests, incidents, both.');
    const now = env.now();
    const data = { now: toIst(now) };
    if (args.kind !== 'incidents') {
      const cases = await clinicJson(env, '/api/rights-cases?status=open');
      if (!Array.isArray(cases)) throw new ToolError('The clinic app returned an unexpected list of privacy requests.');
      // Only what the question needs: no patientName, patientId or internal id.
      data.requests = cases.map((c) => ({
        number: c.number,
        type: c.type,
        received: toIst(new Date(c.receivedAt)),
        requester_verified: c.verification === 'verified',
        acknowledged: c.acknowledgedAt !== null,
        state: c.sla,
        acknowledge_by: toIst(new Date(c.ackDueAt)),
        target: toIst(new Date(c.targetAt)),
        hard_deadline: toIst(new Date(c.dueAt)),
        hours_to_target: hoursBetween(now, new Date(c.targetAt)),
      }));
    }
    if (args.kind !== 'requests') {
      const incidents = await clinicJson(env, '/api/incidents');
      if (!Array.isArray(incidents)) throw new ToolError('The clinic app returned an unexpected list of incidents.');
      data.incidents = incidents
        .filter((i) => i.status === 'open')
        .map((i) => ({
          number: i.number,
          scenario: i.scenario,
          aware_at: toIst(new Date(i.awareAt)),
          is_cyber: i.isCyber,
          personal_data: i.personalData,
          clocks: i.clocks
            .filter((k) => k.applies)
            .map((k) => ({ clock: k.label, due: toIst(new Date(k.dueAt)), state: k.state, hours_left: k.doneAt ? null : hoursBetween(now, new Date(k.dueAt)) })),
        }));
    }
    return { ok: true, data };
  },

  async deadline_calculator(args, env) {
    if (!RULE_LABEL[args.rule]) return fail(`Unknown rule "${args.rule}". Use one of: ${Object.keys(RULE_LABEL).join(', ')}.`);
    if (typeof args.start !== 'string' || !/^\d{4}-\d\d-\d\dT\d\d:\d\d(:\d\d(\.\d+)?)?(Z|[+-]\d\d:\d\d)$/.test(args.start)) {
      return fail('start must be an ISO 8601 date-time with an offset, e.g. 2026-12-19T09:40:00+05:30 (use +05:30 for Indian time).');
    }
    const start = new Date(args.start);
    if (Number.isNaN(start.getTime())) return fail(`start "${args.start}" is not a real date and time. Check the day and month.`);
    let days = 30;
    if (args.response_days !== undefined) {
      if (args.rule !== 'rights_target_30_days') return fail('response_days is only for rights_target_30_days. Leave it out for this rule.');
      if (!Number.isInteger(args.response_days) || args.response_days < 1 || args.response_days > 90) return fail('response_days must be a whole number of days from 1 to 90.');
      days = args.response_days;
    }
    const inc = incidentDeadlines(start);
    const due = {
      cert_in_6h: () => inc.certInDue,
      board_initial_24h: () => inc.boardInitialDue,
      board_report_72h: () => inc.boardReportDue,
      rights_ack_2_working_days: () => addWorkingDays(start, 2),
      rights_target_30_days: () => caseDeadlines(start, days).targetAt,
    }[args.rule]();
    const now = env.now();
    const left = hoursBetween(now, due);
    const note = args.rule === 'rights_ack_2_working_days' ? 'Working days are Monday to Saturday: Sundays are skipped. Public holidays are not skipped (they count as working days), so check the calendar if one falls in between.' : undefined;
    return {
      ok: true,
      data: { rule: args.rule, label: RULE_LABEL[args.rule], start: toIst(start), due: toIst(due), due_text: istText(due), now: toIst(now), hours_left: left, overdue: left < 0, ...(note && { note }) },
    };
  },

  async save_report(args, env) {
    if (typeof args.filename !== 'string' || !/^[A-Za-z0-9][A-Za-z0-9._-]{0,80}\.md$/.test(args.filename) || args.filename.includes('..')) {
      return fail('filename must end in .md and use only letters, digits, dots, dashes and underscores (no folders), e.g. dpdp-todo.md.');
    }
    if (typeof args.markdown !== 'string' || !args.markdown.trim()) return fail('markdown is empty: write the report first, then save it.');
    if (args.markdown.length > 50_000) return fail('The report is over 50,000 characters. Shorten it and save again.');
    const savedAs = await env.saveReport(args.filename, args.markdown);
    return { ok: true, data: { saved_as: savedAs, characters: args.markdown.length } };
  },
};
