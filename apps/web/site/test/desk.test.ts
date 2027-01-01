import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { build } from "esbuild";
import { measure } from "@papers/press/driver";
import { ENTRY } from "@papers/press/engine";
import { COLS, ROWS, Cover, STEP, WIDTH } from "../browser/cover.ts";
import { lining } from "../browser/lining.ts";
import { smooth } from "../browser/room-camera.ts";

test("the printed cover and its inner face share a curved, inextensible sheet all the way around the spine", () => {
  const cover = new Cover();
  let bow = 0;
  for (let tick = 1; tick < 185; tick++) {
    const t = tick * STEP;
    const drag = Math.min(1, (t * 24) / 21);
    const dx = (225 * (1 - Math.cos(drag * Math.PI))) / 2;
    const grip = (630 - 560) / (677 - 560);
    const spine = 722 + (733 - 722) * grip;
    cover.step(drag === 1 ? null : Math.acos(Math.max(-0.94, 1 - dx / (855 - spine))), grip);
    const { x, z, mesh } = lining(cover, smooth(t / 1.42));
    if (cover.angle() < Math.PI / 2) continue;
    assert.equal(x[0], 0);
    assert.equal(z[0], 0);
    for (let i = 1; i <= COLS; i++) {
      assert.ok(Math.abs(Math.hypot(x[i] - x[i - 1], z[i] - z[i - 1]) - 1 / COLS) < 1e-10);
      for (const j of [0, ROWS]) {
        const k = 3 * (j * (COLS + 1) + i);
        assert.ok(Math.abs(mesh[k] - x[i] * WIDTH) < 1e-9);
        assert.ok(Math.abs(mesh[k + 2] - z[i] * WIDTH) < 1e-9);
      }
      bow = Math.max(bow, Math.abs(z[i] * x[COLS] - x[i] * z[COLS]) * WIDTH);
    }
  }
  assert.ok(bow > 0.005);
  const flat = lining(new Cover(true), 1);
  assert.equal(flat.x.at(-1), -1);
  assert.ok(Math.max(...flat.z) < 1e-9);
});

test("lifting the snow cabin issue removes the painted shadow and casts a separate moving shadow", async () => {
  const bundle = await build({
    stdin: {
      resolveDir: import.meta.dirname,
      contents: `
        import { desk } from "../browser/desk.ts";
        import { Cover, STEP } from "../browser/cover.ts";
        import { PageBlock } from "../browser/page-block.ts";
        import { projection, smooth } from "../browser/room-camera.ts";
        import { lining } from "../browser/lining.ts";
        globalThis[${JSON.stringify(ENTRY)}]=async src=>{
          const photo=new Image();
          photo.src=src;
          await photo.decode();
          const room=document.createElement("div");
          const table=desk(photo,room);
          table.reveal(2);
          const [wood,shade]=room.children;
          const sample=document.createElement("canvas");
          sample.width=1280;
          sample.height=720;
          const ctx=sample.getContext("2d",{willReadFrequently:true});
          ctx.drawImage(photo,0,0,1280,720);
          function edge(){
            const pixels=ctx.getImageData(550,625,130,36).data;
            let delta=0;
            for(let i=0;i<130;i++){
              const row=Math.round(17-.054*i);
              const p=(row*130+i)*4;
              delta+=pixels[p+130*4*10+1]-pixels[p+1];
            }
            return delta/130;
          }
          const original=edge();
          ctx.drawImage(wood,0,0);
          const restored=edge();
          const cover=new Cover(),block=new PageBlock(false,17);
          const rect=new DOMRect(0,0,1280,720);
          const samples=[];
          for(let i=1;i<=165;i++){
            const elapsed=i*STEP;
            const phase=elapsed/1.42;
            const travel=smooth(phase);
            const opening=Math.max(0,(elapsed-.17)/.68);
            cover.step(opening<1?1.44*(1-Math.cos(Math.PI*opening)):null);
            block.step(travel,cover.angle());
            if(![45,90,165].includes(i))continue;
            table.cast(block,lining(cover,travel).mesh,projection(2,rect,1280,720,658/920,phase),rect,travel);
            ctx.clearRect(0,0,1280,720);
            ctx.drawImage(shade,0,0);
            const pixels=ctx.getImageData(340,516,490,180).data;
            let weight=0,sum=0;
            for(let p=3;p<pixels.length;p+=4){
              weight+=pixels[p];
              sum+=(Math.floor(p/4)%490)*pixels[p];
            }
            samples.push({weight,center:weight?sum/weight:0});
          }
          table.reset();
          return {original,restored,samples,hidden:wood.hidden&&shade.hidden};
        };`,
    },
    bundle: true,
    format: "iife",
    write: false,
  });
  const source = readFileSync(new URL("../room.png", import.meta.url)).toString("base64");
  const result = await measure<string, { original: number; restored: number; samples: { weight: number; center: number }[]; hidden: boolean }>({
    document: "<!doctype html><meta charset=utf-8>",
    script: bundle.outputFiles[0]!.text,
    resolve: () => undefined,
    inputs: new Map([[1280, "data:image/png;base64," + source]]),
  });
  const { original, restored, samples, hidden } = result.get(1280)!;
  assert.ok(original > 15);
  assert.ok(Math.abs(restored) < original * 0.5);
  assert.ok(samples[0].weight > 0 && samples[1].weight > 0);
  assert.ok(samples[1].center < samples[0].center - 10);
  assert.equal(samples[2].weight, 0);
  assert.ok(hidden);
});
