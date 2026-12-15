"use strict";

const el = id => document.getElementById(id);
const defaults = {scale_percent: 100, darkness: 0, contrast: 100, threshold: 128, mode: "photo", rotation: 0, auto_levels: true, invert: false};
const ranges = {scale_percent: "width", darkness: "darkness", contrast: "contrast", threshold: "threshold"};
const hints = {
  photo: "Smooth shading for photographs and gradients.",
  ordered: "A regular dot pattern for shaded illustrations.",
  threshold: "A sharp cutoff for logos, lettering and line art.",
};
const levels = [25, 50, 75, 100, 150, 200, 300, 400];
const dpi = 180;
const dotsPerMm = dpi / 25.4;
const rollWidth = 80 * dotsPerMm;
const viewport = el("viewport");
const paper = el("paper");
let session;
let source;
let proof;
let sourceChange;
let sourceFailed = false;
let lastFile;
let revision = 0;
let timer;
let running = false;
let connecting = false;
let printing = false;
let saving = false;
let printIntent;
let lastJobProof;
let scale = 1;

function status(message, error = false) {
  el("status").textContent = message;
  el("status").classList.toggle("error", error);
}

function updateActions() {
  el("open").disabled = !session || printing;
  el("sample").disabled = !session || printing;
  el("controls").disabled = !session || printing || sourceFailed;
  el("save").disabled = !proof || saving || printing;
  el("print").disabled = !proof || !session?.printer_name || printing || saving;
  let printLabel = source?.name === "Tone test strip" ? "Print tone strip" : "Print image";
  if (proof && lastJobProof === proof.proof_id) printLabel = "Print again";
  if (proof && printIntent?.proof_id === proof.proof_id) printLabel = "Retry print request";
  el("print").textContent = printing ? "Sending…" : printLabel;
}

function setSource(details) {
  source = details;
  el("source-name").textContent = details.name;
  el("source-name").title = details.name;
  el("source-size").textContent = details.width.toLocaleString() + " × " + details.height.toLocaleString() + " px";
}

function settings() {
  const result = {
    mode: el("mode").value, rotation: el("rotation").valueAsNumber,
    auto_levels: el("auto").checked, invert: el("invert").checked,
  };
  for (const [key, id] of Object.entries(ranges)) result[key] = el(id).valueAsNumber;
  return result;
}

function readouts() {
  for (const [key, id] of Object.entries(ranges)) {
    const value = el(id).valueAsNumber;
    const prefix = id === "darkness" && value > 0 ? "+" : "";
    const suffix = key === "scale_percent" || key === "contrast" ? "%" : "";
    el(id + "-output").value = prefix + value + suffix;
  }
  const mode = el("mode").value;
  el("threshold-setting").hidden = mode !== "threshold";
  el("mode-hint").textContent = hints[mode];
}

function applySettings(values) {
  for (const [key, id] of Object.entries(ranges)) {
    el(id).value = Number.isInteger(values[key]) ? values[key] : defaults[key];
  }
  el("auto").checked = typeof values.auto_levels === "boolean" ? values.auto_levels : defaults.auto_levels;
  el("invert").checked = values.invert === true;
  el("mode").value = Object.hasOwn(hints, values.mode) ? values.mode : defaults.mode;
  el("rotation").value = 0;
  readouts();
}

function savePreferences() {
  const values = settings();
  delete values.rotation;
  try { localStorage.setItem("receipt-press-settings", JSON.stringify(values)); } catch { /* Storage can be disabled. */ }
}

async function checkResponse(response) {
  if (response.ok) return response;
  const content = await response.json().catch(() => ({}));
  const error = new Error(content.error || "The server could not complete the request (" + response.status + ").");
  error.status = response.status;
  throw error;
}

async function post(path, body, headers = {}) {
  const response = await fetch(path, {
    method: "POST", headers: {"X-Receipt-CSRF": session.csrf, ...headers}, body, cache: "no-store",
  });
  return (await checkResponse(response)).json();
}

function postJSON(path, value) {
  return post(path, JSON.stringify(value), {"Content-Type": "application/json"});
}

function clearPaper(message) {
  paper.hidden = true;
  paper.querySelector("img")?.remove();
  el("stage-message").textContent = message;
  el("stage-message").hidden = false;
  el("dimensions").textContent = "80 mm roll · 180 dpi";
  viewport.classList.remove("pannable");
  el("zoom-in").disabled = el("zoom-out").disabled = true;
}

function failure(error, fallback) {
  if ([401, 403, 409].includes(error.status)) {
    session = null;
    proof = null;
    el("retry").textContent = "Reconnect";
    el("retry").hidden = false;
    clearPaper("Reconnect to load the current image.");
  }
  status(error instanceof TypeError ? fallback : error.message, true);
  updateActions();
}

async function loadPreview(url, description) {
  const image = new Image();
  image.alt = description;
  image.draggable = false;
  // Keep the previously displayed proof intact until the replacement has decoded.
  await new Promise((resolve, reject) => {
    image.onload = resolve;
    image.onerror = () => reject(new Error("Could not load the preview. Open the image again to retry."));
    image.src = url;
  });
  if (image.decode) await image.decode();
  return image;
}

async function showView() {
  const current = proof;
  if (!current) return;
  const view = el("view").value;
  try {
    if (view === "original" && !current.original) {
      current.original = loadPreview(current.original_url, "Original image at the selected print size");
    }
    const image = view === "print" ? current.image : await current.original;
    if (proof !== current || view !== el("view").value) return;
    const previous = paper.querySelector("img");
    if (previous !== image) {
      if (previous) previous.replaceWith(image);
      else paper.append(image);
    }
    el("stage-message").hidden = true;
    paper.hidden = false;
    layoutPreview();
  } catch (error) {
    if (proof !== current || view !== el("view").value) return;
    current.original = null;
    el("view").value = "print";
    await showView();
    status(error.message, true);
  }
}

function measure(current) {
  return (current.image_width / dotsPerMm).toFixed(1) + " × " + (current.height / dotsPerMm).toFixed(1)
    + " mm · " + current.image_width + " × " + current.height.toLocaleString() + " dots";
}

function layoutPreview() {
  if (!proof || paper.hidden) return;
  const style = getComputedStyle(el("mat"));
  const availableWidth = Math.max(1, viewport.clientWidth - 2 * parseFloat(style.paddingLeft) - 1);
  const availableHeight = Math.max(1, viewport.clientHeight - 2 * parseFloat(style.paddingTop) - 1);
  const widthScale = availableWidth / rollWidth;
  const zoom = el("zoom").value;
  if (zoom === "fit") scale = Math.min(widthScale, availableHeight / (proof.height + 18));
  else if (zoom === "width") scale = widthScale;
  else scale = Number(zoom) / 100;
  paper.style.width = rollWidth * scale + "px";
  paper.style.height = (proof.height + 18) * scale + "px";
  paper.style.padding = 9 * scale + "px " + ((rollWidth - proof.width) / 2) * scale + "px";
  const image = paper.querySelector("img");
  if (image) image.style.imageRendering = scale >= 1 ? "pixelated" : "auto";

  const ruler = el("ruler");
  ruler.style.top = 9 * scale + "px";
  const step = [10, 20, 50, 100, 200, 500, 1000].find(mm => mm * dotsPerMm * scale >= 24) || 2000;
  const ticks = document.createDocumentFragment();
  for (let mm = 0; mm <= proof.height / dotsPerMm; mm += step) {
    const tick = document.createElement("span");
    tick.style.top = mm * dotsPerMm * scale + "px";
    tick.textContent = mm === 0 ? "0 mm" : String(mm);
    ticks.append(tick);
  }
  ruler.replaceChildren(ticks);
  el("zoom-out").disabled = scale <= levels[0] / 100 + .00001;
  el("zoom-in").disabled = scale >= levels[levels.length - 1] / 100 - .00001;
  viewport.classList.toggle("pannable", viewport.scrollWidth > viewport.clientWidth + 1 || viewport.scrollHeight > viewport.clientHeight + 1);
}

function applyZoom(mode, x, y) {
  el("zoom").value = mode;
  if (!proof) return;
  const area = viewport.getBoundingClientRect();
  x ??= area.left + area.width / 2;
  y ??= area.top + area.height / 2;
  const before = paper.getBoundingClientRect();
  const fx = (x - before.left) / before.width;
  const fy = (y - before.top) / before.height;
  layoutPreview();
  const after = paper.getBoundingClientRect();
  viewport.scrollLeft += after.left + fx * after.width - x;
  viewport.scrollTop += after.top + fy * after.height - y;
}

function stepZoom(direction, x, y) {
  const percent = Math.round(scale * 10000) / 100;
  const step = direction > 0 ? levels.find(n => n > percent) : levels.slice().reverse().find(n => n < percent);
  if (step) applyZoom(String(step), x, y);
}

function invalidate(message = "Updating preview…", delay = 140) {
  revision++;
  proof = null;
  printIntent = null;
  lastJobProof = null;
  viewport.setAttribute("aria-busy", "true");
  status(message);
  updateActions();
  clearTimeout(timer);
  timer = setTimeout(() => { timer = null; void renderLatest(); }, delay);
}

async function renderLatest() {
  if (running || timer || !session || sourceFailed) return;
  running = true;
  const ticket = revision;
  const change = sourceChange;
  sourceChange = null;
  let replacingSource = Boolean(change);
  try {
    if (change) {
      const data = change.file
        ? await post("/api/image", change.file, {"Content-Type": "application/octet-stream", "X-Image-Name": encodeURIComponent(change.file.name)})
        : await post("/api/sample", null);
      lastFile = change.file || null;
      setSource(data.source);
      replacingSource = false;
    }
    if (ticket !== revision) return;
    if (!source) throw new Error("Open an image or select the tone strip to begin.");
    if (!el("rotation").validity.valid) throw new Error("Enter an angle from −180° to 180° in steps of 0.1°.");
    const data = await postJSON("/api/render", {source_id: source.id, settings: settings()});
    if (ticket !== revision) return;
    const image = await loadPreview(data.preview_url, "Black and white receipt ready for printing");
    if (ticket !== revision) return;
    proof = {...data, image};
    el("dimensions").textContent = measure(data);
    await showView();
    if (ticket !== revision) return;
    status(session.printer_name ? "Ready to print" : "Printer unconfigured. PNG export is available.");
  } catch (error) {
    // A slider event during a failed upload must never render the previous file
    // and silently re-enable Print under the new file selection.
    if (replacingSource && !sourceChange) {
      sourceFailed = true;
      clearTimeout(timer);
      timer = null;
      el("retry").textContent = "Restore preview";
      el("retry").hidden = !source;
    } else if (ticket !== revision) return;
    proof = null;
    clearPaper("Preview unavailable");
    failure(error, "Could not reach Receipt Press. Check the connection and try again.");
  } finally {
    running = false;
    if (ticket === revision || sourceFailed) viewport.setAttribute("aria-busy", "false");
    updateActions();
    if (ticket !== revision && !timer) void renderLatest();
  }
}

function choose(file) {
  if (!session || printing) return;
  if (file && file.size > 32 * 1024 * 1024) {
    // Invalidate the existing proof just as for a server-side upload rejection.
    sourceFailed = true;
    sourceChange = null;
    invalidate("Opening image…", 0);
    clearPaper("This file is too large.");
    el("retry").textContent = "Restore preview";
    el("retry").hidden = !source;
    status("Choose an image of 32 MiB or smaller.", true);
    viewport.setAttribute("aria-busy", "false");
    return;
  }
  sourceFailed = false;
  el("retry").hidden = true;
  sourceChange = {file};
  el("rotation").value = 0;
  el("view").value = "print";
  el("zoom").value = "fit";
  clearPaper(file ? "Opening image…" : "Opening tone strip…");
  invalidate(file ? "Uploading image…" : "Opening tone strip…", 0);
}

async function connect() {
  if (connecting) return;
  connecting = true;
  el("retry").hidden = true;
  status("Connecting…");
  try {
    const data = await checkResponse(await fetch("/api/session", {cache: "no-store"}));
    session = await data.json();
    sourceFailed = false;
    el("printer-label").textContent = session.printer_name
      ? "Epson TM-T70II · " + session.printer_name : "Epson TM-T70II · 80 mm roll";
    if (session.source) {
      setSource(session.source);
      invalidate();
    } else {
      source = null;
      choose(lastFile);
    }
  } catch (error) {
    session = null;
    el("retry").textContent = "Reconnect";
    el("retry").hidden = false;
    clearPaper("Connection unavailable");
    failure(error, "Could not reach Receipt Press. Reconnect to try again.");
  } finally {
    connecting = false;
    updateActions();
  }
}

async function submit() {
  if (!proof || printing || saving || !session?.printer_name) return;
  const current = proof;
  if (!printIntent || printIntent.proof_id !== current.proof_id) {
    const bytes = crypto.getRandomValues(new Uint8Array(16));
    const request_id = Array.from(bytes, value => value.toString(16).padStart(2, "0")).join("");
    printIntent = {proof_id: current.proof_id, request_id};
  }
  printing = true;
  updateActions();
  el("view").value = "print";
  await showView();
  status("Sending receipt to the printer…");
  try {
    const result = await postJSON("/api/print", printIntent);
    lastJobProof = current.proof_id;
    printIntent = null;
    status("Queued · " + result.job_id);
  } catch (error) {
    if (error.status === 502) {
      // CUPS answered this attempt. A later explicit reprint is a fresh request.
      lastJobProof = current.proof_id;
      printIntent = null;
    }
    failure(error, "Submission unconfirmed. Check the printer queue before trying again.");
  } finally {
    printing = false;
    updateActions();
  }
}

async function save() {
  if (!proof || saving || printing) return;
  const current = proof;
  const name = source.name === "Tone test strip" ? "tone-strip" : source.name.replace(/\.[^.]+$/, "");
  saving = true;
  updateActions();
  try {
    const response = await checkResponse(await fetch(current.download_url, {cache: "no-store"}));
    const url = URL.createObjectURL(await response.blob());
    const link = document.createElement("a");
    link.href = url;
    link.download = name + "-receipt.png";
    document.body.append(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 60_000);
    if (current === proof) status("Saved " + link.download);
  } catch (error) {
    if (current === proof) failure(error, "The download failed. Check the connection and try again.");
  } finally {
    saving = false;
    updateActions();
  }
}

for (const id of ["width", "rotation", "mode", "auto", "invert", "darkness", "contrast", "threshold"]) {
  el(id).addEventListener("input", () => { readouts(); savePreferences(); invalidate(); });
}
function turn(direction) {
  let angle = el("rotation").valueAsNumber || 0;
  angle = Math.round((angle + direction * 90) * 10) / 10;
  if (angle > 180) angle -= 360;
  if (angle < -180) angle += 360;
  el("rotation").value = angle;
  invalidate();
}
el("left").addEventListener("click", () => turn(-1));
el("right").addEventListener("click", () => turn(1));
el("reset").addEventListener("click", () => { applySettings(defaults); savePreferences(); invalidate(); });
el("open").addEventListener("click", () => el("file").click());
el("file").addEventListener("change", () => {
  const file = el("file").files[0];
  if (file) choose(file);
  el("file").value = "";
});
el("sample").addEventListener("click", () => choose(null));
el("retry").addEventListener("click", () => {
  if (!session) return void connect();
  sourceFailed = false;
  el("retry").hidden = true;
  invalidate("Restoring preview…", 0);
});
el("print").addEventListener("click", event => { if (event.detail < 2) void submit(); });
el("save").addEventListener("click", save);
el("view").addEventListener("change", showView);
el("zoom").addEventListener("change", () => applyZoom(el("zoom").value));
el("zoom-in").addEventListener("click", () => stepZoom(1));
el("zoom-out").addEventListener("click", () => stepZoom(-1));
new ResizeObserver(layoutPreview).observe(viewport);

let dragDepth = 0;
window.addEventListener("dragenter", event => {
  if (event.dataTransfer.types.includes("Files")) {
    event.preventDefault();
    dragDepth++;
    document.body.classList.add("file-over");
  }
});
window.addEventListener("dragover", event => {
  if (event.dataTransfer.types.includes("Files")) event.preventDefault();
});
window.addEventListener("dragleave", () => {
  dragDepth = Math.max(0, dragDepth - 1);
  if (!dragDepth) document.body.classList.remove("file-over");
});
window.addEventListener("drop", event => {
  if (!event.dataTransfer.types.includes("Files")) return;
  event.preventDefault();
  dragDepth = 0;
  document.body.classList.remove("file-over");
  if (event.dataTransfer.files.length === 1) choose(event.dataTransfer.files[0]);
  else status("Drop one image at a time.", true);
});

let drag;
viewport.addEventListener("pointerdown", event => {
  if (event.pointerType !== "mouse" || event.button !== 0 || !viewport.classList.contains("pannable")) return;
  drag = {x: event.clientX, y: event.clientY, left: viewport.scrollLeft, top: viewport.scrollTop};
  viewport.setPointerCapture(event.pointerId);
  viewport.classList.add("dragging");
  event.preventDefault();
});
viewport.addEventListener("pointermove", event => {
  if (!drag) return;
  viewport.scrollLeft = drag.left + drag.x - event.clientX;
  viewport.scrollTop = drag.top + drag.y - event.clientY;
});
viewport.addEventListener("lostpointercapture", () => { drag = null; viewport.classList.remove("dragging"); });
viewport.addEventListener("wheel", event => {
  if (!proof || !(event.ctrlKey || event.metaKey) || !event.deltaY) return;
  event.preventDefault();
  stepZoom(event.deltaY < 0 ? 1 : -1, event.clientX, event.clientY);
}, {passive: false});

let saved;
try { saved = JSON.parse(localStorage.getItem("receipt-press-settings")); } catch { /* Use defaults. */ }
applySettings({...defaults, ...saved});
void connect();
