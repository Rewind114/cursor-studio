/* Motion drafts are immutable per-state snapshots. No project writes until Save & build. */
const MotionEditor = (() => {
  const $ = id => document.getElementById(id);
  const current = () => $("motion-state").value;
  const settings = key => motionEdits.get(key) || STATUS.motion_settings[key];
  const route = suffix => "/api/projects/" + encodeURIComponent(CURRENT) + "/" + suffix;
  const labels = key => CS_I18N.t(key);
  const ids = ["left_eye","right_eye","face","neck","left_shoulder","right_shoulder","center","left_hand","right_hand","base"];
  const colors = {protect:"#7447ea", move:"#1d9b77", hair:"#009ad7", prop:"#e49614", fixed:"#e33f62",left_hand:"#e09853",right_hand:"#ff8979",body:"#318878"};
  const modes = ["doll","performance","poses","natural","lively","expressive","quiet","custom"];
  const undo = [], redo = [];
  let wired = false, lastKey = "", project = "", revision = "", generation = 0;
  let paused = matchMedia("(prefers-reduced-motion: reduce)").matches;
  let timer, frame = 0, frames = 0;
  let rig, rigImage, gesture, ticket = 0, pan = [0,0];
  const equal = (a,b) => JSON.stringify(a) === JSON.stringify(b);
  const clamp = (x,min=0,max=1) => Math.min(max,Math.max(min,x));

  function choices(id, items, prefix) {
    const field = $(id), old = field.value;
    field.replaceChildren(...items.map(k => new Option(labels(prefix + k), k)));
    if (items.includes(old)) field.value = old;
  }

  function clear() {
    ++generation;
    ++ticket;
    clearTimeout(timer);
    $("perf-duration").value="";
    clearPoses();
    project = lastKey = revision = "";
    rig = rigImage = gesture = null;
    undo.length = redo.length = 0;
    $("motion-recover").hidden = true;
    $("rig-controls").open = false;
    $("motion-review").close();
    $("motion-view").value = "live";
  }

  function init() {
    if (!wired) { wire(); wired = true; }
    const token = STATUS.manifest.artifact_versions?.static_built || "";
    // Never carry hand-painted coordinates over to replaced art.
    if (project && (project !== CURRENT || revision !== token)) {
      if (motionEdits.size) toast(L("素材已更换，动作草稿已重置。","Artwork changed. Motion drafts reset."));
      motionEdits.clear();
      clear();
    }
    const prev = project === CURRENT ? $("perf-duration").value : "";
    if (project !== CURRENT) clearPoses();
    const m = STATUS.manifest;
    $("perf-duration").replaceChildren(new Option((m.n_frames/m.fps).toFixed(1)+" s · "+L("当前","Current"),""),
      ...[[24,20],[48,20],[60,20],[60,15],[60,12],[60,10]].map(([n,f])=>new Option(n/f+" s · "+f+" fps",n+"/"+f)));
    $("perf-duration").value=prev;
    project = CURRENT;
    revision = token;
    choices("motion-mode", modes, "mode.");
    choices("motion-batch", ["auto","dolls","smart","natural","lively","reduce","quiet","eyes","reset"], "batch.");
    choices("rig-tool", ["points","brush","eraser","pan"], "rig.");
    choices("rig-point", ids, "rig.");
    choices("rig-region", Object.keys(colors), "rig.");
    for (const [id,key] of Object.entries({"motion-batch":"batch","motion-strip":"state",
        "motion-prev":"prev","motion-next":"next","motion-rate":"rate","motion-view":"compare",
        "rig-tool":"tool","rig-canvas":"canvas"})) {
      $(id).setAttribute("aria-label",labels("move."+key));
    }
    const strip = $("motion-strip"), offset = strip.scrollTop;
    strip.replaceChildren();
    for (const st of STATUS.manifest.states) {
      const b = document.createElement("button"), img = new Image(), title = document.createElement("span");
      b.type = "button";
      b.dataset.state = st.key;
      b.onclick = () => { $("motion-state").value = st.key; showMotionState(); };
      img.alt = "";
      img.src = "/files/" + encodeURIComponent(CURRENT) + "/previews/static_composed/" +
        encodeURIComponent(st.key) + ".png?v=" + encodeURIComponent(token);
      title.textContent = String(st.id).padStart(2,"0") + " · " + CS_I18N.stateLabel(st);
      b.append(img,title);
      strip.append(b);
    }
    strip.scrollTop = offset;
    if (!motionEdits.size) {
      undo.length = redo.length = 0;
      try {
        const raw = sessionStorage.getItem("cs-motion:" + project);
        if (raw) {
          const saved = JSON.parse(raw);
          const bar = $("motion-recover");
          const storageKey = "cs-motion:" + project;
          bar.hidden = saved.rev!==token || saved.base!==JSON.stringify(STATUS.motion_settings)
            || !saved.changes || !Object.keys(saved.changes).length;
          function dismiss() {
            bar.hidden = true;
            try { sessionStorage.removeItem(storageKey); } catch {}
          }
          $("recover-no").onclick = dismiss;
          $("recover-yes").onclick = () => {
            if (bar.hidden || motionEdits.size || $("motion-fields").disabled) return;
            edit(saved.changes);
            dismiss();
            showMotionState();
          };
        }
      } catch {}
    }
    ++ticket;
    rig = rigImage = null;
  }

  function sync(key) {
    if (!$("doll-panel").hidden) clearKeys();
    $("motion-undo").disabled = !undo.length;
    $("motion-redo").disabled = !redo.length;
    const strip = $("motion-strip");
    for (const b of strip.children) {
      const k = b.dataset.state;
      b.setAttribute("aria-pressed",String(k === key));
      b.dataset.locked = settings(k).motion_locked ? "true" : "false";
      b.dataset.dirty = motionEdits.has(k) ? "true" : "false";
      b.title = b.textContent + (settings(k).motion_locked ? " · " + labels("move.lock") : "");
      if (k === key) {
        const spot = b.getBoundingClientRect(), viewport = strip.getBoundingClientRect();
        if (spot.top<viewport.top || spot.bottom>viewport.bottom) strip.scrollTop += spot.top-viewport.top;
        if (spot.left<viewport.left || spot.right>viewport.right) strip.scrollLeft += spot.left-viewport.left;
      }
    }
  }

  function edit(changes) {
    if ($("motion-fields").disabled || project !== CURRENT) return;
    const before = new Map(motionEdits);
    let changed = false;
    for (const [key,st] of Object.entries(changes)) {
      if (!Object.hasOwn(STATUS.motion_settings,key) || equal(st,settings(key))) continue;
      changed = true;
      if (equal(st,STATUS.motion_settings[key])) motionEdits.delete(key);
      else motionEdits.set(key,st);
    }
    if (changed) {
      $("motion-recover").hidden = true;
      undo.push(before);
      if (undo.length>60) undo.shift();
      redo.length = 0;
    }
  }

  function restore(from,to) {
    if (!from.length) return;
    to.push(new Map(motionEdits));
    motionEdits.clear();
    for (const [key,value] of from.pop()) motionEdits.set(key,value);
    $("motion-view").value="live";
    showMotionState();
  }

  function select(key) {
    if (key!==lastKey) {
      clearPoses();
      if (!$("doll-panel").hidden) setupLibrary();
      ++ticket;
      rig = rigImage = gesture = null;
      lastKey = key;
      $("rig-zoom").value="1";
      pan=[0,0];
    }
    clearTimeout(timer);
    frames = 0;
    $("motion-trial").hidden=true;
    $("motion-trial").onload = $("motion-trial").onerror = null;
    $("motion-current").textContent = $("motion-state").selectedOptions[0].textContent;
    const poster = $("motion-poster");
    poster.src = Array.from($("motion-strip").children).find(b => b.dataset.state === key).firstChild.src;
    poster.hidden = false;
    if ($("rig-controls").open) {
      if (!rig) loadRig();
      else paint();
    }
    display();
  }

  // The server renders one lossless vertical strip. Its exact frame sequence can
  // be inspected even on browsers without animated PNG seeking.
  function display() {
    clearTimeout(timer);
    $("motion-toggle").textContent = labels(paused ? "move.play" : "move.pause");
    $("motion-time").textContent = frames ? (frame+1)+" / "+frames : "–";
    for (const id of ["motion-prev","motion-next","motion-rate","motion-toggle"]) $(id).disabled = frames<2;
    $("motion-trial").style.top = (-100*frame)+"%";
    if (!paused && frames>1 && ACTIVE_TAB===3 && !document.hidden && !$("motion-review").open) {
      timer = setTimeout(() => {
        frame = (frame+1)%frames;
        display();
      },1000/((($("motion-view").value!=="saved" && timing()?.fps) || STATUS.manifest.fps || 20)*Number($("motion-rate").value)));
    }
  }

  function picture(url,id,onFailure) {
    const img = $("motion-trial");
    img.onload = () => {
      if (id!==motionSerial || project!==CURRENT) return;
      frames = Math.max(1, Math.round(img.naturalHeight / img.naturalWidth));
      frame=0;
      $("motion-poster").hidden = true;
      img.hidden=false;
      $("motion-message").textContent="";
      display();
    };
    img.onerror = () => {
      if (id!==motionSerial || project!==CURRENT) return;
      if (onFailure) return onFailure();
      $("motion-message").textContent=L("预览图暂不可用","Preview unavailable");
    };
    img.src=url;
  }

  function original(key) {
    picture($("motion-strip").querySelector('[aria-pressed="true"] img').src,motionSerial);
  }

  function play(result,id) {
    picture("data:image/png;base64,"+(result.atlas||result.image),id);
  }


  // All points and brush radii are fractions of the original square. Zoom and
  // pan exist only in the canvas transform and never enter the saved coordinates.
  async function fetchRig(key) {
    const item = await api(route("rig/" + encodeURIComponent(key)));
    const image = new Image();
    image.src = "data:image/png;base64," + item.image;
    await image.decode();
    return {item,image};
  }
  async function loadRig() {
    const id = ++ticket, key = current(), work = CURRENT;
    gesture = rig = rigImage = null;
    $("rig-status").textContent = L("正在定位…","Finding landmarks…");
    $("rig-canvas").getContext("2d").clearRect(0,0,768,768);
    try {
      const {item,image} = await fetchRig(key);
      if (id !== ticket || key !== current() || work!==CURRENT) return;
      const layers = new Image();
      layers.src = "data:image/png;base64," + item.layers;
      await layers.decode();
      if (id !== ticket || key !== current() || work!==CURRENT) return;
      rig = {...item,layers};
      rigImage = image;
      paint();
    } catch {
      if (id === ticket) $("rig-status").textContent=L("定位失败，请收起后重试。","Close and reopen to retry.");
    }
  }

  function brushSettings() {
    const active = settings(current());
    const draft = gesture?.data || active;
    return {points:{...rig.points,...draft.rig_points},masks:draft.rig_masks,manual:draft.rig_points};
  }

  function paint() {
    const tool = $("rig-tool").value, marks = tool === "points", brush = ["eraser","brush"].includes(tool);
    $("rig-point-label").hidden = !marks;
    $("rig-region-label").hidden = $("rig-size-label").hidden = $("rig-clear").hidden = !brush;
    const canvas = $("rig-canvas"), ctx = canvas.getContext("2d"), width=canvas.width;
    canvas.style.cursor = tool==="pan" ? "grab" : "crosshair";
    if (!rig || !rigImage) return;
    const z = Number($("rig-zoom").value), px = z*width;
    const {points,masks,manual} = brushSettings();
    const selected = $("rig-point").value, role = $("rig-region").value;
    $("rig-default").disabled = !Object.keys(manual).length;
    $("rig-copy").disabled = !Object.keys(manual).length;
    $("rig-clear").disabled = !masks[role]?.length;
    $("rig-status").textContent = marks
      ? (manual[selected] ? labels("rig.manual") : rig.confidence[selected]<.5 ? labels("rig.low") : labels("rig.estimated"))
      : tool==="pan" ? labels("rig.panHelp") : labels(tool==="brush" ? "rig.brushHelp" : "rig.eraserHelp");
    ctx.clearRect(0,0,width,width);
    ctx.save();
    ctx.translate((.5+pan[0])*width,(.5+pan[1])*width);
    ctx.scale(px,px);
    ctx.translate(-.5,-.5);
    ctx.drawImage($("rig-layers").checked ? rig.layers : rigImage,0,0,1,1);
    if ($("rig-visible").checked) {
      ctx.lineCap="round";
      ctx.lineJoin="round";
      for (const [name,strokes] of Object.entries(masks)) {
        ctx.strokeStyle=colors[name];
        ctx.globalAlpha = name===role ? .52 : .28;
        for (const stroke of strokes) {
          ctx.lineWidth=2*stroke.radius;
          ctx.beginPath();
          ctx.moveTo(...stroke.points[0]);
          for (const point of stroke.points) ctx.lineTo(...point);
          ctx.stroke();
        }
      }
      ctx.globalAlpha=1;
      if (marks) {
        const dot = 1/Math.max(canvas.clientWidth*z,1);
        for (const key of [...ids.filter(k=>k!==selected),selected]) {
          if (!points[key]) continue;
          const [x,y] = points[key];
          ctx.beginPath();
          ctx.arc(x,y,dot*(key===selected ? 8:5),0,Math.PI*2);
          ctx.fillStyle = key===selected ? "#593bd6" : manual[key] ? "#006c67" : "#27365a";
          ctx.fill();
          ctx.lineWidth=2*dot;
          ctx.strokeStyle="white";
          ctx.stroke();
        }
      }
    }
    ctx.restore();
  }

  function pointer(event) {
    const rect = $("rig-canvas").getBoundingClientRect();
    return [(event.clientX-rect.left)/rect.width,(event.clientY-rect.top)/rect.height];
  }

  function normalized(screen) {
    return screen.map((v,i)=>clamp(.5+(v-.5-pan[i])/Number($("rig-zoom").value)));
  }
  const distance = (a,b) => Math.hypot(a[0]-b[0],a[1]-b[1]);
  const pointCount = m => Object.values(m).flat().reduce((n,s)=>n+s.points.length,0);

  function gestureStart(e) {
    if (!rig || gesture || $("motion-fields").disabled || !e.isPrimary || e.button!==0) return;
    e.preventDefault();
    const canvas=$("rig-canvas"), tool=$("rig-tool").value, role=$("rig-region").value;
    const screen=pointer(e), xy=normalized(screen);
    const data=structuredClone(settings(current()));
    let count=pointCount(data.rig_masks);
    if (tool==="brush") {
      const list = data.rig_masks[role] ??= [];
      if (list.length>=128 || count>=4096) return toast(labels("rig.full"),true);
      list.push({points:[],radius:Number($("rig-size").value)/100});
    }
    if (tool==="points" && $("rig-visible").checked) {
      const {points}=brushSettings();
      const closest=Object.keys(points).sort((a,b)=>distance(points[a],xy)-distance(points[b],xy))[0];
      if (closest && distance(points[closest],xy)*canvas.clientWidth*$("rig-zoom").value<10) {
        $("rig-point").value=closest;
      }
    }
    if (tool!=="pan") $("rig-visible").checked=true;
    gesture={tool,role,key:current(),id:e.pointerId,screen,pan,data,count};
    canvas.setPointerCapture(e.pointerId);
    gestureMove(e);
  }

  function gestureMove(e) {
    const g = gesture;
    if (!g || e.pointerId!==g.id || g.key!==current()) return;
    const screen=pointer(e), point=normalized(screen).map(v=>Number(v.toFixed(5)));
    if (g.tool==="pan") {
      const limit=(Number($("rig-zoom").value)-1)/2;
      pan=g.pan.map((v,i)=>clamp(v+screen[i]-g.screen[i],-limit,limit));
    } else if (g.tool==="points") {
      g.data.rig_points[$("rig-point").value]=point;
    } else if (g.tool==="brush") {
      const path=g.data.rig_masks[g.role].at(-1).points;
      if (g.count>=4096 || path.length && distance(point,path.at(-1))<.002) return;
      path.push(point);
      g.count++;
    } else {
      // Erase whole intersecting strokes, never a stroke of another paint role.
      const strokes=g.data.rig_masks[g.role] || [];
      const r=Number($("rig-size").value)/100;
      const keep=strokes.filter(stroke=>!stroke.points.some((p,i)=>{
        const prev=stroke.points[Math.max(i-1,0)];
        const dx=p[0]-prev[0], dy=p[1]-prev[1];
        const t=clamp(((point[0]-prev[0])*dx+(point[1]-prev[1])*dy)/(dx*dx+dy*dy||1));
        return distance(point,[prev[0]+t*dx,prev[1]+t*dy])<=r+stroke.radius;
      }));
      if (keep.length) g.data.rig_masks[g.role]=keep;
      else delete g.data.rig_masks[g.role];
    }
    paint();
  }

  function commitOne(data) {
    edit({[current()]:data});
    $("motion-view").value="live";
    showMotionState();
  }

  function gestureEnd(e) {
    if (!gesture || e.pointerId!==gesture.id) return;
    const g=gesture;
    gesture=null;
    if (e.type==="pointerup" && g.tool!=="pan" && g.key===current()) commitOne(g.data);
    else paint();
  }


  function outline(item,image) {
    const canvas=document.createElement("canvas");
    canvas.width=canvas.height=40;
    const ctx=canvas.getContext("2d");
    const [l,t,r,b]=item.bounds || [0,0,1,1];
    ctx.drawImage(image,256*l,256*t,256*(r-l),256*(b-t),0,0,40,40);
    const pixels=ctx.getImageData(0,0,40,40).data;
    return Array.from({length:1600},(_,i)=>pixels[i*4+3]>=80);
  }

  // Transfer hand corrections as offsets relative to each target's own
  // landmarks, after checking the silhouette, face and scale.
  function remap(source, target, from, to) {
    const shapeA=outline(rig,rigImage), shapeB=outline(target.item,target.image);
    const overlap=shapeA.filter((x,i)=>x&&shapeB[i]).length;
    const union=shapeA.filter((x,i)=>x||shapeB[i]).length;
    const dims = value => {
      const [l,t,r,b] = value.bounds || [0,0,1,1];
      return [r-l,b-t];
    };
    const a=dims(rig), b=dims(target.item);
    const score=overlap/(union||1);
    if (score<.7 || distance(rig.points.face,target.item.points.face)>.14 ||
        b.some((x,i)=>x/a[i]<.72 || x/a[i]>1.36)) return null;
    const moved={};
    for (const [id,p] of Object.entries(source.rig_points)) {
      const center=target.item.points[id], original=rig.points[id];
      if (!center || !original || distance(center,original)>.17) return null;
      if (id.endsWith("eye") && target.item.confidence[id]<.6) return null;
      moved[id]=center.map((x,i)=>Number(clamp(x+(p[i]-original[i])*b[i]/a[i]).toFixed(5)));
    }
    return {score,moved};
  }

  function description(st) {
    return [labels("mode."+st.motion_mode),labels("motion."+st.motion_preset),
        st.motion_strength+"%",labels("eyeStyle."+(st.blink?st.eye_style:"off")),
        labels("particle."+st.particle)].join(" · ");
  }

  function rigThumbnail(target, points) {
    const c=document.createElement("canvas");
    c.width=c.height=256;
    const ctx=c.getContext("2d");
    ctx.drawImage(target.image,0,0,256,256);
    for (const [x,y] of Object.values(points)) {
      ctx.beginPath();
      ctx.arc(x*256,y*256,7,0,Math.PI*2);
      ctx.fillStyle="#5d50dc";
      ctx.fill();
      ctx.strokeStyle="#fff";
      ctx.lineWidth=2;
      ctx.stroke();
    }
    return c;
  }

  async function review(kind) {
    const dialog=$("motion-review"), btn=$("motion-confirm"), diff=$("motion-diff");
    const all=kind==="all", copy=kind==="copy", n=++generation, changes={};
    const valid=()=>n===generation && dialog.open && project===CURRENT;
    if (copy && !rig) return;
    $("motion-caption").textContent=all ? labels("move.all") : copy ? labels("rig.copy") :
        $("motion-batch").selectedOptions[0].text;
    diff.classList.toggle("me-overview",all);
    diff.replaceChildren();
    btn.hidden=true;
    btn.onclick=null;
    const progress=$("motion-progress");
    progress.textContent=L("正在准备…","Preparing…");
    dialog.showModal();
    display();
    try {
      const st=STATUS.manifest.states;
      const batch=kind==="batch" ? await api(route("recommend-motion"),"POST",
        {mode:$("motion-batch").value,drafts:Object.fromEntries(motionEdits)}) : null;
      if (!valid()) return;
      for (const [i,item] of st.entries()) {
        if (!valid()) return;
        const key=item.key, old=settings(key);
        progress.textContent=L("正在检查 ","Checking ")+(i+1)+" / "+st.length;
        if (!all && old.motion_locked) continue;
        const row=document.createElement("label"), enabled=document.createElement("input");
        const summary=document.createElement("div"), head=document.createElement("strong");
        head.textContent=CS_I18N.stateLabel(item);
        enabled.type="checkbox";
        enabled.checked=true;
        enabled.onchange=()=>{ btn.disabled=!diff.querySelector("input:checked"); };
        summary.append(head);
        if (all) {
          const tile = new Image();
          const jump = document.createElement("button");
          jump.type="button";
          jump.onclick=()=>{
            dialog.close();
            $("motion-state").value=key;
            showMotionState();
          };
          tile.alt="";
          jump.append(tile,head);
          tile.src=$("motion-strip").children[i].querySelector("img").src;
          diff.append(jump);
          continue;
        }
        if (copy) {
          if (key===current() || Object.keys(old.rig_points).length || Object.keys(old.rig_masks).length ||
              STATUS.manifest.eye_overrides?.[key]?.length) continue;
          const target=await fetchRig(key);
          if (!valid()) return;
          const match=remap(settings(current()),target);
          if (!match) continue;
          changes[key]={...old,rig_points:match.moved};
          row.append(enabled,rigThumbnail(target,match.moved));
          summary.append(document.createElement("br"),
            L("轮廓重合 ","Outline overlap ")+Math.round(100*match.score)+"%");
        } else {
          const updated=batch.settings[key];
          if (!updated || equal(updated,old)) continue;
          changes[key]=updated;
          row.append(enabled);
          summary.append(document.createElement("br"),description(old),document.createElement("br"),"→ "+description(updated));
        }
        row.append(summary);
        diff.append(row);
        enabled.dataset.state=key;
      }
      if (all) {
        // One request at a time. Closing this dialog discards unfinished trials.
        for (const [i,item] of st.entries()) {
          if (!valid()) return;
          progress.textContent=L("正在试播 ","Rendering ")+(i+1)+" / "+st.length;
          const key=item.key;
          const data=await api(route("motion-preview"),"POST",{state:key,settings:settings(key), timing:timing()});
          if (!valid()) return;
          diff.children[i].querySelector("img").src="data:image/png;base64,"+data.image;
        }
        progress.textContent=L("点击任一动作继续调整。","Choose a pose to edit.");
        return;
      }
      if (!Object.keys(changes).length) {
        progress.textContent=copy ? L("未找到没有标注的相似姿势，请单独调整。","No similar unmarked poses. Adjust individually.") :
          L("没有需要调整的动作。已锁定的动作会被跳过。","No changes. Locked poses are skipped.");
        return;
      }
      progress.textContent=copy ? L("核对标记位置。仅复制标记点，跳过差异较大、已锁定或已有标注的动作。",
        "Check the dots. Only points transfer. Dissimilar, locked and marked poses are skipped.") :
        L("只调整勾选的动作，跳过锁定项。可撤销。","Only selected poses change. Locked poses are skipped. Undo is available.");
      btn.hidden=btn.disabled=false;
      btn.onclick=()=>{
        if (!valid()) return;
        const selected={};
        for (const input of diff.querySelectorAll("input:checked")) {
          const key=input.dataset.state;
          if (!settings(key).motion_locked) selected[key]=changes[key];
        }
        edit(selected);
        $("motion-view").value="live";
        dialog.close();
        showMotionState();
      };
    } catch {
      if (valid()) progress.textContent=L("预览未完成，请关闭后重试。","Preview interrupted. Close and retry.");
    }
  }

  function wire() {
    $("motion-undo").onclick=()=>restore(undo,redo);
    $("motion-redo").onclick=()=>restore(redo,undo);
    $("motion-toggle").onclick=()=>{paused=!paused;display();};
    $("motion-view").onchange=showMotionState;
    $("motion-rate").onchange=display;
    $("motion-bg").onclick=()=>{
      const stage=$("motion-stage");
      stage.dataset.tone=stage.dataset.tone==="dark"?"light":stage.dataset.tone==="light"?"grid":"dark";
    };
    for (const [id,step] of [["motion-prev",-1],["motion-next",1]]) {
      $(id).onclick=()=>{
        paused=true;
        frame=(frame+frames+step)%frames;
        display();
      };
    }
    $("perf-parts").onclick=async()=>{
      const key=current();
      try {
        const {zip}=await api(route("motion-parts"),"POST",{state:key,settings:settings(key)});
        const a=document.createElement("a");
        a.href=URL.createObjectURL(new Blob([Uint8Array.from(atob(zip),c=>c.charCodeAt(0))],{type:"application/zip"}));
        a.download=key+"-regions.zip";
        a.click();
        setTimeout(()=>URL.revokeObjectURL(a.href),10000);
      } catch(e){toast(e.message,true)}
    };
    $("rig-layers").onchange=paint;
    $("perf-duration").onchange=showMotionState;
    $("doll-batch").onclick=()=>{$("motion-batch").value="dolls";review("batch")};
    $("doll-show").onclick=()=>toggleTool("doll-panel");
    $("doll-select").onchange=clearKeys;
    $("doll-generate").onclick=generateKeys;
    $("perf-smart").onclick=()=>{$("motion-batch").value="smart";review("batch")};
    $("perf-custom").onclick=()=>{$("rig-controls").open=true;$("rig-controls").scrollIntoView({block:"nearest"})};
    $("perf-open").onclick=()=>toggleTool("perf-panel");
    $("perf-files").onchange=()=>{
      const files=Array.from($("perf-files").files).sort((a,b)=>a.name.localeCompare(b.name,undefined,{numeric:true}));
      $("perf-list").textContent=files.map(f=>f.name).join(" → ");
    };
    $("perf-save").onclick=importPoses;
    $("motion-apply").onclick=()=>review("batch");
    $("motion-all").onclick=()=>review("all");
    $("motion-close").onclick=()=>$("motion-review").close();
    $("motion-review").onclose=()=>{
      ++generation;
      $("motion-diff").replaceChildren();
      $("motion-confirm").onclick=null;
      display();
    };
    $("rig-copy").onclick=()=>review("copy");
    $("rig-controls").ontoggle=()=>{
      if ($("rig-controls").open) {
        if (rig) paint();
        else loadRig();
      } else {
        ++ticket;
        gesture=null;
      }
    };
    for (const id of ["rig-point","rig-tool","rig-visible","rig-region"]) $(id).onchange=paint;
    $("rig-zoom").oninput=()=>{
      const limit=(Number($("rig-zoom").value)-1)/2;
      pan=pan.map(v=>clamp(v,-limit,limit));
      paint();
    };
    $("rig-default").onclick=()=>commitOne({...settings(current()),rig_points:{}});
    $("rig-clear").onclick=()=>{
      const data=settings(current()), masks={...data.rig_masks};
      delete masks[$("rig-region").value];
      commitOne({...data,rig_masks:masks});
    };
    const canvas=$("rig-canvas");
    canvas.onpointerdown=gestureStart;
    canvas.onpointermove=gestureMove;
    canvas.onpointerup=canvas.onpointercancel=canvas.onlostpointercapture=gestureEnd;
    canvas.onkeydown=e=>{
      const direction={ArrowLeft:[-1,0],ArrowRight:[1,0],ArrowUp:[0,-1],ArrowDown:[0,1]}[e.key];
      if (!direction || !rig || $("rig-tool").value!=="points") return;
      e.preventDefault();
      const key=$("rig-point").value, data=settings(current());
      const point=(data.rig_points[key] || rig.points[key]).map((v,i)=>clamp(v+direction[i]/256));
      commitOne({...data,rig_points:{...data.rig_points,[key]:point}});
    };
    window.addEventListener("beforeunload",e=>{
      if (!motionEdits.size) return;
      e.preventDefault();
      e.returnValue="";
    });
    window.addEventListener("pagehide",()=>{
      if (motionEdits.size && project===CURRENT) {
        try {
          sessionStorage.setItem("cs-motion:"+project,JSON.stringify({rev:revision,
            base:JSON.stringify(STATUS.motion_settings),changes:Object.fromEntries(motionEdits)}));
        } catch {}
      }
    });
    document.addEventListener("visibilitychange",display);
  }
  function timing() {
    const v=$("perf-duration").value;
    if (!v) return null;
    const [n_frames,fps]=v.split("/").map(Number);
    return {n_frames,fps};
  }
  let poseRequest=0;
  function clearKeys(){
    ++poseRequest;
    $("doll-keys").replaceChildren();
    $("doll-apply").hidden=$("doll-save").hidden=true;
    $("doll-apply").onclick=$("doll-save").onclick=null;
    $("doll-generate").disabled=false;
    $("doll-note").textContent=labels("doll.note");
  }
  function setupLibrary(){
    clearKeys();
    const {items,suggested}=STATUS.doll_library;
    const rec=suggested[current()];
    $("doll-select").replaceChildren(...Object.entries(items).map(([id,names])=>
      new Option(L(...names)+(id===rec?L(" · 推荐"," · Suggested"):""),id)));
    const st=settings(current());
    addRecipes($("doll-select"), current());
    $("doll-select").value=st.motion_mode==="doll"?(st.performance_recipe || st.motion_preset):rec;
  }
  async function generateKeys(){
    clearKeys();
    const serial=poseRequest,key=current(),work=CURRENT;
    const selected=$("doll-select").value;
    const base=Object.hasOwn(STATUS.doll_library.items,selected);
    const draft={...settings(key),motion_mode:"doll",performance_recipe:base?"":selected,
      motion_preset:base?selected:STATUS.doll_library.suggested[key],
      use_bframe:false,particle:"none",eye_style:"auto"};
    $("doll-generate").disabled=true;
    $("doll-note").textContent=L("正在用这张静态人偶生成 8 个姿势…","Drawing eight poses locally…");
    try {
      const {frames,zip}=await api(route("doll-keys"),"POST",{state:key,settings:draft});
      if (serial!==poseRequest || work!==CURRENT || key!==current()) return;
      frames.forEach((data,i)=>{
        const img=new Image();
        img.src="data:image/png;base64,"+data;
        img.alt=String(i+1);
        img.style.width="100%";
        $("doll-keys").append(img);
      });
      $("doll-apply").hidden=draft.motion_locked;
      $("doll-save").hidden=false;
      $("doll-note").textContent=draft.motion_locked ? L("动作已锁定，仅供预览。","Locked. Preview only.") : labels("doll.ready");
      $("doll-apply").onclick=()=>{commitOne(draft);toggleTool(null)};
      $("doll-save").onclick=()=>{
        const a=document.createElement("a");
        a.href=URL.createObjectURL(new Blob([Uint8Array.from(atob(zip),c=>c.charCodeAt(0))],{type:"application/zip"}));
        a.download=key+"-"+(draft.performance_recipe||draft.motion_preset)+".zip";
        a.click();
        setTimeout(()=>URL.revokeObjectURL(a.href),10000);
      };
    }catch(e){if(serial===poseRequest)$("doll-note").textContent=e.message}
    finally{if(serial===poseRequest)$("doll-generate").disabled=false}
  }
  function toggleTool(panel) {
    const opening = panel && $(panel).hidden;
    for (const [button, target] of [["doll-show","doll-panel"],["perf-open","perf-panel"]]) {
      const visible = target === panel && opening;
      $(target).hidden = !visible;
      $(button).setAttribute("aria-expanded", String(visible));
    }
    if (!$("doll-panel").hidden) setupLibrary();
  }
  function clearPoses(){
    clearKeys();
    toggleTool(null);
    $("perf-files").value="";
    $("perf-list").textContent="";
  }
  async function importPoses(){
    const key=current(),work=CURRENT;
    const files=Array.from($("perf-files").files).sort((a,b)=>a.name.localeCompare(b.name,undefined,{numeric:true}));
    if (files.length<1 || files.length>12 || files.reduce((n,f)=>n+f.size,0)>12*1024*1024)
      return toast(L("请选择一张 4×2 拼图或 2–12 张透明 PNG，总计不超过 12 MB。","Use a 4×2 sheet or 2–12 transparent PNGs up to 12 MB total."),true);
    if (settings(key).motion_locked) return toast(L("请先解锁动作。","Unlock this pose first."),true);
    const replace=STATUS.pose_tracks.includes(key);
    if (replace && !confirm(L("替换此动作的关键图？已确认的相关动画将需要重新生成。","Replace these poses? Rebuild any affected animation."))) return;
    $("perf-save").disabled=true;
    try {
      const images=await Promise.all(files.map(file=>fileToB64(file)));
      if (work!==CURRENT || current()!==key) return;
      await api(route("import-poses"),"POST",{state:key,images,replace,sheet:files.length===1});
      if (work!==CURRENT) return;
      if (!STATUS.pose_tracks.includes(key)) STATUS.pose_tracks.push(key);
      if (replace && STATUS.motion_settings[key].motion_mode==="poses") STATUS.stale_artifacts.animated = true;
      if (current()!==key) return;
      clearPoses();
      commitOne({...settings(key),motion_mode:"poses",pose_engine:$("pose-engine").value});
      if (replace && STATUS.motion_settings[key].motion_mode==="poses") {
        $("anim-preview-area").hidden=$("open-preview-html").hidden=$("btn-gate4").hidden=true;
        $("btn-animate-inc").hidden=false;
        STATUS.valid_gates.animated_approved=false;
        $("btn-gate4").disabled=true;
      }
      toast(L("关键图已导入，请检查试播并重新生成。","Poses imported. Check playback and rebuild."));
    } catch(e){toast(e.message,true)}
    finally {$("perf-save").disabled=false}
  }
  return {clear, init, select, sync, edit, play, original, timing, picture};
})();
