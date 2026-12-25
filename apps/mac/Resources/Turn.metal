#include <metal_stdlib>
using namespace metal;

struct Node {
  float4 point;
  float4 normal;
};

struct Scene {
  float2 extent;
  float2 binding;
  float2 leaf;
  float light;
  float single;
  float cameraDistance;
  float progress;
};

struct SheetVertex {
  float4 position [[position]];
  float2 uv;
  float3 normal;
  float3 world;
};

struct Quad {
  float4 position [[position]];
  float2 uv;
};

float4 project(float2 at, float z, float scale, constant Scene& s) {
  float2 screen = (s.binding + at / scale) / s.extent;
  return float4((screen * 2 - 1) * float2(1, -1), 0.8 - z * 0.6, 1) * scale;
}

vertex SheetVertex leafVertex(uint i [[vertex_id]], const device Node* mesh [[buffer(0)]], constant Scene& s [[buffer(1)]]) {
  Node n = mesh[i];
  float3 p = n.point.xyz;
  float w = 1 - p.z / s.cameraDistance;
  float4 clip = project(p.xy * s.leaf, p.z, w, s);
  return {clip, float2(n.point.w, n.normal.w), n.normal.xyz, p};
}

constexpr sampler stock(filter::linear, mip_filter::linear, address::clamp_to_edge, max_anisotropy(8));
constexpr sampler smoothPaper(filter::linear, address::clamp_to_zero);

fragment float4 leafFragment(SheetVertex v [[stage_in]], bool front [[front_facing]],
                             texture2d<float> face [[texture(0)]], texture2d<float> reverse [[texture(1)]],
                             constant Scene& s [[buffer(1)]]) {
  float4 a = face.sample(stock, v.uv);
  float4 b = reverse.sample(stock, float2(1 - v.uv.x, v.uv.y));
  if (s.single > 0) b = float4(mix(float3(.956,.935,.883) * a.a,a.rgb,0.045), a.a);
  float4 sheet = front ? a : b;
  if (sheet.a < .01) discard_fragment();
  float3 color = sheet.rgb / max(sheet.a, .001);
  float3 other = front ? b.rgb : a.rgb;
  float ink = saturate(1 - dot(other, float3(.213, .715, .072)) / .85);
  float3 n = normalize(v.normal) * (front ? 1.0 : -1.0);
  float3 sun = normalize(float3(.46, -.34, .82));
  float nl = dot(n, sun);
  float diffuse = .7 * (.75 + .25 * n.z) + .38 * max(nl,0.0);
  float exposure = diffuse / (.7 + .38 * sun.z);
  float bounce = .105 * (1 - .5 * max(nl,0.0));
  float back = .34 * max(-nl,0.0) * (1 - .55 * ink);
  float3 view = normalize(float3(0,0,s.cameraDistance) - v.world);
  float grazing = 1 - smoothstep(0.0, .13, abs(dot(n, view)));
  float3 gain = mix(float3(1), float3(exposure + bounce) + float3(1,.89,.74) * back, s.light);
  gain *= 1 + (nl > 0 ? .095 : -.26) * grazing * s.light;
  gain = min(gain,1.0) + .073 * (1 - exp(-max(gain-1,0.0)/.11));
  color *= gain * (1 - .04 * ink);
  float u = v.uv.x;
  float crease = exp(-u * 34) * .135 + exp(-u * 170) * .21;
  if (s.single > 0) {
    sheet.a *= (1 - smoothstep(.04,.29,-v.world.x)) * (1 - smoothstep(.28,.72,s.progress));
  } else {
    color *= 1 - (crease + (front ? .05 : .063) * u * u) * (1 - s.light);
  }
  float rim = min(1 - u, min(v.uv.y, 1 - v.uv.y));
  color += (1 - smoothstep(0., .0017, rim)) * s.light * .06;
  return float4(saturate(color) * sheet.a, sheet.a);
}

vertex float4 shadowVertex(uint i [[vertex_id]], uint k [[instance_id]], const device Node* mesh [[buffer(0)]],
                           constant Scene& s [[buffer(1)]]) {
  float3 p = mesh[i].point.xyz;
  float phase = float(k) * 2.3999632;
  float r = sqrt((float(k % 24) + .5)/24.0);
  float2 dir = float2(cos(phase), sin(phase)) * r;
  float2 lamp = k < 24 ? float2(-.49,.29) + .106 * dir : .64 * dir;
  float2 pixel = p.xy * s.leaf + lamp * p.z * s.leaf.x;
  return project(pixel, 0, 1, s);
}

fragment float castShadow() { return 1.0 / 48; }

vertex Quad quadVertex(uint i [[vertex_id]]) {
  float2 uv = float2((i << 1) & 2, i & 2);
  return {float4(uv * float2(2,-2) + float2(-1,1), .96, 1), uv};
}

fragment float4 shade(Quad v [[stage_in]], texture2d<float> shadow [[texture(0)]], constant Scene& s [[buffer(1)]]) {
  float2 p = (v.uv * s.extent - s.binding) / s.leaf;
  float d = min(.5 - abs(p.y), min(1 - p.x, p.x + 1 - s.single));
  if (d < -.013) discard_fragment();
  float2 delta = 2.5 / s.extent;
  float total = 0;
  for(int y = -2; y <= 2; ++y) {
    for(int x = -2; x <= 2; ++x) {
      float weight = exp(-.53 * (x*x+y*y));
      total += weight * shadow.sample(smoothPaper, v.uv + float2(x,y) * delta).r;
    }
  }
  float strength = smoothstep(-.013, .002, d) * mix(.42,.62,s.light);
  float opacity = saturate(total * .171) * strength;
  if (s.single > 0) opacity *= 1 - smoothstep(.28,.72,s.progress);
  return float4(float3(.075,.045,.02) * opacity, opacity);
}

float2 brushSeed(float2 p) {
  float3 p3 = fract(p.xyx * float3(.1031,.1030,.0973));
  p3 += dot(p3, p3.yzx + 33.33);
  return fract((p3.xx + p3.yz) * p3.zy);
}

float cloud(float2 p) {
  float2 cell = floor(p);
  float2 f = fract(p);
  f = f * f * (3 - 2 * f);
  return mix(mix(brushSeed(cell).x, brushSeed(cell + float2(1,0)).x, f.x),
             mix(brushSeed(cell + float2(0,1)).x, brushSeed(cell + 1).x, f.x), f.y);
}

float sunspots(float2 p, float scale, float time) {
  float2 w = p * float2(.68,1) / scale;
  float2 id = floor(w);
  float transmission = 1;
  for (int y = -1; y <= 1; y++) {
    for (int x = -1; x <= 1; x++) {
      float2 k = id + float2(x,y);
      float2 a = brushSeed(k);
      float2 b = brushSeed(k + 43.5);
      float2 drift = .105 * sin(time * (.33 + b) + 6.283 * a);
      float2 centre = k + .14 + a * .72 + drift;
      float d = distance(w, centre);
      float light = .65 + .35 * sin(time * (.23 + .38*a.x) + 6.283*b.y);
      transmission *= 1 - (1 - smoothstep(.04, .29 + .45*b.x, d)) * light * smoothstep(.32, .83, b.y);
    }
  }
  return 1 - transmission;
}

fragment float4 daylight(Quad v [[stage_in]], constant float4& params [[buffer(0)]]) {
  float2 q = v.uv;
  float2 a = (q - float2(.05,.36)) / float2(.165,.42);
  float2 b = (q - float2(.97,.28)) / float2(.155,.40);
  float2 c = (q - float2(.68,.02)) / float2(.24,.1);
  float edge = max(max(exp(-dot(a,a)),exp(-dot(b,b))),.65 * exp(-dot(c,c)));
  if (edge < .015) return 0;
  float2 p = (q - .5) * params.xy;
  float2 w = float2(dot(p,float2(.82,-.57)),dot(p,float2(.57,.82)));
  float t = params.z;
  float band = cloud(w / float2(230,78) + float2(3 + .011*t, 7));
  float beam = smoothstep(.18,.77,band);
  float glow = sunspots(w + 5, 48, t) + .57 * sunspots(w - 1, 28, t+3);
  float alpha = edge * (.06 + .33 * glow) * (.29 + .71 * beam);
  return float4(float3(1,.78,.37) * alpha, alpha);
}
