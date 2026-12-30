/* Local-only project tools. The server validates all paths, archives and approvals. */
(() => {
  "use strict";
  const projectUrl = name => "/api/projects/" + encodeURIComponent(name);
  const root = document.documentElement;
  const useDark = matchMedia("(prefers-color-scheme: dark)");
  function read(key, fallback) {
    try { return JSON.parse(localStorage.getItem("cs." + key)) ?? fallback; }
    catch { return fallback; }
  }
  function store(key, value) {
    try { localStorage.setItem("cs." + key, JSON.stringify(value)); return true; }
    catch { return false; }
  }
  const theme = byId("toggle-theme");
  function setTheme(dark) {
    root.dataset.appearance = dark ? "dark" : "light";
    theme.setAttribute("aria-pressed", String(dark));
    theme.title = dark ? L("切换为浅色","Switch to light mode") : L("切换为深色","Switch to dark mode");
  }
  theme.onclick = () => {
    const dark = root.dataset.appearance !== "dark";
    setTheme(dark);
    store("dark", dark);
  };
  useDark.onchange = () => setTheme(read("dark", useDark.matches));
  function translate() {
    theme.setAttribute("aria-label", L("深色模式","Dark mode"));
    byId("open-library").textContent = L("我的作品","My projects");
    byId("open-layout").textContent = L("调整指针与角色布局","Adjust pointer and character");
    byId("download-gallery").textContent = L("下载离线展板","Download offline gallery");
    setTheme(read("dark", useDark.matches));
  }
  translate();
  window.addEventListener("cs-lang-changed", translate);

  function available() {
    if (!ACTIVE_JOB_ID && !IN_FLIGHT.size) return true;
    toast(L("请等待当前任务完成。","Wait for the current task to finish."), true);
    return false;
  }

  function dialog(id, title) {
    const el = document.createElement("dialog");
    el.id = id;
    el.className = "studio-dialog";
    el.setAttribute("aria-labelledby", id + "-title");
    el.innerHTML = '<div class="row dialog-heading"><h2></h2><button class="header-action" type="button">×</button></div>' +
      '<div class="dialog-body"></div><div class="dialog-notice" role="status"></div>';
    const heading = el.querySelector("h2");
    heading.id = id + "-title";
    heading.textContent = title;
    const close = el.querySelector("button");
    el.addEventListener("paste", event => event.stopPropagation());
    close.setAttribute("aria-label", L("关闭","Close"));
    close.onclick = () => {
      if (el.dispatchEvent(new Event("cancel", {cancelable:true}))) el.close();
    };
    el.onclose = () => el.remove();
    el.oncancel = event => { if (el.inert) event.preventDefault(); };
    document.body.append(el);
    return el;
  }

  function notice(el, message, error = false) {
    const output = el.querySelector(".dialog-notice");
    output.textContent = message;
    output.classList.toggle("is-error", error);
  }

  async function download(url, filename) {
    const response = await fetch(url);
    if (!response.ok) throw new Error("Download failed");
    const link = document.createElement("a");
    link.href = URL.createObjectURL(await response.blob());
    link.download = filename;
    document.body.append(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(link.href), 30000);
  }

  byId("download-gallery").onclick = async function () {
    if (!available()) return;
    const project = CURRENT;
    const hint = byId("gallery-hint");
    IN_FLIGHT.add("gallery");
    this.disabled = true;
    hint.textContent = L("正在整理展板…","Preparing the gallery…");
    try {
      await download(projectUrl(project) + "/gallery.zip", project + "-gallery.zip");
      hint.textContent = L("下载已开始。解压后打开 index.html。","Download started. Extract the ZIP and open index.html.");
    } catch {
      hint.textContent = L("导出失败。请检查静态预览是否已更新并确认。","Export failed. Check that your static preview is current and approved.");
    } finally {
      IN_FLIGHT.delete("gallery");
      this.disabled = false;
    }
  };

  const stages = ["init","planned","pilot_ready","pilot_approved","static_ready",
    "static_approved","animated_ready","animated_approved","packaged","applied"];
  function progress(project) {
    const names = L(["设计方案","准备试做","查看试做","准备静态版","查看静态版","静态版已确认","查看动画","动画已确认","已打包","已应用"],
      ["Design","Ready for pilot","Review pilot","Prepare stills","Review stills","Stills approved","Review animation","Animation approved","Packaged","Applied"]);
    return names[stages.indexOf(project.stage)] || names[0];
  }
  function makeButton(label, fn) {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "btn btn-sm";
    button.textContent = label;
    button.onclick = fn;
    return button;
  }

  byId("open-library").onclick = async function () {
    if (byId("library")) return;
    if (!available()) return;
    const returnY = window.scrollY;
    const box = document.createElement("main");
    box.id = "library";
    box.setAttribute("aria-labelledby","library-title");
    box.innerHTML = `
      <div class="row dialog-heading">
        <h2 id="library-title"></h2>
        <button type="button" id="library-back" class="btn btn-sm">${L("返回","Back")}</button>
      </div>
      <div class="dialog-body"></div>
      <div class="dialog-notice" role="status"></div>`;
    box.querySelector("h2").textContent = this.textContent;
    document.body.append(box);
    this.setAttribute("aria-expanded","true");
    window.scrollTo(0,0);
    const body = box.querySelector(".dialog-body");
    body.innerHTML = `
      <div class="row library-filter">
        <input type="search" id="work-search" autofocus placeholder="${L("搜索作品或文件夹","Search projects or folders")}">
        <select aria-label="${L("排序","Sort by")}" id="work-sort">
          <option value="recent">${L("最近编辑","Recently edited")}</option>
          <option value="title">${L("作品名称","Title")}</option>
          <option value="stage">${L("制作进度","Progress")}</option>
        </select>
        <label><input type="checkbox" id="only-stars"> ${L("仅收藏","Favorites")}</label>
        <input type="file" hidden id="backup-file" accept=".zip,application/zip">
        <button class="btn" id="restore-work">${L("导入备份","Import backup")}</button>
      </div>
      <form id="work-name-form" hidden>
        <label for="work-name"></label>
        <div class="row">
          <input type="text" id="work-name" aria-required="true" autocomplete="off">
          <button type="submit" class="btn btn-primary"></button>
          <button type="button" class="btn">${L("取消","Cancel")}</button>
        </div>
      </form>
      <div id="work-list"></div>`;
    const list = byId("work-list"), search = byId("work-search");
    const sort = byId("work-sort"), filter = byId("only-stars");
    const saved = read("favorites", []);
    const favorites = new Set(Array.isArray(saved) ? saved : []);

    const form = byId("work-name-form"), field = byId("work-name");
    const filters = body.querySelector(".library-filter");
    function closeForm() {
      form.hidden = true;
      list.inert = filters.inert = false;
      form.onsubmit = null;
      notice(box, "");
      search.focus({preventScroll:true});
    }
    form.querySelector("button[type=button]").onclick = closeForm;
    const leave = (opened = false) => {
      window.removeEventListener("keydown", onEscape);
      box.remove();
      this.setAttribute("aria-expanded","false");
      this.focus({preventScroll:true});
      window.scrollTo(0, opened ? 0 : returnY);
    };
    function back() {
      if (box.inert) return;
      if (form.hidden) leave();
      else closeForm();
    }
    function onEscape(event) {
      if (event.key !== "Escape" || event.isComposing) return;
      event.preventDefault();
      back();
    }
    window.addEventListener("keydown", onEscape);
    byId("library-back").onclick = back;
    function editName(label, initial, action, submit) {
      form.querySelector("label").textContent = label;
      form.querySelector("button").textContent = action;
      field.value = initial;
      field.oninput = () => notice(box, "");
      form.hidden = false;
      filters.inert = list.inert = true;
      notice(box, "");
      field.focus();
      field.select();
      form.onsubmit = event => {
        event.preventDefault();
        if (!field.value.trim()) {
          notice(box, L("请输入名称","Enter a name"), true);
          field.focus();
          return;
        }
        submit(field.value.trim());
      };
    }

    async function run(task, failure) {
      if (box.inert) return;
      box.inert = true;
      notice(box, L("处理中…","Working…"));
      try {
        const message = await task();
        if (!form.hidden) closeForm();
        notice(box, message || "");
      } catch {
        notice(box, failure, true);
      } finally {
        box.inert = false;
      }
    }

    function copyOrRestore(project, file) {
      if (file && (!file.size || file.size > 32 * 1024 ** 2)) {
        notice(box, L("请选择不超过 32 MB 的作品备份。","Choose a project backup up to 32 MB."), true);
        return;
      }
      editName(L("新作品的文件夹名","New project folder name"),
        project ? project.project_name + "_copy" : file.name.replace(/\.zip$/i, ""),
        project ? L("创建副本","Duplicate") : L("导入","Import"), name => {
        const key = name.replace(/[^a-zA-Z0-9_\-\u4e00-\u9fff]+/g, "_").replace(/^_+|_+$/g, "");
        if (!key || key.length > 64 || /[\\/:*?"<>|]/.test(name) ||
            META.projects.some(p => p.project_name.toLowerCase() === key.toLowerCase())) {
          notice(box, L("请换一个未使用的名称，最多 64 字，不能包含路径。","Use a unique name up to 64 characters without a path."), true);
          return;
        }
        run(async () => {
          const result = project
            ? await api(projectUrl(project.project_name) + "/duplicate","POST",{name})
            : await api("/api/restore-work","POST",{name, data:(await fileToB64(file)).split(",")[1]});
          await loadMeta();
          search.value = result.project_name;
          filter.checked = false;
          render();
          return L("素材和设置已存入新作品，打开后请重新确认方案。","Artwork and settings copied. Open the new project to review the design.");
        }, L("无法创建副本，请检查名称和备份内容。","Could not create a copy. Check the name and backup contents."));
      });
    }

    function rename(project) {
      const name = project.project_name;
      editName(L("作品名称（文件夹名保持不变）","Title (keeps the folder name)"),
        project.display_title, L("保存","Save"), title => {
        if (title === project.display_title) return closeForm();
        if (title.length > 128) return notice(box,L("作品名称最多 128 字。","Use up to 128 characters."),true);
        run(async () => {
          await api(projectUrl(name) + "/plan","POST",{display_title:title});
          if (CURRENT === name) {
            STATUS.manifest.display_title = title;
            byId("cur-proj-name").textContent = title;
          }
          await loadMeta();
          search.value = "";
          render();
          return L("作品已重命名。","Project renamed.");
        },L("重命名失败，请检查作品是否仍在原目录。","Unable to rename. Check the project folder."));
      });
    }

    function row(project) {
      const name = project.project_name, url = projectUrl(name);
      const item = document.createElement("article");
      item.className = "work-row";
      item.innerHTML = '<button class="work-open"><img loading="lazy" alt=""><span><strong></strong><small></small><small></small></span></button><div class="work-actions"></div>';
      const img = item.querySelector("img");
      img.src = url + "/thumbnail?t=" + encodeURIComponent(project.updated_at);
      img.onerror = () => { img.onerror = null; img.src = "/favicon.svg"; };
      item.querySelector("strong").textContent = project.display_title || name;
      const [folder, info] = item.querySelectorAll("small");
      folder.textContent = name;
      folder.hidden = name === project.display_title;
      const date = new Date(project.updated_at);
      info.textContent = progress(project) + (isNaN(date) ? "" : " · " + date.toLocaleString(root.lang, {dateStyle:"medium",timeStyle:"short"}));
      item.querySelector("button").onclick = () => run(async () => {
        const opened = await openWork({value:name});
        if (opened) leave(true);
        return opened === false ? L("打开失败，请刷新后重试。","Unable to open. Refresh and try again.") : "";
      }, L("打开失败。","Unable to open project."));
      const star = makeButton(favorites.has(name) ? "★" : "☆", () => {
        if (favorites.has(name)) favorites.delete(name);
        else favorites.add(name);
        const ok = store("favorites", Array.from(favorites));
        render();
        notice(box, ok ? L("已更新此浏览器中的收藏。","Favorites updated in this browser.")
          : L("浏览器无法保存收藏。","This browser cannot save favorites."), !ok);
      });
      star.classList.add("work-star");
      star.setAttribute("aria-label", L("收藏","Favorite") + " " + name);
      star.setAttribute("aria-pressed", String(favorites.has(name)));
      item.querySelector(".work-actions").append(star,
        makeButton(L("重命名","Rename"), () => rename(project)),
        makeButton(L("复制","Duplicate"), () => copyOrRestore(project)),
        makeButton(L("打开目录","Open folder"), () => {
          run(async () => {
            await api(url + "/reveal","POST",{confirm:true});
            return L("已请求打开作品目录。","Requested to open the folder.");
          }, L("无法打开目录，请在本机文件管理器中查找作品。","Could not open the folder. Use your file manager."));
        }),
        makeButton(L("导出备份","Backup"), () => run(async () => {
          await download(url + "/backup.zip", name + "-source.zip");
          return L("备份下载已开始，包含原图、素材和设置。","Backup download started. It includes the source image, artwork and settings.");
        }, L("备份失败，请检查作品文件。","Backup failed. Check the project files."))));
      return item;
    }

    function render() {
      const query = search.value.trim().toLocaleLowerCase();
      const projects = META.projects.filter(p => (!filter.checked || favorites.has(p.project_name)) &&
        [p.project_name,p.display_title].some(s => s?.toLocaleLowerCase().includes(query)));
      projects.sort((a,b) => {
        if (sort.value === "title") return a.display_title.localeCompare(b.display_title, root.lang);
        if (sort.value === "stage") return stages.indexOf(b.stage) - stages.indexOf(a.stage);
        return String(b.updated_at).localeCompare(String(a.updated_at));
      });
      list.replaceChildren(...projects.map(row));
      if (!projects.length) list.textContent = META.projects.length
        ? L("没有匹配的作品，请调整搜索或收藏筛选。","No matches. Change the search or favorites filter.")
        : L("从首页选择图片新建作品，或在这里导入备份。","Choose an image on the home page or import a backup here.");
    }
    search.oninput = sort.onchange = filter.onchange = render;
    byId("restore-work").onclick = () => byId("backup-file").click();
    byId("backup-file").onchange = function () {
      if (this.files[0]) copyOrRestore(null, this.files[0]);
      this.value = "";
    };
    await run(async () => {
      await loadMeta();
      render();
      return L("备份包含原图，请妥善保存。","Backups include original images. Keep them private.");
    }, L("作品列表加载失败，请关闭后重试。","Could not load projects. Close and retry."));
    search.focus();
  };

  byId("open-layout").onclick = function () {
    if (!available() || byId("layout-editor")) return;
    const project = CURRENT, states = STATUS.manifest.states;
    const box = dialog("layout-editor", this.textContent);
    const controls = {
      pointer: [65,135,100,L("指针大小","Pointer size")],
      character:[45,125,100,L("角色大小","Character size")],
      x:[0,100,100,L("水平位置","Horizontal")],
      y:[0,100,100,L("垂直位置","Vertical")],
      gap:[-25,25,0,L("间距","Spacing")],
      effect:[0,100,100,L("动画装饰","Animation effects")],
    };
    box.querySelector(".dialog-body").innerHTML = `
      <div class="layout-grid">
        <div class="layout-monitor">
          <select id="layout-state" aria-label="${L("选择动作","Select state")}"></select>
          <div id="layout-pad">
            <img id="layout-preview" draggable="false" alt="${L("指针和角色的组合预览","Pointer and character preview")}">
          </div>
          <small>${L("标准 C 档 · 拖动预览移动角色","Preset C · Drag to move the character")}</small>
        </div>
        <div class="layout-controls">
          <div class="row">
            <div id="layout-anchors" role="group" aria-label="${L("九宫格定位","Position grid")}"></div>
            <div class="layout-guide">${L("选择角色位置。空间不足时，可缩小角色。动画装饰在生成动画后显示。","Choose a position. Shrink the character for more room. Effects appear after you build the animation.")}</div>
          </div>
          <div id="layout-sliders"></div>
        </div>
      </div>
      <div class="row layout-footer">
        <button class="btn" id="layout-reset">${L("恢复默认","Reset")}</button>
        <button class="btn" id="layout-all">${L("应用到全部","Apply to all 17")}</button>
        <button class="btn btn-primary" id="layout-apply">${L("应用到当前","Apply to one")}</button>
      </div>`;
    // Keep save and reset in reach when the preview and controls stack on phones.
    box.querySelector(".dialog-notice").before(box.querySelector(".layout-footer"));
    const select = byId("layout-state"), pad = byId("layout-pad");
    const preview = byId("layout-preview"), anchors = byId("layout-anchors");
    const inputs = {};
    let current = states[0], draft = {...current.layout};
    let timer, revision = 0, running = false, pending = false;
    function dirty() {
      return Object.keys(controls).some(k => draft[k] !== current.layout?.[k]);
    }
    function allowDiscard() {
      return !dirty() || confirm(L("放弃未应用的布局调整？","Discard unapplied layout changes?"));
    }
    function warnOnExit(event) {
      if (dirty()) { event.preventDefault(); event.returnValue = ""; }
    }
    window.addEventListener("beforeunload", warnOnExit);
    box.oncancel = event => { if (box.inert || !allowDiscard()) event.preventDefault(); };
    box.addEventListener("close", () => {
      clearTimeout(timer);
      window.removeEventListener("beforeunload", warnOnExit);
    });

    async function renderPreview() {
      if (!box.open || project !== CURRENT) return;
      if (running) { pending = true; return; }
      running = true;
      pending = false;
      const version = revision;
      try {
        const result = await api(projectUrl(project) + "/layout-preview","POST", {state:current.key,layout:draft});
        if (box.open && version === revision) {
          preview.src = "data:image/png;base64," + result.image;
          pad.removeAttribute("aria-busy");
          notice(box,L("应用后需更新并重新确认静态预览。","After applying, rebuild and review the static preview."));
        }
      } catch {
        if (version === revision && box.open) {
          preview.removeAttribute("src");
          pad.removeAttribute("aria-busy");
          notice(box,L("预览失败，请检查素材或调整后重试。","Preview unavailable. Check artwork or adjust a control to retry."),true);
        }
      } finally {
        running = false;
        if (pending) renderPreview();
      }
    }
    function update() {
      for (const [key,control] of Object.entries(inputs)) {
        const v = draft[key] ?? controls[key][2];
        control.value = v;
        control.nextElementSibling.textContent = draft[key] == null && (key === "x" || key === "y")
          ? L("自动","Auto") : v + (key === "gap" ? "px" : "%");
      }
      for (const b of anchors.children) {
        b.setAttribute("aria-pressed", String(+b.dataset.x === draft.x && +b.dataset.y === draft.y));
      }
      byId("layout-apply").disabled = !dirty();
      revision++;
      pad.setAttribute("aria-busy","true");
      clearTimeout(timer);
      timer = setTimeout(renderPreview, 65);
    }
    for (const state of states) select.add(new Option(state.id + " · " + CS_I18N.stateLabel(state),state.key));
    select.onchange = () => {
      if (!allowDiscard()) { select.value = current.key; return; }
      current = states.find(s => s.key === select.value);
      draft = {...current.layout};
      preview.removeAttribute("src");
      update();
    };
    for (const [key,[min,max,,label]] of Object.entries(controls)) {
      const field = document.createElement("label");
      field.innerHTML = '<span></span><input type="range"><output></output>';
      field.firstChild.textContent = label;
      const input = field.querySelector("input");
      inputs[key] = input;
      Object.assign(input, {id:"layout-" + key,min,max});
      input.oninput = () => { draft[key] = Number(input.value); update(); };
      byId("layout-sliders").append(field);
    }
    const positions = L(["左上","上","右上","左","中心","右","左下","下","右下"],
      ["Top left","Top","Top right","Left","Center","Right","Bottom left","Bottom","Bottom right"]);
    positions.forEach((name,index) => {
      const x = (index%3)*50, y = Math.floor(index/3)*50;
      const button = makeButton("", () => { Object.assign(draft,{x,y,gap:0}); update(); });
      button.title = name;
      button.setAttribute("aria-label",name);
      Object.assign(button.dataset,{x,y});
      anchors.append(button);
    });

    let drag;
    pad.onpointerdown = event => {
      if (event.button !== 0 || !event.isPrimary) return;
      pad.setPointerCapture(event.pointerId);
      drag = {id:event.pointerId, x:event.clientX, y:event.clientY, left:+inputs.x.value, top:+inputs.y.value};
    };
    pad.onpointermove = event => {
      if (drag?.id !== event.pointerId) return;
      const clamp = value => Math.max(0, Math.min(100, Math.round(value)));
      // Map the gesture into the available travel. The renderer clamps the actual pixels.
      const travel = Math.max(0.08, 1 - 182 * inputs.character.value / (256 * 90)) * pad.clientWidth;
      draft.x = clamp(drag.left + 100 * (event.clientX - drag.x) / travel);
      draft.y = clamp(drag.top + 100 * (event.clientY - drag.y) / travel);
      update();
    };
    pad.onlostpointercapture = () => { drag = null; };
    byId("layout-reset").onclick = () => { draft = {}; update(); };

    async function save(all) {
      if (box.inert || project !== CURRENT) return;
      if (motionEdits.size || byId("plan-editor").dataset.dirty) {
        notice(box,L("先保存方案和动作调整，再应用布局。","Save design and motion edits before applying the layout."),true);
        return;
      }
      const targets = (all ? states : [current]).filter(state =>
        Object.keys(controls).some(k => state.layout?.[k] !== draft[k]));
      if (!targets.length) return notice(box,L("布局没有变化。","No changes to apply."));
      if ((all || STATUS.valid_gates.static_approved) && !confirm(
        L("更新 " + targets.length + " 个动作的布局？需重新生成并确认静态版与后续成果。",
          "Update " + targets.length + " layout(s)? Rebuild and review the stills and subsequent outputs."))) return;
      box.inert = true;
      IN_FLIGHT.add("layout");
      notice(box,L("正在保存…","Saving…"));
      let saved = false;
      try {
        const layout_changes = Object.fromEntries(targets.map(state => [state.key, draft]));
        await api(projectUrl(project) + "/plan","POST",{layout_changes});
        saved = true;
        await selectProject(project);
        await loadMeta();
        box.close();
        toast(L("已保存布局。请更新静态预览并确认。","Layout saved. Rebuild and review the static preview."));
      } catch {
        if (saved) {
          box.close();
          toast(L("布局已保存，刷新后查看。","Layout saved. Refresh to see it."),true);
        } else {
          notice(box,L("保存失败，请检查是否已确认试做。","Save failed. Check your pilot approval."),true);
        }
      } finally {
        box.inert = false;
        IN_FLIGHT.delete("layout");
      }
    }
    byId("layout-apply").onclick = () => save(false);
    byId("layout-all").onclick = () => save(true);
    box.showModal();
    update();
  };
})();
