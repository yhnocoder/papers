export async function currentGlossary(date: string) {
  const path = "/api/glossary/" + date;
  const cache = await window.caches?.open("papers-magazines").catch(() => undefined);
  if (!navigator.onLine) return (await cache?.match(path))?.json();
  try {
    const response = await fetch(path, { redirect: "error" });
    if (response.ok) {
      if (cache) void cache.put(path, response.clone()).catch(() => {});
      return response.json();
    }
  } catch {
    return (await cache?.match(path))?.json();
  }
}

export async function saveOffline(worker: string, date: string) {
  await navigator.serviceWorker.register(worker, { scope: "/" });
  await navigator.serviceWorker.ready;
  const cache = await caches.open("papers-magazines");
  const path = "/" + date;
  const page = await fetch(path, { redirect: "error" });
  if (!page.ok) throw new Error(`无法下载 ${path}`);
  const document = new DOMParser().parseFromString(await page.clone().text(), "text/html");
  const manifest = document.getElementById("resources")?.textContent;
  if (!manifest) throw new Error("本期缺少离线资源清单");
  const urls: string[] = JSON.parse(manifest);
  const saved = new Set((await cache.keys()).map((key) => new URL(key.url).pathname));
  const missing = urls.filter((url) => !saved.has(url));
  if (missing.some((url) => !/^\/(press|figures)\/[\w.-]+$/.test(url))) throw new Error("无效的离线资源路径");
  await cache.addAll(missing.map((url) => new Request(url, { redirect: "error" })));
  await cache.put(path, page);
}
