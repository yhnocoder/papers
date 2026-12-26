#include <metal_stdlib>
using namespace metal;

struct Vertex {
    float3 position;
    float3 normal;
    float2 uv;
};

struct Projected {
    float4 position [[position]];
    float3 normal;
    float2 uv;
    float3 world;
};

vertex Projected turnVertex(uint id [[vertex_id]], device const Vertex *mesh [[buffer(0)]],
                            constant float4 &view [[buffer(1)]]) {
    Vertex v = mesh[id];
    float w = 1.0 - v.position.z / 2600.0;
    float2 p = v.position.xy - float2(0, 460);
    float2 ndc = view.xy * w + view.zw * p;
    return {float4(ndc, w * (0.9 - v.position.z / 1600.0), w), v.normal, v.uv, v.position};
}

vertex float4 shadowVertex(uint id [[vertex_id]], device const Vertex *mesh [[buffer(0)]]) {
    float3 p = mesh[id].position;
    float2 q = p.xy + p.z * float2(-0.56, 0.415);
    return float4(q.x / 728.0, 1.0 - q.y / 460.0, 0, 1);
}

fragment float shadowFragment(constant float &opacity [[buffer(0)]]) {
    return opacity;
}

fragment float4 turnFragment(Projected in [[stage_in]], bool front [[front_facing]],
                             texture2d<float> recto [[texture(0)]], texture2d<float> verso [[texture(1)]],
                             texture2d<float> shade [[texture(2)]], constant float4 &params [[buffer(0)]],
                             constant float4 &sampleRect [[buffer(1)]], constant float &leftInset [[buffer(2)]]) {
    constexpr sampler paper(filter::linear, mip_filter::linear, address::clamp_to_edge);
    constexpr sampler light(filter::linear, mip_filter::linear, address::clamp_to_zero);
    float2 direct = in.uv * sampleRect.xy + sampleRect.zw;
    float2 reverse = float2(1.0 - in.uv.x, in.uv.y) * sampleRect.xy + float2(leftInset, sampleRect.w);
    float4 base = front ? recto.sample(paper, direct) : verso.sample(paper, reverse);
    if (base.a < 0.02) discard_fragment();
    if (params.w >= 0) {
        float4 other = front ? verso.sample(paper, reverse, level(2.0)) : recto.sample(paper, direct, level(2.0));
        base.rgb *= 1.0 - 0.045 * max(0.0, 1.0 - dot(other.rgb, float3(0.2126, 0.7152, 0.0722)) / 0.85);
    }
    if (params.w <= 0) {
        float2 uv = in.world.xy / float2(1456, 920) + float2(0.5, 0);
        float occlusion = shade.sample(light, uv, level(2.7)).r * 0.17
                        + shade.sample(light, uv, level(4.0)).r * 0.43
                        + shade.sample(light, uv, level(5.6)).r * 0.40;
        return float4(base.rgb * (1 - params.y * occlusion * float3(0.42, 0.43, 0.45)), base.a);
    }
    float3 n = normalize(in.normal) * (front ? 1.0 : -1.0);
    float nl = dot(n, normalize(float3(0.46, -0.34, 0.82)));
    float lift = params.x;
    float brightness = (0.525 + 0.175*n.z + 0.38*max(nl,0.0)) / 1.012;
    float3 gain = float3(mix(1.0, brightness, lift) + 0.15*lift);
    gain += float3(1,0.90,0.74) * (0.38 * max(-nl,0.0) * params.z * lift);
    float3 view = normalize(float3(0,460,2600) - in.world);
    float rim = 1.0 - smoothstep(0.0, 0.14, abs(dot(n,view)));
    gain *= mix(1.0, nl > 0 ? 1.10 : 0.70, rim*lift);
    gain = min(gain, 1.0) + 0.05 * (1.0 - exp(-max(gain-1.0,0.0)/0.12));
    return float4(base.rgb * gain, base.a);
}
