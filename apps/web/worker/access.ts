import { createRemoteJWKSet, jwtVerify } from "jose";

const localHostnames = new Set(["localhost", "127.0.0.1", "[::1]"]);
const keySets = new Map<string, ReturnType<typeof createRemoteJWKSet>>();

export interface AccessSettings {
  ACCESS_TEAM_DOMAIN: string;
  ACCESS_AUD: string;
}

function keySetOf(issuer: string): ReturnType<typeof createRemoteJWKSet> {
  let keySet = keySets.get(issuer);
  if (!keySet) {
    keySet = createRemoteJWKSet(new URL(`${issuer}/cdn-cgi/access/certs`));
    keySets.set(issuer, keySet);
  }
  return keySet;
}

export async function cameThroughAccess(request: Request, settings: AccessSettings): Promise<boolean> {
  if (!settings.ACCESS_TEAM_DOMAIN || !settings.ACCESS_AUD) {
    return localHostnames.has(new URL(request.url).hostname);
  }
  const token = request.headers.get("Cf-Access-Jwt-Assertion");
  if (!token) {
    return false;
  }
  const issuer = `https://${settings.ACCESS_TEAM_DOMAIN}`;
  try {
    await jwtVerify(token, keySetOf(issuer), { issuer, audience: settings.ACCESS_AUD });
    return true;
  } catch {
    return false;
  }
}
