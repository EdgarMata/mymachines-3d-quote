import assert from "node:assert/strict";
import { test } from "node:test";
import { browserEvent, firstTouchCampaign, previewHeaders } from "../src/analytics.ts";

test("only bounded standard campaign parameters are read", () => {
  assert.deepEqual(firstTouchCampaign("?utm_source=synthetic&utm_medium=demo&utm_campaign=funnel&ignored=user%40example.test"),
    { utm_source: "synthetic", utm_medium: "demo", utm_campaign: "funnel" });
  for (const search of ["?utm_source=a&utm_source=b", "?utm_source=person%40example.test",
    "?utm_campaign=missing-source", "?utm_source=" + "a".repeat(49), "?utm_source=full%20name"]) {
    assert.equal(firstTouchCampaign(search), null);
  }
});

test("analytics and campaign choices are independent and operation IDs rotate", () => {
  const campaign = firstTouchCampaign("?utm_source=synthetic");
  assert.deepEqual(previewHeaders({ analytics: false, campaign: null }), {});
  assert.deepEqual(previewHeaders({ analytics: false, campaign }), { "X-Quote-Campaign": '{"utm_source":"synthetic"}' });
  const first = previewHeaders({ analytics: true, campaign: null });
  const second = previewHeaders({ analytics: true, campaign: null });
  assert.match(first["X-Quote-Measurement"], /^[0-9a-f-]{36}$/);
  assert.notEqual(first["X-Quote-Measurement"], second["X-Quote-Measurement"]);
  assert.equal(first["X-Quote-Campaign"], undefined);
});

test("browser observations omit the page referrer and stop after opt-out", (context) => {
  const fetch = context.mock.method(globalThis, "fetch", async () => new Response(null, { status: 204 }));
  const choice = { analytics: true, campaign: firstTouchCampaign("?utm_source=synthetic") };
  browserEvent("application_visit", choice);
  const [url, init] = fetch.mock.calls[0].arguments;
  assert.equal(url, "/api/commercial/analytics/application_visit");
  assert.equal(init?.referrerPolicy, "no-referrer");
  assert.equal(init?.body, undefined);
  choice.analytics = false;
  browserEvent("model_upload_started", choice);
  assert.equal(fetch.mock.callCount(), 1);
});
