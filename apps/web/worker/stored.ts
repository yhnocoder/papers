const contentTypes: Record<string, string> = {
  html: "text/html; charset=utf-8",
  css: "text/css; charset=utf-8",
  js: "text/javascript; charset=utf-8",
  json: "application/json",
  png: "image/png",
  svg: "image/svg+xml",
  webp: "image/webp",
  woff2: "font/woff2",
  pdf: "application/pdf",
};

export const unchanging = "private, max-age=31536000, immutable";
export const revalidated = "no-cache";

export function notFound(): Response {
  return new Response("Not found\n", { status: 404, headers: { "Content-Type": "text/plain; charset=utf-8" } });
}

export async function stored(request: Request, bucket: R2Bucket, key: string, cacheControl: string): Promise<Response> {
  const object = await bucket.get(key, { onlyIf: request.headers, range: request.headers });
  if (!object) {
    return notFound();
  }
  const headers = new Headers({
    "Content-Type": contentTypes[key.slice(key.lastIndexOf(".") + 1)] ?? "application/octet-stream",
    "Cache-Control": cacheControl,
    ETag: object.httpEtag,
    "Accept-Ranges": "bytes",
  });
  if (!("body" in object)) {
    return new Response(null, { status: 304, headers });
  }
  if (object.range && "offset" in object.range && object.range.length !== undefined && object.range.length < object.size) {
    const first = object.range.offset ?? 0;
    headers.set("Content-Range", `bytes ${first}-${first + object.range.length - 1}/${object.size}`);
    return new Response(object.body, { status: 206, headers });
  }
  return new Response(object.body, { headers });
}
