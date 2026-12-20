const CAPTURE_ENDPOINT = "http://127.0.0.1:17890/capture";
const HOST_NAME = "com.local.hls_launcher";
const tabHeaders = new Map();

function isStreamUrl(url) {
  const lower = (url || "").toLowerCase();
  if (lower.includes("/_/js/") || lower.includes(".js") || lower.includes(".css")) return false;
  if (lower.includes("/hls_playlist/")) return false;
  return lower.includes(".m3u8") || lower.includes("/hls_variant/");
}

function cleanTitle(rawTitle) {
  if (!rawTitle) return "";
  return rawTitle
    .replace(/\s*[-|–—]\s*(avple\.tv|avple|線上看|免費看).*$/i, "")
    .trim();
}

async function upsertCapturedItem(item) {
  const { capturedItems = [] } = await chrome.storage.local.get("capturedItems");
  const idx = capturedItems.findIndex((x) => x.url === item.url);
  if (idx >= 0) {
    capturedItems[idx] = {
      ...capturedItems[idx],
      ...item,
      title: item.title || capturedItems[idx].title,
      poster: item.poster || capturedItems[idx].poster
    };
  } else {
    capturedItems.unshift(item);
  }
  await chrome.storage.local.set({ capturedItems: capturedItems.slice(0, 100) });
}

chrome.webRequest.onBeforeSendHeaders.addListener(
  (details) => {
    if (details.tabId < 0) return;
    const headers = details.requestHeaders || [];
    let referer = "";
    let origin = "";
    let userAgent = "";

    for (const h of headers) {
      const name = h.name.toLowerCase();
      if (name === "referer") referer = h.value || "";
      if (name === "origin") origin = h.value || "";
      if (name === "user-agent") userAgent = h.value || "";
    }

    tabHeaders.set(details.tabId, {
      referer,
      origin,
      userAgent: userAgent || navigator.userAgent
    });
  },
  { urls: ["<all_urls>"] },
  ["requestHeaders", "extraHeaders"]
);

chrome.webRequest.onCompleted.addListener(
  (details) => {
    if (!isStreamUrl(details.url)) return;

    const cached = tabHeaders.get(details.tabId) || {};
    const fallbackTitle = decodeURIComponent(details.url.split("/").pop()?.split("?")[0] || "未命名影片");
    const baseItem = {
      id: details.url,
      url: details.url,
      title: fallbackTitle,
      poster: "",
      referer: cached.referer || details.initiator || "",
      origin: cached.origin || details.initiator || "",
      userAgent: cached.userAgent || navigator.userAgent,
      capturedAt: new Date().toLocaleTimeString()
    };

    // 1. 先保證寫入 storage，不被後續抓標題/縮圖卡死
    upsertCapturedItem(baseItem).catch(() => {});

    // 2. 再非阻塞補抓分頁標題與縮圖
    if (details.tabId >= 0 && chrome.tabs?.get) {
      chrome.tabs.get(details.tabId, (tab) => {
        if (!chrome.runtime.lastError && tab?.title) {
          upsertCapturedItem({
            ...baseItem,
            title: cleanTitle(tab.title) || fallbackTitle
          }).catch(() => {});
        }
      });
    }

    if (details.tabId >= 0 && chrome.scripting?.executeScript) {
      chrome.scripting
        .executeScript({
          target: { tabId: details.tabId },
          func: () => {
            const og = document.querySelector('meta[property="og:image"]')?.content || "";
            const tw = document.querySelector('meta[name="twitter:image"]')?.content || "";
            const videoPoster = document.querySelector("video")?.getAttribute("poster") || "";
            return {
              title: document.title || "",
              poster: og || tw || videoPoster || ""
            };
          }
        })
        .then(([res]) => {
          const r = res?.result;
          if (!r) return;
          upsertCapturedItem({
            ...baseItem,
            title: cleanTitle(r.title) || fallbackTitle,
            poster: r.poster || ""
          }).catch(() => {});
        })
        .catch(() => {});
    }
  },
  { urls: ["<all_urls>"] }
);

async function postOne(item) {
  const res = await fetch(CAPTURE_ENDPOINT, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(item)
  });
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
}

async function ensureGuiRunning() {
  try {
    const probe = await fetch(CAPTURE_ENDPOINT, { method: "OPTIONS" });
    if (probe.ok || probe.status === 204) return true;
  } catch {}

  await new Promise((resolve) => {
    chrome.runtime.sendNativeMessage(HOST_NAME, { action: "launch" }, () => resolve());
  });

  for (let i = 0; i < 12; i++) {
    await new Promise((r) => setTimeout(r, 500));
    try {
      const check = await fetch(CAPTURE_ENDPOINT, { method: "OPTIONS" });
      if (check.ok || check.status === 204) return true;
    } catch {}
  }
  return false;
}

chrome.runtime.onMessage.addListener((msg, _sender, sendResponse) => {
  if (msg?.type !== "SEND_SELECTED") return;
  (async () => {
    const ready = await ensureGuiRunning();
    const results = [];
    for (const item of msg.items || []) {
      try {
        if (!ready) throw new Error("GUI 啟動逾時");
        await postOne(item);
        results.push({ url: item.url, ok: true });
      } catch (err) {
        results.push({ url: item.url, ok: false, error: String(err) });
      }
    }
    sendResponse({ results });
  })();
  return true;
});

