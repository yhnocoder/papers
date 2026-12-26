#include <metal_stdlib>
using namespace metal;

float hash(float2 p) {
    return fract(sin(dot(p, float2(127.1, 311.7))) * 43758.5453);
}

float2 hash2(float2 p) {
    return float2(hash(p), fract(sin(dot(p, float2(269.5, 183.3))) * 43758.5453));
}

float noise(float2 p) {
    float2 i = floor(p), f = smoothstep(0.0f, 1.0f, fract(p));
    return mix(mix(hash(i), hash(i + float2(1, 0)), f.x),
               mix(hash(i + float2(0, 1)), hash(i + 1), f.x), f.y);
}

float light(float2 q, float2 centre, float2 radius) {
    float2 d = (q - centre) / radius;
    return exp(-dot(d, d));
}

float region(float2 q) {
    float l = light(q, float2(0.08, 0.62), float2(0.15, 0.42));
    float r = light(q, float2(0.95, 0.80), float2(0.12, 0.36));
    float t = light(q, float2(0.62, 1.0), float2(0.2, 0.08));
    return max(l, max(r, 0.6 * t));
}

constant float2x2 along(float2(0.819, -0.574), float2(0.574, 0.819));

float streak(float2 w) {
    return noise(w / float2(210, 82) + 11);
}

float blobs(float2 w, float2 size, float cell, float seed) {
    float2 g = w / float2(1.55, 1), id = floor(g / cell);
    float keep = 1;
    for (int y = -1; y <= 1; y++) {
        for (int x = -1; x <= 1; x++) {
            float2 c = id + float2(x, y);
            float2 h = hash2(c + seed), k = hash2(c * 1.7 + seed + 9);
            float2 sway = 0.12 * float2(sin(k.y * 6.28), cos(k.x * 6.28));
            float2 centre = (c + 0.2 + 0.6 * h + sway) * cell;
            float r = cell * (0.5 + 0.34 * k.x), d = distance(g, centre);
            if (d >= r) continue;
            float2 back = centre * float2(1.55, 1);
            float there = region((back * along) / size) * smoothstep(0.4, 0.66, streak(back));
            float blink = 0.66 + 0.34 * sin(h.x * 6.28);
            keep *= 1 - (1 - smoothstep(0.0, r, d)) * smoothstep(0.12, 0.42, there * (0.5 + 0.9 * h.y))
                      * (0.5 + 0.5 * k.y) * blink;
        }
    }
    return 1 - keep;
}

kernel void desk(texture2d<float> oil [[texture(0)]],
                 device uchar4 *pixels [[buffer(0)]],
                 constant float3 &viewport [[buffer(1)]],
                 uint2 pos [[thread_position_in_grid]],
                 uint2 extent [[threads_per_grid]]) {
    constexpr sampler tile(address::repeat, filter::linear, mip_filter::linear);
    float2 frag = float2(pos.x, extent.y - 1 - pos.y) + 0.5;
    float2 px = frag / viewport.z, q = px / viewport.xy, uv = px / 520.0;
    float lod = log2(oil.get_width() / (520.0 * viewport.z));
    float2 e = float2(1.2 / 520.0, 0);
    float dx = oil.sample(tile, uv + e, level(lod)).r - oil.sample(tile, uv - e, level(lod)).r;
    float dy = oil.sample(tile, uv + e.yx, level(lod)).r - oil.sample(tile, uv - e.yx, level(lod)).r;
    float relief = 0.46 * dx + 0.34 * dy;
    float pig = oil.sample(tile, uv * 0.47 + 0.3, level(lod + log2(0.47f))).r - 0.507;

    float2 w = along * px;
    float sun = 1 - (1 - 0.85 * blobs(w, viewport.xy, 40, 1))
                  * (1 - 0.8 * blobs(w, viewport.xy, 25, 37))
                  * (1 - 0.3 * blobs(w, viewport.xy, 90, 71));
    float halo = region(q) * smoothstep(0.38, 0.75, streak(w));
    float cloud = noise(px / 260.0 + 3) - 0.5;
    float3 base = float3(0.335, 0.278, 0.136) * mix(0.72, 1.0, smoothstep(0.0, 0.5, q.y))
                * (1 + 0.24 * cloud + 0.3 * halo);
    float3 lit = mix(base, float3(0.86, 0.69, 0.35), sun * 0.72) + float3(0.2, 0.17, 0.1) * sun * sun * sun;
    float3 col = lit * (1 + 3.6 * relief + 0.6 * pig) + (hash(frag) - 0.5) / 255.0;
    pixels[pos.y * extent.x + pos.x] = uchar4(uchar3(saturate(col) * 255 + 0.5), 255);
}
