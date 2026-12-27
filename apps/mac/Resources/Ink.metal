#include <metal_stdlib>
using namespace metal;

static float grain(float2 p) {
    float3 q = fract(p.xyx * float3(.1031, .1030, .0973));
    q += dot(q, q.yzx + 33.33);
    return 2.0 * fract((q.x + q.y) * q.z) - 1.0;
}

static float fibre(float2 p, float2 size) {
    p /= size;
    float2 cell = floor(p);
    float2 w = smoothstep(0.0, 1.0, fract(p));
    return mix(mix(grain(cell), grain(cell + float2(1, 0)), w.x),
               mix(grain(cell + float2(0, 1)), grain(cell + 1.0), w.x), w.y);
}

static float paperNoise(float2 p) {
    return 278 * fibre(p, float2(113, 81)) + 212 * fibre(p, float2(53, 42))
                    + 136 * fibre(p, float2(27, 17)) + 92 * fibre(p, float2(12, 10))
                    + 73 * fibre(p, float2(6, 4)) + 49 * fibre(p, float2(5, 1.55))
                    + 45 * grain(floor(p));
}

static half3 inkDensity(half age) {
    return smoothstep(half3(0), half3(764, 624, 534), half3(age));
}

kernel void contentsInk(texture2d_array<half, access::write> mask [[texture(0)]], uint2 pixel [[thread_position_in_grid]]) {
    float2 uv = (float2(pixel) + 0.5) / float2(mask.get_width(), mask.get_height());
    float u = fract(2.0 * uv.x);
    float noise = paperNoise(uv * float2(920, 610));
    float delay = uv.x < 0.5 ? 64 + 820 * uv.y + 318 * u : 672 + 599 * uv.y + 467 * u;
    half start = half(clamp(delay + 0.86 * noise, 0.0, 1780.0));
    for (uint i = 0; i < mask.get_array_size(); ++i) {
        half age = half(2560.0 * float(i) / float(mask.get_array_size() - 1)) - start;
        mask.write(half4(inkDensity(age).g), pixel, i);
    }
}

struct SpreadLayout {
    float4 bands;
    float widthRatio;
    float top;
    float height;
    float continuationBottom;
};

kernel void developMap(texture2d<half, access::write> clock [[texture(0)]],
                       constant SpreadLayout &layout [[buffer(0)]], uint2 pixel [[thread_position_in_grid]]) {
    float2 uv = (float2(pixel) + 0.5) / float2(clock.get_width(), clock.get_height());
    bool right = uv.x >= 0.5;
    float u = saturate(right ? 1 - (1 - uv.x) * layout.widthRatio : uv.x * layout.widthRatio);
    float2 p = float2(u, uv.y) * float2(460, 610) + (right ? float2(221, 104) : float2(12, 21));
    float variation = paperNoise(p);
    float4 bands = layout.bands;
    float y = layout.top + layout.height * uv.y;
    float t;
    if (right) {
        float v = saturate((y - 65) / max(1.0, layout.continuationBottom - 65));
        t = 672 + 599 * v + 467 * u + 0.86 * variation;
    } else if (y < bands.x) {
        t = 52 + 79 * saturate((y - 65) / (bands.x - 65)) + 319 * u + 0.82 * variation;
    } else if (y < bands.y) {
        t = 290 + 119 * (y - bands.x) / (bands.y - bands.x) + 240 * u + 0.72 * variation;
    } else if (y < bands.z) {
        t = 430 + 108 * (y - bands.y) / (bands.z - bands.y) + 210 * u + 0.68 * variation;
    } else if (y < bands.w) {
        t = 835 + 465 * (y - bands.z) / (bands.w - bands.z) + 169 * u + 160 * abs(u - 0.36) + 0.91 * variation;
    } else {
        t = 561 + 322 * saturate((y - bands.w) / (894 - bands.w)) + 273 * u + 0.94 * variation;
    }
    clock.write(half4(half(clamp(t, 0.0, 1780.0))), pixel);
}

kernel void develop(texture2d<half, access::read> clock [[texture(0)]],
                    texture2d<half, access::read> blank [[texture(1)]],
                    texture2d<half, access::read> printed [[texture(2)]],
                    texture2d<half, access::write> page [[texture(3)]],
                    constant float &progress [[buffer(0)]], uint2 pixel [[thread_position_in_grid]]) {
    half4 paper = blank.read(pixel);
    half3 ink = printed.read(pixel).rgb;
    if (paper.a == 0.0h || all(paper.rgb == ink)) {
        page.write(paper, pixel);
        return;
    }
    half age = half(progress * 2560.0) - clock.read(pixel).r;
    half3 density = inkDensity(age);
    half gray = dot(ink, half3(.213, .715, .072));
    ink = mix(half3(gray), ink, smoothstep(half(180), half(750), age));
    page.write(half4(mix(paper.rgb, ink, density), 1.0h), pixel);
}
