/* RC15 Visual Categorized Pointer Gallery & Modular Customizer */
const PointerGallery = (() => {
  let targetContext = "plan"; // "plan" | "new"
  let activeCat = "recommended";
  let darkBg = false;
  let previewSize = 96;
  let showCombo = true;
  let showAll17 = false;
  let charRec = null;
  let draft = { style: "chibi_bold", motif: "star", material: "", pointer_motion: "" };
  let wired = false;

  const $ = id => document.getElementById(id);
  const zh = () => (typeof CS_I18N !== "undefined" ? CS_I18N.isZh() : true);
  const T = (c, e) => (zh() ? c : e);

  function catalog() {
    return (typeof META !== "undefined" && META && META.styles) || {};
  }

  function currentPalette() {
    if (targetContext === "plan") {
      return {
        outline: $("ed-outline")?.value || STATUS?.manifest?.palette?.outline || "#1D2038",
        fill: $("ed-fill")?.value || STATUS?.manifest?.palette?.fill || "#FAF2D6",
        accent: $("ed-accent")?.value || STATUS?.manifest?.palette?.accent || "#E0B24C",
        accent_dark: STATUS?.manifest?.palette?.accent_dark || "#C48E2E",
      };
    }
    return { outline: "#1D2038", fill: "#FAF2D6", accent: "#E0B24C", accent_dark: "#C48E2E" };
  }

  function previewUrl(opts = {}) {
    const pal = currentPalette();
    const st = opts.style || draft.style || "chibi_bold";
    const mt = opts.motif !== undefined ? opts.motif : (draft.motif || "star");
    const mat = opts.material !== undefined ? opts.material : (draft.material || "");
    const pm = opts.pointer_motion !== undefined ? opts.pointer_motion : (draft.pointer_motion || "");
    const state = opts.state || "Normal";
    const size = opts.size || 96;
    const params = new URLSearchParams({
      style: st,
      motif: mt,
      state,
      size: String(size),
      outline: pal.outline,
      fill: pal.fill,
      accent: pal.accent,
      accent_dark: pal.accent_dark,
    });
    if (mat) params.set("material", mat);
    if (pm) params.set("pointer_motion", pm);
    if (opts.withChar && typeof CURRENT === "string" && CURRENT && targetContext === "plan") {
      params.set("project", CURRENT);
      params.set("preset", "C");
    }
    return "/api/style-preview?" + params.toString();
  }

  function ensureDialog() {
    if (wired && $("pointer-gallery-dialog")) return;
    wired = true;
    const dlg = document.createElement("dialog");
    dlg.id = "pointer-gallery-dialog";
    dlg.setAttribute("aria-labelledby", "pp-modal-title");
    dlg.innerHTML = `
      <div class="pp-modal-wrap">
        <div class="pp-modal-head">
          <div>
            <h3 id="pp-modal-title"></h3>
            <span class="muted" id="pp-modal-sub" style="font-size:12px;"></span>
          </div>
          <div class="row">
            <button type="button" class="btn btn-sm" id="pp-bg-toggle"></button>
            <button type="button" class="btn btn-sm" id="pp-close-btn">✕</button>
          </div>
        </div>
        <div class="pp-cats" id="pp-cats" role="tablist"></div>
        <div id="pp-char-rec" class="hidden" style="padding:8px 16px;background:rgba(125,92,230,.06);border-bottom:1px solid var(--border);font-size:12px;"></div>
        <div class="pp-modal-body">
          <div class="pp-grid" id="pp-grid"></div>
          <aside class="pp-inspector">
            <div class="pp-stage" id="pp-stage">
              <div class="row" style="justify-content:space-between;width:100%;">
                <strong id="pp-sel-name" style="font-size:14px;"></strong>
                <div class="row" style="gap:4px;">
                  <select id="pp-size-sel" style="padding:3px 6px;font-size:11.5px;">
                    <option value="32">32px</option>
                    <option value="48">48px</option>
                    <option value="64">64px</option>
                    <option value="96" selected>96px</option>
                    <option value="128">128px</option>
                  </select>
                </div>
              </div>
              <div class="pp-stage-main">
                <img id="pp-main-img" alt="" />
                <img id="pp-combo-img" alt="" style="width:116px;height:116px;" hidden />
              </div>
              <small id="pp-sel-desc" style="font-size:11.5px;text-align:center;opacity:.85;line-height:1.4;"></small>
              <label id="pp-combo-toggle-wrap" style="font-size:11.5px;display:flex;align-items:center;gap:5px;cursor:pointer;">
                <input type="checkbox" id="pp-combo-toggle" checked />
                <span id="pp-combo-label"></span>
              </label>
              <div class="pp-states-strip" id="pp-states-strip"></div>
            </div>
            <details class="pp-adv-box" id="pp-adv-box">
              <summary id="pp-adv-summary"></summary>
              <div class="pp-adv-fields">
                <label><span id="pp-lbl-motif"></span><select id="pp-adv-motif"></select></label>
                <label><span id="pp-lbl-material"></span><select id="pp-adv-material"></select></label>
                <label><span id="pp-lbl-motion"></span><select id="pp-adv-motion"></select></label>
              </div>
            </details>
          </aside>
        </div>
        <div class="pp-modal-foot">
          <button type="button" class="btn btn-sm" id="pp-reset-btn"></button>
          <div class="row">
            <button type="button" class="btn" id="pp-cancel-btn"></button>
            <button type="button" class="btn btn-primary" id="pp-apply-btn"></button>
          </div>
        </div>
      </div>
    `;
    document.body.appendChild(dlg);

    $("pp-close-btn").onclick = () => dlg.close();
    $("pp-cancel-btn").onclick = () => dlg.close();
    $("pp-bg-toggle").onclick = () => { darkBg = !darkBg; renderAll(); };
    $("pp-size-sel").onchange = () => { previewSize = Number($("pp-size-sel").value) || 96; renderInspector(); };
    $("pp-combo-toggle").onchange = () => { showCombo = $("pp-combo-toggle").checked; renderInspector(); };
    $("pp-adv-motif").onchange = () => { draft.motif = $("pp-adv-motif").value; renderInspector(); };
    $("pp-adv-material").onchange = () => { draft.material = $("pp-adv-material").value; renderInspector(); };
    $("pp-adv-motion").onchange = () => { draft.pointer_motion = $("pp-adv-motion").value; renderInspector(); };
    $("pp-reset-btn").onclick = () => {
      const stInfo = (catalog().styles || {})[draft.style] || {};
      draft.motif = stInfo.motif || "star";
      draft.material = "";
      draft.pointer_motion = "";
      populateAdvancedSelects();
      renderInspector();
    };
    $("pp-apply-btn").onclick = () => applySelection();
  }

  function populateAdvancedSelects() {
    const cat = catalog();
    const motifs = cat.motifs || {};
    const mats = cat.materials || {};
    const mots = cat.pointer_motions || {};

    const mSel = $("pp-adv-motif");
    mSel.replaceChildren(...Object.entries(motifs).map(([k, v]) => new Option(T(v.name, v.name_en), k)));
    if (draft.motif) mSel.value = draft.motif;

    const matSel = $("pp-adv-material");
    matSel.replaceChildren(
      new Option(T("跟随风格默认", "Style default"), ""),
      ...Object.entries(mats).map(([k, v]) => new Option(T(v.name, v.name_en), k)),
    );
    matSel.value = draft.material || "";

    const pmSel = $("pp-adv-motion");
    pmSel.replaceChildren(
      new Option(T("跟随风格默认", "Style default"), ""),
      ...Object.entries(mots).map(([k, v]) => new Option(T(v.name, v.name_en), k)),
    );
    pmSel.value = draft.pointer_motion || "";
  }

  function renderCategories() {
    const cats = catalog().categories || [];
    const wrap = $("pp-cats");
    wrap.replaceChildren(...cats.map(c => {
      const b = document.createElement("button");
      b.type = "button";
      b.className = "pp-cat-btn";
      b.setAttribute("aria-pressed", String(activeCat === c.id));
      b.textContent = T(c.name, c.name_en);
      b.onclick = () => { activeCat = c.id; renderCategories(); renderGrid(); };
      return b;
    }));
  }

  function renderGrid() {
    const styles = catalog().styles || {};
    const grid = $("pp-grid");
    const entries = Object.entries(styles).filter(([k, info]) => {
      if (activeCat === "all") return true;
      if (activeCat === "recommended") return !!info.recommended;
      return info.category === activeCat;
    });
    grid.replaceChildren(...entries.map(([key, info]) => {
      const card = document.createElement("button");
      card.type = "button";
      card.className = "pp-card";
      card.dataset.style = key;
      card.setAttribute("aria-pressed", String(draft.style === key));
      const thumb = document.createElement("div");
      thumb.className = "pp-card-thumb" + (darkBg ? " dark" : "");
      const img = new Image();
      img.alt = T(info.name, info.name_en);
      img.loading = "lazy";
      img.src = previewUrl({ style: key, motif: info.motif || "star", material: "", pointer_motion: "", size: 80 });
      thumb.appendChild(img);
      const title = document.createElement("strong");
      title.textContent = T(info.name, info.name_en);
      const sub = document.createElement("span");
      const catObj = (catalog().categories || []).find(c => c.id === info.category);
      sub.textContent = catObj ? T(catObj.name, catObj.name_en) : "";
      card.append(thumb, title, sub);
      card.onclick = () => {
        draft.style = key;
        draft.motif = info.motif || "star";
        draft.material = "";
        draft.pointer_motion = "";
        populateAdvancedSelects();
        renderGrid();
        renderInspector();
      };
      return card;
    }));
  }

  function renderInspector() {
    const styles = catalog().styles || {};
    const info = styles[draft.style] || {};
    const stage = $("pp-stage");
    stage.classList.toggle("dark", darkBg);
    $("pp-sel-name").textContent = T(info.name || draft.style, info.name_en || draft.style);
    $("pp-sel-desc").textContent = T(info.description || "", info.description_en || info.description || "");
    const mainImg = $("pp-main-img");
    mainImg.style.width = previewSize + "px";
    mainImg.style.height = previewSize + "px";
    mainImg.src = previewUrl({ size: Math.max(48, previewSize), state: "Normal" });

    const canCombo = targetContext === "plan" && typeof CURRENT === "string" && !!CURRENT;
    $("pp-combo-toggle-wrap").hidden = !canCombo;
    const comboImg = $("pp-combo-img");
    if (canCombo && showCombo) {
      comboImg.hidden = false;
      comboImg.src = previewUrl({ size: 128, state: "Normal", withChar: true });
    } else {
      comboImg.hidden = true;
    }

    const sampleStates = showAll17 ? [
      ["Normal", T("普通", "Normal")], ["Help", T("帮助", "Help")], ["Working", T("后台", "Work")],
      ["Busy", T("忙碌", "Busy")], ["Precision", T("精准", "Cross")], ["Text", T("文本", "Text")],
      ["HandWriting", T("手写", "Write")], ["Unavailable", T("禁止", "No")], ["Vertical", T("垂直", "Vert")],
      ["Horizontal", T("水平", "Horiz")], ["Diagonal1", T("斜向1", "Diag1")], ["Diagonal2", T("斜向2", "Diag2")],
      ["Move", T("移动", "Move")], ["Alternate", T("候选", "Alt")], ["Link", T("链接", "Link")],
      ["Pin", T("位置", "Pin")], ["Person", T("人员", "Person")],
    ] : [
      ["Normal", T("普通", "Normal")],
      ["Help", T("帮助", "Help")],
      ["Busy", T("忙碌", "Busy")],
      ["Precision", T("精准", "Cross")],
      ["Text", T("文本", "Text")],
      ["HandWriting", T("手写", "Write")],
      ["Move", T("移动", "Move")],
      ["Link", T("链接", "Link")],
    ];
    const cells = sampleStates.map(([sk, lbl]) => {
      const cell = document.createElement("div");
      cell.className = "pp-state-mini";
      const im = new Image();
      im.alt = lbl;
      im.src = previewUrl({ state: sk, size: 48 });
      const sp = document.createElement("span");
      sp.textContent = lbl;
      cell.append(im, sp);
      return cell;
    });
    const toggleBtn = document.createElement("button");
    toggleBtn.type = "button";
    toggleBtn.className = "btn btn-sm";
    toggleBtn.style.gridColumn = "1 / -1";
    toggleBtn.style.marginTop = "4px";
    toggleBtn.textContent = showAll17 ? T("收起至 8 态精选", "Show 8 Key States") : T("查看完整 17 态套组", "Preview All 17 States");
    toggleBtn.onclick = () => { showAll17 = !showAll17; renderInspector(); };
    $("pp-states-strip").replaceChildren(...cells, toggleBtn);
  }

  function renderCharRecommendations() {
    const box = $("pp-char-rec");
    if (!box) return;
    if (!charRec || targetContext !== "plan" || !Array.isArray(charRec.recommended_themes) || !charRec.recommended_themes.length) {
      box.classList.add("hidden");
      return;
    }
    box.classList.remove("hidden");
    const themesHtml = charRec.recommended_themes.map(r => `
      <button type="button" class="btn btn-sm pp-rec-theme" data-style="${r.style}" data-motif="${r.motif}" data-mat="${r.material}"
              title="${escapeHtml(T(r.reason_zh, r.reason_en))}">
        ✨ ${escapeHtml(T(r.name_zh, r.name_en))}
      </button>
    `).join("");
    const palsHtml = (charRec.palettes || []).map(p => `
      <button type="button" class="btn btn-sm pp-rec-pal" data-pal='${JSON.stringify(p.palette)}'
              style="display:inline-flex;align-items:center;gap:4px;">
        <span style="width:10px;height:10px;border-radius:50%;background:${p.palette.accent};border:1px solid ${p.palette.outline};display:inline-block;"></span>
        ${escapeHtml(T(p.label_zh, p.label_en))}
      </button>
    `).join("");
    box.innerHTML = `
      <div class="row" style="gap:6px;flex-wrap:wrap;align-items:center;">
        <strong>${T("✨ 为当前角色推荐：", "✨ Recommended for character:")}</strong>
        ${themesHtml}
        <span class="muted" style="margin-left:6px;">${T("一键配色：", "Palettes:")}</span>
        ${palsHtml}
      </div>
    `;
    box.querySelectorAll(".pp-rec-theme").forEach(btn => {
      btn.onclick = () => {
        draft.style = btn.dataset.style;
        draft.motif = btn.dataset.motif || draft.motif;
        draft.material = btn.dataset.mat || "";
        populateAdvancedSelects();
        renderAll();
      };
    });
    box.querySelectorAll(".pp-rec-pal").forEach(btn => {
      btn.onclick = () => {
        try {
          const p = JSON.parse(btn.dataset.pal);
          if ($("ed-outline")) $("ed-outline").value = p.outline;
          if ($("ed-fill")) $("ed-fill").value = p.fill;
          if ($("ed-accent")) $("ed-accent").value = p.accent;
          renderAll();
        } catch {}
      };
    });
  }

  async function loadCharRecommendations() {
    charRec = null;
    if (targetContext !== "plan" || typeof CURRENT !== "string" || !CURRENT) {
      renderCharRecommendations();
      return;
    }
    try {
      charRec = await api(`/api/projects/${encodeURIComponent(CURRENT)}/pointer-recommend`);
    } catch {
      charRec = null;
    }
    renderCharRecommendations();
  }

  function renderAll() {
    $("pp-modal-title").textContent = T("选择指针造型与材质（20 款原创风格）", "Choose Pointer Art & Finish (20 Original Styles)");
    $("pp-modal-sub").textContent = T("普通模式点选即用；展开右侧高级选项可自由组合纹样、材质与微动效。", "Pick any preset directly, or open Advanced to mix motifs, materials & motion.");
    $("pp-bg-toggle").textContent = darkBg ? T("☀️ 切至浅色背景", "☀️ Light Backdrop") : T("🌙 切至深色背景", "🌙 Dark Backdrop");
    $("pp-combo-label").textContent = T("预览与当前角色的组合效果", "Preview paired with current character");
    $("pp-adv-summary").textContent = T("🎛️ 高级自定义（纹样 · 材质 · 微动效）", "🎛️ Advanced Customization (Motif · Material · Motion)");
    $("pp-lbl-motif").textContent = T("装饰纹样", "Motif");
    $("pp-lbl-material").textContent = T("材质质感", "Material");
    $("pp-lbl-motion").textContent = T("指针微动效", "Pointer Motion");
    $("pp-reset-btn").textContent = T("恢复该风格默认", "Reset Style Defaults");
    $("pp-cancel-btn").textContent = T("取消", "Cancel");
    $("pp-apply-btn").textContent = T("应用此指针样式", "Use This Pointer");
    renderCategories();
    renderGrid();
    renderInspector();
  }

  function applySelection() {
    if (targetContext === "plan") {
      const stSel = $("ed-style");
      const mtSel = $("ed-motif");
      if (stSel) stSel.value = draft.style;
      if (mtSel) mtSel.value = draft.motif;
      window.CURRENT_POINTER_CONFIG = {};
      if (draft.material) window.CURRENT_POINTER_CONFIG.material = draft.material;
      if (draft.pointer_motion) window.CURRENT_POINTER_CONFIG.pointer_motion = draft.pointer_motion;
      const pe = $("plan-editor");
      if (pe) pe.dataset.dirty = "true";
      const saveBtn = $("btn-save-plan");
      if (saveBtn) saveBtn.hidden = false;
      if (typeof refreshPlanStylePreview === "function") refreshPlanStylePreview(true);
    } else {
      const ns = $("new-style");
      const nm = $("new-motif");
      if (ns) ns.value = draft.style;
      if (nm) nm.value = draft.motif;
      if (typeof updateNewStylePreview === "function") updateNewStylePreview();
    }
    $("pointer-gallery-dialog").close();
  }

  function open(context = "plan") {
    targetContext = context;
    ensureDialog();
    if (context === "plan") {
      draft.style = $("ed-style")?.value || STATUS?.manifest?.pointer_style || "chibi_bold";
      draft.motif = $("ed-motif")?.value || STATUS?.manifest?.motif || "star";
      const pc = window.CURRENT_POINTER_CONFIG || STATUS?.manifest?.pointer_config || {};
      draft.material = pc.material || "";
      draft.pointer_motion = pc.pointer_motion || "";
    } else {
      draft.style = $("new-style")?.value || "chibi_bold";
      draft.motif = $("new-motif")?.value || "star";
      draft.material = "";
      draft.pointer_motion = "";
    }
    populateAdvancedSelects();
    renderAll();
    loadCharRecommendations();
    $("pointer-gallery-dialog").showModal();
  }

  function populateSelectOptions(styleSelectId, motifSelectId, curStyle, curMotif) {
    const cat = catalog();
    const styles = cat.styles || {};
    const motifs = cat.motifs || {};
    const sEl = $(styleSelectId);
    if (sEl && Object.keys(styles).length) {
      sEl.replaceChildren(...Object.entries(styles).map(([k, info]) => new Option(T(info.name, info.name_en), k)));
      if (curStyle && styles[curStyle]) sEl.value = curStyle;
    }
    const mEl = $(motifSelectId);
    if (mEl && Object.keys(motifs).length) {
      mEl.replaceChildren(...Object.entries(motifs).map(([k, info]) => new Option(T(info.name, info.name_en), k)));
      if (curMotif && motifs[curMotif]) mEl.value = curMotif;
    }
  }

  return { open, populateSelectOptions, previewUrl };
})();
