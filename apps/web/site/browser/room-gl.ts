import { COLS, ROWS, WIDTH, HEIGHT, type Cover } from "./cover.ts";

export const books = [
  [187, 529, 326, 528, 289, 633, 120, 631],
  [345, 564, 495, 559, 508, 680, 315, 687],
  [510, 523, 659, 518, 701, 628, 529, 637],
  [722, 558, 871, 560, 922, 677, 733, 677],
  [890, 535, 1036, 532, 1118, 645, 947, 651],
];

const SHADOW_SAMPLES = 12;
const vertex = `#version 300 es
layout(location=0) in vec3 point;
layout(location=1) in vec2 uv;
uniform vec4 farEdge, nearEdge;
uniform vec2 shadowSlope;
layout(location=2) in vec3 normal;
out vec3 surface;
uniform highp int layer;
out vec2 imageUV;
out vec2 sheet;
out vec3 world;
vec2 desk(vec2 p){
  vec4 line = mix(farEdge, nearEdge, p.y / (1.16 - 0.16*p.y));
  return mix(line.xy,line.zw,p.x);
}
void main(){
  surface=normal;
  vec3 p = point / vec3(${WIDTH},${HEIGHT},${WIDTH});
  if(layer==1) p.xy += shadowSlope*p.z;
  vec2 pixel = desk(p.xy);
  float depth = 1.16 - 0.16*p.y;
  if(layer==2){
    pixel.x += (pixel.x-640.) * (0.066*p.z) / (depth-0.066*p.z);
    pixel.y -= p.z * 138.0 / depth;
    depth -= 0.066*p.z;
  }
  vec2 ndc = (pixel / vec2(640.,360.) - 1.) * vec2(1.,-1.);
  gl_Position=vec4(ndc*depth,layer==2 ? depth-1.1 : 0.5,depth);
  imageUV=desk(uv)/vec2(1280.,720.);
  sheet=uv;
  world=point;
}`;
const fragment = `#version 300 es
precision highp float;
in vec2 imageUV;
in vec2 sheet;
in vec3 world;
in vec3 surface;
uniform vec2 view;
float grain(vec2 uv){
  vec3 p=fract(vec3(uv.xyx)*vec3(.1031,.1030,.0973));
  p+=dot(p,p.yzx+33.33);
  return fract((p.x+p.y)*p.z)-.5;
}
uniform sampler2D photo;
uniform sampler2D title;
uniform highp int layer;
out vec4 color;
void main(){
  vec2 px=vec2(gl_FragCoord.x,view.y-gl_FragCoord.y)*vec2(1280.,720.)/view;
  if(px.x<389. && px.y>649.+.115*(px.x-240.)+.006*pow(max(0.,px.x-319.),2.)) discard;
  float fiber=grain(gl_FragCoord.xy)*.032;
  float gutter=exp(-sheet.x*27.);
  if(layer==0){
    color=texture(title,sheet);
    color.rgb*=vec3(.99,.96,.92)*(1.-.38*gutter+.025*sin(sheet.y*6.));
    color.rgb+=fiber;
  }else if(layer==1){
    float shade=.31+.19*exp(-world.z*60.);
    color=vec4(.08,.045,.03,1.-pow(1.-shade,1./${SHADOW_SAMPLES}.));
  }else{
    vec3 n=normalize(surface)*(gl_FrontFacing?-1.:1.);
    float light=max(0.,dot(n,normalize(vec3(.32,-.57,1.))));
    vec3 paper=texture(photo,imageUV).rgb;
    if(gl_FrontFacing) paper=mix(vec3(.95,.89,.77),paper,.095)*(1.-.3*gutter)+fiber;
    vec3 sun=vec3(1.,.93,.79);
    vec3 ambient=vec3(.44,.43,.42)+.09*n.z;
    vec3 gain=(ambient+.63*sun*light)/(.53+.63*sun*.836);
    float edge=min(min(sheet.x,1.-sheet.x)*728.,min(sheet.y,1.-sheet.y)*920.);
    color=vec4(mix(paper,vec3(.94,.84,.67),.36*exp(-edge*.5))*sqrt(gain),1.);
  }
}`;

export function renderer(canvas: HTMLCanvasElement, image: HTMLImageElement, date: string) {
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
  gl.uniform2f(uniform("view"), canvas.width, canvas.height);
  const label = document.createElement("canvas");
  label.width = 728;
  label.height = 920;
  const ctx = label.getContext("2d")!;
  ctx.fillStyle = "#f4ecdc";
  ctx.fillRect(0, 0, 728, 920);
  ctx.strokeStyle = "#ae936c";
  ctx.lineWidth = 1.5;
  ctx.strokeRect(42, 42, 644, 836);
  ctx.strokeRect(48, 48, 632, 824);
  ctx.fillStyle = "#453528";
  ctx.textAlign = "center";
  ctx.font = "23px Georgia,serif";
  ctx.fillText("P  A  P  E  R  S", 364, 138);
  ctx.font = "italic 93px Georgia,serif";
  ctx.fillText("arXiv Daily", 364, 382);
  ctx.fillRect(326, 438, 76, 2);
  ctx.font = "34px Georgia,serif";
  ctx.fillText(date.replaceAll("-", "  ·  "), 364, 518);
  for (const [unit, source, name] of [
    [0, image, "photo"],
    [1, label, "title"],
  ] as const) {
    gl.activeTexture(gl.TEXTURE0 + unit);
    gl.bindTexture(gl.TEXTURE_2D, gl.createTexture());
    gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, source);
    gl.generateMipmap(gl.TEXTURE_2D);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR_MIPMAP_LINEAR);
    gl.uniform1i(uniform(name), unit);
  }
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
  const flat = new Float32Array((uv.length / 2) * 3);
  for (let i = 0; i < uv.length; i += 2) flat.set([uv[i] * WIDTH, uv[i + 1] * HEIGHT, 0], (i / 2) * 3);
  const moving = new Float32Array(flat.length);
  const surface = new Float32Array(flat.length);
  const slope = uniform("shadowSlope");
  const layer = uniform("layer");
  const draw = (n: number) => {
    gl.uniform1i(layer, n);
    gl.drawElements(gl.TRIANGLES, indices.length, gl.UNSIGNED_SHORT, 0);
  };
  return (book: number, cover: Cover) => {
    gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT | gl.STENCIL_BUFFER_BIT);
    gl.uniform4fv(uniform("farEdge"), books[book].slice(0, 4));
    gl.uniform4fv(uniform("nearEdge"), [...books[book].slice(6), ...books[book].slice(4, 6)]);
    moving.set(cover.position);
    const stride = 3 * (COLS + 1);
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
    gl.bufferData(gl.ARRAY_BUFFER, flat, gl.DYNAMIC_DRAW);
    draw(0);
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
