import assert from "node:assert/strict";
import { test } from "node:test";
import { authorizationFresh, estimateGate, submitLead } from "../src/commercial.ts";

const auth = { estimate_reference: "a".repeat(32), authorization_token: "synthetic-token",
  expires_at: Math.floor(Date.now() / 1000) + 3600 };
const contact = { email: "synthetic@example.com", full_name: "Synthetic Person", marketing_consent: false,
  privacy_acknowledged: true, privacy_notice_version: "commercial-preview-v1" };
const receipt = { request_reference: "b".repeat(32), status: "recorded", message: "Saved locally. Delivery is not active." };

test("estimate changes and return to old parameters cannot restore stale results", () => {
  const gate = estimateGate();
  const first = gate.invalidate();
  assert.equal(gate.accepts(first), true);
  gate.invalidate(); // Change quantity/orientation/file.
  gate.invalidate(); // Even if returning to the original values.
  assert.equal(gate.accepts(first), false);
  const next = gate.invalidate();
  assert.equal(gate.accepts(next), true);
});

test("authorization expires at the exact boundary", () => {
  assert.equal(authorizationFresh(auth, auth.expires_at * 1000 - 1), true);
  assert.equal(authorizationFresh(auth, auth.expires_at * 1000), false);
});

test("email request sends no file, price or token in the URL or body", async () => {
  let calls = 0;
  const transport: typeof fetch = async (url, init) => {
    calls++;
    assert.equal(url, "/api/commercial/requests/email-estimate");
    assert.equal((init!.headers as Record<string, string>).Authorization, `Bearer ${auth.authorization_token}`);
    const body = JSON.parse(init!.body as string);
    assert.deepEqual(body, { ...contact, estimate_reference: auth.estimate_reference });
    assert.equal(body.marketing_consent, false);
    assert.equal((init!.headers as Record<string, string>)["Idempotency-Key"], "synthetic-key-0001");
    return Response.json(receipt, { status: 202 });
  };
  assert.deepEqual(await submitLead("email_estimate", auth, contact, "synthetic-key-0001", null, undefined, transport), receipt);
  assert.equal(calls, 1);
});

test("manufacturing uses original file and bounded metadata in multipart", async () => {
  const file = new File(["synthetic STL"], "synthetic.stl");
  const transport: typeof fetch = async (_url, init) => {
    const body = init!.body as FormData;
    assert.equal(body.get("file"), file);
    assert.equal(JSON.parse(body.get("metadata") as string).estimate_reference, auth.estimate_reference);
    assert.equal((init!.headers as Record<string, string>)["Content-Type"], undefined);
    return Response.json(receipt, { status: 202 });
  };
  await submitLead("manufacturing_quote", auth, contact, "synthetic-key-0001", file, undefined, transport);
});

test("failed requests do not auto-retry and manual retry preserves idempotency", async () => {
  const keys: string[] = [];
  const transport: typeof fetch = async (_url, init) => {
    keys.push((init!.headers as Record<string, string>)["Idempotency-Key"]);
    return new Response("Busy", { status: 503 });
  };
  for (let manual = 0; manual < 2; manual++) {
    await assert.rejects(submitLead("email_estimate", auth, contact, "same-manual-key", null, undefined, transport), /temporarily unavailable/);
    assert.equal(keys.length, manual + 1);
  }
  assert.deepEqual(keys, ["same-manual-key", "same-manual-key"]);
});

test("expired authorization or missing original file never makes a request", async () => {
  const transport: typeof fetch = async () => { throw new Error("must not send"); };
  await assert.rejects(submitLead("email_estimate", { ...auth, expires_at: 0 }, contact, "key", null, undefined, transport), /expired/);
  await assert.rejects(submitLead("manufacturing_quote", auth, contact, "key", null, undefined, transport), /original STL/);
});

test("unconfirmed server state is not presented as saved or sent", async () => {
  const transport: typeof fetch = async () => Response.json({ status: "sent" }, { status: 200 });
  await assert.rejects(submitLead("email_estimate", auth, contact, "key", null, undefined, transport), /could not be confirmed/);
});
