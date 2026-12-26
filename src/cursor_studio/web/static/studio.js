/* UI state only. The service validates each approval and download. */
const byId = id => document.getElementById(id);
const L = (zh, en) => CS_I18N.isZh() ? zh : en;

function showMascot() {
  byId("character").src = "/static/" + byId("demo-mascot-sel").value + ".gif";
}

function chooseMethod() {
  const quick = byId("method").value === "quick";
  byId("btn-init-project").hidden = quick;
  byId("btn-quick-form").hidden = !quick;
  byId("manual-only").hidden = quick;
  byId("new-notes").hidden = quick;
  byId("method-tip").hidden = quick;
}

function prepareSource(file) {
  byId("creation").hidden = false;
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

function goHome() {
  if (ACTIVE_JOB_ID || IN_FLIGHT.size) return toast(L("请先等待当前任务完成", "Wait for the current task to finish."));
  location.reload();
}

function openWork(select) {
  if (ACTIVE_JOB_ID || IN_FLIGHT.size) {
    select.value = CURRENT || "";
    return toast(L("请先等待当前任务完成", "Wait for the current task to finish."));
  }
  if (select.value) selectProject(select.value);
  else goHome();
}

function syncLanguage() {
  for (const key of Object.keys(CARD_LANG)) CARD_LANG[key] = L("zh", "en");
  if (SOURCE_FILE_OBJ) byId("dz-source-label").textContent = SOURCE_FILE_OBJ.name || L("剪贴板图片", "Pasted picture");
}

function syncStudio() {
  const vg = STATUS.valid_gates;
  const m = STATUS.manifest;
  const quick = !!m.quick_options?.mode;
  const allowed = [true, vg.planned, vg.pilot_approved, vg.static_approved, vg.static_approved];
  allowed.forEach((ok, i) => {
    byId("tab-" + i).disabled = !ok;
    byId("tab-" + i).classList.toggle("done", !!allowed[i + 1] && i < 3 || (i === 3 && !!vg.animated_approved));
  });
  byId("cur-proj-name").textContent = m.display_title || m.project_name;
  byId("pilot-tools").open = !quick && !STATUS.assets.pilot_preview_exists;
  byId("static-tools").open = !quick && !STATUS.assets.static_grid_exists;
  byId("btn-build-static").hidden = !byId("btn-gate3").disabled || vg.static_approved || quick && m.stage === "pilot_approved";
  byId("btn-animate-inc").hidden = !byId("btn-gate4").disabled || vg.animated_approved;
  byId("pkg-mode").querySelector('[value="animated"]').disabled = !vg.animated_approved;
  byId("gate2-hint").textContent = vg.pilot_approved ? L("试做已确认", "Pilot approved") : "";
  byId("gate3-hint").textContent = vg.static_approved ? L("静态版已确认", "Static version approved") : "";
  byId("gate4-hint").textContent = vg.animated_approved
    ? L("动画已确认","Animation approved")
    : byId("btn-gate4").disabled ? L("生成最新预览后再确认", "Build a fresh preview before approval.") : "";
}
