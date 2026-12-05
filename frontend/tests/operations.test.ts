import assert from "node:assert/strict";
import { test } from "node:test";
import {
  approvedCampaigns, campaignInputs, campaignLanding, deploymentValues, formatDatabaseBudget, formatRetention,
  parseDatabaseBudget, parseRetention, reportQuery, weekRange,
} from "../src/admin/commercialOperations.ts";

test("reporting uses UTC intervals with an exclusive end and bounded date ranges", () => {
  const now = new Date("2026-12-05T05:10:00Z");
  const range = weekRange(now);
  assert.deepEqual(range, { from: "2026-11-29", through: "2026-12-05", byCampaign: true });
  const result = reportQuery(range, now);
  assert.equal(Number(result.get("to")) - Number(result.get("from")), 7 * 86400);
  assert.equal(result.get("by_campaign"), "true");
  for (const changes of [{ from: "2026-02-31" }, { from: "2026-08-01" }, { through: "2026-12-06" }, { from: "" }]) {
    assert.throws(() => reportQuery({ ...range, ...changes }, now));
  }
});

test("campaign approval preserves complete tuples, validates slugs and anchors landing URLs", () => {
  const base = { ...campaignInputs(), utm_source: "synthetic", utm_medium: "preview", utm_campaign: "demo" };
  const second = { ...base, utm_content: "variant-b", utm_term: "fixture" };
  assert.deepEqual(approvedCampaigns([base, second]), [
    { utm_source: "synthetic", utm_medium: "preview", utm_campaign: "demo" },
    { utm_source: "synthetic", utm_medium: "preview", utm_campaign: "demo", utm_content: "variant-b", utm_term: "fixture" },
  ]);
  assert.throws(() => approvedCampaigns([base, base]), /unique/);
  assert.throws(() => approvedCampaigns(Array(33).fill(base)), /up to 32/);
  assert.throws(() => campaignLanding("https://quote.example.test", { ...base, utm_source: "//other.example.test" }));
  assert.equal(campaignLanding("https://quote.example.test", second),
    "https://quote.example.test/?utm_source=synthetic&utm_medium=preview&utm_campaign=demo&utm_content=variant-b&utm_term=fixture");
});

test("deployment settings keep measurement and attribution independent and omit private locations", () => {
  const values = deploymentValues({
    measurement: false, campaign_attribution: true, retention_seconds: 60, database_bytes: 131072,
    campaigns: [{ utm_source: "synthetic", utm_campaign: "preview" }],
  });
  assert.match(values, /COMMERCIAL_ANALYTICS_ENABLED=false/);
  assert.match(values, /COMMERCIAL_CAMPAIGN_ATTRIBUTION_ENABLED=true/);
  assert.match(values, /COMMERCIAL_CAMPAIGN_CATALOG='\[\{"utm_source":"synthetic","utm_campaign":"preview"\}\]'/);
  assert.doesNotMatch(values, /STORAGE_DIR|PASSWORD|TOKEN/);
});

test("analytics retention and capacity display typical values in days and MiB", () => {
  assert.equal(formatRetention(30 * 86400), "30 days");
  assert.equal(formatRetention(86400), "1 day");
  assert.equal(formatRetention(36 * 3600), "1.5 days");
  assert.equal(formatDatabaseBudget(8 * 1024 ** 2), "8 MiB");
  assert.equal(formatDatabaseBudget(128 * 1024), "128 KiB");
  assert.equal(parseRetention("1,5 days"), 129600);
  assert.equal(parseDatabaseBudget("8.5 MiB"), 8912896);
});

test("analytics settings round-trip exactly at limits and with irregular seconds and bytes", () => {
  for (const seconds of [60, 61, 90, 3601, 86401, 30 * 86400 - 1, 90 * 86400]) {
    assert.equal(parseRetention(formatRetention(seconds)), seconds);
  }
  for (const bytes of [131072, 131073, 786432, 1048577, 8388609, 64 * 1024 ** 2]) {
    assert.equal(parseDatabaseBudget(formatDatabaseBudget(bytes)), bytes);
  }
  assert.equal(parseDatabaseBudget("1.00000095367431640625 MiB"), 1048577);
  assert.equal(parseRetention("0.125 days"), 10800);
});

test("analytics settings reject imprecise, invalid, and out-of-range quantities", () => {
  for (const text of ["", "60", "59 s", "90.001 days", "60.0000000000000000001 s", "1 week", "1e2 days"]) {
    assert.equal(parseRetention(text), undefined);
  }
  for (const text of ["127 KiB", "65 MiB", "131072.5 B", "8.0000000000000000001 MiB", "8 MB", "8".repeat(49) + " MiB"]) {
    assert.equal(parseDatabaseBudget(text), undefined);
  }
});
