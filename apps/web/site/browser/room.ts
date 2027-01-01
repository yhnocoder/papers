import { lining, leftPage } from "./lining.ts";
import { desk } from "./desk.ts";
import { boba } from "./boba.ts";
import { Cover, STEP } from "./cover.ts";
import { PageBlock } from "./page-block.ts";
import { bentPage } from "./bent-page.ts";
import { renderer } from "./room-gl.ts";
import { books, plane, projection, smooth, PAGE, HEIGHT_PX } from "./room-camera.ts";

const TURN = 0.68;
const TRAVEL = 1.42;

export function readingRoom(date: string, source: string, initial: boolean, spread: () => string, canEnter: () => boolean) {
  const root = document.documentElement;
  const book = document.getElementById("book")!;
  const dialog = document.createElement("dialog");
  dialog.id = "room";
  dialog.setAttribute("aria-label", "阅览室");
  const scene = document.createElement("div");
  const room = document.createElement("div");
  room.id = "interior";
  const photo = new Image();
  photo.alt = "";
  room.append(photo);
  const table = desk(photo, room);
  const surroundings = document.createElement("div");
  surroundings.id = "surroundings";
  surroundings.append(room);
  book.before(surroundings);
  const canvas = document.createElement("canvas");
  const skip = document.createElement("button");
  skip.className = "skip";
  skip.textContent = "直接阅读";
  skip.onclick = () => read();
  dialog.append(scene, canvas, skip);
  document.body.append(dialog);
  const jacket = document.createElement("div");
  jacket.id = "jacket";
  jacket.hidden = true;
  const print = new Image();
  print.alt = "";
  jacket.append(print);
  book.append(jacket);
  function projectPrint(index: number) {
    const [a, b, g, c, d, h, x, y] = plane(books[index]);
    const uv = new DOMMatrix([a / PAGE, b / PAGE, 0, g / PAGE, c / HEIGHT_PX, d / HEIGHT_PX, 0, h / HEIGHT_PX, 0, 0, 1, 0, x, y, 0, 1]);
    print.style.transform = uv.inverse().toString();
    print.src = source;
    jacket.hidden = false;
  }
  const launch = document.createElement("button");
  launch.className = "desk";
  launch.textContent = "书桌";
  launch.title = "回到书桌";
  book.tabIndex = -1;
  let draw: ReturnType<typeof renderer> = null;
  let frame = 0,
    selected = -1,
    home = 2,
    scroll: number | null = null;
  let motion: "grip" | "release" | "turn" | "enter" | "return" = "turn";
  let last = 0,
    elapsed = 0,
    accumulated = 0,
    angle = 0,
    grip = 0.72;
  let cover = new Cover();
  let block = new PageBlock();
  const bent = bentPage(book);
  const left = leftPage(book);
  let progress = 0,
    speed = 0,
    releasedAt = 0,
    releasedSpeed = 0;
  function followGrip() {
    const target = (0.65 * cover.angle()) / Math.PI;
    const force = 100 * (target - progress) - 20 * speed;
    speed += STEP * Math.max(-4, Math.min(4, force));
    progress = Math.max(0, Math.min(0.7, progress + speed * STEP));
  }
  const reduce = matchMedia("(prefers-reduced-motion: reduce)");
  const place = () => {
    const rect = scene.getBoundingClientRect();
    Object.assign(room.style, { left: rect.left + "px", top: rect.top + "px", width: rect.width + "px", height: rect.height + "px" });
    return rect;
  };
  function pose() {
    const rect = place();
    const travel = smooth(progress);
    const opening = cover.angle();
    const matrix = projection(selected, rect, innerWidth, innerHeight, parseFloat(root.style.getPropertyValue("--k")), progress, opening);
    const w = matrix[3] * PAGE + matrix[7] * HEIGHT_PX * 0.5 + matrix[15];
    const x = (matrix[0] * PAGE + matrix[4] * HEIGHT_PX * 0.5 + matrix[12]) / w;
    const y = (matrix[1] * PAGE + matrix[5] * HEIGHT_PX * 0.5 + matrix[13]) / w;
    const scale = (Math.hypot(matrix[0] - matrix[3] * x, matrix[1] - matrix[3] * y) * devicePixelRatio) / w;
    const radius = Math.min(1.45, 0.42 * Math.sqrt(Math.max(0, 1 / (scale * scale) - 1)));
    book.style.setProperty("--ink-blur", radius * (1 - smooth((progress - 0.6) / 0.28)) + "px");
    const shape = lining(cover, travel);
    const inside = left.render(shape, opening, travel);
    bent.render(block, matrix, progress, inside);
    const fold = Math.PI - opening;
    const flat = 1 - smooth(fold / 0.34);
    book.style.transform = "matrix3d(" + matrix.join(",") + ")";
    book.style.setProperty("--fold", fold + "rad");
    book.style.setProperty("--flat", String(flat));
    book.style.setProperty("--shade", String(0.26 * Math.sin(fold)));
    book.style.setProperty("--height", String(Math.sin(Math.PI * travel)));
    surroundings.style.opacity = String(1 - smooth((progress - 0.32) / 0.68));
    room.style.transform = "scale(" + (1 + travel * 0.45) + ")";
    room.style.filter = "blur(" + smooth((progress - 0.12) / 0.8) * 7.5 + "px)";
    book.style.setProperty("--sun", String(1 - smooth((travel - 0.13) / 0.73)));
    table.cast(block, shape.mesh, matrix, rect, travel);
    root.style.setProperty("--tools", String(smooth((progress - 0.74) / 0.26)));
    canvas.hidden = !draw || fold < 0.002;
    if (!canvas.hidden) draw?.(selected, opening, shape.mesh, matrix, 1 - flat, block);
  }
  function reset() {
    cancelAnimationFrame(frame);
    bent.clear();
    left.clear();
    selected = -1;
    canvas.hidden = true;
    dialog.classList.remove("moving");
    setTeaBusy(false);
    book.style.removeProperty("transform");
    for (const key of ["--fold", "--flat", "--shade", "--height", "--sun", "--ink-blur"]) book.style.removeProperty(key);
    table.reset();
    jacket.hidden = true;
    surroundings.style.opacity = "";
    room.style.transform = "";
    room.style.filter = "";
    root.style.removeProperty("--tools");
  }
  function read() {
    if (selected !== -1) home = selected;
    reset();
    dialog.close();
    book.focus({ preventScroll: true });
    surroundings.hidden = true;
    root.classList.remove("at-desk", "carrying");
    const url = location.pathname + location.search + spread();
    if (history.state?.desk && photo.naturalWidth) history.pushState({ fromDesk: true }, "", url);
    else history.replaceState(history.state?.fromDesk ? history.state : null, "", url);
  }
  function rest() {
    reset();
    root.classList.add("at-desk");
    root.classList.remove("carrying");
    place();
  }
  function show(back = false) {
    if (!canEnter() || dialog.open) return;
    canvas.hidden = true;
    dialog.showModal();
    dialog.focus();
    dialog.scrollLeft = back && scroll !== null ? scroll : (dialog.scrollWidth - dialog.clientWidth) / 2;
    surroundings.hidden = false;
    history.replaceState({ desk: true }, "", location.pathname + location.search);
    if (back && !reduce.matches) start(home, "return");
    else rest();
  }
  dialog.oncancel = (e) => {
    e.preventDefault();
    if (!photo.naturalWidth) read();
    else if (selected === -1) open(home, false);
  };
  dialog.onscroll = () => {
    if (selected === -1) place();
  };
  addEventListener("resize", () => {
    if (dialog.open) place();
  });
  for (const name of ["pointerdown", "pointermove", "pointerup", "pointercancel", "keydown", "wheel"])
    dialog.addEventListener(name, (e) => e.stopPropagation());
  function animate(now: number) {
    accumulated += Math.min(0.05, Math.max(0, (now - last) / 1000));
    last = now;
    while (accumulated >= STEP) {
      accumulated -= STEP;
      elapsed += STEP;
      if (motion === "grip") cover.step(angle, grip);
      else if (motion === "turn" || motion === "return") {
        const back = motion === "return";
        const at = elapsed - (back ? 0.5 : 0.17);
        if (at >= 0) {
          const target = (2.88 * (1 - Math.cos((Math.PI * at) / TURN))) / 2;
          cover.step(at > TURN ? null : back ? Math.PI - target : target, grip);
        }
      } else cover.step(null);
      if (motion === "grip" || motion === "release") {
        followGrip();
        if (motion === "release") {
          const side = cover.landed();
          if (side === "closed" && progress < 0.012) {
            rest();
            return;
          }
          if (side === "open") {
            motion = "enter";
            releasedAt = progress;
            releasedSpeed = Math.max(0, speed);
            elapsed = 0;
          }
        }
      } else if (motion === "enter") {
        const duration = TRAVEL * (1 - releasedAt);
        const t = Math.min(1, elapsed / duration);
        progress = releasedAt + (1 - releasedAt) * t + (releasedSpeed * duration - (1 - releasedAt)) * t * (1 - t) ** 2;
      } else {
        const t = Math.min(1, elapsed / TRAVEL);
        progress = motion === "return" ? 1 - t : t;
      }
      block.step(smooth(progress), cover.angle());
      if (motion === "return" && progress === 0) {
        rest();
        return;
      }
      if (progress >= 1 && motion !== "return") {
        read();
        return;
      }
    }
    pose();
    frame = requestAnimationFrame(animate);
  }
  function start(index: number, mode: typeof motion) {
    selected = home = index;
    scroll = dialog.scrollLeft;
    motion = mode;
    cover = new Cover(mode === "return");
    const spreads = [...book.querySelectorAll(".spread")];
    const current = spreads.findIndex((el) => el.classList.contains("onR"));
    block = new PageBlock(mode === "return", spreads.length - current);
    progress = mode === "return" ? 1 : 0;
    speed = 0;
    elapsed = accumulated = angle = 0;
    dialog.classList.add("moving");
    setTeaBusy(true);
    root.classList.remove("at-desk");
    root.classList.add("carrying");
    table.reveal(index);
    if (!draw) projectPrint(index);
    canvas.hidden = false;
    pose();
    last = performance.now();
    frame = requestAnimationFrame(animate);
  }
  function open(index: number, drag: boolean) {
    if (selected !== -1) return;
    home = index;
    if (reduce.matches) {
      scroll = dialog.scrollLeft;
      read();
      return;
    }
    if (!photo.naturalWidth) return;
    start(index, drag ? "grip" : "turn");
  }
  books.forEach((corners, i) => {
    const button = document.createElement("button");
    button.setAttribute("aria-label", `打开 ${date} · ${["雪城", "红果", "木屋", "海岸", "山茶"][i]}`);
    button.title = "点击打开，或向左拖动封面";
    const xs = corners.filter((_, j) => j % 2 === 0),
      ys = corners.filter((_, j) => j % 2 === 1);
    const x = Math.min(...xs),
      y = Math.min(...ys),
      w = Math.max(...xs) - x,
      h = Math.max(...ys) - y;
    button.style.left = x / 12.8 + "%";
    button.style.top = y / 7.2 + "%";
    button.style.width = w / 12.8 + "%";
    button.style.height = h / 7.2 + "%";
    button.style.clipPath = "polygon(" + xs.map((v, j) => `${(100 * (v - x)) / w}% ${(100 * (ys[j] - y)) / h}%`).join(",") + ")";
    let down = 0,
      width = 0;
    button.onpointerdown = (e) => {
      if (e.button || !e.isPrimary || selected !== -1) return;
      const rect = button.getBoundingClientRect();
      down = e.clientX;
      const at = (e.clientY - rect.top) / rect.height;
      const binding = rect.left + (((corners[0] - x) * (1 - at) + (corners[6] - x) * at) * rect.width) / w;
      width = Math.max(30, Math.min(e.clientX - binding, Math.max(30, e.clientX - 8)));
      grip = Math.max(0.15, Math.min(0.85, at));
      button.setPointerCapture(e.pointerId);
    };
    button.onpointermove = (e) => {
      if (!dialog.open || !button.hasPointerCapture(e.pointerId) || (down - e.clientX < 5 && selected === -1)) return;
      if (selected === -1) open(i, true);
      if (motion === "grip" && selected === i) angle = Math.acos(Math.max(-0.94, Math.min(1, 1 - (down - e.clientX) / width)));
    };
    button.onlostpointercapture = () => {
      if (motion === "grip" && selected === i) {
        motion = "release";
      }
    };
    button.onclick = (e) => {
      if (dialog.open) {
        if (e.detail === 0) grip = 0.72;
        open(i, false);
      }
    };
    scene.append(button);
  });
  const setTeaBusy = boba(room, scene, photo);
  photo.onload = () => {
    skip.hidden = true;
    launch.textContent = "书桌";
    launch.title = "回到书桌";
    draw = renderer(canvas, photo);
    if (window.requestIdleCallback) window.requestIdleCallback(table.prepare);
    launch.hidden = false;
  };
  photo.onerror = () => {
    if (dialog.open) read();
    launch.hidden = false;
    launch.textContent = "重试书桌";
    launch.title = "书房图片加载失败，点击重试";
  };
  canvas.addEventListener("webglcontextlost", (e) => {
    e.preventDefault();
    draw = null;
    if (selected !== -1) projectPrint(selected);
  });
  canvas.addEventListener("webglcontextrestored", () => {
    draw = renderer(canvas, photo);
    if (draw) jacket.hidden = true;
  });
  launch.hidden = true;
  launch.onclick = () => {
    if (!canEnter()) return;
    if (!photo.naturalWidth) {
      photo.src = source;
      show();
    } else if (history.state?.fromDesk) history.back();
    else show(true);
  };
  addEventListener("popstate", (event) => {
    if (event.state?.desk && !dialog.open) {
      if (canEnter() && photo.naturalWidth) show(true);
      else history.replaceState(null, "", spread());
    } else if (event.state?.fromDesk && dialog.open) {
      if (selected !== -1) reset();
      if (photo.naturalWidth) open(home, false);
      else read();
    }
  });
  surroundings.hidden = true;
  photo.src = source;
  if (initial) show();
  return { launch, active: () => dialog.open };
}
