// A reference check is temporary. Nothing is written to a project until Create.
const portraitCheck = (() => {
  let serial = 0, current, data, result, status, choice, marks = [];
  const el = id => document.getElementById("ref-" + id);
  const t = (zh, en) => CS_I18N.isZh() ? zh : en;
  function useCrop() {
    return byId("method").value === "quick" && !!selected()?.image && Boolean(choice ?? (result.recommend && byId("method").value === "quick"));
  }
  function selected() {
    return choice === "full" ? result?.figure : result;
  }
  function markers() {
    const dots = el("dots");
    dots.replaceChildren();
    for (const [x,y] of marks.length ? marks : result?.eyes || []) {
      const dot = document.createElement("i");
      dot.style.left = (100*x)+"%";
      dot.style.top = (100*y)+"%";
      dots.append(dot);
    }
  }
  function refresh() {
    if (!current || byId("method").value !== "quick") return;
    const issues = result?.issues || [];
    const advice = [];
    if (issues.includes("background")) advice.push(t("背景复杂","Busy background"));
    if (issues.includes("small")) advice.push(t("人物缩小后难辨","Face may be too small"));
    if (issues.includes("resolution")) advice.push(t("分辨率偏低","Low resolution"));
    if (issues.includes("eyes")) advice.push(t("双眼位置不确定","Eyes unclear"));
    if (issues.includes("review")) advice.push(t("请核对眼位","Check the eyes"));
    const busy = status === "busy", failed = status === "failed";
    const marking = marks.length === 1;
    const warning = failed || advice.length;
    el("notice").textContent = busy ? t("正在本机检查图片…","Checking image locally…")
      : failed ? t("检查失败，请重试或使用原图。","Check failed. Retry or use the original.")
      : advice.join(" · ") || t("图片适合制作","Ready to use");
    el("notice").classList.toggle("caution",!!warning);
    el("select").hidden = busy || failed || !(result?.image || result?.figure);
    el("original").setAttribute("aria-pressed",!useCrop());
    el("focus").hidden = !result?.image;
    el("full").hidden = !result?.figure;
    el("full").textContent = t("完整人物","Full figure");
    el("full").setAttribute("aria-pressed",choice === "full" && useCrop());
    el("focus").setAttribute("aria-pressed",choice !== "full" && useCrop());
    el("original").textContent = t("保留原图","Original");
    el("focus").textContent = t("人物特写","Portrait") + (result?.recommend ? t(" · 推荐"," · Suggested") : "");
    el("hint").textContent = marking ? t("请再点另一只眼睛。","Select the other eye.")
      : busy || failed ? "" : choice === "full" && useCrop()
      ? t("保留画面内的人物，请检查发梢和道具。","Check hair tips and props in the cutout.")
      : !result?.image ? t("点下方校正眼位，可手动选取人物。","Mark both eyes below to select the person.")
      : useCrop() ? t("将使用特写，可能裁掉发梢和道具。","The portrait may clip hair or props.")
      : result.recommend ? t("想看清人物，可选择特写。","Try the portrait for a clearer face.") : "";
    const variant = choice === "full" ? result?.figure : result?.image ? result : result?.figure;
    el("preview").hidden = !variant?.image;
    if (variant?.image) {
      const url = "data:image/png;base64,"+variant.image;
      if (el("preview").src !== url) el("preview").src = url;
    }
    const selected = useCrop() ? el("preview").src : SOURCE_PREVIEW_URL;
    if (selected && byId("chosen-image").src !== selected) byId("chosen-image").src = selected;
    el("adjust").hidden = busy || failed;
    el("adjust").textContent = t("校正眼位","Adjust eyes");
    el("manual").textContent = t("在原图上依次点击两只眼睛的中心。","Tap each eye center on the original.");
    el("reset").textContent = failed ? t("重试","Retry") : t("重新识别","Detect again");
    el("reset").hidden = busy || (!failed && !el("panel").open && result?.confidence !== "manual");
    el("panel").hidden = busy || failed;
    if (el("panel").hidden && el("panel").open) el("panel").open = false;
    el("cancel").textContent = t("取消选点","Cancel picks");
    el("cancel").hidden = !marking;
    for (const id of ["btn-quick-form","btn-init-project"]) byId(id).disabled = busy || marking;
    markers();
  }
  async function inspect(file, pair) {
    const version = ++serial;
    if (byId("method").value !== "quick") {
      current = file;
      data = result = choice = null;
      marks = [];
      status = "reference";
      el("card").hidden = true;
      for (const id of ["btn-quick-form","btn-init-project"]) byId(id).disabled = false;
      if (SOURCE_PREVIEW_URL) byId("chosen-image").src = SOURCE_PREVIEW_URL;
      return;
    }
    if (current !== file || !pair) {
      choice = undefined;
      data = null;
      el("panel").open = false;
    }
    current = file;
    result = null;
    status = "busy";
    marks = [];
    el("card").hidden = false;
    refresh();
    try {
      const src = data || await fileToB64(file);
      if (version !== serial) return;
      data = src;
      el("photo").src = src;
      const report = await api("/api/reference-check","POST",{image_b64:src,filename:file.name,marks:pair});
      if (version !== serial) return;
      result = report;
      status = "ok";
      if (pair) choice = choice === "full" && report.figure ? "full" : true;

    } catch {
      if (version === serial) status = "failed";
    } finally {
      if (version === serial) refresh();
    }
  }
  function source(file) {
    if (file !== current || !useCrop()) return {file};
    const bytes = Uint8Array.from(atob(selected().image),c=>c.charCodeAt(0));
    return {file:new File([bytes],"portrait.png",{type:"image/png"}), eyes:selected().mapped.length ? selected().mapped : undefined};
  }
  function pick(ev) {
    const box = el("photo").getBoundingClientRect();
    if (!box.width || !box.height || status !== "ok") return;
    const point = [(ev.clientX-box.left)/box.width,(ev.clientY-box.top)/box.height];
    if (!point.every(n=>n>=0 && n<=1)) return;
    if (!marks.length) {
      marks=[point]; refresh(); return;
    }
    const x = Math.abs(marks[0][0]-point[0]), y=Math.abs(marks[0][1]-point[1]);
    if (x < .008 || x*el("photo").naturalWidth < Math.max(4,y*el("photo").naturalHeight)) {
      toast(t("请点另一只眼睛的中心。","Select the other eye center."),true);
      return;
    }
    inspect(current,[marks[0],point]);
  }
  document.addEventListener("DOMContentLoaded",()=>{
    el("original").onclick = ()=>{choice=false;refresh()};
    el("full").onclick = ()=>{choice="full";refresh()};
    el("focus").onclick = ()=>{choice=true;refresh()};
    el("reset").onclick = ()=>inspect(current);
    el("cancel").onclick = ()=>{marks=[];refresh()};
    el("panel").ontoggle = ()=>{if(!el("panel").open) marks=[];refresh()};
    el("photo").onclick = pick;
    byId("method").addEventListener("change",()=>{if(current) inspect(current)});
  });
  return {inspect,refresh,source};
})();
