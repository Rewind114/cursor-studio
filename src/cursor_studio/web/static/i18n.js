/* Zero-dependency bilingual (zh-CN / en-US) localization module for Cursor Studio Workbench. */
(function () {
  const STORAGE_KEY = "cursor_studio_lang";
  const SUPPORTED = ["zh-CN", "en-US"];
  const DICTS = { "zh-CN": {}, "en-US": {} };

  function detectInitialLang() {
    try {
      const saved = localStorage.getItem(STORAGE_KEY);
      if (saved && SUPPORTED.includes(saved)) return saved;
    } catch (_) {}
    const nav = (navigator.language || "zh-CN").toLowerCase();
    return nav.startsWith("zh") ? "zh-CN" : "en-US";
  }

  let currentLang = detectInitialLang();

  function formatTemplate(str, vars) {
    if (!vars) return str;
    return String(str).replace(/\{(\w+)\}/g, (_, k) => (vars[k] !== undefined ? String(vars[k]) : `{${k}}`));
  }

  function t(key, vars, fallback) {
    const dict = DICTS[currentLang] || {};
    const alt = DICTS["zh-CN"] || {};
    const raw = dict[key] !== undefined ? dict[key] : (alt[key] !== undefined ? alt[key] : (fallback !== undefined ? fallback : key));
    return formatTemplate(raw, vars);
  }

  function applyDom() {
    document.documentElement.lang = currentLang;
    const titleVal = t("app.title", null, "");
    if (titleVal && titleVal !== "app.title") document.title = titleVal;

    document.querySelectorAll("[data-i18n]").forEach((el) => {
      const key = el.getAttribute("data-i18n");
      if (!key) return;
      const val = t(key, null, null);
      if (val && val !== key) el.textContent = val;
    });
    document.querySelectorAll("[data-i18n-html]").forEach((el) => {
      const key = el.getAttribute("data-i18n-html");
      if (!key) return;
      const val = t(key, null, null);
      if (val && val !== key) el.innerHTML = val;
    });
    document.querySelectorAll("[data-i18n-placeholder]").forEach((el) => {
      const key = el.getAttribute("data-i18n-placeholder");
      if (!key) return;
      const val = t(key, null, null);
      if (val && val !== key) el.placeholder = val;
    });
    const langBtn = document.getElementById("btn-lang-toggle");
    if (langBtn) {
      langBtn.querySelector("span").textContent = currentLang === "zh-CN" ? "English" : "中文";
      langBtn.setAttribute("data-lang", currentLang);
    }
  }

  async function loadLocales() {
    const fetchOne = async (code) => {
      try {
        const resp = await fetch(`/static/locales/${code}.json`, { cache: "no-store" });
        if (resp.ok) DICTS[code] = await resp.json();
      } catch (_) {}
    };
    await Promise.all([fetchOne("zh-CN"), fetchOne("en-US")]);
    applyDom();
    return currentLang;
  }

  function setLang(code) {
    if (!SUPPORTED.includes(code)) return currentLang;
    currentLang = code;
    try {
      localStorage.setItem(STORAGE_KEY, code);
    } catch (_) {}
    applyDom();
    window.dispatchEvent(new CustomEvent("cs-lang-changed", { detail: { lang: currentLang } }));
    return currentLang;
  }

  function toggleLang() {
    return setLang(currentLang === "zh-CN" ? "en-US" : "zh-CN");
  }

  function stateLabel(st) {
    if (!st) return "";
    const key = typeof st === "string" ? st : st.key;
    const fb = typeof st === "string" ? st : (st.cn || st.key);
    return t(`state.${key}`, null, fb);
  }

  function motionLabel(code) {
    return t(`motion.${code}`, null, code);
  }

  function particleLabel(code) {
    return t(`particle.${code}`, null, code);
  }

  function eyeReasonLabel(code) {
    return t(`eye.reason.${code}`, null, code);
  }

  window.CS_I18N = {
    get lang() { return currentLang; },
    isZh() { return currentLang === "zh-CN"; },
    t,
    setLang,
    toggleLang,
    loadLocales,
    applyDom,
    stateLabel,
    motionLabel,
    particleLabel,
    eyeReasonLabel,
  };
})();
