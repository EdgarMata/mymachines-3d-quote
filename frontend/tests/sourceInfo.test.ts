import assert from "node:assert/strict";
import { test } from "node:test";
import { resolveSourceInfo } from "../src/sourceInfo.ts";

test("pins the source URL to an immutable commit tree when given a 40-hex SHA", () => {
  const sha = "2a331b5b1aa0395f74939609fc03690a07348ba4";
  const info = resolveSourceInfo(`  ${sha.toUpperCase()}  `);
  assert.equal(info.sourceUrl, `https://github.com/EdgarMata/mymachines-3d-quote/tree/${sha}`);
  assert.equal(info.revisionShort, "2a331b5");
  assert.equal(info.licenseUrl, "/LICENSE");
  assert.equal(info.noticesUrl, "/THIRD_PARTY_NOTICES.md");
  assert.equal(info.bundledLicensesUrl, "/THIRD_PARTY_LICENSES.md");
});

test("falls back safely to the repository URL when revision is absent or invalid", () => {
  for (const invalid of [undefined, "", "main", "2a331b5", "not-a-sha!"]) {
    const info = resolveSourceInfo(invalid);
    assert.equal(info.sourceUrl, "https://github.com/EdgarMata/mymachines-3d-quote");
    assert.equal(info.revisionShort, null);
  }
});
