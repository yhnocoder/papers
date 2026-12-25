import { element, type Geometry, type Module, type Variant } from "@papers/press/engine";
import type { GuideSpec, RelatedSpec } from "./spec.ts";

const BASE: Variant[] = [{ id: "base", cost: 0, elastic: false }];
const SECONDARY_WEIGHT = 0.4;

export function guideModule(spec: GuideSpec): Module {
  return {
    kind: "guide",
    spans: [spec.span],
    preferred: spec.span,
    weight: SECONDARY_WEIGHT,
    lock: true,
    rail: spec.rail,
    alone: !spec.rail,
    variants: () => BASE,
    build: (span: number, _variant: Variant, _t: number, geo: Geometry) =>
      element(
        `<section class="guide" aria-label="今日导读"><h2 class="kick">今日导读</h2><div class="guide-text" style="column-count:${spec.rail ? 1 : span};column-gap:${geo.gap}px">${spec.html}</div></section>`,
      ),
  };
}

export function relatedModule(spec: RelatedSpec): Module {
  return {
    kind: "related",
    spans: [1, 2, 3, 4],
    preferred: null,
    weight: SECONDARY_WEIGHT,
    variants: () => BASE,
    build: (span: number, _variant: Variant, _t: number, geo: Geometry) =>
      element(`<section class="rgroup" style="column-count:${span};column-gap:${geo.gap}px">${spec.header}${spec.items.join("")}</section>`),
    flowParts: () => [element(spec.header), ...spec.items.map(element)],
  };
}
