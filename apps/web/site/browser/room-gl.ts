import { COLS, ROWS, WIDTH, HEIGHT, type Cover } from "./cover.ts";
import { SEGMENTS, type PageBlock } from "./page-block.ts";
import { books, plane, PAGE, HEIGHT_PX, smooth } from "./room-camera.ts";

const SHADOW_SAMPLES = 12;
const vertex = `#version 300 es
layout(location=0) in vec3 point;
layout(location=1) in vec2 uv;
uniform mat3 photoMap;
uniform mat4 projection;
uniform vec2 viewport;
uniform vec2 shadowSlope;
uniform vec2 profile[${SEGMENTS + 1}];
uniform float closed;
layout(location=2) in vec3 normal;
out vec3 surface;
out vec2 receiver;
uniform highp int layer;
out vec2 imageUV;
out vec2 sheet;
out vec3 world;
void main(){
  surface=normal;
  vec3 p = point / vec3(${WIDTH},${HEIGHT},${WIDTH});
  if(layer==1) {
    p.xy += shadowSlope*p.z;
    p.z=0.;
  }
  receiver=p.xy;
  if(p.x>0. && p.x<=1.){
    float u=p.x*${SEGMENTS}.;
    int i=min(int(u),${SEGMENTS - 1});
    vec2 bent=mix(profile[i],profile[i+1],u-float(i));
    p.xz+=(bent-vec2(p.x,0.))*(layer==1?1.:closed);
  }
  vec4 clip=projection*vec4((1.+p.x)*${PAGE}.,p.y*${HEIGHT_PX}.,p.z*${PAGE}.,1.);
  vec2 ndc=(clip.xy*2./viewport-clip.w)*vec2(1.,-1.);
  gl_Position=vec4(ndc,-p.z*.3,clip.w);
  vec3 q=photoMap*vec3(uv,1.);
  imageUV=q.xy/q.z/vec2(1280.,720.);
  sheet=uv;
  world=point;
}`;
const fragment = `#version 300 es
precision highp float;
in vec2 imageUV;
in vec2 sheet;
in vec3 world;
in vec3 surface;
in vec2 receiver;
uniform sampler2D photo;
uniform float contact;
uniform highp int layer;
out vec4 color;
void main(){
  if(layer==1){
    if(receiver.x<0. || receiver.x>1. || receiver.y<0. || receiver.y>1.) discard;
    float shade=(.29+.19*exp(-world.z*60.))*contact;
    color=vec4(.08,.045,.03,1.-pow(1.-shade,1./${SHADOW_SAMPLES}.));
  }else{
    if(gl_FrontFacing) discard;
    vec3 n=normalize(surface);
    float light=max(0.,dot(n,normalize(vec3(.32,-.57,1.))));
    vec3 paper=texture(photo,imageUV).rgb;

    vec3 sun=vec3(1.,.93,.79);
    vec3 ambient=vec3(.44,.43,.42)+.09*n.z;
    vec3 gain=(ambient+.63*sun*light)/(.53+.63*sun*.836);
    float edge=min(min(sheet.x,1.-sheet.x)*728.,min(sheet.y,1.-sheet.y)*920.);
    color=vec4(mix(paper,vec3(.94,.84,.67),.36*exp(-edge*.5))*sqrt(gain),1.);
  }
}`;

export function renderer(canvas: HTMLCanvasElement, image: HTMLImageElement) {
  const gl = canvas.getContext("webgl2", { alpha: true, antialias: true, stencil: true });
  if (!gl) return null;
  const program = gl.createProgram()!;
  for (const [type, source] of [
    [gl.VERTEX_SHADER, vertex],
    [gl.FRAGMENT_SHADER, fragment],
  ] as const) {
    const shader = gl.createShader(type)!;
    gl.shaderSource(shader, source);
    gl.compileShader(shader);
    gl.attachShader(program, shader);
    gl.deleteShader(shader);
  }
  gl.linkProgram(program);
  if (!gl.getProgramParameter(program, gl.LINK_STATUS)) {
    console.error(gl.getProgramInfoLog(program));
    return null;
  }
  gl.useProgram(program);
  const uniform = (name: string) => gl.getUniformLocation(program, name);
  gl.bindTexture(gl.TEXTURE_2D, gl.createTexture());
  gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, image);
  gl.generateMipmap(gl.TEXTURE_2D);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR_MIPMAP_LINEAR);
  const map = uniform("photoMap"),
    camera = uniform("projection"),
    viewport = uniform("viewport"),
    contact = uniform("contact");
  const uv: number[] = [],
    indices: number[] = [];
  for (let y = 0; y <= ROWS; y++)
    for (let x = 0; x <= COLS; x++) {
      const a = y * (COLS + 1) + x,
        b = a + COLS + 1;
      uv.push(x / COLS, y / ROWS);
      if (x < COLS && y < ROWS) indices.push(a, a + 1, b, b, a + 1, b + 1);
    }
  gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, gl.createBuffer());
  gl.bufferData(gl.ELEMENT_ARRAY_BUFFER, new Uint16Array(indices), gl.STATIC_DRAW);
  gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
  gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(uv), gl.STATIC_DRAW);
  gl.vertexAttribPointer(1, 2, gl.FLOAT, false, 0, 0);
  gl.enableVertexAttribArray(1);
  const positions = gl.createBuffer();
  gl.bindBuffer(gl.ARRAY_BUFFER, positions);
  gl.vertexAttribPointer(0, 3, gl.FLOAT, false, 0, 0);
  gl.enableVertexAttribArray(0);
  const normals = gl.createBuffer();
  gl.bindBuffer(gl.ARRAY_BUFFER, normals);
  gl.vertexAttribPointer(2, 3, gl.FLOAT, false, 0, 0);
  gl.enableVertexAttribArray(2);
  const moving = new Float32Array((uv.length / 2) * 3);
  const surface = new Float32Array(moving.length);
  const slope = uniform("shadowSlope");
  const layer = uniform("layer");
  const draw = (n: number) => {
    gl.uniform1i(layer, n);
    gl.drawElements(gl.TRIANGLES, indices.length, gl.UNSIGNED_SHORT, 0);
  };
  const profile = new Float32Array((SEGMENTS + 1) * 2);
  const shape = uniform("profile[0]"),
    closed = uniform("closed");
  return (book: number, cover: Cover, matrix: number[], shade: number, block: PageBlock) => {
    const dpr = Math.min(devicePixelRatio, 2);
    const w = Math.round(innerWidth * dpr),
      h = Math.round(innerHeight * dpr);
    if (canvas.width !== w || canvas.height !== h) {
      canvas.width = w;
      canvas.height = h;
    }
    gl.viewport(0, 0, w, h);
    gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT | gl.STENCIL_BUFFER_BIT);
    gl.uniformMatrix3fv(map, false, plane(books[book]));
    gl.uniformMatrix4fv(camera, false, matrix);
    gl.uniform2f(viewport, innerWidth, innerHeight);
    gl.uniform1f(contact, shade);
    for (let i = 0; i <= SEGMENTS; i++) {
      profile[2 * i] = block.x[i] / WIDTH;
      profile[2 * i + 1] = -block.drop[i] / WIDTH;
    }
    gl.uniform2fv(shape, profile);
    const angle = cover.angle();
    gl.uniform1f(closed, 1 - smooth(angle / 0.65));
    const stride = 3 * (COLS + 1);
    const edgeOn = 1 - smooth((Math.abs(Math.cos(angle)) - 0.22) / 0.45);
    moving.set(cover.position);
    if (edgeOn > 0) {
      for (let i = 0; i < moving.length; i += 3) {
        const radius = (WIDTH * (i % stride)) / (3 * COLS);
        const y = (HEIGHT * Math.floor(i / stride)) / ROWS;
        moving[i] += edgeOn * (radius * Math.cos(angle) - moving[i]);
        moving[i + 1] += edgeOn * (y - moving[i + 1]);
        moving[i + 2] += edgeOn * (radius * Math.sin(angle) - moving[i + 2]);
      }
    }
    for (let i = 0; i < moving.length; i += 3) {
      const l = i % stride === 0 ? i : i - 3,
        r = i % stride === stride - 3 ? i : i + 3;
      const t = Math.max(i - stride, i % stride),
        b = Math.min(i + stride, ROWS * stride + (i % stride));
      const ax = moving[r] - moving[l],
        ay = moving[r + 1] - moving[l + 1],
        az = moving[r + 2] - moving[l + 2];
      const bx = moving[b] - moving[t],
        by = moving[b + 1] - moving[t + 1],
        bz = moving[b + 2] - moving[t + 2];
      surface[i] = ay * bz - az * by;
      surface[i + 1] = az * bx - ax * bz;
      surface[i + 2] = ax * by - ay * bx;
    }
    gl.bindBuffer(gl.ARRAY_BUFFER, normals);
    gl.bufferData(gl.ARRAY_BUFFER, surface, gl.DYNAMIC_DRAW);
    gl.bindBuffer(gl.ARRAY_BUFFER, positions);
    gl.bufferData(gl.ARRAY_BUFFER, moving, gl.DYNAMIC_DRAW);
    gl.enable(gl.STENCIL_TEST);
    gl.stencilOp(gl.KEEP, gl.KEEP, gl.REPLACE);
    gl.enable(gl.BLEND);
    gl.blendFuncSeparate(gl.SRC_ALPHA, gl.ONE_MINUS_SRC_ALPHA, gl.ONE, gl.ONE_MINUS_SRC_ALPHA);
    for (let i = 0; i < SHADOW_SAMPLES; i++) {
      const radius = 0.12 * Math.sqrt((i + 0.5) / SHADOW_SAMPLES);
      const angle = i * Math.PI * (3 - Math.sqrt(5));
      gl.uniform2f(slope, -0.32 + radius * Math.cos(angle), ((0.57 + radius * Math.sin(angle)) * WIDTH) / HEIGHT);
      gl.stencilFunc(gl.NOTEQUAL, i + 1, 255);
      draw(1);
    }
    gl.disable(gl.BLEND);
    gl.disable(gl.STENCIL_TEST);
    gl.enable(gl.DEPTH_TEST);
    draw(2);
    gl.disable(gl.DEPTH_TEST);
  };
}
