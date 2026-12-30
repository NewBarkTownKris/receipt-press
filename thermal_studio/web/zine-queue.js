"use strict";

// Queue records contain finished PNGs, so they outlive the temporary server proof.
const printQueue = (() => {
  const byId = id => document.getElementById(id);
  const dialog = byId("queue-dialog");
  const sheets = byId("queue-print-pages");
  const list = byId("queue-list");
  const message = byId("queue-message");
  const print = byId("print-queue");
  const temporary = new Map();
  let nextId = 0, database, channel, view = 0;

  function openDatabase() {
    return new Promise((resolve, reject) => {
      const request = indexedDB.open("thermal-zine-print-queue", 1);
      request.onupgradeneeded = () => request.result.createObjectStore("items", {
        keyPath: "id", autoIncrement: true,
      });
      request.onsuccess = () => resolve(request.result);
      request.onerror = () => reject(request.error);
    }).catch(() => {
      byId("queue-storage").textContent = "Browser storage is unavailable. This queue lasts until you leave this tab.";
      return null;
    });
  }

  // Transactions are atomic across tabs. Announce success only after commit.
  async function records(action, value) {
    const db = await database;
    if (!db) {
      if (action === "add") {
        const id = ++nextId;
        temporary.set(id, {...value, id});
      }
      if (action === "delete") temporary.delete(value);
      if (action === "getAll") return [...temporary.values()];
      return temporary.size;
    }
    return new Promise((resolve, reject) => {
      const writing = action === "add" || action === "delete";
      const transaction = db.transaction("items", writing ? "readwrite" : "readonly");
      const store = transaction.objectStore("items");
      const request = writing ? store[action](value) : store[action]();
      transaction.oncomplete = () => resolve(request.result);
      transaction.onabort = () => reject(transaction.error || new Error("Could not update the print queue."));
    });
  }

  function row(item, index) {
    const entry = document.createElement("li");
    const preview = new Image();
    preview.src = item.png;
    preview.alt = "";
    const copy = document.createElement("div");
    const title = document.createElement("strong");
    title.textContent = item.title;
    const detail = document.createElement("small");
    detail.textContent = item.scope;
    copy.append(title, detail);
    const remove = document.createElement("button");
    remove.textContent = "Remove";
    remove.onclick = async () => {
      remove.disabled = true;
      print.disabled = true;
      try {
        await records("delete", item.id);
        channel?.postMessage("changed");
        await refresh();
        const buttons = list.querySelectorAll("button");
        (buttons[index] || buttons[index - 1] || byId("close-queue")).focus();
      } catch (error) {
        await refresh();
        message.textContent = error.message;
      }
    };
    entry.append(preview, copy, remove);
    return entry;
  }

  function printableItem(image) {
    const group = document.createElement("div");
    group.className = "print-item";
    // A long replaced element is indivisible in many print engines. Expose a
    // page break at each 720-dot folio without resampling the proof pixels.
    for (let y = 0; y < image.naturalHeight; y += 720) {
      const page = document.createElement("div");
      page.className = "print-page";
      const slice = image.cloneNode();
      slice.style.top = (-y * 25.4 / 180) + "mm";
      page.append(slice);
      group.append(page);
    }
    return group;
  }

  async function refresh() {
    const version = ++view;
    print.disabled = true;
    try {
      if (!dialog.open) {
        const count = await records("count");
        if (version === view) byId("queue-count").textContent = count;
        return;
      }
      const items = await records("getAll");
      if (version !== view) return;
      byId("queue-count").textContent = items.length;
      list.replaceChildren(...items.map(row));
      sheets.replaceChildren();
      message.textContent = items.length ? "" : "Your print queue is empty.";
      const previews = [...list.querySelectorAll("img")];
      await Promise.all(previews.map(image => image.decode()));
      if (version !== view) return;
      sheets.replaceChildren(...previews.map(printableItem));
      print.disabled = !items.length;
    } catch {
      if (version === view) message.textContent = "Couldn't load the print queue. Close it and try again.";
    }
  }

  function start() {
    if (database) return;
    database = openDatabase();
    try {
      channel = new BroadcastChannel("thermal-zine-queue-changes");
      channel.onmessage = refresh;
    } catch {
      // Restricted browsers still refresh their queue whenever it is opened.
    }
    byId("open-queue").onclick = () => {
      dialog.showModal();
      document.body.classList.add("queue-open");
      refresh();
    };
    byId("close-queue").onclick = () => dialog.close();
    dialog.onclose = () => {
      document.body.classList.remove("queue-open");
      sheets.replaceChildren();
      list.replaceChildren();
      refresh();
    };
    print.onclick = () => window.print();
    refresh();
  }

  async function add(item) {
    try {
      await records("add", item);
    } catch {
      throw new Error("Couldn't store this proof. Remove an item from your queue or export the PNG.");
    }
    channel?.postMessage("changed");
    await refresh();
  }
  return {start, add};
})();
