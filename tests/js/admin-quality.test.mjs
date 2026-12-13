import { test } from "node:test";
import assert from "node:assert/strict";
import { readQuality } from "../../birds/web/admin/quality.js";

const time = (n = 0) => ({ n, median: n ? 0 : null, p95: null });
const valid = () => ({
  events: 3, ignored_lines: 1,
  outcomes_ms: {completed:time(1), partial:time(2), failed:time(), fallback:time(), cancelled:time()},
  draft_repairs:{pending:1, rechecked:2, rechecked_and_published:1},
  partial_or_failed_by_stage:{page:1, office_cli:1},
  relay:{events:2, by_mode:{agent:{requests:2, ok:1, success_ms:{
    waited:time(1), after_slot:time(), first_content:time(), tool_assembly:time(), total:time(1),
  }}}},
});

test("separates published fixes, partial work, relay samples and real zeros", () => {
  const data = valid();
  data.prompt = data.outcomes_ms.completed.secret = "private";
  const report = readQuality(data);
  assert.deepEqual(report.issues, {page:1, engine:1});
  assert.equal(report.rechecked, 2);
  assert.equal(report.published, 1);
  assert.equal(report.relay[0].times[0].median, 0);
  assert.equal(report.relay[0].times[1].median, null);
  assert(!JSON.stringify(report).includes("private"));
});

test("no invented repair success, stage, duration, denominator or percentile", () => {
  for (const change of [
    d => d.events++, d => d.outcomes_ms.completed.n--, d => d.draft_repairs.rechecked_and_published++,
    d => d.draft_repairs.pending++, d => d.partial_or_failed_by_stage.page--,
    d => d.partial_or_failed_by_stage.toString = 0, d => d.relay.events++,
    d => d.relay.by_mode.agent.success_ms.waited.n++, d => d.relay.by_mode.agent.success_ms.waited.p95 = 5,
    d => d.relay.by_mode.agent.success_ms.total.median = "10", d => d.relay.by_mode.agent.ok++,
  ]) {
    const data = valid();
    change(data);
    assert.throws(() => readQuality(data));
  }
});
