/* UI state only. The service validates each approval and download. */
const byId = id => document.getElementById(id);
const L = (zh, en) => CS_I18N.isZh() ? zh : en;

function showMascot(button) {
  const key = button.dataset.mascot;
  byId("examples").dataset.theme = key;
  byId("character").src = "/static/" + key + ".gif";
  for (const option of byId("demo-mascot-sel").children) {
    option.setAttribute("aria-pressed", String(option === button));
  }
}

function chooseMethod() {
  const quick = byId("method").value === "quick";
  byId("btn-init-project").hidden = quick;
  byId("project-settings").querySelector("summary").textContent = quick ? CS_I18N.t("project-settings") : CS_I18N.t("custom");
  byId("btn-quick-form").hidden = !quick;
  byId("manual-only").hidden = quick;
  byId("new-notes").hidden = quick;
  byId("method-tip").hidden = quick;
  byId("quick-tip").hidden = !quick;
}

function prepareSource(file) {
  byId("creation").hidden = false;
  byId("start").classList.add("creating");
  byId("dz-source").classList.add("selected");
  byId("dz-source-label").textContent = file.name || L("剪贴板图片", "Pasted picture");
  const field = byId("new-name");
  if (!field.value || field.value === field.dataset.auto) {
    const base = (file.name || "").replace(/\.[^.]*$/, "").replace(/[^\p{L}\p{N}_-]+/gu, "_").slice(0, 40) || "cursor";
    const taken = new Set((META?.projects || []).map(p => p.project_name.toLowerCase()));
    let name = base;
    for (let i = 2; taken.has(name.toLowerCase()); i++) name = base + "_" + i;
    field.value = field.dataset.auto = name;
  }
  byId("new-overwrite").checked = false;
  chooseMethod();
}

function confirmWorkSwitch() {
  return !(motionEdits.size || byId("plan-editor").dataset.dirty) ||
    confirm(L("离开会丢弃未保存的方案或动作调整。继续吗？","Leave and discard unsaved design or motion edits?"));
}

function goHome() {
  if (ACTIVE_JOB_ID || IN_FLIGHT.size) return toast(L("请先等待当前任务完成", "Wait for the current task to finish."));
  if (!confirmWorkSwitch()) return;
  motionEdits.clear();
  location.reload();
}

async function openWork(select) {
  if (ACTIVE_JOB_ID || IN_FLIGHT.size) {
    select.value = CURRENT || "";
    return toast(L("请先等待当前任务完成", "Wait for the current task to finish."));
  }
  if (!select.value) return goHome();
  if (select.value === CURRENT) return true;
  if (!confirmWorkSwitch()) {
    select.value = CURRENT;
    return;
  }
  // Fetch before clearing the current editor so a missing folder leaves its drafts intact.
  const name = select.value;
  const selector = byId("project-select");
  const workspace = byId("workspace");
  const start = byId("start");
  IN_FLIGHT.add("switch");
  selector.disabled = workspace.inert = start.inert = true;
  try {
    const status = await api(`/api/projects/${encodeURIComponent(name)}`);
    await selectProject(name, {status});
    return true;
  } catch {
    selector.value = CURRENT || "";
    toast(L("打开作品失败，请刷新作品列表。","Unable to open this project. Refresh the list."), true);
    return false;
  } finally {
    workspace.inert = start.inert = false;
    selector.disabled = !META.projects.length || (!!CURRENT && META.projects.length === 1);
    IN_FLIGHT.delete("switch");
  }
}

function syncLanguage() {
  chooseMethod();
  byId("project-select").setAttribute("aria-label", L("打开作品","Open a project"));
  byId("demo-mascot-sel").setAttribute("aria-label", L("选择示例角色","Choose a character"));
  for (const option of byId("demo-mascot-sel").children) option.title = option.textContent.trim();
  if (SOURCE_FILE_OBJ) byId("dz-source-label").textContent = SOURCE_FILE_OBJ.name || L("剪贴板图片", "Pasted picture");
}

function syncStudio() {
  const vg = STATUS.valid_gates;
  const m = STATUS.manifest;
  byId("open-layout").hidden = !vg.pilot_approved || STATUS.counts.static_stickers < 17;
  byId("gallery-export").hidden = !vg.static_approved;
  byId("gallery-hint").textContent = vg.animated_approved
    ? L("包含已确认的动画。解压后打开 index.html。","Includes approved animation. Extract and open index.html.")
    : L("包含已确认的静态图。解压后打开 index.html。","Includes approved stills. Extract and open index.html.");
  syncArtworkPath();
  const quick = !needsArtwork();
  const allowed = [true, vg.planned, vg.pilot_approved, vg.static_approved, vg.static_approved];
  allowed.forEach((ok, i) => {
    byId("tab-" + i).disabled = !ok;
    byId("tab-" + i).classList.toggle("done", i < 3 ? !!allowed[i + 1] : i === 3 && !!vg.animated_approved);
  });
  byId("cur-proj-name").textContent = m.display_title || m.project_name;
  byId("pilot-tools").open = readyForDrawing() || (!quick && !STATUS.assets.pilot_preview_exists);
  byId("static-tools").open = !quick && (!STATUS.assets.static_grid_exists || !!STATUS.stale_artifacts.static || awaitingSheets());
  byId("btn-build-static").hidden = !byId("btn-gate3").disabled || vg.static_approved || (quick && m.stage === "pilot_approved" && STATUS.counts.static_stickers < 17);
  byId("btn-animate-inc").hidden = !byId("btn-gate4").disabled || vg.animated_approved;
  byId("pkg-mode").querySelector('[value="animated"]').disabled = !vg.animated_approved;
  byId("gate2-hint").textContent = vg.pilot_approved ? L("试做已确认", "Pilot approved") : "";
  byId("gate3-hint").textContent = vg.static_approved ? L("静态版已确认", "Static version approved")
    : (STATUS.counts.static_stickers >= 17 && byId("btn-gate3").disabled
      ? L("素材已保留，请先更新静态预览。", "Artwork retained. Refresh the static preview first.") : "");
  byId("gate4-hint").textContent = vg.animated_approved
    ? L("动画已确认","Animation approved")
    : byId("btn-gate4").disabled ? L("生成最新预览后再确认", "Build a fresh preview before approval.") : "";
}

// A prompt choice belongs to this project in this tab. It never edits approved artwork.
let poseChoices = {};
let cardRequest = 0;

function poseStorageKey() {
  return "cs.poses.1:" + JSON.stringify([CURRENT, STATUS.manifest.created_at]);
}

function readPoseChoices() {
  for (const store of [localStorage, sessionStorage]) {
    try {
      const saved = JSON.parse(store.getItem(poseStorageKey()) || "null");
      if (saved && typeof saved === "object" && !Array.isArray(saved)) return saved;
    } catch {}
  }
  return {};
}

function savePoseChoices() {
  const payload = JSON.stringify(poseChoices);
  try { localStorage.setItem(poseStorageKey(), payload); } catch {}
  try { sessionStorage.setItem(poseStorageKey(), payload); } catch {}
}

function poseQuery() {
  return Object.keys(poseChoices).length ? "poses=" + encodeURIComponent(JSON.stringify(poseChoices)) : "";
}

async function changePose(key, value) {
  const previous = poseChoices;
  const draft = {...previous};
  if (value === "") delete draft[key];
  else draft[key] = Number(value);
  poseChoices = draft;
  savePoseChoices();
  try {
    await loadTaskCards();
    syncArtworkPath();
  } catch (error) {
    if (poseChoices !== draft) return;
    poseChoices = previous;
    savePoseChoices();
    renderPoseChoices();
    toast(error.message, true);
  }
}

function renderPoseChoices() {
  if (!CARDS?.pose_options || !STATUS) return;
  const states = STATUS.manifest.states;
  const active = document.activeElement?.id;
  function draw(slot, items, paired = false) {
    const box = byId("poses-" + slot);
    const nodes = items.map((st, i) => {
      const label = document.createElement("label");
      const title = document.createElement("span");
      const select = document.createElement("select");
      const detail = document.createElement("small");
      const menu = CARDS.pose_options[st.key];
      const position = paired ? (i ? L("右图","Right") : L("左图","Left")) : String(st.id).padStart(2,"0");
      title.textContent = position + " · " + CS_I18N.stateLabel(st);
      select.id = "pose-" + slot + "-" + st.key;
      select.setAttribute("aria-label", title.textContent);
      for (const option of menu) select.add(new Option(L(option.label_zh, option.label_en), option.value));
      if (STATUS.manifest.character_analysis?.state_pose_overrides?.[st.key]) {
        select.options[0].text = L("已导入的动作", "Imported pose");
      }
      select.value = String(poseChoices[st.key] ?? "");
      const selected = menu[select.selectedIndex] || menu[0];
      detail.textContent = L(selected.zh, selected.en);
      select.onchange = () => changePose(st.key, select.value);
      label.append(title, select);
      if (paired) label.append(detail);
      else select.title = detail.textContent;
      return label;
    });
    box.replaceChildren(...nodes);
  }
  const pilot = states.filter(st => ["Normal","Busy"].includes(st.key));
  draw("analysis", pilot, true);
  draw("others", states.filter(st => !pilot.includes(st)));
  draw("pilot", pilot, true);
  const spec = sheetSpec(byId("sheet-key-sel").value);
  draw("sheet", states.filter(state => spec.ids.includes(state.id)));
  if (active?.startsWith("pose-")) byId(active)?.focus({preventScroll:true});
}

function setCardsLoading(busy) {
  for (const el of document.querySelectorAll('[id^="btn-copy-"], #btn-hdr-taskpack, .pose-grid select')) {
    if (el.tagName === "A") el.inert = busy;
    else el.disabled = busy;
  }
}

// A text plan can guide a drawing tool. Local variations only use the original image.
function needsArtwork() {
  return !STATUS.manifest.quick_options?.mode || STATUS.has_character_analysis ||
    Object.keys(poseChoices).length > 0 || STATUS.qa_reports?.pilot?.artwork_source === "import";
}

// Quick projects may already have 17 files before a single drawing is imported.
// Do not treat file counts as progress on the new artwork.
function hasManualSprites() {
  return STATUS.manifest.history.some(e => ["import_existing_17_sprites", "replace_state"].includes(e.action));
}

function readyForDrawing() {
  const m = STATUS.manifest;
  return !!m.quick_options?.mode && needsArtwork() && STATUS.valid_gates.planned &&
    !STATUS.valid_gates.static_approved && STATUS.qa_reports?.pilot?.artwork_source !== "import" &&
    !STATUS.raw_sheets_imported.length && !hasManualSprites() &&
    ["planned", "pilot_ready", "pilot_approved", "static_ready"].includes(m.stage);
}

function sheetSpec(key) {
  const extra = (CARDS?.remaining_sheets?.[key] || CARDS?.sheets?.[key])?.extra;
  if (extra?.ids) return extra;
  // Older servers only provide the three original cards.
  const start = 6 * SHEET_GROUPS.classic.indexOf(key);
  return {cols:3, rows:2, ids:start < 0 ? [] : STATUS.manifest.states.slice(start,start+6).map(st=>st.id)};
}

function missingSheetKeys() {
  return SHEET_GROUPS[byId("sheet-layout").value].filter(key => !STATUS.raw_sheets_imported.includes(key));
}

function refreshSheetMenu(reset = false) {
  materialLabels();
  const layout = byId("sheet-layout");
  const menu = byId("sheet-key-sel");
  if (CARDS && !CARDS.remaining_sheets) layout.value = "classic";
  layout.disabled = !CARDS?.remaining_sheets;
  const keys = SHEET_GROUPS[layout.value];
  const selected = !reset && keys.includes(menu.value) ? menu.value : missingSheetKeys()[0] || keys[0];
  const names = {
    sheet1:"01–06", sheet2:"07–12", sheet3:L("13–17 + 眨眼","13–17 + blink"),
    rest15:"5×3", rest9:L("第一张 · 9 个","First · 9 poses"), rest6:L("第二张 · 6 个","Second · 6 poses")
  };
  menu.replaceChildren(...keys.map(key => new Option((STATUS.raw_sheets_imported.includes(key) ? "✓ " : "") + (names[key] || sheetSpec(key).ids.map(n => String(n).padStart(2,"0")).join(" · ")), key)));
  menu.value = selected;
  menu.hidden = keys.length === 1;
  menu.setAttribute("aria-label", L("选择拼图","Select sheet"));
}

function changeSheetLayout() {
  refreshSheetMenu(true);
  renderSelectedSheetCard();
  byId("reuse-unfilled").querySelector("input").checked = false;
  renderQABox("static-qa-box", null);
  syncArtworkPath();
}

function awaitingSheets() {
  const count = STATUS.raw_sheets_imported.length;
  return STATUS.valid_gates.pilot_approved && !STATUS.valid_gates.static_approved &&
    !hasManualSprites() && missingSheetKeys().length > 0 &&
    (STATUS.qa_reports?.pilot?.artwork_source === "import" || !STATUS.manifest.quick_options?.mode || count > 0) &&
    (STATUS.manifest.stage === "pilot_approved" || !!STATUS.stale_artifacts.static || !STATUS.assets.static_grid_exists);
}

function syncArtworkPath() {
  const m = STATUS.manifest;
  const draw = needsArtwork();
  const quick = !!m.quick_options?.mode;
  const hasSheets = STATUS.raw_sheets_imported.length > 0;
  const direct = hasManualSprites();
  const importedPilot = STATUS.qa_reports?.pilot?.artwork_source === "import";
  const baseHint = L("单图快做会沿用同一个姿势，只改变角度和小图标。带场景的图片可能保留背景，建议用透明底角色图。",
    "Quick mode reuses one pose with different angles and badges. Scenery may remain. Use a cutout with a transparent background.");
  byId("plan-route").textContent = draw
    ? L("确认后，复制试做提示词和参考图，交给你常用的绘图 AI 画出两个动作。", "After approval, send the pilot prompt and reference to your image AI to draw two poses.")
    : baseHint;
  byId("plan-route").hidden = m.stage !== "init";
  byId("btn-gate1").textContent = draw ? L("确认设计，去画动作", "Approve and prepare artwork") : L("确认，用原图试做", "Approve and reuse original");
  byId("pilot-bottom-gate").querySelector("button").textContent = draw
    ? L("确认试做，去导入动作图", "Approve and import poses")
    : L("确认，用原图制作全套", "Approve and reuse original");
  const waiting = readyForDrawing();
  const oldPilot = waiting && STATUS.assets.pilot_preview_exists;
  const oldGrid = waiting && STATUS.assets.static_grid_exists && !STATUS.stale_artifacts.static;
  const pending = awaitingSheets();
  const partial = pending && STATUS.counts.static_stickers >= 17 && (hasSheets || quick);
  const total = SHEET_GROUPS[byId("sheet-layout").value].length;
  const count = total - missingSheetKeys().length;
  byId("drawing-needed").hidden = !waiting;
  byId("drawing-status").textContent = L("动作已设计好，还需要一张试做图", "Your poses are planned. Add a pilot image.");
  byId("drawing-next").textContent = oldPilot
    ? L("之前的预览沿用了原图。要让人物换动作，请导入同一角色左右各一个动作的横图。", "The previous preview reused the original pose. Import a new two-pose image to change it.")
    : L("工作台会帮你处理画好的图片，文字说明不会自动变成画。", "The workbench processes artwork you supply. Text alone does not create images.");
  byId("pilot-route").hidden = waiting || !quick || importedPilot || !STATUS.assets.pilot_preview_exists;
  byId("pilot-route").textContent = baseHint;
  byId("show-old-pilot").hidden = !oldPilot;
  byId("pilot-review").hidden = oldPilot && !byId("show-old-pilot").querySelector("input").checked;
  byId("static-route").hidden = !quick || direct || hasSheets || importedPilot || !STATUS.assets.static_grid_exists || !!STATUS.stale_artifacts.static;
  byId("static-route-text").textContent = oldGrid
    ? L("还没有导入动作图。可以先画两个动作试试，或直接导入全套图片。", "No pose artwork imported. Try two poses first or import the full set.")
    : baseHint;
  byId("sheet-progress").hidden = !pending;
  const switching = hasSheets && !count;
  byId("sheet-progress").textContent = switching
    ? L("已保留现有拼图。导入新方案的图片后，才会替换对应动作。", "Existing poses stay in place until you import a new sheet.")
    : L("已导入 " + count + " / " + total + " 张拼图。", count + " of " + total + " sheets imported.");
  byId("show-old-static").hidden = !oldGrid;
  byId("reuse-unfilled").hidden = !partial;
  const reviewHidden = (oldGrid && !byId("show-old-static").querySelector("input").checked) ||
    (partial && !byId("reuse-unfilled").querySelector("input").checked);
  byId("static-review").hidden = reviewHidden;
  byId("adjust").hidden = reviewHidden;
  byId("quick-resume").classList.toggle("hidden", !quick || !["planned", "pilot_approved"].includes(m.stage) ||
    importedPilot || hasSheets || direct || (m.stage === "pilot_approved" && STATUS.counts.static_stickers > 0));
  byId("quick-resume").textContent = L("沿用原图快做（不换动作）", "Reuse original pose");
}

function openDrawingTools() {
  showTab(1);
  const tools = byId("pilot-tools");
  tools.open = true;
  tools.scrollIntoView({block:"start"});
}

function analysisMessage(record) {
  const count = Object.keys(record.state_pose_overrides || {}).length;
  const items = [];
  if (record.character_notes || record.character_summary) items.push(L("角色特征", "character details"));
  if (record.palette) items.push(L("配色", "colors"));
  if (record.recommended_pointer_style) items.push(L("指针样式", "cursor style"));
  if (record.recommended_motif) items.push(L("装饰", "decoration"));
  if (count) items.push(L(count + " 个动作说明", count + " pose descriptions"));
  return L("已导入" + items.join("、") + "。还没有生成新图片。", "Imported " + items.join(", ") + ". No new artwork has been drawn yet.");
}

function showAnalysisResult(error = false) {
  const fb = byId("analysis-feedback");
  fb.dataset.result = error ? "error" : "ok";
  fb.style.color = error ? "var(--err)" : "var(--ok)";
  fb.textContent = error
    ? L("未能导入。请复制 AI 的完整回复，保留开头和结尾的大括号，再试一次。", "Could not import. Copy the full AI reply, including the opening and closing braces, and try again.")
    : analysisMessage(STATUS.manifest.character_analysis);
}

function copied(button, message) {
  toast(message);
  if (!button) return;
  clearTimeout(button.copyTimer);
  button.dataset.copied = L("✓ 已复制", "✓ Copied");
  button.copyTimer = setTimeout(() => delete button.dataset.copied, 2000);
}

async function copyPicture(button) {
  const url = button.previousElementSibling.href;
  if (!CARDS || button.disabled) return;
  button.disabled = true;
  try {
    const png = async () => {
      const res = await fetch(url);
      if (!res.ok) throw new Error("Image unavailable");
      const image = await createImageBitmap(await res.blob());
      const canvas = document.createElement("canvas");
      canvas.width = image.width;
      canvas.height = image.height;
      canvas.getContext("2d").drawImage(image, 0, 0);
      image.close();
      return new Promise((resolve, reject) => canvas.toBlob(blob => blob ? resolve(blob) : reject(), "image/png"));
    };
    if (!navigator.clipboard?.write || !window.ClipboardItem) throw new Error("Clipboard unavailable");
    await navigator.clipboard.write([new ClipboardItem({"image/png": png()})]);
    copied(button, L("图片已复制，可以粘贴到绘图工具了。", "Image copied. Paste it into your drawing tool."));
  } catch {
    toast(L("未能复制图片，请点击旁边的下载按钮。","Could not copy the image. Use the download button instead."), true);
  } finally { button.disabled = false; }
}

function beginImageCheck(pasted) {
  if (IN_FLIGHT.size || ACTIVE_JOB_ID) return false;
  IN_FLIGHT.add("checking-image");
  byId("check-message").textContent = pasted
    ? L("图片已粘贴，正在检测，请稍等…","Image pasted. Checking it now…")
    : L("正在检测图片，请稍等…","Checking your images. Please wait…");
  byId("image-check").showModal();
  return true;
}

function endImageCheck() {
  byId("image-check").close();
  IN_FLIGHT.delete("checking-image");
}

// Drafts stay in this tab until the user chooses to build. Serialize the local
// previews so dragging a slider never starts a backlog of expensive renders.
const motionEdits = new Map();
let motionSerial = 0, motionTimer, previewBusy = false, pendingTrial = null;

function clearMotionDrafts() {
  MotionEditor.clear();
  motionEdits.clear();
  ++motionSerial;
  clearTimeout(motionTimer);
  pendingTrial = null;
  byId("motion-state").replaceChildren();
  byId("motion-trial").hidden = true;
  byId("motion-trial").removeAttribute("src");
}

function motionLabel(st) {
  const key = STATUS.motion_settings?.[st.key]?.motion_preset || st.motion_preset;
  const labels = STATUS.motion_options?.[key];
  return labels ? L(...labels) : L(MOTION_CN[key] || key, key.replaceAll("_"," "));
}

function initMotionEditor() {
  const available = STATUS?.motion_settings && STATUS.valid_gates.static_approved;
  byId("motion-editor").hidden = !available;
  if (!available) return;
  MotionEditor.init();
  const picker = byId("motion-state");
  const current = picker.value || "Normal";
  picker.replaceChildren(...STATUS.manifest.states.map(st =>
    new Option(String(st.id).padStart(2,"0") + " · " + CS_I18N.stateLabel(st), st.key)));
  picker.value = current;
  byId("motion-kind").replaceChildren(...Object.entries(STATUS.motion_options).map(
    ([id, names]) => new Option(L(...names), id)));
  byId("motion-eyes").replaceChildren(...["off", ...STATUS.eye_options].map(
    id => new Option(CS_I18N.t("eyeStyle." + id), id)));
  byId("motion-effect").replaceChildren(...STATUS.particle_options.map(
    id => new Option(CS_I18N.t("particle." + id), id)));
  showMotionState();
}

function showMotionState() {
  const key = byId("motion-state").value;
  const st = motionEdits.get(key) || STATUS.motion_settings[key];
  byId("motion-mode").value = st.motion_mode;
  byId("motion-lock").checked = st.motion_locked;
  byId("motion-kind").value = st.motion_preset;
  byId("motion-strength").value = st.motion_strength;
  byId("motion-effect").value = st.particle;
  byId("motion-eyes").value = st.blink ? st.eye_style : "off";
  byId("motion-lag").checked = st.follow_through;
  byId("motion-alt").checked = st.use_bframe;
  byId("motion-alt-label").hidden = !STATUS.bframes_present.includes(key);
  MotionEditor.select(key);
  refreshMotionTrial(key, st);
}

function editMotion(changedPreset = false) {
  const eye = byId("motion-eyes");
  if (changedPreset) {
    const pairing = {playful:"wink", doze:"sleepy"};
    eye.value = pairing[byId("motion-kind").value] || eye.value;
  }
  const key = byId("motion-state").value;
  const original = motionEdits.get(key) || STATUS.motion_settings[key];
  const draft = {
    ...original,
    motion_mode:byId("motion-mode").value,
    motion_locked:byId("motion-lock").checked,
    motion_preset:byId("motion-kind").value,
    motion_strength:Number(byId("motion-strength").value),
    particle:byId("motion-effect").value,
    blink:eye.value !== "off",
    eye_style:eye.value === "off" ? original.eye_style : eye.value,
    follow_through:byId("motion-lag").checked,
    use_bframe:byId("motion-alt").checked
  };
  MotionEditor.edit({[key]:draft});
  byId("motion-view").value = "live";
  refreshMotionTrial(key, draft);
}

function resetMotion() {
  const key = byId("motion-state").value;
  MotionEditor.edit({[key]:STATUS.motion_settings[key]});
  showMotionState();
}

function refreshMotionTrial(key, settings) {
  const dirty = motionEdits.size;
  const still = settings.motion_preset === "still";
  byId("motion-strength").disabled = still;
  byId("motion-lag").disabled = still || !settings.motion_strength;
  byId("motion-percent").value = still ? "—" : settings.motion_strength + "%";
  byId("motion-reset").disabled = !motionEdits.has(key);
  byId("motion-note").textContent = dirty
    ? L("已调整 " + dirty + " 个动作。点击下方按钮保存并生成动画。", dirty + " edits. Build to save your changes.")
    : L("切换指针即可单独试播。眼神和泪光需要先识别或标注双眼。","Select a cursor to try it. Eye effects and tears need detected or marked eyes.");
  byId("anim-preview-area").hidden = !!dirty;
  byId("open-preview-html").hidden = !!dirty;
  byId("btn-gate4").hidden = !!dirty;
  byId("btn-animate-inc").hidden = !dirty && (!byId("btn-gate4").disabled || STATUS.valid_gates.animated_approved);
  byId("btn-animate-inc").textContent = dirty ? L("保存并生成动画","Save and build") : CS_I18N.t("s3.btn_animate");
  byId("gate4-hint").textContent = dirty ? "" : STATUS.valid_gates.animated_approved
    ? L("动画已确认", "Animation approved") : STATUS.exports.animated_stickers_status === "stale"
    ? L("请重新生成整套动画，查看新版效果。","Rebuild to refresh the full preview.") : "";
  MotionEditor.sync(key);
  const id = ++motionSerial;
  pendingTrial = null;
  clearTimeout(motionTimer);
  if (byId("motion-view").value === "original") {
    MotionEditor.original(key);
    return;
  }
  byId("motion-message").textContent = L("正在试播…","Preparing…");
  motionTimer = setTimeout(() => {
    pendingTrial = {id, project:CURRENT, state:key, settings};
    playMotionTrial();
  }, 220);
}

async function playMotionTrial() {
  if (previewBusy || !pendingTrial) return;
  const {id, project, state, settings} = pendingTrial;
  pendingTrial = null;
  if (ACTIVE_TAB !== 3 || project !== CURRENT) return;
  previewBusy = true;
  try {
    const result = await api("/api/projects/" + encodeURIComponent(project) + "/motion-preview",
      "POST", {state, settings:byId("motion-view").value==="saved" ? STATUS.motion_settings[state] : settings, atlas:true});
    if (id !== motionSerial || project !== CURRENT) return;
    MotionEditor.play(result, id);
  } catch {
    if (id === motionSerial) {
      byId("motion-trial").hidden = true;
      byId("motion-message").textContent = L("试播失败，请重新选择动作。","Preview failed. Choose a movement to retry.");
    }
  } finally {
    previewBusy = false;
    if (pendingTrial) playMotionTrial();
  }
}
