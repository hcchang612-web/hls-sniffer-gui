const listEl = document.getElementById("list");
const statusEl = document.getElementById("status");
const selectedUrls = new Set();

function render(items) {
  listEl.innerHTML = "";
  if (!items.length) {
    listEl.textContent = "目前尚未攔截到 .m3u8 影片，請先播放影片。";
    return;
  }

  for (const item of items) {
    const row = document.createElement("label");
    row.className = "item";

    const cb = document.createElement("input");
    cb.type = "checkbox";
    cb.checked = selectedUrls.has(item.url);
    cb.addEventListener("change", () => {
      if (cb.checked) selectedUrls.add(item.url);
      else selectedUrls.delete(item.url);
    });

    const img = document.createElement("img");
    img.className = "thumb";
    img.src = item.poster || "";
    img.alt = item.title || "";

    const meta = document.createElement("div");
    meta.className = "meta";
    meta.innerHTML = `<div class="title">${item.title}</div><div class="url">${item.url}</div>`;

    row.append(cb, img, meta);
    listEl.appendChild(row);
  }
}

async function load() {
  const { capturedItems = [] } = await chrome.storage.local.get("capturedItems");
  render(capturedItems);
}

document.getElementById("sendBtn").addEventListener("click", async () => {
  const { capturedItems = [] } = await chrome.storage.local.get("capturedItems");
  const chosen = capturedItems.filter((x) => selectedUrls.has(x.url));
  if (!chosen.length) {
    statusEl.textContent = "請先勾選至少一部影片。";
    return;
  }
  statusEl.textContent = `傳送中 (${chosen.length})...`;
  const resp = await chrome.runtime.sendMessage({ type: "SEND_SELECTED", items: chosen });
  const okCount = (resp?.results || []).filter((r) => r.ok).length;
  statusEl.textContent = `已送出 ${okCount}/${chosen.length} 筆至本機下載器。`;
});

document.getElementById("clearBtn").addEventListener("click", async () => {
  selectedUrls.clear();
  await chrome.storage.local.set({ capturedItems: [] });
  render([]);
  statusEl.textContent = "已清空。";
});

load();