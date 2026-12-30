/* RC15 Eye Studio: Plain-Language Eye Controls, Zoom Comparison & "Make Blinking Natural" AI Keyframe Flow */
const EyeStudio = (() => {
  const $ = id => document.getElementById(id);
  const zh = () => (typeof CS_I18N !== "undefined" ? CS_I18N.isZh() : true);
  const T = (c, e) => (zh() ? c : e);

  let wired = false;
  let activeState = "Normal";
  let activeCard = null;
  let faceZoomOn = false;
  let dragEyeIdx = -1;

  function ensureDialog() {
    if (wired && $("eye-keyframe-dialog")) return;
    wired = true;
    const dlg = document.createElement("dialog");
    dlg.id = "eye-keyframe-dialog";
    dlg.setAttribute("aria-labelledby", "ek-title");
    dlg.innerHTML = `
      <div class="ek-wrap">
        <div class="ek-head">
          <div>
            <h3 id="ek-title"></h3>
            <span class="muted" id="ek-sub" style="font-size:12px;"></span>
          </div>
          <button type="button" class="btn btn-sm" id="ek-close">✕</button>
        </div>
        <div class="ek-body">
          <div class="row" style="justify-content:space-between;">
            <div class="row">
              <label style="font-size:12.5px;"><span id="ek-lbl-state"></span>
                <select id="ek-state-sel"></select>
              </label>
              <label style="font-size:12.5px;"><span id="ek-lbl-tpl"></span>
                <select id="ek-tpl-sel">
                  <option value="closed"></option>
                  <option value="happy_closed"></option>
                  <option value="wink"></option>
                  <option value="half_closed"></option>
                </select>
              </label>
            </div>
            <div class="row">
              <button type="button" class="btn btn-sm btn-primary" id="ek-copy-prompt"></button>
              <button type="button" class="btn btn-sm" id="ek-copy-img"></button>
              <a class="btn btn-sm" id="ek-dl-pack" download></a>
              <a class="btn btn-sm" id="ek-dl-batch" download></a>
            </div>
          </div>

          <details id="ek-prompt-details">
            <summary id="ek-prompt-summary" style="cursor:pointer;font-size:12.5px;font-weight:700;color:var(--muted);"></summary>
            <pre class="prompt-box" id="ek-prompt-pre" style="max-height:170px;"></pre>
          </details>

          <div class="ek-grid">
            <div class="tool-box" style="margin:0;">
              <div class="row" style="justify-content:space-between;margin-bottom:6px;">
                <strong id="ek-closed-title" style="font-size:13px;"></strong>
                <span class="pill" id="ek-closed-pill"></span>
              </div>
              <div class="dropzone" id="ek-dz-closed">
                <strong id="ek-dz-closed-lbl"></strong>
                <span class="muted" id="ek-dz-closed-sub" style="font-size:11.5px;"></span>
              </div>
              <input type="file" id="ek-file-closed" accept="image/*" class="hidden" />
              <button type="button" class="btn btn-sm btn-danger hidden" id="ek-rm-closed"></button>
            </div>
            <div class="tool-box" style="margin:0;">
              <div class="row" style="justify-content:space-between;margin-bottom:6px;">
                <strong id="ek-half-title" style="font-size:13px;"></strong>
                <span class="pill" id="ek-half-pill"></span>
              </div>
              <div class="dropzone" id="ek-dz-half">
                <strong id="ek-dz-half-lbl"></strong>
                <span class="muted" id="ek-dz-half-sub" style="font-size:11.5px;"></span>
              </div>
              <input type="file" id="ek-file-half" accept="image/*" class="hidden" />
              <button type="button" class="btn btn-sm btn-danger hidden" id="ek-rm-half"></button>
            </div>
          </div>

          <div id="ek-feedback" class="hidden"></div>
          <div id="ek-compare" class="ek-compare hidden">
            <figure><img id="ek-before-img" alt="" /><figcaption id="ek-before-cap"></figcaption></figure>
            <span style="font-size:20px;font-weight:800;color:var(--accent);">→</span>
            <figure><img id="ek-after-img" alt="" /><figcaption id="ek-after-cap"></figcaption></figure>
          </div>
        </div>
      </div>
    `;
    document.body.appendChild(dlg);

    $("ek-close").onclick = () => dlg.close();
    $("ek-state-sel").onchange = () => { activeState = $("ek-state-sel").value; loadCard(); };
    $("ek-tpl-sel").onchange = () => loadCard();
    $("ek-copy-prompt").onclick = () => {
      if (!activeCard) return;
      copyTextSafe(T(activeCard.prompt_zh, activeCard.prompt_en), $("ek-copy-prompt"));
    };
    $("ek-copy-img").onclick = async () => {
      if (!activeCard || !CURRENT) return;
      try {
        const res = await fetch(`/files/${encodeURIComponent(CURRENT)}/${activeCard.sticker_url}`);
        const blob = await res.blob();
        if (navigator.clipboard && window.ClipboardItem) {
          await navigator.clipboard.write([new ClipboardItem({ [blob.type || "image/png"]: blob })]);
          toast(T("已复制当前静态人偶图片，可直接粘贴给 AI。", "Sprite image copied! Paste directly into your AI."));
        } else {
          toast(T("当前浏览器不支持直接复制图片，请点击下载参考包。", "Direct image copy not supported here — download the pack instead."));
        }
      } catch {
        toast(T("复制图片失败，请点击下载参考包。", "Could not copy image — download the pack instead."), true);
      }
    };

    const wireUpload = (dzId, inputId, kind) => {
      const dz = $(dzId), inp = $(inputId);
      dz.onclick = () => inp.click();
      dz.addEventListener("dragover", e => { e.preventDefault(); dz.classList.add("dragover"); });
      dz.addEventListener("dragleave", () => dz.classList.remove("dragover"));
      dz.addEventListener("drop", e => {
        e.preventDefault(); dz.classList.remove("dragover");
        if (e.dataTransfer?.files?.[0]) uploadKeyframe(e.dataTransfer.files[0], kind);
      });
      inp.onchange = () => { if (inp.files?.[0]) uploadKeyframe(inp.files[0], kind); inp.value = ""; };
    };
    wireUpload("ek-dz-closed", "ek-file-closed", "closed");
    wireUpload("ek-dz-half", "ek-file-half", "half");

    $("ek-rm-closed").onclick = () => removeKeyframe("closed");
    $("ek-rm-half").onclick = () => removeKeyframe("half");
  }

  function refreshStaticLabels() {
    $("ek-title").textContent = T("✨ 让眨眼更自然（AI 辅助闭眼关键图）", "✨ Make Blinking More Natural (AI Eye Keyframes)");
    $("ek-sub").textContent = T("把静态人偶与局部编辑提示词发给任意 AI，导入后工作台会严格校验并仅融合眼睛局部变化。", "Send your sprite + precision local-edit prompt to any AI. Only verified local eye changes are blended back.");
    $("ek-lbl-state").textContent = T("姿势：", "Pose: ");
    $("ek-lbl-tpl").textContent = T("目标表情：", "Expression: ");
    const tpl = $("ek-tpl-sel");
    tpl.options[0].text = T("自然闭眼", "Natural Closed");
    tpl.options[1].text = T("开心闭眼 (^ ^)", "Happy Closed (^ ^)");
    tpl.options[2].text = T("单眼眨眼", "Single Wink");
    tpl.options[3].text = T("半闭眼 (50%)", "Half-Closed (50%)");
    $("ek-copy-prompt").textContent = T("复制绘图提示词", "Copy Prompt");
    $("ek-copy-img").textContent = T("复制当前人偶", "Copy Sprite");
    $("ek-dl-pack").textContent = T("下载单态遮罩包", "Download Mask Pack");
    $("ek-dl-batch").textContent = T("批量导出全套", "Batch Export All");
    $("ek-prompt-summary").textContent = T("查看完整局部编辑提示词", "View full local-edit prompt");
    $("ek-closed-title").textContent = T("闭眼图（推荐）", "Closed-Eye Image (Recommended)");
    $("ek-dz-closed-lbl").textContent = T("⬆️ 上传 / 拖入闭眼图", "⬆️ Upload / Drop Closed-Eye PNG");
    $("ek-dz-closed-sub").textContent = T("自动对齐轮廓，保护原图刘海与身体", "Auto-aligned, preserves bangs & body");
    $("ek-rm-closed").textContent = T("移除闭眼图", "Remove Closed Image");
    $("ek-half-title").textContent = T("半闭眼图（可选进阶）", "Half-Closed Image (Optional)");
    $("ek-dz-half-lbl").textContent = T("⬆️ 上传 / 拖入半闭眼图", "⬆️ Upload / Drop Half-Closed PNG");
    $("ek-dz-half-sub").textContent = T("与睁眼+闭眼构成三关键帧丝滑过渡", "Creates 3-keyframe silky blink transition");
    $("ek-rm-half").textContent = T("移除半闭眼图", "Remove Half Image");
    $("ek-before-cap").textContent = T("原画（睁眼）", "Original (Open)");
    $("ek-after-cap").textContent = T("局部融合后（刘海/身体未改）", "Local Eye Fusion (Bangs/Body Untouched)");
  }

  async function loadCard() {
    if (!CURRENT) return;
    const tpl = $("ek-tpl-sel").value || "closed";
    const enc = encodeURIComponent(CURRENT);
    const lang = zh() ? "zh" : "en";
    $("ek-dl-pack").href = `/api/projects/${enc}/eye-keyframes/pack.zip?states=${encodeURIComponent(activeState)}&template=${encodeURIComponent(tpl)}&lang=${lang}`;
    $("ek-dl-batch").href = `/api/projects/${enc}/eye-keyframes/pack.zip?template=${encodeURIComponent(tpl)}&lang=${lang}`;
    try {
      activeCard = await api(`/api/projects/${enc}/eye-keyframes?state=${encodeURIComponent(activeState)}&template=${encodeURIComponent(tpl)}`);
      $("ek-prompt-pre").textContent = T(activeCard.prompt_zh, activeCard.prompt_en);
      $("ek-closed-pill").textContent = activeCard.closed_exists ? T("已导入", "Imported") : T("未导入", "None");
      $("ek-closed-pill").className = "pill " + (activeCard.closed_exists ? "ok" : "");
      $("ek-rm-closed").classList.toggle("hidden", !activeCard.closed_exists);
      $("ek-half-pill").textContent = activeCard.half_exists ? T("已导入", "Imported") : T("未导入", "None");
      $("ek-half-pill").className = "pill " + (activeCard.half_exists ? "ok" : "");
      $("ek-rm-half").classList.toggle("hidden", !activeCard.half_exists);
    } catch (e) {
      toast(e.message, true);
    }
  }

  async function uploadKeyframe(file, kind) {
    if (!CURRENT || !file) return;
    const fb = $("ek-feedback");
    fb.className = "ek-status-box";
    fb.textContent = T("正在对齐轮廓并校验非眼部区域保护…", "Aligning silhouette & checking hair/body preservation…");
    fb.classList.remove("hidden");
    $("ek-compare").classList.add("hidden");
    try {
      const b64 = await fileToB64(file);
      const res = await api(`/api/projects/${encodeURIComponent(CURRENT)}/eye-keyframes/import`, "POST", {
        state: activeState,
        kind,
        filename: file.name || "eye_kf.png",
        image_b64: b64,
      });
      fb.className = "ek-status-box " + (res.valid ? "ok" : "err");
      fb.textContent = T(res.message_zh, res.message_en);
      if (res.valid && res.before_b64 && res.after_b64) {
        $("ek-before-img").src = "data:image/png;base64," + res.before_b64;
        $("ek-after-img").src = "data:image/png;base64," + res.after_b64;
        $("ek-compare").classList.remove("hidden");
        await loadCard();
        if (typeof loadEyeSummary === "function") await loadEyeSummary();
        if (typeof showMotionState === "function") showMotionState();
      }
    } catch (e) {
      fb.className = "ek-status-box err";
      fb.textContent = e.message;
    }
  }

  async function removeKeyframe(kind) {
    if (!CURRENT) return;
    try {
      await api(`/api/projects/${encodeURIComponent(CURRENT)}/eye-keyframes/delete`, "POST", { state: activeState, kind });
      $("ek-compare").classList.add("hidden");
      $("ek-feedback").classList.add("hidden");
      await loadCard();
      if (typeof loadEyeSummary === "function") await loadEyeSummary();
      if (typeof showMotionState === "function") showMotionState();
      toast(T("已移除眼部关键图", "Eye keyframe removed."));
    } catch (e) { toast(e.message, true); }
  }

  function openModal(stateKey) {
    if (!CURRENT || !STATUS?.manifest?.states) return;
    ensureDialog();
    refreshStaticLabels();
    activeState = stateKey || $("motion-state")?.value || "Normal";
    const sel = $("ek-state-sel");
    sel.replaceChildren(...STATUS.manifest.states.map(st =>
      new Option(`#${String(st.id).padStart(2, "0")} ${CS_I18N.stateLabel(st)}`, st.key)
    ));
    sel.value = activeState;
    $("ek-feedback").classList.add("hidden");
    $("ek-compare").classList.add("hidden");
    loadCard();
    $("eye-keyframe-dialog").showModal();
  }

  function toggleFaceZoom() {
    faceZoomOn = !faceZoomOn;
    const vp = $("motion-viewport");
    const btn = $("motion-face-zoom");
    if (vp) vp.classList.toggle("face-zoom", faceZoomOn);
    if (btn) {
      btn.setAttribute("aria-pressed", String(faceZoomOn));
      btn.textContent = faceZoomOn ? T("还原全景", "Reset Zoom") : T("放大脸部", "Zoom Face");
    }
  }

  function updateFriendlyBanner(stateKey) {
    const zBtn = $("motion-face-zoom");
    if (zBtn) {
      zBtn.setAttribute("aria-pressed", String(faceZoomOn));
      zBtn.textContent = faceZoomOn ? T("还原全景", "Reset Zoom") : T("放大脸部", "Zoom Face");
    }
    const box = $("eye-friendly-banner");
    if (!box || !EYE_SUMMARY || !Array.isArray(EYE_SUMMARY.states)) return;
    const item = EYE_SUMMARY.states.find(s => s.key === stateKey);
    if (!item || !item.sticker_exists) { box.classList.add("hidden"); return; }

    // Plain language ONLY — never display raw confidence scores, coordinates, or internal engine names!
    if (item.degraded || (!item.will_blink && item.blink_enabled) || item.open_state === "closed" || item.open_state === "wink_left" || item.open_state === "wink_right") {
      const msg = T(item.message_zh || "这张图的眼睛不太容易识别，已保留原表情。", item.message_en || "Eyes are hard to detect here — keeping original expression.");
      box.className = "es-banner";
      box.innerHTML = `
        <span>${escapeHtml(msg)}</span>
        <div class="es-banner-actions">
          <button type="button" class="btn btn-sm" id="es-act-manual">${T("手动调整", "Adjust Manually")}</button>
          <button type="button" class="btn btn-sm btn-primary" id="es-act-upload">${T("上传闭眼图", "Upload Closed-Eye")}</button>
          <button type="button" class="btn btn-sm" id="es-act-keep">${T("保持原表情", "Keep Original")}</button>
        </div>
      `;
      box.classList.remove("hidden");
      $("es-act-manual").onclick = () => {
        const det = $("motion");
        if (det) det.open = true;
        if (typeof selectEyeState === "function") selectEyeState(stateKey);
        $("eye-annotator-card")?.scrollIntoView({ behavior: "smooth", block: "center" });
      };
      $("es-act-upload").onclick = () => openModal(stateKey);
      $("es-act-keep").onclick = () => {
        const sel = $("motion-eyes");
        if (sel) { sel.value = "off"; if (typeof editMotion === "function") editMotion(); }
      };
    } else if (item.blink_sprite_usable) {
      box.className = "es-banner ok";
      box.innerHTML = `<span>✨ ${T("已启用专属 AI 闭眼关键图，眨眼效果自然保留原画风格。", "Using dedicated AI closed-eye keyframe for natural blinking.")}</span>
        <button type="button" class="btn btn-sm" id="es-act-manage">${T("管理闭眼图", "Manage Keyframe")}</button>`;
      box.classList.remove("hidden");
      $("es-act-manage").onclick = () => openModal(stateKey);
    } else {
      box.classList.add("hidden");
    }
  }

  // Upgrade #eye-canvas with smooth drag-to-reposition eye centers!
  function wireInteractiveEyeCanvas() {
    const cvs = $("eye-canvas");
    if (!cvs || cvs.dataset.rc15DragWired) return;
    cvs.dataset.rc15DragWired = "1";

    const to256 = ev => {
      const r = cvs.getBoundingClientRect();
      return [
        Math.max(4, Math.min(252, Math.round((ev.clientX - r.left) * 256 / r.width))),
        Math.max(4, Math.min(252, Math.round((ev.clientY - r.top) * 256 / r.height))),
      ];
    };

    cvs.addEventListener("pointerdown", ev => {
      if (!CURRENT) return;
      const [x, y] = to256(ev);
      // Seed override from auto eyes if user starts dragging an existing detected eye!
      if ((!EYE_OVERRIDE || EYE_OVERRIDE.length < 2) && EYE_AUTO && EYE_AUTO.length >= 2) {
        EYE_OVERRIDE = EYE_AUTO.map(e => [...e]);
      }
      dragEyeIdx = -1;
      for (let i = 0; i < (EYE_OVERRIDE || []).length; i++) {
        const e = EYE_OVERRIDE[i];
        if (!e) continue;
        if (Math.hypot(x - e[0], y - e[1]) <= Math.max(16, (e[2] || 10) + 6)) {
          dragEyeIdx = i;
          cvs.setPointerCapture(ev.pointerId);
          break;
        }
      }
    });

    cvs.addEventListener("pointermove", ev => {
      if (dragEyeIdx < 0 || !EYE_OVERRIDE[dragEyeIdx]) return;
      const [x, y] = to256(ev);
      const r = Number($("eye-radius")?.value) || EYE_OVERRIDE[dragEyeIdx][2] || 10;
      EYE_OVERRIDE[dragEyeIdx] = [x, y, r, Math.max(4, Math.round(r * 0.88))];
      if (typeof redrawEyeCanvas === "function") redrawEyeCanvas();
    });

    const endDrag = () => { dragEyeIdx = -1; };
    cvs.addEventListener("pointerup", endDrag);
    cvs.addEventListener("pointercancel", endDrag);
  }

  // RC16 Task G: "Make Motion Richer" (让动作更丰富) External AI Motion Keyframe Dialog
  let motionWired = false;
  let activeMotionCard = null;

  function ensureMotionDialog() {
    if (motionWired && $("motion-keyframe-dialog")) return;
    motionWired = true;
    const dlg = document.createElement("dialog");
    dlg.id = "motion-keyframe-dialog";
    dlg.setAttribute("aria-labelledby", "mk-title");
    dlg.innerHTML = `
      <div class="ek-wrap">
        <div class="ek-head">
          <div>
            <h3 id="mk-title"></h3>
            <span class="muted" id="mk-sub" style="font-size:12px;"></span>
          </div>
          <button type="button" class="btn btn-sm" id="mk-close">✕</button>
        </div>
        <div class="ek-body">
          <div class="row" style="justify-content:space-between;flex-wrap:wrap;gap:6px;">
            <div class="row" style="gap:8px;">
              <label style="font-size:12.5px;"><span id="mk-lbl-state"></span>
                <select id="mk-state-sel"></select>
              </label>
              <label style="font-size:12.5px;"><span id="mk-lbl-type"></span>
                <select id="mk-type-sel"></select>
              </label>
            </div>
            <div class="row" style="gap:6px;">
              <button type="button" class="btn btn-sm btn-primary" id="mk-copy-prompt"></button>
              <a class="btn btn-sm" id="mk-dl-pack" download></a>
            </div>
          </div>
          <details open>
            <summary id="mk-prompt-summary" style="cursor:pointer;font-size:12.5px;font-weight:700;color:var(--muted);"></summary>
            <pre class="prompt-box" id="mk-prompt-pre" style="max-height:160px;"></pre>
          </details>
          <div class="tool-box" style="margin:0;">
            <div class="dropzone" id="mk-dz">
              <strong id="mk-dz-lbl"></strong>
              <span class="muted" id="mk-dz-sub" style="font-size:11.5px;"></span>
            </div>
            <input type="file" id="mk-file" accept="image/*" class="hidden" />
            <div class="row" style="margin-top:8px;justify-content:space-between;">
              <span class="pill" id="mk-status-pill"></span>
              <button type="button" class="btn btn-sm btn-danger hidden" id="mk-rm"></button>
            </div>
          </div>
          <div id="mk-feedback" class="hidden"></div>
          <div id="mk-compare" class="ek-compare hidden">
            <figure><img id="mk-before-img" alt="" /><figcaption id="mk-before-cap"></figcaption></figure>
            <span style="font-size:20px;font-weight:800;color:var(--accent);">→</span>
            <figure><img id="mk-after-img" alt="" /><figcaption id="mk-after-cap"></figcaption></figure>
          </div>
        </div>
      </div>
    `;
    document.body.appendChild(dlg);
    $("mk-close").onclick = () => dlg.close();
    $("mk-state-sel").onchange = () => { activeState = $("mk-state-sel").value; loadMotionCard(); };
    $("mk-type-sel").onchange = () => loadMotionCard();
    $("mk-copy-prompt").onclick = () => {
      if (!activeMotionCard) return;
      copyTextSafe(activeMotionCard.prompt || T(activeMotionCard.prompt_zh, activeMotionCard.prompt_en), $("mk-copy-prompt"));
    };
    const dz = $("mk-dz"), inp = $("mk-file");
    dz.onclick = () => inp.click();
    dz.addEventListener("dragover", e => { e.preventDefault(); dz.classList.add("dragover"); });
    dz.addEventListener("dragleave", () => dz.classList.remove("dragover"));
    dz.addEventListener("drop", async e => {
      e.preventDefault(); dz.classList.remove("dragover");
      const f = e.dataTransfer?.files?.[0];
      if (f) await uploadMotionKeyframe(f);
    });
    inp.onchange = async () => { const f = inp.files?.[0]; inp.value = ""; if (f) await uploadMotionKeyframe(f); };
    $("mk-rm").onclick = async () => {
      if (!CURRENT) return;
      const kt = $("mk-type-sel").value;
      await api(`/api/projects/${encodeURIComponent(CURRENT)}/motion-keyframes/delete`, {
        method: "POST", body: JSON.stringify({ state: activeState, kf_type: kt }),
      });
      toast(T("已恢复原动作效果。", "Restored original motion."));
      await loadMotionCard();
    };
  }

  async function loadMotionCard() {
    if (!CURRENT) return;
    const kt = $("mk-type-sel").value || "pose_peak";
    const lang = zh() ? "zh" : "en";
    activeMotionCard = await api(`/api/projects/${encodeURIComponent(CURRENT)}/motion-keyframes?state=${encodeURIComponent(activeState)}&type=${encodeURIComponent(kt)}&lang=${lang}`);
    $("mk-title").textContent = T("✨ 让动作更丰富（AI 辅助动作关键图）", "✨ Make Motion Richer (AI Motion Keyframes)");
    $("mk-sub").textContent = T("用您常用的 AI 生成准备/高潮/手部或道具关键图，工作台自动校验比例并流畅插值。", "Generate prep/peak/hand/prop keyframes with your favorite AI; the studio validates alignment and blends smoothly.");
    $("mk-lbl-state").textContent = T("状态：", "State:");
    $("mk-lbl-type").textContent = T("关键图类型：", "Keyframe:");
    $("mk-copy-prompt").textContent = T("📋 复制提示词", "📋 Copy Prompt");
    $("mk-dl-pack").textContent = T("📦 下载参考图与遮罩包", "📦 Download Reference & Mask Pack");
    $("mk-dl-pack").href = `/api/projects/${encodeURIComponent(CURRENT)}/motion-keyframes/pack.zip?state=${encodeURIComponent(activeState)}&type=${encodeURIComponent(kt)}&lang=${lang}`;
    $("mk-prompt-summary").textContent = T("展开查看精准动作编辑提示词", "Show precision motion-edit prompt");
    $("mk-prompt-pre").textContent = activeMotionCard.prompt || T(activeMotionCard.prompt_zh, activeMotionCard.prompt_en);
    $("mk-dz-lbl").textContent = T("拖拽或点击导入 AI 生成的透明 PNG 动作图", "Drop or click to import transparent PNG motion keyframe");
    $("mk-dz-sub").textContent = T("自动检查透明背景、人物比例、脸部一致性与轮廓对齐", "Auto-checks transparency, scale, face consistency & alignment");
    const exists = (activeMotionCard.existing_types || []).includes(kt);
    $("mk-status-pill").textContent = exists ? T("已导入该关键图", "Imported") : T("尚未导入", "Not imported");
    $("mk-rm").textContent = T("删除并恢复原效果", "Remove & Restore Original");
    $("mk-rm").classList.toggle("hidden", !exists);
    $("mk-feedback").classList.add("hidden");
    $("mk-compare").classList.add("hidden");
  }

  async function uploadMotionKeyframe(file) {
    if (!CURRENT) return;
    const kt = $("mk-type-sel").value || "pose_peak";
    const b64 = await fileToB64(file);
    const res = await api(`/api/projects/${encodeURIComponent(CURRENT)}/motion-keyframes/import`, {
      method: "POST", body: JSON.stringify({ state: activeState, kf_type: kt, filename: file.name, image_b64: b64 }),
    });
    const fb = $("mk-feedback");
    fb.classList.remove("hidden");
    if (res.valid) {
      fb.className = "es-banner ok";
      fb.textContent = T(res.message_zh, res.message_en);
      if (res.before_b64 && res.after_b64) {
        $("mk-before-img").src = "data:image/png;base64," + res.before_b64;
        $("mk-after-img").src = "data:image/png;base64," + res.after_b64;
        $("mk-before-cap").textContent = T("原静态人偶", "Original");
        $("mk-after-cap").textContent = T("校验融合后", "Verified Keyframe");
        $("mk-compare").classList.remove("hidden");
      }
      await loadMotionCard();
    } else {
      fb.className = "es-banner";
      const rw = T(res.rework_prompt_zh || "", res.rework_prompt_en || "");
      fb.innerHTML = `<div><strong>${escapeHtml(T(res.message_zh, res.message_en))}</strong>` +
        (rw ? `<div class="muted" style="margin-top:4px;">${T("返修建议：", "Rework tip: ")}${escapeHtml(rw)}</div>` : "") + `</div>`;
    }
  }

  async function openMotionModal(stateKey) {
    if (!CURRENT) return;
    ensureMotionDialog();
    activeState = stateKey || activeState || "Normal";
    const stSel = $("mk-state-sel");
    const states = STATUS?.manifest?.states || [];
    stSel.replaceChildren(...states.map(s => new Option(`#${String(s.id).padStart(2, "0")} ${T(s.cn, s.en)}`, s.key)));
    stSel.value = activeState;
    const tSel = $("mk-type-sel");
    if (!tSel.options.length) {
      const types = [
        ["pose_peak", T("动作最大幅度姿势（高潮帧）", "Peak Action Pose")],
        ["pose_prep", T("准备姿势（蓄力帧）", "Anticipation Pose")],
        ["pose_recover", T("恢复与收尾姿势（回弹帧）", "Recovery / Settle Pose")],
        ["hand_action", T("手部动作变化图", "Hand & Arm Action")],
        ["prop_action", T("道具变化图", "Prop Action Variant")],
        ["expr_special", T("特殊表情图", "Special Expression")],
      ];
      tSel.replaceChildren(...types.map(([id, lbl]) => new Option(lbl, id)));
    }
    await loadMotionCard();
    $("motion-keyframe-dialog").showModal();
  }

  return { openModal, openMotionModal, toggleFaceZoom, updateFriendlyBanner, wireInteractiveEyeCanvas };
})();
