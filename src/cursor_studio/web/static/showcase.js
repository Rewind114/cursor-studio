// Browse immutable releases. A project is created only when the user saves.
(() => {
  const $ = byId, room = $("showcase"), editor = $("exhibit-edit");
  const stage = $("exhibit-preview"), status = $("exhibit-info"), save = $("exhibit-save");
  const controls = [
    ["character", 45, 125, 100, "人物大小", "Character size"],
    ["pointer", 65, 135, 100, "指针大小", "Pointer size"],
    ["gap", -25, 25, 0, "间距", "Spacing"]
  ];
  let items = [], states = [], edition, selected, upload, pending, serial = 0, timer, previous;
  let layout = {}, busy = false;
  const reduce = matchMedia("(prefers-reduced-motion: reduce)");
  let playing = !reduce.matches, viewingOriginal = false, previewSrc = "";
  const toggle = $("showcase-play"), original = $("exhibit-play");

  function playback() {
    toggle.hidden = !items.some(item => item.animated);
    toggle.textContent = playing ? L("暂停动效", "Pause motion") : L("播放动效", "Play motion");
    for (const img of $("exhibits").querySelectorAll("img[data-motion]")) {
      const src = playing && !edition && !document.hidden && !CURRENT ? img.dataset.motion : img.dataset.poster;
      if (img.getAttribute("src") !== src) img.src = src;
    }
  }

  function showOriginal(on) {
    viewingOriginal = on && !!edition?.animated;
    original.hidden = !edition?.animated;
    original.textContent = viewingOriginal ? L("返回调整", "Back to edit") : L("播放原版", "Play original");
    if (edition) stage.src = viewingOriginal ? url(edition, "play" + selected.key) : previewSrc;
    save.disabled = !pending || viewingOriginal;
    if (viewingOriginal) status.textContent = L("正在播放原版，调整参数可返回编辑。", "Playing the original. Move a slider to resume editing.");
    else if (pending) note();
  }
  toggle.onclick = () => { playing = !playing; playback(); };
  original.onclick = () => showOriginal(!viewingOriginal);
  stage.onerror = () => { if (viewingOriginal) showOriginal(false); };
  reduce.onchange = () => { playing = !reduce.matches; playback(); };
  document.addEventListener("visibilitychange", playback);
  new MutationObserver(playback).observe(document.body, {attributes:true, attributeFilter:["class"]});
  const url = (item, key) => "/api/showcase/" + item.id + "/" + key;

  function node(tag, text, css) {
    const element = document.createElement(tag);
    if (text) element.textContent = text;
    if (css) element.className = css;
    if (tag === "button") element.type = "button";
    return element;
  }

  function picture(item, key) {
    const img = node("img");
    img.src = url(item, key);
    img.alt = "";
    img.draggable = false;
    return img;
  }

  function card(item) {
    const article = node("article");
    const art = node("div", "", "exhibit-art");
    for (const key of ["Help", "Normal", "Busy"]) {
      const img = picture(item, key);
      if (item.animated) {
        img.dataset.poster = url(item, key);
        img.dataset.motion = url(item, "play" + key);
        img.loading = "lazy";
        img.onerror = () => {
          if (img.dataset.motion) {
            delete img.dataset.motion;
            img.src = img.dataset.poster;
          }
        };
      }
      art.append(img);
    }
    const title = node("h3", item.title);
    const edit = node("button", L("调整单图", "Edit one"), "btn btn-sm");
    edit.onclick = () => open(item);
    const actions = node("div", "", "exhibit-actions");
    for (const platform of item.platforms) {
      const os = platform === "windows" ? "Windows" : "macOS";
      const link = node("a", "↓ " + os, "btn btn-sm");
      link.setAttribute("aria-label", L("下载 ", "Download ") + item.title + " · " + os);
      link.href = url(item, platform);
      link.download = item.id + (platform === "windows" ? ".zip" : ".cape");
      actions.append(link);
    }
    actions.append(edit);
    article.append(art, title, actions);
    return article;
  }

  function translate() {
    $("showcase-title").textContent = L("成品展览", "Cursor gallery");
    $("showcase-note").textContent = L("17 个动态指针 · 点击系统名称下载", "17 animated cursors · Choose your platform to download");
    $("exhibits").replaceChildren(...items.map(card));
    $("exhibit-back").textContent = L("← 返回展览", "← Gallery");
    $("exhibit-replace").textContent = L("替换人物图", "Replace artwork");
    $("exhibit-reset").textContent = L("重置", "Reset");
    save.textContent = L("保存为副本并继续制作", "Save a copy and continue");
    playback();
    if (edition) {
      renderEditor();
      showOriginal(viewingOriginal);
    }
  }

  function open(item) {
    previous = window.scrollY;
    edition = item;
    playback();
    editor.hidden = false;
    room.classList.add("editing");
    $("exhibit-states").scrollLeft = 0;
    select(states[0]);
    window.scrollTo(0, 0);
    $("exhibit-back").focus({preventScroll:true});
  }

  function close() {
    ++serial;
    clearTimeout(timer);
    room.classList.remove("editing");
    editor.hidden = true;
    edition = upload = pending = null;
    stage.removeAttribute("src");
    playback();
    $("exhibit-file").value = "";
  }

  $("exhibit-back").onclick = () => {
    if (busy) return;
    const idx = items.indexOf(edition);
    close();
    $("exhibits").children[idx]?.querySelector("button")?.focus({preventScroll:true});
    window.scrollTo(0, previous);
  };

  function select(state) {
    selected = state;
    upload = null;
    layout = {};
    $("exhibit-file").value = "";
    previewSrc = url(edition, selected.key);
    renderEditor();
    preview();
  }

  function renderEditor() {
    $("exhibit-name").textContent = edition.title;
    $("exhibit-selected").textContent = String(selected.id).padStart(2,"0") + " · " + CS_I18N.stateLabel(selected);
    const scroll = $("exhibit-states").scrollLeft;
    $("exhibit-states").replaceChildren(...states.map(st => {
      const btn = node("button");
      btn.title = CS_I18N.stateLabel(st);
      btn.setAttribute("aria-label", btn.title);
      btn.setAttribute("aria-pressed", String(st === selected));
      btn.append(picture(edition, st.key), node("small", String(st.id).padStart(2, "0")));
      btn.onclick = () => {
        if (selected === st) return;
        select(st);
        $("exhibit-states").children[states.indexOf(st)].focus({preventScroll:true});
      };
      return btn;
    }));
    $("exhibit-states").scrollLeft = scroll;
    $("exhibit-sliders").replaceChildren(...controls.map(([key,min,max,initial,zh,en]) => {
      const label = node("label"), range = node("input"), value = node("output");
      Object.assign(range, {type:"range", min, max, value:layout[key] ?? initial});
      const show = () => value.textContent = range.value + (key === "gap" ? " px" : "%");
      range.oninput = () => { layout[key] = Number(range.value); show(); preview(); };
      show();
      label.append(node("span", L(zh,en)), range, value);
      return label;
    }));
    if (pending) note();
  }

  function note() {
    status.textContent = upload || Object.keys(layout).length
      ? L("切换图片会重置本次调整。保存副本可保留更改。", "Switching images resets this edit. Save a copy to keep it.")
      : L("只调整选中的指针，原方案不变。", "Only this cursor changes. The original stays intact.");
  }

  function preview() {
    const id = ++serial;
    clearTimeout(timer);
    pending = null;
    showOriginal(false);
    status.textContent = upload ? L("正在检测图片…","Checking artwork…") : L("正在预览…","Updating…");
    timer = setTimeout(async () => {
      try {
        const body = {state:selected.key, layout:{...layout}};
        if (upload) {
          body.filename = upload.name;
          body.image_b64 = await fileToB64(upload);
        }
        if (id !== serial) return;
        const result = await api(url(edition, "preview"), "POST", body);
        if (id !== serial) return;
        previewSrc = "data:image/png;base64," + result.image;
        pending = body;
        if (!viewingOriginal) showOriginal(false);
      } catch {
        if (id === serial) status.textContent = L("无法预览，试试透明背景的人物图，或点重置。","Preview failed. Try transparent artwork or reset.");
      }
    }, 130);
  }

  $("exhibit-reset").onclick = () => select(selected);
  $("exhibit-replace").onclick = () => $("exhibit-file").click();
  $("exhibit-file").onchange = event => {
    const file = event.target.files[0];
    if (!file) return;
    upload = file;
    event.target.value = "";
    preview();
  };
  save.onclick = async () => {
    if (busy || !pending || IN_FLIGHT.size || ACTIVE_JOB_ID) return;
    busy = editor.inert = true;
    IN_FLIGHT.add("showcase");
    status.textContent = L("正在保存副本…","Saving a copy…");
    try {
      const result = await api(url(edition, "create"), "POST",
        {...pending, title:edition.title + L(" · 副本", " · Copy")});
      IN_FLIGHT.delete("showcase");
      close();
      await loadMeta();
      await openWork({value:result.project_name});
      if (result.standard_interpolation) {
        toast(L("副本已保留关键帧。当前使用标准补间，重新生成的动效会与原版略有不同。",
                "Key poses saved. This copy uses standard interpolation, so regenerated motion may differ."));
      }
    } catch (error) {
      if (editor.hidden) toast(L("副本已保存，请从我的作品打开。","Copy saved. Open it in My projects."),true);
      else status.textContent = L("保存失败，请重试。","Could not save. Please retry.");
    } finally {
      IN_FLIGHT.delete("showcase");
      busy = editor.inert = false;
    }
  };
  window.addEventListener("cs-lang-changed", translate);
  api("/api/showcase").then(data => {
    items = data.items;
    states = data.states;
    if (!items.length) return;
    translate();
    room.hidden = false;
  }).catch(() => { room.hidden = true; });
})();
