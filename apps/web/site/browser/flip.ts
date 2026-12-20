const PW = 728;
const PH = 920;
const CORNER = 9;
const COLS = 80;
const ROWS = 24;
const SLOTS = 4;

function norm(v: readonly number[]): [number, number, number] {
  const l = Math.hypot(...v);
  return [v[0]! / l, v[1]! / l, v[2]! / l];
}

export const params = { duration: 750, bend: 3.2, soft: 0.4, late: 3, lag: -0.65, twist: 0.5, cam: 2600, key: 0.38, sky: 0.7, skyDir: 0.5, bounce: 0.18, trans: 0.9, sunR: 0.085, shadow: 0.75, dy: -12, L: norm([0.46, 0.34, 0.82]) };

export const ease = (x: number) => (x < 0.5 ? 0.5 * Math.pow(2 * x, 1.6) : 0.5 + 0.5 * (1 - Math.pow(1 - (2 * x - 1), 2.4)));
export const invEase = (y: number) => (y < 0.5 ? 0.5 * Math.pow(2 * y, 1 / 1.6) : 1 - 0.5 * Math.pow(2 - 2 * y, 1 / 2.4));

const HALF = (PH / 2).toFixed(1);

const VS_COMMON = `#version 300 es
precision highp float;
uniform vec2 uOrigin, uView; uniform float uK, uCam;
vec4 project(vec3 p){
  float w = (uCam - p.z) / uCam;
  vec2 px = uOrigin + uK * vec2(p.x, ${HALF} + (p.y - ${HALF}));
  vec2 c = uOrigin + uK * vec2(0.0, ${HALF});
  px = c + (px - c) / w;
  vec2 ndc = vec2(px.x / uView.x * 2.0 - 1.0, 1.0 - px.y / uView.y * 2.0);
  return vec4(ndc * w, -p.z / 4000.0 * w, w);
}`;
const LEAF_VS = `${VS_COMMON}
in vec3 aPos; in vec3 aNor; in vec2 aUv;
out vec3 vN; out vec2 vUv; out vec3 vP;
void main(){ vN = aNor; vUv = aUv; vP = aPos; gl_Position = project(aPos); }`;
const LEAF_FS = `#version 300 es
precision highp float;
uniform sampler2D uFront, uBack; uniform vec3 uL; uniform float uLift, uKey, uSky, uSkyDir, uBounce, uTrans, uCam;
in vec3 vN; in vec2 vUv; in vec3 vP; out vec4 o;
float lum(vec3 c){ return dot(c, vec3(0.2126, 0.7152, 0.0722)); }
float amb(vec3 n){ return uSky * (1.0 - uSkyDir + uSkyDir * (n.z * 0.5 + 0.5)); }
void main(){
  { vec2 d = vUv * vec2(${PW}.0, ${PH}.0), c = vec2(${PW - CORNER}.0, clamp(d.y, ${CORNER}.0, ${PH - CORNER}.0)); if (d.x > ${PW - CORNER}.0 && distance(d, c) > ${CORNER}.0) discard; }
  vec3 N = normalize(vN);
  vec2 fuv = vUv, buv = vec2(1.0 - vUv.x, vUv.y);
  vec3 me, other;
  if (gl_FrontFacing) { me = texture(uFront, fuv).rgb; other = texture(uBack, buv).rgb; }
  else { N = -N; me = texture(uBack, buv).rgb; other = texture(uFront, fuv).rgb; }
  float flatE = amb(vec3(0.0, 0.0, 1.0)) + uKey * uL.z;
  float nl = dot(N, uL);
  float ink = 1.0 - clamp(lum(other) / 0.85, 0.0, 1.0);
  me *= 1.0 - 0.04 * ink;
  float bent = (amb(N) + uKey * max(nl, 0.0)) / flatE;
  float e = mix(1.0, bent, uLift) + uBounce * uLift * (1.0 - 0.5 * max(nl, 0.0)) / flatE;
  e = e > 1.0 ? 1.0 + (e - 1.0) * mix(0.3, 1.0, uLift) : e;
  float back = uKey * max(-nl, 0.0) * uTrans * uLift;
  vec3 V = normalize(vec3(0.0, ${HALF}, uCam) - vP);
  float edge = (1.0 - smoothstep(0.0, 0.14, abs(dot(N, V)))) * uLift;
  vec3 lit = me * e + me * vec3(1.0, 0.9, 0.74) * back * (1.0 - 0.5 * ink) / flatE;
  lit = mix(lit, lit * (nl > 0.0 ? 1.1 : 0.7), edge);
  o = vec4(min(lit, 1.0), 1.0);
}`;
const CAST_VS = `#version 300 es
precision highp float;
in vec3 aPos; uniform vec3 uDir;
void main(){
  vec2 q = aPos.xy - aPos.z * uDir.xy / uDir.z;
  gl_Position = vec4(q.x / ${PW.toFixed(1)}, 1.0 - q.y / ${HALF}, 0.0, 1.0);
}`;
const CAST_FS = `#version 300 es
precision highp float; uniform float uW; out vec4 o; void main(){ o = vec4(uW); }`;
const SHADE_VS = `${VS_COMMON}
in vec2 aQ; out vec2 vQ;
void main(){ vQ = aQ; gl_Position = project(vec3((aQ.x * 2.0 - 1.0) * ${PW.toFixed(1)}, aQ.y * ${PH.toFixed(1)}, 0.0)); }`;
const SHADE_FS = `#version 300 es
precision highp float; uniform sampler2D uMap, uSkyMap; uniform float uStrength, uSunW, uSkyW; in vec2 vQ; out vec4 o;
float soft(sampler2D m, vec2 uv, float step, float sigma){
  vec2 px = step / vec2(textureSize(m, 0)); float s = 0.0, wsum = 0.0;
  for (int i = -4; i <= 4; i++) for (int j = -4; j <= 4; j++) { float w = exp(-float(i * i + j * j) / sigma); s += w * texture(m, uv + vec2(float(i), float(j)) * px).r; wsum += w; }
  return s / wsum;
}
void main(){
  vec2 uv = vec2(vQ.x, 1.0 - vQ.y);
  float a = clamp(soft(uMap, uv, 1.0, 5.0) * uSunW + soft(uSkyMap, uv, 1.0, 9.0) * uSkyW, 0.0, 1.0) * uStrength;
  o = vec4(vec3(0.0), a);
}`;

export interface Leaf {
  front: number;
  back: number;
  t: number;
  twist: number;
}

export interface Flip {
  readonly slots: number;
  load(key: number, url: string): Promise<WebGLTexture>;
  has(key: number): boolean;
  drop(key: number): void;
  render(leaves: readonly Leaf[]): void;
  clear(): void;
  resize(): void;
}

interface Program {
  p: WebGLProgram;
  u: Record<string, WebGLUniformLocation>;
}

interface Target {
  fbo: WebGLFramebuffer;
  map: WebGLTexture;
  w: number;
  h: number;
  lights: [number, number, number][];
  unit: number;
  gain: number;
}

export function createFlip(canvas: HTMLCanvasElement): Flip | null {
  const context = canvas.getContext("webgl2", { alpha: true, premultipliedAlpha: true, antialias: true, depth: true, stencil: false, powerPreference: "high-performance" });
  if (!context) return null;
  const gl: WebGL2RenderingContext = context;
  const P = params;
  const sh = (type: number, src: string) => {
    const s = gl.createShader(type)!;
    gl.shaderSource(s, src);
    gl.compileShader(s);
    if (!gl.getShaderParameter(s, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(s) ?? "shader");
    return s;
  };
  const prog = (vs: string, fs: string, attrs: string[]): Program => {
    const p = gl.createProgram();
    gl.attachShader(p, sh(gl.VERTEX_SHADER, vs));
    gl.attachShader(p, sh(gl.FRAGMENT_SHADER, fs));
    attrs.forEach((a, i) => gl.bindAttribLocation(p, i, a));
    gl.linkProgram(p);
    if (!gl.getProgramParameter(p, gl.LINK_STATUS)) throw new Error(gl.getProgramInfoLog(p) ?? "program");
    const u: Record<string, WebGLUniformLocation> = {};
    const n = gl.getProgramParameter(p, gl.ACTIVE_UNIFORMS) as number;
    for (let i = 0; i < n; i++) {
      const info = gl.getActiveUniform(p, i)!;
      u[info.name] = gl.getUniformLocation(p, info.name)!;
    }
    return { p, u };
  };
  const leaf = prog(LEAF_VS, LEAF_FS, ["aPos", "aNor", "aUv"]);
  const cast = prog(CAST_VS, CAST_FS, ["aPos"]);
  const shade = prog(SHADE_VS, SHADE_FS, ["aQ"]);

  const NV = (COLS + 1) * (ROWS + 1);
  const idx = new Uint16Array(COLS * ROWS * 6);
  for (let j = 0, k = 0; j < ROWS; j++)
    for (let i = 0; i < COLS; i++) {
      const a = j * (COLS + 1) + i;
      const b = a + 1;
      const c = a + COLS + 1;
      const d = c + 1;
      idx.set([a, c, b, b, c, d], k);
      k += 6;
    }
  const ibo = gl.createBuffer();
  const slots = Array.from({ length: SLOTS }, () => {
    const data = new Float32Array(NV * 8);
    const vao = gl.createVertexArray();
    gl.bindVertexArray(vao);
    const vbo = gl.createBuffer();
    gl.bindBuffer(gl.ARRAY_BUFFER, vbo);
    gl.bufferData(gl.ARRAY_BUFFER, data.byteLength, gl.DYNAMIC_DRAW);
    gl.enableVertexAttribArray(0);
    gl.vertexAttribPointer(0, 3, gl.FLOAT, false, 32, 0);
    gl.enableVertexAttribArray(1);
    gl.vertexAttribPointer(1, 3, gl.FLOAT, false, 32, 12);
    gl.enableVertexAttribArray(2);
    gl.vertexAttribPointer(2, 2, gl.FLOAT, false, 32, 24);
    gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, ibo);
    gl.bufferData(gl.ELEMENT_ARRAY_BUFFER, idx, gl.STATIC_DRAW);
    return { data, vao, vbo };
  });
  const qvao = gl.createVertexArray();
  gl.bindVertexArray(qvao);
  const qbo = gl.createBuffer();
  gl.bindBuffer(gl.ARRAY_BUFFER, qbo);
  gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([0, 0, 1, 0, 0, 1, 1, 1]), gl.STATIC_DRAW);
  gl.enableVertexAttribArray(0);
  gl.vertexAttribPointer(0, 2, gl.FLOAT, false, 0, 0);
  gl.bindVertexArray(null);

  const target = (w: number, h: number, unit: number): Target => {
    const fbo = gl.createFramebuffer();
    const map = gl.createTexture();
    const sten = gl.createRenderbuffer();
    gl.bindTexture(gl.TEXTURE_2D, map);
    gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA8, w, h, 0, gl.RGBA, gl.UNSIGNED_BYTE, null);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
    gl.bindRenderbuffer(gl.RENDERBUFFER, sten);
    gl.renderbufferStorage(gl.RENDERBUFFER, gl.STENCIL_INDEX8, w, h);
    gl.bindFramebuffer(gl.FRAMEBUFFER, fbo);
    gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.TEXTURE_2D, map, 0);
    gl.framebufferRenderbuffer(gl.FRAMEBUFFER, gl.STENCIL_ATTACHMENT, gl.RENDERBUFFER, sten);
    gl.bindFramebuffer(gl.FRAMEBUFFER, null);
    return { fbo, map, w, h, lights: [], unit, gain: 0 };
  };
  const sunT = target(364, 230, 15);
  const skyT = target(92, 58, 6);
  {
    const L = P.L;
    const flat = P.sky + P.key * L[2];
    const keyShare = (P.key * L[2]) / flat;
    const skyShare = 1 - keyShare;
    const t1 = norm([-L[1], L[0], 0]);
    const t2 = [L[1] * t1[2] - L[2] * t1[1], L[2] * t1[0] - L[0] * t1[2], L[0] * t1[1] - L[1] * t1[0]] as const;
    const NS = 16;
    const NK = 40;
    for (let i = 0; i < NS; i++) {
      const r = P.sunR * Math.sqrt((i + 0.5) / NS);
      const a = i * 2.39996;
      sunT.lights.push(norm([0, 1, 2].map((k) => L[k]! + r * (Math.cos(a) * t1[k]! + Math.sin(a) * t2[k]!))));
    }
    sunT.gain = (keyShare * 255) / (NS * sunT.unit);
    for (let i = 0; i < NK; i++) {
      const z = 0.6 + (0.38 * (i + 0.5)) / NK;
      const r = Math.sqrt(1 - z * z);
      const a = i * 2.39996 + 0.7;
      skyT.lights.push([r * Math.cos(a), r * Math.sin(a), z]);
    }
    skyT.gain = (skyShare * 0.38 * 255) / (NK * skyT.unit);
  }

  const textures = new Map<number, { tex: WebGLTexture | null; ready: Promise<WebGLTexture> }>();
  const aniso = gl.getExtension("EXT_texture_filter_anisotropic");
  function load(key: number, url: string): Promise<WebGLTexture> {
    const known = textures.get(key);
    if (known) return known.ready;
    const entry: { tex: WebGLTexture | null; ready: Promise<WebGLTexture> | null } = { tex: null, ready: null };
    const ready = new Promise<WebGLTexture>((done, fail) => {
      const img = new Image();
      img.onload = () => {
        const t = gl.createTexture();
        gl.bindTexture(gl.TEXTURE_2D, t);
        gl.pixelStorei(gl.UNPACK_FLIP_Y_WEBGL, false);
        gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA8, gl.RGBA, gl.UNSIGNED_BYTE, img);
        gl.generateMipmap(gl.TEXTURE_2D);
        gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR_MIPMAP_LINEAR);
        gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR);
        gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
        gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
        if (aniso) gl.texParameterf(gl.TEXTURE_2D, aniso.TEXTURE_MAX_ANISOTROPY_EXT, Math.min(8, gl.getParameter(aniso.MAX_TEXTURE_MAX_ANISOTROPY_EXT) as number));
        entry.tex = t;
        done(t);
      };
      img.onerror = fail;
      img.src = url;
    });
    entry.ready = ready;
    textures.set(key, entry as { tex: WebGLTexture | null; ready: Promise<WebGLTexture> });
    return ready;
  }
  const has = (key: number) => !!textures.get(key)?.tex;
  const drop = (key: number) => {
    const e = textures.get(key);
    if (!e) return;
    textures.delete(key);
    if (e.tex) gl.deleteTexture(e.tex);
    else e.ready.then((t) => gl.deleteTexture(t), () => {});
  };

  function phiFlight(s: number, v: number, t: number, twist: number): number {
    const pi = Math.PI;
    const up = Math.sin(pi * t);
    const lead = Math.cos(pi * Math.pow(t, P.late));
    const pos = Math.max(lead, 0);
    const bend = P.bend * up * (P.lag < 0 ? pos - P.lag * (1 - pos) : lead < 0 ? lead * P.lag : lead);
    return Math.min(pi, Math.max(0, pi * t + bend * Math.pow(s, 1.35) * (1 + twist * (v - 0.5) * 2) - P.soft * up * Math.exp(-s / 0.2)));
  }
  function fill(slot: (typeof slots)[number], t: number, twist: number, bias: number): void {
    const data = slot.data;
    const W1 = COLS + 1;
    for (let j = 0; j <= ROWS; j++) {
      const v = 1 - j / ROWS;
      const y = (j / ROWS) * PH;
      let x = 0;
      let z = 0;
      for (let i = 0; i <= COLS; i++) {
        const s = i / COLS;
        const k = (j * W1 + i) * 8;
        if (i > 0) {
          const pm = phiFlight(s - 0.5 / COLS, v, t, twist);
          const ds = PW / COLS;
          x += Math.cos(pm) * ds;
          z += Math.sin(pm) * ds;
        }
        data[k] = x;
        data[k + 1] = y;
        data[k + 2] = z + 0.15 + bias;
        data[k + 6] = s;
        data[k + 7] = j / ROWS;
      }
    }
    for (let j = 0; j <= ROWS; j++)
      for (let i = 0; i <= COLS; i++) {
        const k = (j * W1 + i) * 8;
        const a = (j * W1 + Math.max(i - 1, 0)) * 8;
        const b = (j * W1 + Math.min(i + 1, COLS)) * 8;
        const c = (Math.max(j - 1, 0) * W1 + i) * 8;
        const d = (Math.min(j + 1, ROWS) * W1 + i) * 8;
        const ux = data[b]! - data[a]!;
        const uy = data[b + 1]! - data[a + 1]!;
        const uz = data[b + 2]! - data[a + 2]!;
        const vx = data[d]! - data[c]!;
        const vy = data[d + 1]! - data[c + 1]!;
        const vz = data[d + 2]! - data[c + 2]!;
        const nx = -(uz * vy - uy * vz);
        const ny = -(ux * vz - uz * vx);
        const nz = -(uy * vx - ux * vy);
        const l = Math.hypot(nx, ny, nz) || 1;
        data[k + 3] = nx / l;
        data[k + 4] = -ny / l;
        data[k + 5] = nz / l;
      }
    gl.bindBuffer(gl.ARRAY_BUFFER, slot.vbo);
    gl.bufferSubData(gl.ARRAY_BUFFER, 0, data);
  }

  let geo = { ox: 0, oy: 0, k: 1, w: 1, h: 1 };
  function resize(): void {
    const dpr = Math.min(devicePixelRatio || 1, 2.5);
    const w = innerWidth;
    const h = innerHeight;
    if (canvas.width !== Math.round(w * dpr) || canvas.height !== Math.round(h * dpr)) {
      canvas.width = Math.round(w * dpr);
      canvas.height = Math.round(h * dpr);
    }
    const k = parseFloat(getComputedStyle(document.documentElement).getPropertyValue("--k")) || 1;
    geo = { ox: w / 2, oy: h / 2 + P.dy - (PH / 2) * k, k, w, h };
  }
  function common(u: Program["u"]): void {
    gl.uniform2f(u.uOrigin!, geo.ox, geo.oy);
    gl.uniform2f(u.uView!, geo.w, geo.h);
    gl.uniform1f(u.uK!, geo.k);
    gl.uniform1f(u.uCam!, P.cam);
  }
  const lift = (t: number) => Math.sin(Math.PI * Math.min(1, Math.max(0, t)));

  function render(all: readonly Leaf[]): void {
    const leaves = all.slice(0, SLOTS);
    leaves.forEach((l, i) => fill(slots[i]!, l.t, l.twist, (l.t < 0.5 ? leaves.length - 1 - i : i) * 0.4));
    gl.disable(gl.DEPTH_TEST);
    gl.disable(gl.CULL_FACE);
    gl.enable(gl.BLEND);
    gl.blendFunc(gl.ONE, gl.ONE);
    gl.enable(gl.STENCIL_TEST);
    gl.stencilOp(gl.KEEP, gl.KEEP, gl.REPLACE);
    gl.useProgram(cast.p);
    for (const T of [sunT, skyT]) {
      gl.bindFramebuffer(gl.FRAMEBUFFER, T.fbo);
      gl.viewport(0, 0, T.w, T.h);
      gl.clearColor(0, 0, 0, 0);
      gl.clearStencil(0);
      gl.clear(gl.COLOR_BUFFER_BIT | gl.STENCIL_BUFFER_BIT);
      T.lights.forEach((l, i) => {
        gl.stencilFunc(gl.NOTEQUAL, i + 1, 0xff);
        gl.uniform3f(cast.u.uDir!, l[0], -l[1], l[2]);
        leaves.forEach((one, n) => {
          const q = Math.min(1, lift(one.t) / 0.75);
          const r = Math.min(1, Math.max(0, (one.t - 0.12) / 0.44));
          gl.uniform1f(cast.u.uW!, Math.floor(T.unit * Math.min(q * q * (3 - 2 * q), r * r * (3 - 2 * r)) + (i + 0.5) / T.lights.length) / 255);
          gl.bindVertexArray(slots[n]!.vao);
          gl.drawElements(gl.TRIANGLES, idx.length, gl.UNSIGNED_SHORT, 0);
        });
      });
    }
    gl.disable(gl.STENCIL_TEST);
    gl.bindFramebuffer(gl.FRAMEBUFFER, null);
    gl.viewport(0, 0, canvas.width, canvas.height);
    gl.clearColor(0, 0, 0, 0);
    gl.clearDepth(1);
    gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
    gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA);
    gl.useProgram(shade.p);
    common(shade.u);
    gl.uniform1f(shade.u.uStrength!, 1);
    gl.uniform1f(shade.u.uSunW!, sunT.gain * P.shadow);
    gl.uniform1f(shade.u.uSkyW!, skyT.gain * P.shadow);
    gl.uniform1i(shade.u.uMap!, 0);
    gl.uniform1i(shade.u.uSkyMap!, 1);
    gl.activeTexture(gl.TEXTURE1);
    gl.bindTexture(gl.TEXTURE_2D, skyT.map);
    gl.activeTexture(gl.TEXTURE0);
    gl.bindTexture(gl.TEXTURE_2D, sunT.map);
    gl.bindVertexArray(qvao);
    gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
    gl.disable(gl.BLEND);
    gl.enable(gl.DEPTH_TEST);
    gl.depthFunc(gl.LEQUAL);
    gl.useProgram(leaf.p);
    common(leaf.u);
    gl.uniform3f(leaf.u.uL!, P.L[0], P.L[1], P.L[2]);
    gl.uniform1f(leaf.u.uKey!, P.key);
    gl.uniform1f(leaf.u.uSky!, P.sky);
    gl.uniform1f(leaf.u.uSkyDir!, P.skyDir);
    gl.uniform1f(leaf.u.uBounce!, P.bounce);
    gl.uniform1f(leaf.u.uTrans!, P.trans);
    gl.uniform1i(leaf.u.uFront!, 0);
    gl.uniform1i(leaf.u.uBack!, 1);
    leaves.forEach((l, n) => {
      gl.uniform1f(leaf.u.uLift!, lift(l.t));
      gl.activeTexture(gl.TEXTURE0);
      gl.bindTexture(gl.TEXTURE_2D, textures.get(l.front)!.tex);
      gl.activeTexture(gl.TEXTURE1);
      gl.bindTexture(gl.TEXTURE_2D, textures.get(l.back)!.tex);
      gl.bindVertexArray(slots[n]!.vao);
      gl.drawElements(gl.TRIANGLES, idx.length, gl.UNSIGNED_SHORT, 0);
    });
    gl.bindVertexArray(null);
  }
  function clear(): void {
    gl.bindFramebuffer(gl.FRAMEBUFFER, null);
    gl.viewport(0, 0, canvas.width, canvas.height);
    gl.clearColor(0, 0, 0, 0);
    gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
  }
  return { slots: SLOTS, load, has, drop, render, clear, resize };
}
