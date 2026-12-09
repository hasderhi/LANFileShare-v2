(() => {
  "use strict";

  const TOKEN_KEY = "lanshare-token";
  const POLL_MS = 4000;

  const supplied = new URLSearchParams(location.hash.slice(1)).get("token");
  if (supplied) {
    try { sessionStorage.setItem(TOKEN_KEY, supplied); } catch {}
    history.replaceState(null, "", location.pathname + location.search);
  }
  let token = null;
  try { token = sessionStorage.getItem(TOKEN_KEY); } catch {}

  const $ = selector => document.querySelector(selector);
  const app = $("#app");
  const locked = $("#locked");
  const input = $("#file-input");
  const dropZone = $("#drop-zone");
  const list = $("#file-list");
  const empty = $("#empty");
  const toast = $("#toast");

  const ICONS = {
    download: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 4v11m0 0-4-4m4 4 4-4M5 19h14"/></svg>',
    trash: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M5 7h14M10 11v6M14 11v6M6 7l1 12h10l1-12M9 7V4h6v3"/></svg>',
    close: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 6l12 12M18 6 6 18"/></svg>',
  };

  class AuthError extends Error {}

  let maxUpload = 0;
  let lastSignature = "";
  let toastTimer;

  function notify(message) {
    toast.textContent = message;
    toast.classList.add("show");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => toast.classList.remove("show"), 4000);
  }

  function formatSize(bytes) {
    if (bytes < 1024) return `${bytes} B`;
    const units = ["KB", "MB", "GB", "TB"];
    let value = bytes / 1024, index = 0;
    while (value >= 1024 && index < units.length - 1) { value /= 1024; index++; }
    return `${value.toFixed(value >= 10 ? 0 : 1)} ${units[index]}`;
  }

  function lock() {
    app.hidden = true;
    locked.hidden = false;
  }

  function authHeaders(extra = {}) {
    return token ? { Authorization: `Bearer ${token}`, ...extra } : extra;
  }

  async function api(url, options = {}) {
    const response = await fetch(url, { ...options, headers: authHeaders(options.headers) });
    const data = await response.json().catch(() => ({}));
    if (response.status === 401) throw new AuthError();
    if (!response.ok) throw new Error(data.error || `Request failed (${response.status})`);
    return data;
  }

  function handleError(error) {
    if (error instanceof AuthError) lock();
    else notify(error.message);
  }

  function updateEmpty() {
    const hasRows = list.children.length > 0;
    list.hidden = !hasRows;
    empty.hidden = hasRows;
  }

  function iconButton(label, icon) {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "icon-button";
    button.title = label;
    button.setAttribute("aria-label", label);
    button.innerHTML = icon;
    return button;
  }

  function fileRow(file) {
    const row = document.createElement("li");
    row.className = "file";

    const meta = document.createElement("div");
    meta.className = "file-meta";
    const name = document.createElement("div");
    name.className = "file-name";
    name.textContent = file.name;
    name.title = file.name;
    const info = document.createElement("div");
    info.className = "file-info";
    info.textContent = formatSize(file.size);
    meta.append(name, info);

    const actions = document.createElement("div");
    actions.className = "file-actions";

    const download = document.createElement("a");
    download.className = "icon-button";
    download.href = `/api/download/${encodeURIComponent(file.name)}`;
    download.setAttribute("download", file.name);
    download.title = "Download";
    download.setAttribute("aria-label", `Download ${file.name}`);
    download.innerHTML = ICONS.download;

    const remove = iconButton(`Delete ${file.name}`, ICONS.trash);
    let timer;
    const disarm = () => {
      remove.classList.remove("armed");
      remove.innerHTML = ICONS.trash;
    };
    remove.addEventListener("click", async () => {
      if (!remove.classList.contains("armed")) {
        remove.classList.add("armed");
        remove.textContent = "Delete?";
        timer = setTimeout(disarm, 3000);
        return;
      }
      clearTimeout(timer);
      try {
        await api(`/api/files/${encodeURIComponent(file.name)}`, { method: "DELETE" });
        await refresh();
      } catch (error) {
        disarm();
        handleError(error);
      }
    });

    actions.append(download, remove);
    row.append(meta, actions);
    return row;
  }

  function render(files) {
    list.querySelectorAll("li.file:not(.uploading)").forEach(node => node.remove());
    for (const file of files) list.append(fileRow(file));
    updateEmpty();
  }

  async function refresh() {
    const data = await api("/api/files");
    maxUpload = data.max_upload || 0;
    const signature = JSON.stringify(data.files);
    if (signature === lastSignature) return;
    lastSignature = signature;
    render(data.files);
  }

  function uploadRow(file) {
    const row = document.createElement("li");
    row.className = "file uploading";
    const meta = document.createElement("div");
    meta.className = "file-meta";
    const name = document.createElement("div");
    name.className = "file-name";
    name.textContent = file.name;
    const info = document.createElement("div");
    info.className = "file-info";
    info.textContent = `Waiting · ${formatSize(file.size)}`;
    meta.append(name, info);
    const bar = document.createElement("div");
    bar.className = "bar";
    row.append(meta, bar);
    list.prepend(row);
    updateEmpty();

    return {
      progress(fraction) {
        bar.style.width = `${Math.round(fraction * 100)}%`;
        info.textContent = `${Math.round(fraction * 100)}% · ${formatSize(file.size)}`;
      },
      fail(message) {
        bar.remove();
        info.classList.add("error");
        info.textContent = message;
        const dismiss = iconButton("Dismiss", ICONS.close);
        dismiss.addEventListener("click", () => { row.remove(); updateEmpty(); });
        row.append(dismiss);
      },
      remove() { row.remove(); updateEmpty(); },
    };
  }

  function uploadOne(file) {
    return new Promise(resolve => {
      const row = uploadRow(file);
      if (maxUpload && file.size > maxUpload) {
        row.fail(`Larger than the ${formatSize(maxUpload)} limit`);
        return resolve();
      }
      const xhr = new XMLHttpRequest();
      xhr.open("POST", "/api/upload");
      if (token) xhr.setRequestHeader("Authorization", `Bearer ${token}`);
      xhr.setRequestHeader("X-Filename", encodeURIComponent(file.name));
      xhr.setRequestHeader("Content-Type", "application/octet-stream");
      xhr.upload.onprogress = event => {
        if (event.lengthComputable) row.progress(event.loaded / event.total);
      };
      xhr.onload = async () => {
        if (xhr.status === 201) {
          row.progress(1);
          await refresh().catch(() => {});
          row.remove();
        } else {
          let message = `Upload failed (${xhr.status})`;
          try { message = JSON.parse(xhr.responseText).error || message; } catch {}
          row.fail(message);
          if (xhr.status === 401) lock();
        }
        resolve();
      };
      xhr.onerror = () => { row.fail("Connection lost"); resolve(); };
      xhr.send(file);
    });
  }

  let uploading = false;
  async function uploadAll(files) {
    if (!files.length || uploading) {
      if (uploading) notify("Wait for the current upload to finish");
      return;
    }
    uploading = true;
    for (const file of files) await uploadOne(file);
    uploading = false;
  }

  input.addEventListener("change", () => {
    const files = [...input.files];
    input.value = "";
    uploadAll(files);
  });

  const hasFiles = event => event.dataTransfer && [...event.dataTransfer.types].includes("Files");
  let dragDepth = 0;
  addEventListener("dragenter", event => {
    if (!hasFiles(event)) return;
    event.preventDefault();
    dragDepth++;
    dropZone.classList.add("over");
  });
  addEventListener("dragover", event => { if (hasFiles(event)) event.preventDefault(); });
  addEventListener("dragleave", event => {
    if (!hasFiles(event)) return;
    dragDepth = Math.max(0, dragDepth - 1);
    if (!dragDepth) dropZone.classList.remove("over");
  });
  addEventListener("drop", event => {
    if (!hasFiles(event)) return;
    event.preventDefault();
    dragDepth = 0;
    dropZone.classList.remove("over");
    uploadAll([...event.dataTransfer.files]);
  });

  async function start() {
    try {
      if (token) await api("/api/session", { method: "POST" });
      await refresh();
      updateEmpty();
    } catch (error) {
      if (error instanceof AuthError) lock();
      else { updateEmpty(); notify(error.message); }
      return;
    }
    setInterval(() => {
      if (!document.hidden && !uploading) refresh().catch(error => { if (error instanceof AuthError) lock(); });
    }, POLL_MS);
    document.addEventListener("visibilitychange", () => {
      if (!document.hidden) refresh().catch(() => {});
    });
  }

  start();
})();
