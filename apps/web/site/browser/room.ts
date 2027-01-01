import { Cover, STEP } from "./cover.ts";
import { books, renderer } from "./room-gl.ts";

export function readingRoom(date: string, source: string, initial: boolean, spread: () => string, canEnter: () => boolean) {
  const dialog = document.createElement("dialog");
  dialog.id = "room";
  dialog.setAttribute("aria-label", "阅览室");
  const scene = document.createElement("div");
  const photo = new Image();
  photo.alt = "林间阅览室，桌上摆着五本杂志";
  const canvas = document.createElement("canvas");
  canvas.width = 1920;
  canvas.height = 1080;
  scene.append(photo, canvas);
  dialog.append(scene);
  document.body.append(dialog);
  const launch = document.createElement("button");
  launch.className = "desk";
  launch.textContent = "书桌";
  launch.title = "回到书桌";
  let draw: ReturnType<typeof renderer> = null;
  let frame = 0;
  let selected = -1;
  let motion: "grip" | "release" | "turn" | "enter" = "turn";
  let last = 0,
    elapsed = 0,
    accumulated = 0,
    angle = 0;
  let grip = 0.72;
  let focusX = 0,
    focusY = 0;
  function focus(zoom: number) {
    const progress = zoom * zoom * (3 - 2 * zoom);
    const scale = 1 + progress * 2.35;
    const rect = dialog.getBoundingClientRect();
    const move = (center: number, span: number, scroll: number, target: number) => {
      const desired = progress * (scroll + center - target) - target * (scale - 1);
      const min = Math.min(0, scroll + 2 * center - span * scale);
      return Math.max(min, Math.min(scroll, desired));
    };
    const x = move(rect.width / 2, scene.offsetWidth, dialog.scrollLeft, focusX * scene.offsetWidth);
    const y = move(rect.height / 2, scene.offsetHeight, 0, focusY * scene.offsetHeight);
    scene.style.transform = `translate3d(${x}px,${y}px,0) scale(${scale})`;
  }
  let cover = new Cover();
  const reduce = matchMedia("(prefers-reduced-motion: reduce)");
  function exit() {
    cancelAnimationFrame(frame);
    selected = -1;
    motion = "turn";
    dialog.classList.remove("moving");
    dialog.close();
    dialog.style.opacity = "";
    scene.style.transform = "";
    canvas.hidden = true;
    history.replaceState(null, "", location.pathname + location.search + spread());
  }
  function show() {
    if (!canEnter() || dialog.open) return;
    canvas.hidden = true;
    dialog.showModal();
    dialog.focus();
    dialog.scrollLeft = (dialog.scrollWidth - dialog.clientWidth) / 2;
    history.replaceState(null, "", location.pathname + location.search);
  }
  dialog.oncancel = (e) => {
    e.preventDefault();
    exit();
  };
  for (const name of ["pointerdown", "pointermove", "pointerup", "pointercancel", "keydown", "wheel"])
    dialog.addEventListener(name, (e) => e.stopPropagation());
  function animate(now: number) {
    accumulated += Math.min(0.05, (now - last) / 1000);
    last = now;
    while (accumulated >= STEP) {
      accumulated -= STEP;
      elapsed += STEP;
      if (motion === "grip") cover.step(angle, grip);
      else if (motion === "turn" && elapsed < 0.61) cover.step(1.41 * (1 - Math.cos((Math.PI * elapsed) / 0.61)), grip);
      else cover.step(null);
      if (motion === "release") {
        const side = cover.landed();
        if (side === "closed") {
          selected = -1;
          canvas.hidden = true;
          dialog.classList.remove("moving");
          return;
        }
        if (side === "open") {
          motion = "enter";
          elapsed = 0;
        }
      }
    }
    draw?.(selected, cover);
    if (motion === "turn" || motion === "enter") {
      const duration = motion === "turn" ? 0.86 : 0.42;
      const zoom = Math.min(1, elapsed / duration);
      focus(zoom);
      dialog.style.opacity = String(Math.min(1, (duration - elapsed) / 0.25));
      if (elapsed >= duration) {
        exit();
        return;
      }
    }
    frame = requestAnimationFrame(animate);
  }
  function open(index: number, drag: boolean) {
    if (selected !== -1) return;
    if (!draw || reduce.matches) {
      exit();
      return;
    }
    selected = index;
    dialog.classList.add("moving");
    motion = drag ? "grip" : "turn";
    cover = new Cover();
    elapsed = accumulated = angle = 0;
    last = performance.now();
    canvas.hidden = false;
    const corners = books[index];
    focusX = (corners[0] + corners[6]) / 2560;
    focusY = (corners[1] + corners[7]) / 1440;
    frame = requestAnimationFrame(animate);
  }
  const buttons = books.map((corners, i) => {
    const button = document.createElement("button");
    button.setAttribute("aria-label", `打开 ${date} · ${["雪城", "红果", "木屋", "海岸", "山茶"][i]}`);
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
      if (!button.hasPointerCapture(e.pointerId) || (down - e.clientX < 5 && selected === -1)) return;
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
    return button;
  });
  photo.onload = () => {
    draw = renderer(canvas, photo, date);
    launch.hidden = false;
  };
  photo.onerror = () => {
    if (dialog.open) exit();
  };
  canvas.addEventListener("webglcontextlost", (e) => {
    e.preventDefault();
    draw = null;
    if (dialog.open) exit();
  });
  canvas.addEventListener("webglcontextrestored", () => {
    draw = renderer(canvas, photo, date);
  });
  launch.hidden = true;
  launch.onclick = show;
  launch.addEventListener("keydown", (e) => {
    if (e.key === " ") e.stopPropagation();
  });
  photo.src = source;
  if (initial) show();
  return { launch, active: () => dialog.open };
}
