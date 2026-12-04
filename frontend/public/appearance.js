/* Load before the first paint. All appearance controls use this same store. */
(() => {
  const key = "mymachines-appearance";
  const media = window.matchMedia("(prefers-color-scheme: dark)");
  const listeners = new Set();
  const valid = value => value === "light" || value === "dark" ? value : "system";
  let preference = "system";
  try {
    preference = valid(window.localStorage.getItem(key));
  } catch {
    // Appearance still works in this document when storage is denied.
  }

  function apply() {
    const mode = preference === "system" ? (media.matches ? "dark" : "light") : preference;
    document.documentElement.dataset.appearance = mode;
    listeners.forEach(listener => listener());
  }

  window.myMachinesAppearance = {
    preference: () => preference,
    mode: () => document.documentElement.dataset.appearance,
    subscribe(listener) {
      listeners.add(listener);
      return () => listeners.delete(listener);
    },
    select(value) {
      preference = valid(value);
      try {
        window.localStorage.setItem(key, preference);
      } catch {
        // Keep the in-memory preference.
      }
      apply();
    },
  };
  media.addEventListener("change", apply);
  window.addEventListener("storage", event => {
    if (event.key === key || event.key === null) {
      try {
        if (event.storageArea !== window.localStorage) return;
      } catch {
        return;
      }
      preference = valid(event.newValue);
      apply();
    }
  });
  apply();
})();
