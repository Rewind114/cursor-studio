/* Local-only material review. No project writes until the sheet is confirmed. */
function materialRepairs() {
  const reasons = [
    ["选择返修重点…", "Choose a correction…"],
    ["动作重复", "Repeated pose", "换掉相同的身体倾角与双臂轮廓，让姿势遮住道具后仍然可辨。", "Recompose torso tilt and both arm outlines so the pose reads even without props."],
    ["角色太小", "Small subject", "等比放大到约占 75% 格宽，头顶与道具各留至少 10% 空白。", "Scale uniformly to about 75% width with 10% headroom and clearance around props."],
    ["背景错误", "Wrong background", "去掉原图场景、边框和阴影，按下方指定背景色填满四角及发丝缝隙。", "Remove scenery, borders and shadows. Fill corners and hair gaps with the specified key color."],
    ["道具丢失", "Missing prop", "补齐指定道具，露出完整外轮廓，握柄贴合掌心，勿遮住脸部。", "Restore the specified prop, its full outline and visible grip, keeping the face clear."],
    ["手部错误", "Incorrect hands", "逐一检查左右肢体、关节和手指数量，让腕部与手掌相接，无手角色保持原形。", "Check both limbs, joints and digit counts. Connect wrists to palms. Keep handless characters handless."],
    ["脸型变化", "Changed face", "对照试做图恢复额宽、下颌弧线、眼距和发际线，只改表情。", "Restore forehead width, jaw curve, eye spacing and hairline from the pilot. Only vary expression."],
    ["画幅错误", "Wrong framing", "重排为 512×512 正方形单格，保持比例，不拉伸或裁切四肢。", "Reframe as one 512×512 square, keeping proportions and every limb intact."]
  ];
  const field = byId("rework-user-feedback");
  const picker = byId("material-repair") || document.createElement("select");
  picker.id = "material-repair";
  picker.setAttribute("aria-label", L(...reasons[0]));
  picker.replaceChildren(...reasons.map(([zh,en],i) => new Option(L(zh,en),i)));
  picker.onchange = () => {
    if (!picker.selectedIndex) return;
    const [, , zh, en] = reasons[picker.selectedIndex];
    const note = L(zh,en);
    if (!field.value.includes(note)) field.value = [field.value.trim(),note].filter(Boolean).join("\n");
    picker.selectedIndex = 0;
    refreshReworkCard(true);
  };
  field.before(picker);
}

function materialLabels() {
  materialRepairs();
  const clean = byId("material-clean");
  const labels = (id, zh, en) => { byId(id).textContent = L(zh, en); };
  labels("material-clean-label", "背景清理", "Background cleanup");
  labels("material-adjust-label","导入前预览并调整分割线","Preview and adjust guides before import");
  labels("material-audit", "检查动作与配色", "Compare poses and colors");
  const layout = byId("sheet-layout");
  const names = {
    quad:L("细画 · 4 + 4 + 4 + 3","Detail · 4 + 4 + 4 + 3"),
    dozen:L("分两次画 · 12 + 3","Two sheets · 12 + 3"),
    panorama:L("重画全套 · 17 + 闭眼","All 17 + blink")
  };
  for (const o of layout.options) if (names[o.value]) o.textContent = names[o.value];
  [...clean.options].forEach((o,i) => {
    o.textContent = L(["保守 · 保留细节","标准","加强 · 注意近色配饰"],["Gentle · keep details","Standard","Strong · check similar colors"])[i];
  });
  byId("material-issues").replaceChildren();
  byId("material-audit").hidden = !STATUS?.counts?.static_stickers;
}

async function auditMaterials() {
  const owner = CURRENT;
  const button = byId("material-audit"), host = byId("material-issues");
  if (!owner || button.disabled) return;
  button.disabled = true;
  host.textContent = L("正在比较动作，请稍等…","Comparing poses…");
  try {
    const result = await api("/api/projects/" + encodeURIComponent(owner) + "/material-audit", "POST", {});
    if (owner !== CURRENT) return;
    host.textContent = result.issues.length
      ? L("仅供参考，可能把相同角色或有意相似的动作标出来。","Suggestions only. Similar characters or deliberate similarities may be flagged.")
      : L("已检查 "+result.count+" 张，未发现明显异常。",result.count+" poses checked. No obvious concerns.");
    const explanation = document.createElement("p");
    explanation.className = "muted";
    explanation.textContent = L(
      "按 48 像素比较轮廓、整体倾角、重心、脸部与手部区域、上半部和服装颜色。适合统一半身构图，遮挡、侧身和无手角色可能误报。未识别具体五官或道具，结果不影响确认。",
      "Compares 48 px silhouettes, tilt, weight, face and hand regions, and upper and lower colors. Best for matching busts. Occlusion, profiles or handless designs may give false alerts. This does not identify individual features or props, or block approval.");
    host.append(explanation);
    for (const issue of result.issues) {
      const row = document.createElement("div"), label = document.createElement("span");
      label.textContent = L(issue.zh,issue.en);
      const copy = document.createElement("button");
      copy.type = "button"; copy.className = "btn btn-sm";
      copy.textContent = L("生成返修提示词","Prepare repair prompt");
      const st = STATUS.manifest.states.find(s => s.id === issue.id);
      copy.onclick = () => {
        const field = byId("rework-user-feedback");
        const fix = L(issue.fix_zh, issue.fix_en);
        if (REWORK_CARD_STATE !== st.key) field.value = "";
        if (!field.value.includes(fix)) field.value = [field.value.trim(),fix].filter(Boolean).join("\n");
        openReworkDrawer(st.key);
      };
      row.append(label,copy); host.append(row);
    }
  } catch (e) {
    if (owner === CURRENT) host.textContent = e.message;
  } finally { button.disabled = false; }
}

async function adjustMaterials(owner, payload, spec) {
  const result = await api("/api/projects/" + encodeURIComponent(owner) + "/material-preview", "POST", payload);
  if (owner !== CURRENT) return null;
  const dialog = document.createElement("dialog");
  dialog.className = "cut-review";
  const stage = document.createElement("div"), area = document.createElement("div");
  area.className = "cut-scroll"; stage.className = "cut-sheet"; area.append(stage);
  const sheet = new Image();
  sheet.alt = L("分割预览","Cut preview");
  let cleared = "data:image/png;base64," + result.image;
  const original = payload.image_b64.startsWith("data:") ? payload.image_b64 : "data:image/png;base64," + payload.image_b64;
  sheet.src = cleared;
  sheet.draggable = false;
  await sheet.decode();
  if (owner !== CURRENT) return null;
  stage.append(sheet);
  const cuts = {x:[...result.cuts.x],y:[...result.cuts.y]};
  const controls = document.createElement("div"), footer = document.createElement("div");
  controls.className = footer.className = "row";
  function button(parent, title, run) {
    const b = document.createElement("button");
    b.type = "button"; b.className = "btn btn-sm"; b.textContent = title;
    b.onclick = run; parent.append(b); return b;
  }
  const history = [];
  const guides = [];
  function draw() {
    for (const {b,axis,i} of guides) {
      b.style[axis==="x"?"left":"top"] = (cuts[axis][i]*100)+"%";
      b.setAttribute("aria-valuenow",Math.round(cuts[axis][i]*100));
    }
    undo.disabled = !history.length;
  }
  function snapshot() {
    history.push({x:[...cuts.x],y:[...cuts.y],cleanup:payload.cleanup});
    if (history.length>50) history.shift();
  }
  function move(axis,i,value) {
    const a = cuts[axis], gap=.18/(a.length+1);
    a[i]=Math.max((a[i-1]??0)+gap,Math.min((a[i+1]??1)-gap,value));
    draw();
  }
  for (const axis of ["x","y"]) cuts[axis].forEach((_,i)=>{
    const b = document.createElement("button");
    b.type = "button"; b.className = "cut-guide cut-"+axis;
    b.setAttribute("role","slider");
    b.setAttribute("aria-label", L(axis==="x"?"列分割线 ":"行分割线 ",axis==="x"?"Column guide ":"Row guide ")+(i+1));
    b.setAttribute("aria-orientation", axis==="x"?"horizontal":"vertical");
    b.onpointerdown = e=>{snapshot(); b.setPointerCapture(e.pointerId);};
    b.onpointermove = e=>{
      if (!b.hasPointerCapture(e.pointerId)) return;
      const r = stage.getBoundingClientRect();
      move(axis,i,axis==="x" ? (e.clientX-r.left)/r.width : (e.clientY-r.top)/r.height);
    };
    b.onkeydown=e=>{
      if (!["ArrowLeft","ArrowRight","ArrowUp","ArrowDown"].includes(e.key))return;
      e.preventDefault(); snapshot();
      move(axis,i,cuts[axis][i]+(["ArrowLeft","ArrowUp"].includes(e.key)?-.005:.005));
    };
    guides.push({b,axis,i}); stage.append(b);
  });
  const before = button(controls,L("查看原图","Original"),()=>{
    const raw = sheet.src === cleared;
    sheet.src = raw ? original : cleared;
    before.textContent = raw ? L("清理后","Cutout") : L("查看原图","Original");
  });
  const zoom = button(controls,L("放大","Zoom in"),()=>{
    zoom.textContent = stage.classList.toggle("zoomed") ? L("缩小","Fit") : L("放大","Zoom in");
  });
  const modes = byId("material-clean").cloneNode(true);
  modes.removeAttribute("id");
  modes.setAttribute("aria-label",L("切片清理强度","Cutout cleanup strength"));
  modes.value = payload.cleanup;
  controls.append(modes);
  const cache = new Map([[payload.cleanup, {image:cleared, cuts:result.cuts}]]);
  function setMode(value) {
    payload.cleanup = modes.value = value;
    sheet.src = cleared = cache.get(value).image;
    before.textContent = L("查看原图","Original");
  }
  modes.onchange = async () => {
    const cleanup = modes.value;
    controls.inert = area.inert = true;
    save.disabled = true;
    try {
      if (!cache.has(cleanup)) {
        const next = await api("/api/projects/"+encodeURIComponent(owner)+"/material-preview", "POST", {...payload,cleanup});
        cache.set(cleanup, {image:"data:image/png;base64," + next.image,cuts:next.cuts});
      }
      if (!dialog.open || owner !== CURRENT) return;
      snapshot(); setMode(cleanup); draw();
    } catch (e) {
      modes.value = payload.cleanup;
      if (dialog.open) toast(e.message,true);
    } finally {
      controls.inert = area.inert = false;
      save.disabled = false;
    }
  };
  const undo = button(controls,L("撤销","Undo"),()=>{
    const last = history.pop();
    if (last) {
      cuts.x = last.x; cuts.y = last.y;
      if (payload.cleanup !== last.cleanup) setMode(last.cleanup);
    }
    draw();
  });
  button(controls,L("等分","Equal grid"),()=>{
    snapshot();
    for(const axis of ["x","y"]) cuts[axis]=cuts[axis].map((_,i,a)=>(i+1)/(a.length+1));
    draw();
  });
  button(controls,L("自动","Auto"),()=>{
    const automatic = cache.get(payload.cleanup).cuts;
    snapshot(); cuts.x=[...automatic.x]; cuts.y=[...automatic.y]; draw();
  });
  button(footer,L("取消","Cancel"),()=>dialog.close());
  const save = button(footer,L("按分割线导入","Import cells"),()=>dialog.close("save"));
  save.classList.add("btn-primary");
  const description=document.createElement("p");
  description.textContent=L("拖动分割线或用方向键微调。近色发丝或配饰可能被误删，可切换到保守模式。取消不会修改作品。",
    "Drag guides or use arrow keys. Hair or accents close to the background color may disappear. Try Gentle to protect them. Cancel to leave the project unchanged.");
  dialog.append(description,controls,area,footer);
  document.body.append(dialog);draw();
  return new Promise(resolve=>{
    dialog.onclose = ()=>{dialog.remove(); resolve(dialog.returnValue==="save"?cuts:null);};
    dialog.showModal();
  });
}
