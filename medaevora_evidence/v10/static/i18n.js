"use strict";

const studioLocale = (() => {
  const root = "/static/studio/locales/";
  const storageKey = "medaevora.evidence.locale";
  const legacyKey = "metasearch.studio.locale";
  const fallback = "en-US";
  let active = fallback;
  let registry = { "en-US": "English", "zh-CN": "简体中文" };
  const catalogs = new Map();

  async function read(name) {
    const response = await fetch(root + encodeURIComponent(name) + ".json");
    if (!response.ok) throw new Error("Unable to load locale " + name);
    return response.json();
  }

  async function catalog(locale) {
    if (!catalogs.has(locale)) catalogs.set(locale, await read(locale));
    return catalogs.get(locale);
  }

  function preferred(languages) {
    for (const lang of languages) {
      const tag = lang.toLowerCase();
      const exact = Object.keys(registry).find((key) => key.toLowerCase() === tag);
      if (exact) return exact;
      const match = Object.keys(registry).find((key) => key.split("-")[0] === tag.split("-")[0]);
      if (match) return match;
    }
    return fallback;
  }

  async function select(language, persist = true) {
    const wanted = Object.hasOwn(registry, language) ? language : fallback;
    if (wanted !== fallback) {
      await catalog(wanted).catch(() => {});
    }
    active = wanted === "zh-CN" || catalogs.has(wanted) ? wanted : catalogs.has(fallback) ? fallback : "zh-CN";
    document.documentElement.lang = active;
    if (persist && active === wanted) {
      try { localStorage.setItem(storageKey, active); } catch { /* Storage can be disabled. */ }
    }
    return active;
  }

  async function initialize() {
    await Promise.all([
      read("index").then((index) => { registry = { ...registry, ...index }; }).catch(() => {}),
      catalog(fallback).catch(() => {}),
    ]);
    let saved;
    try { saved = localStorage.getItem(storageKey) || localStorage.getItem(legacyKey); } catch { /* Storage can be disabled. */ }
    return select(saved && Object.hasOwn(registry, saved) ? saved : preferred(navigator.languages || []), false);
  }

  function t(key, parameters) {
    const local = catalogs.get(active);
    const english = catalogs.get(fallback);
    let value = local?.[key] ?? (active === "zh-CN" ? key : english?.[key] ?? key);
    if (parameters) value = value.replace(/\{([A-Za-z_]+)\}/g, (token, name) =>
      Object.hasOwn(parameters, name) ? String(parameters[name]) : token
    );
    return value;
  }

  function localizeShell(root = document) {
    root.querySelectorAll("[data-l10n]").forEach((item) => {
      item.textContent = t(item.dataset.l10n);
    });
    for (const [suffix, attribute] of [["Aria", "aria-label"], ["Placeholder", "placeholder"], ["Title", "title"]]) {
      const key = "l10n" + suffix;
      root.querySelectorAll("[data-l10n-" + suffix.toLowerCase() + "]").forEach((item) => {
        item.setAttribute(attribute, t(item.dataset[key]));
      });
    }
  }

  function number(value, options) {
    return new Intl.NumberFormat(active, options).format(value);
  }

  function date(value, options = {}) {
    return new Intl.DateTimeFormat(active, { dateStyle: "medium", timeStyle: "short", ...options }).format(new Date(value));
  }

  return { initialize, select, t, number, date, localizeShell, language: () => active, registry: () => registry };
})();
