import { readFileSync } from "node:fs";
import assert from "node:assert/strict";
import { test } from "node:test";
import { runInNewContext } from "node:vm";

const script = readFileSync(new URL("../public/appearance.js", import.meta.url), "utf8");

function browser({ saved = null, dark = false, denied = false } = {}) {
  const handlers = {};
  const root = { dataset: {} };
  const storage = {
    getItem: () => saved,
    setItem: (key, value) => {
      assert.equal(key, "mymachines-appearance");
      saved = value;
    },
  };
  const media = {
    matches: dark,
    addEventListener(name, callback) { handlers[name] = callback; },
  };
  const window = {
    get localStorage() {
      if (denied) throw new Error("storage denied");
      return storage;
    },
    matchMedia(query) {
      assert.equal(query, "(prefers-color-scheme: dark)");
      return media;
    },
    addEventListener(name, callback) { handlers[name] = callback; },
  };
  runInNewContext(script, { window, document: { documentElement: root } });
  return { appearance: window.myMachinesAppearance, root, handlers, storage, media, saved: () => saved };
}

test("System applies before paint and follows live operating-system changes", () => {
  const { appearance, root, handlers, media } = browser({ dark: true });
  assert.equal(appearance.preference(), "system");
  assert.equal(root.dataset.appearance, "dark");
  let notified = 0;
  const unsubscribe = appearance.subscribe(() => {
    notified += 1;
    assert.equal(root.dataset.appearance, "light");
  });
  media.matches = false;
  handlers.change();
  assert.equal(notified, 1);
  unsubscribe();
  media.matches = true;
  handlers.change();
  assert.equal(notified, 1);
});

test("explicit choices persist across initial renders and synchronize between tabs", () => {
  const first = browser({ dark: true });
  first.appearance.select("light");
  first.handlers.change();
  assert.equal(first.appearance.mode(), "light");
  const second = browser({ saved: first.saved(), dark: true });
  assert.equal(second.appearance.mode(), "light");
  second.handlers.storage({ key: "mymachines-appearance", newValue: "dark", storageArea: second.storage });
  assert.equal(second.appearance.mode(), "dark");
  second.handlers.storage({ key: null, newValue: null, storageArea: second.storage });
  assert.equal(second.appearance.preference(), "system");
});

test("unavailable or invalid stored preferences keep appearance usable", () => {
  const blocked = browser({ denied: true });
  blocked.appearance.select("dark");
  assert.equal(blocked.appearance.mode(), "dark");
  assert.equal(blocked.saved(), null);
  const invalid = browser({ saved: "invalid" });
  assert.equal(invalid.appearance.preference(), "system");
  assert.equal(invalid.appearance.mode(), "light");
});
