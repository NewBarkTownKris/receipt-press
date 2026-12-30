"use strict";

const el = id => document.getElementById(id);
const templates = {
  "photographic-essay": "Photographic essay", "negative-collage": "Negative collage",
  "experimental-typography": "Experimental typography", "contact-sheet": "Contact sheet",
  "collectible-receipt": "Collectible receipt",
};
const frames = {
  "frame-01": {name: "Steam on the approach", item: "2017839423"},
  "frame-02": {name: "Tower window", item: "2017839416"},
  "frame-03": {name: "Yard office", item: "2017839337"},
  "frame-04": {name: "Locomotive repair", item: "2017839384"},
  "frame-05": {name: "Driving wheel", item: "2017839338"},
  "frame-06": {name: "Retarder operator", item: "2017839404"},
};
const toneDefaults = {mode: "photo", darkness: 0, contrast: 100, threshold: 128, invert: false, auto_levels: true};
const shadedDocumentTones = {auto_levels: false, darkness: 0, contrast: 100};
const toneModes = new Set(Array.from(el("mode").options, option => option.value));
const centered = {x: 50, y: 50, rotation: 0};
const ranges = {darkness: [-100, 100], contrast: [50, 200], threshold: [0, 255]};
const invalidLabelCharacters = /[\x00-\x1f\x7f-\x9f\u2028\u2029\ud800-\udfff]/gu;
const MiB = 1024 * 1024;
const MAX_PAGES = 12;
let catalog, labelFields, session, project, undo;
let pageIndex = 0, panelIndex = 0;
let pageZoom = "fit";
let version = 0, timer, rendering = false, proof, printIntent, printed = false;
let busy = false, dirty = false, failedUpload = null;
const page = () => project.pages[pageIndex];
const panel = () => page().panels[panelIndex];
const isStrip = () => el("scope").value === "strip";
const clone = obj => JSON.parse(JSON.stringify(obj));
const pad = n => String(n).padStart(2, "0");

function status(message, error = false) {
  el("status").textContent = message;
  el("status").classList.toggle("error", error);
}
function setChoices(select, entries, value) {
  select.replaceChildren(...entries.map(([id, name]) => new Option(name, id)));
  select.value = value;
}
function referencedAssets() {
  return new Set(project.pages.flatMap(p => p.panels.map(item => item.asset)));
}
function updateActions() {
  el("open-project").disabled = !catalog || busy;
  el("save-project").disabled = !project || busy;
  el("controls").disabled = !project || busy;
  el("scope").disabled = !project || busy;
  el("print").disabled = !proof || session?.standalone_zine || !session?.printer_name || busy;
  el("add-to-queue").disabled = !proof || !session?.standalone_zine || busy;
  el("open-queue").disabled = busy;
  el("save-png").disabled = !proof || busy;
  el("print").textContent = printIntent ? "Retry print" : printed ? "Print again" : isStrip() ? "Print zine" : "Print page";
  if (!project) return;
  el("add-page").disabled = project.pages.length >= MAX_PAGES;
  el("remove-page").disabled = project.pages.length === 1;
  el("earlier").disabled = pageIndex === 0;
  el("later").disabled = pageIndex === project.pages.length - 1;
  el("undo").hidden = !undo;
}
function pageChoices() {
  setChoices(el("page-select"), project.pages.map((p, i) =>
    [i, pad(i + 1) + "   " + (p.title || templates[p.template])]), pageIndex);
}
function panelChoices() {
  setChoices(el("panel-select"), page().panels.map((p, i) =>
    [i, pad(i + 1) + "   " + (p.caption || frames[p.asset]?.name || "Uploaded image")]), panelIndex);
}
function showPanel() {
  const current = panel();
  el("caption").value = current.caption;
  el("mode").value = current.settings.mode;
  el("auto").checked = current.settings.auto_levels;
  el("invert").checked = current.settings.invert;
  for (const key of Object.keys(ranges)) el(key).value = current.settings[key];
  const framing = {...centered, ...current.framing};
  el("panel-rotation").value = framing.rotation;
  for (const axis of ["x", "y"]) {
    el("focus-" + axis).value = framing[axis];
    el("focus-" + axis + "-value").value = framing[axis] + "%";
  }
  showValues();
  const assets = Object.keys(project.assets);
  const entries = Object.entries(frames).map(([id, frame]) => [id, id.slice(-2) + " · " + frame.name]);
  for (const id of assets) entries.push([id, "Upload · " + id.slice("upload-".length)]);
  setChoices(el("asset"), entries, current.asset);
  const frame = frames[current.asset];
  const credit = el("plate-credit");
  credit.hidden = !frame;
  if (frame) credit.href = "https://www.loc.gov/item/" + frame.item + "/";
  else credit.removeAttribute("href");
  const used = referencedAssets();
  el("clean-assets").hidden = !assets.some(id => !used.has(id));
}
function showValues() {
  for (const key of Object.keys(ranges)) {
    el(key + "-value").value = el(key).value + (key === "contrast" ? "%" : "");
  }
  el("threshold-control").hidden = el("mode").value !== "threshold";
}
function showLabels() {
  const current = page();
  const fields = labelFields[current.template];
  const help = "Clear a field to hide it. {folio} prints the page number and page count.";
  el("label-help").textContent = current.template === "collectible-receipt"
    ? help + " {serial} prints the receipt’s generated ID." : help;
  const rows = Object.entries(fields).map(([key, field]) => {
    const templateText = catalog[current.template].labels?.[key] ?? field.default;
    const row = document.createElement("div");
    row.className = "page-label";
    const input = document.createElement("input");
    input.type = "text";
    input.id = "label-" + key;
    input.maxLength = field.max_length;
    input.value = current.labels?.[key] ?? field.default;
    input.autocomplete = "off";
    input.placeholder = "Hidden on this page";
    const label = document.createElement("label");
    label.htmlFor = input.id;
    label.textContent = field.label;
    const reset = document.createElement("button");
    reset.type = "button";
    reset.id = "reset-label-" + key;
    reset.className = "text-action";
    reset.textContent = "Reset";
    reset.setAttribute("aria-label", "Reset " + field.label);
    reset.disabled = input.value === templateText;

    input.oninput = () => {
      const line = input.value.replace(invalidLabelCharacters, " ");
      if (line !== input.value) input.value = line;
      if (input.value === field.default) {
        delete current.labels?.[key];
        if (current.labels && !Object.keys(current.labels).length) delete current.labels;
      } else {
        current.labels ??= {};
        current.labels[key] = input.value;
      }
      reset.disabled = input.value === templateText;
      edited();
    };
    reset.onclick = () => {
      input.value = templateText;
      input.oninput();
      input.focus();
    };
    row.append(label, reset, input);
    return row;
  });
  el("label-fields").replaceChildren(...rows);
}
function showPage() {
  pageChoices();
  el("template").value = page().template;
  el("title").value = page().title;
  el("subtitle").value = page().subtitle;
  showLabels();
  panelChoices();
  showPanel();
  updateActions();
}
function snapshot(action) {
  // Page replacements and removals leave their page objects intact for this undo.
  undo = {project: {...project, pages: project.pages.slice()}, pageIndex, panelIndex};
  el("undo").textContent = "Undo " + action;
}
function edited() {
  dirty = true;
  undo = null;
  updateActions();
  invalidate();
}
function invalidate() {
  version++;
  proof = null;
  printed = false;
  printIntent = null;
  clearTimeout(timer);
  if (failedUpload && project.pages.some(p => p.panels.includes(failedUpload.panel))) {
    el("paper").hidden = true;
    el("empty").hidden = false;
    el("empty").textContent = "Choose an image or restore the previous proof.";
    el("viewport").setAttribute("aria-busy", "false");
    status(failedUpload.message, true);
    el("retry").textContent = "Restore proof";
    el("retry").hidden = false;
    updateActions();
    return;
  }
  failedUpload = null;
  el("retry").textContent = "Retry";
  el("retry").hidden = true;
  el("viewport").setAttribute("aria-busy", "true");
  status("Rendering proof…");
  updateActions();
  timer = setTimeout(renderLatest, 180);
}
async function responseOf(response) {
  if (response.ok) return response;
  const body = await response.json().catch(() => ({}));
  const error = new Error(body.error || "The server could not complete this request (" + response.status + ").");
  error.status = response.status;
  throw error;
}
async function getSession() {
  session = await (await responseOf(await fetch("/api/session", {cache: "no-store"}))).json();
  el("receipt-press-link").hidden = session.standalone_zine;
  el("print").hidden = session.standalone_zine;
  el("save-png").textContent = session.standalone_zine ? "Export PNG" : "Save PNG";
  el("add-to-queue").hidden = !session.standalone_zine;
  el("open-queue").hidden = !session.standalone_zine;
  if (session.standalone_zine) printQueue.start();
}
async function post(path, data) {
  return (await responseOf(await fetch(path, {
    method: "POST", headers: {"Content-Type": "application/json", "X-Receipt-CSRF": session.csrf},
    body: JSON.stringify(data), cache: "no-store",
  }))).json();
}
async function renderLatest() {
  if (rendering || failedUpload || !project) return;
  rendering = true;
  const ticket = version;
  try {
    const body = {project, page_index: isStrip() ? null : pageIndex};
    let result;
    try {
      result = await post("/api/zine/render", body);
    } catch (error) {
      if (error.status !== 401 && error.status !== 403) throw error;
      await getSession();
      if (ticket !== version) return;
      result = await post("/api/zine/render", body);
    }
    if (ticket !== version) return;
    const image = new Image();
    image.id = "proof-image";
    image.alt = isStrip() ? "Rendered zine strip" : "Rendered zine page " + (pageIndex + 1);
    image.src = result.preview_url;
    await image.decode();
    if (ticket !== version) return;
    el("proof-image")?.remove();
    el("paper").prepend(image);
    const pages = isStrip() ? project.pages : [];
    el("page-overview").replaceChildren(...pages.map((p, index) => {
      const tile = document.createElement("li");
      const canvas = document.createElement("canvas");
      canvas.setAttribute("role", "img");
      canvas.setAttribute("aria-label", "Page " + (index + 1) + " of " + pages.length + ": " + (p.title || templates[p.template]));
      const folio = document.createElement("span");
      folio.textContent = pad(index + 1);
      folio.setAttribute("aria-hidden", "true");
      tile.append(canvas, folio);
      return tile;
    }));
    el("paper").hidden = false;
    el("empty").hidden = true;
    proof = result;
    fitPreview();
    el("proof-label").textContent = isStrip() ? "Whole zine · " + project.pages.length + (project.pages.length === 1 ? " page" : " pages") :
      "Page " + (pageIndex + 1) + " / " + project.pages.length;
    el("dimensions").textContent = result.width + " × " + result.height + " dots · " +
      (result.height * 25.4 / 180).toFixed(1) + " mm";
    if (session.standalone_zine) status("Ready");
    else status(session.printer_name ? "Ready · " + session.printer_name : "Ready to save · Printer unconfigured");
  } catch (error) {
    if (ticket !== version) return;
    el("paper").hidden = true;
    el("empty").textContent = "Proof unavailable";
    el("empty").hidden = false;
    el("dimensions").textContent = "512 dots · 180 dpi";
    status(error.message, true);
    el("retry").hidden = false;
  } finally {
    rendering = false;
    if (ticket !== version) {
      clearTimeout(timer);
      timer = setTimeout(renderLatest, 0);
    } else {
      el("viewport").setAttribute("aria-busy", "false");
      updateActions();
    }
  }
}
function fitOverview(image, grid) {
  const mat = el("mat");
  const padding = getComputedStyle(mat);
  const availableWidth = mat.clientWidth - parseFloat(padding.paddingLeft) - parseFloat(padding.paddingRight);
  const availableHeight = mat.clientHeight - parseFloat(padding.paddingTop) - parseFloat(padding.paddingBottom);
  const style = getComputedStyle(grid);
  const gap = parseFloat(style.columnGap);
  const labelHeight = parseFloat(style.lineHeight);
  const count = grid.children.length;
  const pageHeight = image.naturalHeight / count;
  const aspect = image.naturalWidth / pageHeight;
  // Try each row length. The limiting axis changes as the window and page count change.
  let bestColumns = 1, bestWidth = 0;
  for (let columns = 1; columns <= count; columns++) {
    const rows = Math.ceil(count / columns);
    const width = (availableWidth - (columns - 1) * gap) / columns;
    const height = (availableHeight - (rows - 1) * gap) / rows - labelHeight;
    const tileWidth = Math.min(width, height * aspect);
    if (tileWidth > bestWidth) {
      bestWidth = tileWidth;
      bestColumns = columns;
    }
  }
  const width = Math.max(1, Math.floor(bestWidth));
  grid.style.gridTemplateColumns = "repeat(" + bestColumns + ", " + width + "px)";
  grid.style.setProperty("--folio-height", Math.floor(width / aspect) + "px");
  const pixels = Math.min(image.naturalWidth, Math.ceil(width * window.devicePixelRatio));
  Array.from(grid.children).forEach((tile, index) => {
    const canvas = tile.firstElementChild;
    const height = Math.max(1, Math.round(pixels / aspect));
    if (canvas.width === pixels && canvas.height === height) return;
    canvas.width = pixels;
    canvas.height = height;
    canvas.getContext("2d").drawImage(image, 0, index * pageHeight, image.naturalWidth,
      pageHeight, 0, 0, pixels, height);
  });
}
function fitPreview() {
  const image = el("proof-image");
  if (!image || !image.naturalWidth || el("paper").hidden) return;
  const stage = el("viewport");
  const zoom = el("zoom").value;
  const grid = el("page-overview");
  const overview = isStrip() && zoom === "fit" && grid.childElementCount > 0;
  stage.classList.toggle("overview", overview);
  stage.setAttribute("aria-label", overview ? "Whole zine overview" : "Zine proof, scroll to inspect");
  grid.hidden = !overview;
  image.hidden = overview;
  if (overview) {
    fitOverview(image, grid);
    return;
  }
  const availableWidth = Math.max(1, stage.clientWidth - 36);
  const availableHeight = Math.max(1, stage.clientHeight - 36);
  let scale = Number(zoom) / 100;
  if (zoom === "width") scale = availableWidth / image.naturalWidth;
  if (zoom === "fit") scale = Math.min(availableWidth / image.naturalWidth, availableHeight / image.naturalHeight);
  image.style.width = Math.max(1, Math.floor(image.naturalWidth * scale)) + "px";
  image.style.imageRendering = scale >= 1 ? "pixelated" : "auto";
}
function filename(stem) {
  return (stem || "").replace(/[^a-zA-Z0-9_-]+/g, "-").replace(/^-+|-+$/g, "").slice(0, 64) || "thermal-zine";
}
function download(blob, name) {
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = name;
  document.body.append(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 60_000);
}
async function outputPNG(queue = false) {
  if (!proof || busy) return;
  if (queue && !session?.standalone_zine) return;
  const current = proof;
  const title = isStrip() ? project.pages[0].title : page().title;
  const scope = isStrip() ? "Whole zine · " + project.pages.length + (project.pages.length === 1 ? " page" : " pages") : "Page " + (pageIndex + 1);
  const name = filename(title) + (isStrip() ? "-strip" : "-p" + pad(pageIndex + 1)) + ".png";
  busy = true;
  updateActions();
  try {
    const blob = await (await responseOf(await fetch(current.download_url, {cache: "no-store"}))).blob();
    if (current !== proof) return;
    if (queue) {
      await printQueue.add({title: title || "Untitled zine", scope, png: await readDataURL(blob)});
      status("Added to print queue");
    } else {
      download(blob, name);
      status("Saved " + name);
    }
  } catch (error) {
    if (error.status === 409 || error.status === 401) { proof = null; el("retry").hidden = false; }
    status(error.message, true);
  } finally { busy = false; updateActions(); }
}
async function printProof() {
  if (!proof || session.standalone_zine || !session.printer_name || busy) return;
  if (!printIntent) {
    const bytes = crypto.getRandomValues(new Uint8Array(16));
    printIntent = {proof_id: proof.proof_id, request_id: Array.from(bytes, x => x.toString(16).padStart(2, "0")).join("")};
  }
  busy = true;
  updateActions();
  el("print").textContent = "Sending…";
  status("Submitting to " + session.printer_name + "…");
  try {
    const result = await post("/api/print", printIntent);
    status("Queued · " + result.job_id);
    printed = true;
    printIntent = null;
  } catch (error) {
    if (error.status === 502) {
      // The server records spooler outcomes. A fresh attempt must be intentional.
      printed = true;
      printIntent = null;
    }
    if (error.status === 409 || error.status === 401) {
      proof = null;
      printIntent = null;
      el("retry").hidden = false;
    }
    status(error.message + " Check the printer queue before retrying.", true);
  } finally { busy = false; updateActions(); }
}

function fail(message) { throw new Error(message); }
function dataSize(url) {
  const comma = url.indexOf(",");
  const base64 = url.length - comma - 1;
  return base64 * 3 / 4 - (url.endsWith("==") ? 2 : url.endsWith("=") ? 1 : 0);
}
function validateProject(candidate) {
  if (!candidate || candidate.version !== 1 || !Array.isArray(candidate.pages) ||
      !candidate.pages.length || candidate.pages.length > MAX_PAGES ||
      !candidate.assets || Array.isArray(candidate.assets) || typeof candidate.assets !== "object") {
    fail("Open a version 1 zine project with 1–12 pages.");
  }
  const assets = Object.entries(candidate.assets);
  if (assets.length > 32) fail("Use up to 32 uploaded images per project.");
  let total = 0;
  for (const [id, url] of assets) {
    if (!/^upload-[A-Za-z0-9_-]{1,56}$/.test(id) || typeof url !== "string" ||
        !/^data:image\/(?:jpeg|png|webp);base64,[A-Za-z0-9+/]+={0,2}$/.test(url) || dataSize(url) > MiB) {
      fail("An uploaded image in this project is invalid or exceeds 1 MiB.");
    }
    total += dataSize(url);
  }
  if (total > 8 * MiB) fail("Uploaded images must total 8 MiB or less.");
  function readText(value, limit) {
    if (typeof value !== "string" || Array.from(value).length > limit ||
        /[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\ud800-\udfff]/u.test(value)) fail("The project contains invalid page text.");
    return value;
  }
  function readPanel(p) {
    if (!p || typeof p.asset !== "string" || !(Object.hasOwn(frames, p.asset) || Object.hasOwn(candidate.assets, p.asset))) {
      fail("A panel references an unknown image.");
    }
    if (!p.settings || typeof p.settings !== "object" || Array.isArray(p.settings) ||
        Object.keys(p.settings).some(key => !Object.hasOwn(toneDefaults, key))) fail("Invalid panel tone settings.");
    const defaults = p.settings.mode === "sauvola" ? {...toneDefaults, ...shadedDocumentTones} : toneDefaults;
    const settings = {...defaults, ...p.settings};
    if (!toneModes.has(settings.mode) ||
        typeof settings.invert !== "boolean" || typeof settings.auto_levels !== "boolean") fail("Invalid panel tone settings.");
    for (const [key,[min,max]] of Object.entries(ranges)) {
      if (!Number.isInteger(settings[key]) || settings[key] < min || settings[key] > max) fail("Invalid " + key + " setting.");
    }
    const item = {asset: p.asset, caption: readText(p.caption, 72), settings};
    if (p.framing !== undefined) {
      if (!p.framing || Array.isArray(p.framing) || typeof p.framing !== "object" ||
          Object.keys(p.framing).some(key => !Object.hasOwn(centered, key))) fail("Invalid image framing.");
      const framing = {...centered, ...p.framing};
      if (![0,90,180,270].includes(framing.rotation) || [framing.x,framing.y].some(
        n => !Number.isInteger(n) || n < 0 || n > 100)) fail("Invalid image framing.");
      item.framing = framing;
    }
    return item;
  }
  const pages = candidate.pages.map(p => {
    if (!p || !Object.hasOwn(catalog,p.template) || !Array.isArray(p.panels) ||
        p.panels.length !== catalog[p.template].panels.length) fail("Invalid template or panel count.");
    const item = {template:p.template, title:readText(p.title,64), subtitle:readText(p.subtitle,160), panels:p.panels.map(readPanel)};
    if (p.labels !== undefined) {
      if (!p.labels || Array.isArray(p.labels) || typeof p.labels !== "object") fail("Invalid page labels.");
      const fields = labelFields[p.template];
      for (const [key, value] of Object.entries(p.labels)) {
        if (!Object.hasOwn(fields, key)) fail("Unknown label for this template.");
        readText(value, fields[key].max_length);
        if (value.search(invalidLabelCharacters) !== -1) fail("Page labels must be single-line text.");
      }
      item.labels = p.labels;
    }
    return item;
  });
  return {version: 1, pages, assets: candidate.assets};
}
async function openProject(file) {
  if (!file || busy) return;
  busy = true;
  updateActions();
  try {
    if (file.size > 12 * MiB) fail("Choose a project JSON file under 12 MiB.");
    let json;
    try { json = JSON.parse(await file.text()); } catch { fail("Choose a readable zine project JSON file."); }
    const next = validateProject(json);
    snapshot("open project");
    project = next;
    pageIndex = panelIndex = 0;
    dirty = false;
    showPage();
    invalidate();
  } catch (error) { status(error.message, true); }
  finally { busy = false; updateActions(); }
}
function readDataURL(blob) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(reader.result);
    reader.onerror = () => reject(new Error("The image could not be read."));
    reader.readAsDataURL(blob);
  });
}
async function canEmbedOriginalPNG(file) {
  if (file.size < 24 || file.size > MiB) return false;
  // Read the PNG signature and IHDR dimensions regardless of the file picker's MIME type.
  const header = new DataView(await file.slice(0, 24).arrayBuffer());
  return header.getUint32(0) === 0x89504e47 && header.getUint32(4) === 0x0d0a1a0a &&
    header.getUint32(8) === 13 && header.getUint32(12) === 0x49484452 &&
    header.getUint32(16) * header.getUint32(20) <= 4_000_000;
}
async function encodePhoto(file, entries, remainingBytes) {
  if (file.size > 32 * MiB) fail("Choose an image of 32 MiB or smaller.");
  const originalPNG = await canEmbedOriginalPNG(file);
  const source = await readDataURL(originalPNG ? file.slice(0, file.size, "image/png") : file);
  const image = new Image();
  image.src = source;
  try { await image.decode(); } catch { fail("Choose a PNG, JPEG, WebP or another browser-readable photo."); }
  if (image.naturalWidth * image.naturalHeight > 64e6) fail("Choose an image of 64 megapixels or smaller.");
  if (originalPNG && (file.size <= remainingBytes || entries.some(([,url]) => url === source))) {
    return source;
  }
  const canvas = document.createElement("canvas");
  // Use a transparency-capable encoder for artwork, preserving transparent paper.
  const type = file.type === "image/jpeg" ? "image/jpeg" : "image/webp";
  let scale = Math.min(1, 1600 / Math.max(image.naturalWidth, image.naturalHeight));
  for (;;) {
    canvas.width = Math.max(1, Math.round(image.naturalWidth * scale));
    canvas.height = Math.max(1, Math.round(image.naturalHeight * scale));
    const context = canvas.getContext("2d");
    context.imageSmoothingQuality = "high";
    context.drawImage(image, 0, 0, canvas.width, canvas.height);
    const blob = await new Promise(resolve => canvas.toBlob(resolve, type, .88));
    if (!blob) fail("The browser could not prepare this image.");
    if (blob.size <= MiB) return readDataURL(blob);
    scale *= .72;
  }
}
async function upload(file) {
  if (!file || busy) return;
  busy = true;
  updateActions();
  // Disable output actions while preparing a replacement, including on failure.
  status("Preparing image…");
  try {
    const entries = Object.entries(project.assets);
    const remainingBytes = entries.reduce((remaining,[,value]) => remaining - dataSize(value), 8 * MiB);
    const url = await encodePhoto(file, entries, remainingBytes);
    let key = entries.find(([,value]) => value === url)?.[0];
    if (!key) {
      if (entries.length >= 32 || dataSize(url) > remainingBytes) {
        fail("The project is full. Remove unused uploads or use a smaller image.");
      }
      const stem = filename(file.name.replace(/\.[^.]*$/, "")).slice(0, 46);
      key = "upload-" + stem;
      let suffix = 1;
      while (Object.hasOwn(project.assets, key)) key = "upload-" + stem + "-" + (++suffix);
      project.assets[key] = url;
    }
    panel().asset = key;
    if (failedUpload?.panel === panel()) failedUpload = null;
    showPanel();
    edited();
  } catch (error) {
    failedUpload = {panel: panel(), message: error.message};
    invalidate();
  }
  finally { busy = false; updateActions(); }
}
function changeSequence(kind) {
  snapshot(kind === "add" ? "added page" : kind === "remove" ? "removed page" : "page move");
  if (kind === "add") {
    project.pages.splice(pageIndex + 1, 0, clone(catalog[page().template]));
    pageIndex++;
  } else if (kind === "remove") {
    project.pages.splice(pageIndex, 1);
    pageIndex = Math.min(pageIndex, project.pages.length - 1);
  } else {
    const next = pageIndex + (kind === "earlier" ? -1 : 1);
    [project.pages[pageIndex],project.pages[next]] = [project.pages[next],project.pages[pageIndex]];
    pageIndex = next;
  }
  panelIndex = 0;
  dirty = true;
  showPage();
  invalidate();
}
el("page-select").onchange = () => {
  pageIndex = Number(el("page-select").value);
  panelIndex = 0;
  showPage();
  if (!isStrip()) invalidate();
};
el("template").onchange = () => {
  snapshot("template change");
  project.pages[pageIndex] = clone(catalog[el("template").value]);
  panelIndex = 0;
  dirty = true;
  showPage();
  invalidate();
};
el("undo").onclick = () => {
  ({project,pageIndex,panelIndex} = undo);
  undo = null;
  dirty = true;
  showPage();
  invalidate();
};
for (const [id,kind] of [["add-page","add"],["remove-page","remove"],["earlier","earlier"],["later","later"]]) {
  el(id).onclick = () => changeSequence(kind);
}
el("title").oninput = () => { page().title = el("title").value; pageChoices(); edited(); };
el("subtitle").oninput = () => { page().subtitle = el("subtitle").value; edited(); };
el("panel-select").onchange = () => { panelIndex = Number(el("panel-select").value); showPanel(); };
el("caption").oninput = () => { panel().caption = el("caption").value; panelChoices(); edited(); };
el("asset").onchange = () => {
  panel().asset = el("asset").value;
  if (failedUpload?.panel === panel()) failedUpload = null;
  panelChoices();
  showPanel();
  edited();
};
for (const [id,key] of [["focus-x","x"],["focus-y","y"],["panel-rotation","rotation"]]) {
  el(id).oninput = () => {
    panel().framing = {...centered, ...panel().framing, [key]:Number(el(id).value)};
    if (key !== "rotation") el(id + "-value").value = el(id).value + "%";
    edited();
  };
}
el("mode").onchange = () => {
  const settings = panel().settings;
  settings.mode = el("mode").value;
  if (settings.mode === "sauvola") Object.assign(settings, shadedDocumentTones);
  showPanel();
  edited();
};
el("auto").onchange = () => { panel().settings.auto_levels = el("auto").checked; edited(); };
el("invert").onchange = () => { panel().settings.invert = el("invert").checked; edited(); };
for (const key of Object.keys(ranges)) {
  el(key).oninput = () => { panel().settings[key] = Number(el(key).value); showValues(); edited(); };
}
el("upload").onclick = () => el("panel-file").click();
el("panel-file").onchange = event => { const file = event.target.files[0]; event.target.value = ""; void upload(file); };
el("clean-assets").onclick = () => {
  const used = referencedAssets();
  for (const id of Object.keys(project.assets)) if (!used.has(id)) delete project.assets[id];
  showPanel();
  dirty = true;
  undo = null;
  updateActions();
  status("Removed unused uploads.");
};
el("open-project").onclick = () => el("project-file").click();
el("project-file").onchange = event => { const file = event.target.files[0]; event.target.value = ""; void openProject(file); };
el("save-project").onclick = () => {
  const name = filename(project.pages[0].title) + ".zine.json";
  download(new Blob([JSON.stringify(project,null,2) + "\n"], {type:"application/json"}), name);
  dirty = false;
  status("Saved " + name);
};
el("save-png").onclick = () => outputPNG();
el("add-to-queue").onclick = () => outputPNG(true);
el("print").onclick = event => { if (event.detail < 2) void printProof(); };
el("zoom").onchange = fitPreview;
el("scope").onchange = () => {
  const zoom = el("zoom");
  if (isStrip()) pageZoom = zoom.value;
  zoom.value = isStrip() ? "fit" : pageZoom;
  zoom.options[0].text = isStrip() ? "All pages" : "Fit proof";
  el("paper").hidden = true;
  el("empty").textContent = "Preparing the proof…";
  el("empty").hidden = false;
  el("viewport").scrollTo(0, 0);
  invalidate();
};
el("retry").onclick = () => {
  failedUpload = null;
  if (project) invalidate(); else start();
};
new ResizeObserver(fitPreview).observe(el("viewport"));
window.addEventListener("beforeunload", event => {
  if (dirty) { event.preventDefault(); event.returnValue = ""; }
});
async function start() {
  el("retry").hidden = true;
  try {
    await getSession();
    const data = await (await responseOf(await fetch("/api/zine/templates", {cache:"no-store"}))).json();
    catalog = data.templates;
    labelFields = data.label_fields;
    project = {version:1, pages:[clone(catalog["photographic-essay"])], assets:{}};
    if (matchMedia("(max-width: 720px)").matches) el("zoom").value = "width";
    setChoices(el("template"), Object.entries(templates), page().template);
    showPage();
    invalidate();
  } catch (error) {
    status(error.message, true);
    el("retry").hidden = false;
  }
}
start();
