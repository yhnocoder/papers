const TILE = 520;
const FRAME_MS = 33;
const MAX_STEP = 0.1;
const MAX_DPR = 2;
const RESIZE_MS = 80;

const VS = `#version 300 es
in vec2 a; void main(){ gl_Position = vec4(a, 0.0, 1.0); }`;
const FS = `#version 300 es
precision highp float; uniform sampler2D uT; uniform vec2 uSize; uniform float uTile, uDpr, uTime; out vec4 o;
float hash(vec2 p){ return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453); }
vec2 hash2(vec2 p){ return fract(sin(vec2(dot(p, vec2(127.1, 311.7)), dot(p, vec2(269.5, 183.3)))) * 43758.5453); }
float noise(vec2 p){ vec2 i = floor(p), f = fract(p); f = f * f * (3.0 - 2.0 * f); return mix(mix(hash(i), hash(i + vec2(1, 0)), f.x), mix(hash(i + vec2(0, 1)), hash(i + vec2(1, 1)), f.x), f.y); }
float region(vec2 q){
  float l = exp(-pow((q.x - 0.08) / 0.15, 2.0) - pow((q.y - 0.62) / 0.42, 2.0));
  float r = exp(-pow((q.x - 0.95) / 0.12, 2.0) - pow((q.y - 0.80) / 0.36, 2.0));
  float t = 0.6 * exp(-pow((q.x - 0.62) / 0.2, 2.0) - pow((q.y - 1.0) / 0.08, 2.0));
  return max(l, max(r, t));
}
vec2 along(vec2 p){ return vec2(0.819 * p.x + 0.574 * p.y, -0.574 * p.x + 0.819 * p.y); }
float streak(vec2 w){ return noise(vec2(w.x / 210.0, w.y / 82.0) + 11.0 + vec2(uTime * 0.012, 0.0)); }
float blobs(vec2 w, float cell, float seed){
  vec2 g = vec2(w.x / 1.55, w.y), id = floor(g / cell); float keep = 1.0;
  for (int y = -1; y <= 1; y++) for (int x = -1; x <= 1; x++) {
    vec2 c = id + vec2(float(x), float(y)), h = hash2(c + seed), k = hash2(c * 1.7 + seed + 9.0);
    vec2 sway = 0.12 * vec2(sin(uTime * (0.5 + k.x) + k.y * 6.28), cos(uTime * (0.4 + k.y) + k.x * 6.28));
    vec2 centre = (c + 0.2 + 0.6 * h + sway) * cell;
    vec2 back = vec2(centre.x * 1.55, centre.y), spot = vec2(0.819 * back.x - 0.574 * back.y, 0.574 * back.x + 0.819 * back.y);
    float there = region(spot / uSize) * smoothstep(0.4, 0.66, streak(back));
    float r = cell * (0.5 + 0.34 * k.x), d = distance(g, centre);
    float blink = 0.66 + 0.34 * sin(uTime * (0.3 + 0.8 * k.y) + h.x * 6.28);
    keep *= 1.0 - (1.0 - smoothstep(0.0, r, d)) * smoothstep(0.12, 0.42, there * (0.5 + 0.9 * h.y)) * (0.5 + 0.5 * k.y) * blink;
  }
  return 1.0 - keep;
}
void main(){
  vec2 px = gl_FragCoord.xy / uDpr, q = px / uSize, uv = px / uTile;
  float e = 1.2 / uTile;
  float dx = texture(uT, uv + vec2(e, 0)).r - texture(uT, uv - vec2(e, 0)).r, dy = texture(uT, uv + vec2(0, e)).r - texture(uT, uv - vec2(0, e)).r;
  float relief = 0.46 * dx + 0.34 * dy;
  float pig = texture(uT, uv * 0.47 + 0.3).r - 0.507;
  vec2 w = along(px);
  float sun = 1.0 - (1.0 - 0.85 * blobs(w, 40.0, 1.0)) * (1.0 - 0.8 * blobs(w, 25.0, 37.0)) * (1.0 - 0.3 * blobs(w, 90.0, 71.0));
  float halo = region(q) * smoothstep(0.38, 0.75, streak(w));
  float cloud = noise(px / 260.0 + 3.0) - 0.5;
  vec3 base = vec3(0.335, 0.278, 0.136) * mix(0.72, 1.0, smoothstep(0.0, 0.5, q.y)) * (1.0 + 0.24 * cloud + 0.3 * halo);
  vec3 lit = mix(base, vec3(0.86, 0.69, 0.35), sun * 0.72) + vec3(0.2, 0.17, 0.1) * sun * sun * sun;
  vec3 col = lit * (1.0 + 3.6 * relief + 0.6 * pig);
  col += (hash(gl_FragCoord.xy) - 0.5) / 255.0;
  o = vec4(col, 1.0);
}`;

export function backdrop(stage: HTMLElement, texture: string, busy: () => boolean, still: boolean, start: number): () => number {
  const c = document.createElement("canvas");
  c.id = "bg";
  stage.prepend(c);
  const context = c.getContext("webgl2", { antialias: false, alpha: false });
  if (!context) return () => start;
  const gl: WebGL2RenderingContext = context;
  const sh = (type: number, src: string) => {
    const x = gl.createShader(type)!;
    gl.shaderSource(x, src);
    gl.compileShader(x);
    if (!gl.getShaderParameter(x, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(x) ?? "shader");
    return x;
  };
  const p = gl.createProgram();
  gl.attachShader(p, sh(gl.VERTEX_SHADER, VS));
  gl.attachShader(p, sh(gl.FRAGMENT_SHADER, FS));
  gl.bindAttribLocation(p, 0, "a");
  gl.linkProgram(p);
  gl.useProgram(p);
  gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
  gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 1, -1, -1, 1, 1, 1]), gl.STATIC_DRAW);
  gl.enableVertexAttribArray(0);
  gl.vertexAttribPointer(0, 2, gl.FLOAT, false, 0, 0);
  const tex = gl.createTexture();
  const at = (name: string) => gl.getUniformLocation(p, name);
  let ready = false;
  let time = start;
  let last = 0;
  let moving = !still;
  let focused = document.hasFocus();
  let frame = 0;
  const draw = () => {
    if (!ready) return;
    const d = Math.min(MAX_DPR, devicePixelRatio || 1);
    c.width = Math.round(innerWidth * d);
    c.height = Math.round(innerHeight * d);
    gl.viewport(0, 0, c.width, c.height);
    gl.uniform2f(at("uSize"), innerWidth, innerHeight);
    gl.uniform1f(at("uTile"), TILE);
    gl.uniform1f(at("uDpr"), d);
    gl.uniform1f(at("uTime"), time);
    gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
  };
  const loop = (now: number) => {
    frame = focused ? requestAnimationFrame(loop) : 0;
    if (!frame || !moving || document.hidden || busy() || now - last < FRAME_MS) return;
    time += Math.min(MAX_STEP, (now - last) / 1000);
    last = now;
    gl.uniform1f(at("uTime"), time);
    gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
  };
  addEventListener("keydown", (e) => {
    if ((e.key === "b" || e.key === "B") && !e.metaKey && !e.ctrlKey && !e.altKey) moving = !moving;
  });
  const img = new Image();
  img.onload = () => {
    gl.bindTexture(gl.TEXTURE_2D, tex);
    gl.texImage2D(gl.TEXTURE_2D, 0, gl.R8, gl.RED, gl.UNSIGNED_BYTE, img);
    gl.generateMipmap(gl.TEXTURE_2D);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR_MIPMAP_LINEAR);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR);
    ready = true;
    draw();
    c.classList.add("on");
    frame = requestAnimationFrame(loop);
  };
  img.src = texture;
  addEventListener("blur", () => (focused = false));
  addEventListener("focus", () => {
    focused = true;
    if (ready && !frame) frame = requestAnimationFrame(loop);
  });
  let pending = 0;
  addEventListener("resize", () => {
    clearTimeout(pending);
    pending = window.setTimeout(draw, RESIZE_MS);
  });
  return () => time;
}
