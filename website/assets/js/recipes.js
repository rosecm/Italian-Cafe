// Plays the steps of the recipes, one after the other. Each tile is complete without this script.
const root = document.documentElement;
const steps = [...document.querySelectorAll(".step")];
const visible = new Set();
const FLIGHT = 600;
const WORK = 1700;
let current = null;
let last = -1;

const center = (box) => [box.left + box.width / 2, box.top + box.height / 2];

// Makes all movements of a step at the same time, with a delay for each one. Nothing stays changed at the end.
function animate(step) {
  const all = (selector) => [...step.querySelectorAll(selector)];
  const [things, stages] = [all(".in img"), all(".stage")];
  const [result] = all(".result");
  const hasStart = "start" in step.dataset;
  // A plate goes to the place of the slice and waits there.
  const isPlate = hasStart && step.classList.contains("parts");
  const movements = [];
  const move = (element, frames, delay, duration, easing = "ease-in-out") => {
    movements.push(element.animate(frames, { delay, duration, easing }));
  };
  const hold = (element, opacity, from, to) => move(element, [{ opacity }, { opacity }], from, to - from, "linear");

  const landings = things.map((_, index) => 300 + index * 650 + FLIGHT);
  // The knife starts while the plate is on its way.
  const workStart = landings.at(-1) + (isPlate ? -550 : 150);
  const workTime = step.querySelector(".ring") ? WORK : step.dataset.do === "act" ? 700 : 0;
  const done = workStart + workTime;
  const end = done + 1500;

  things.forEach((thing, index) => {
    const target = isPlate ? result : stages[0];
    const [from, to] = [thing.getBoundingClientRect(), target.getBoundingClientRect()];
    const [x, y] = center(to).map((value, axis) => value - center(from)[axis]);
    const stays = isPlate || (!hasStart && index === 0);
    const size = stays ? Math.min(to.width / from.width, to.height / from.height) : 0.6;
    move(thing, [
      { transform: "none", easing: "ease-out" },
      { transform: `translate(${x * 0.35}px, ${y * 0.15 - 12}px) scale(1.1)`, offset: 0.4, easing: "ease-in" },
      { opacity: 1, offset: 0.85 },
      { transform: `translate(${x}px, ${y}px) scale(${size})`, opacity: stays ? 1 : 0.4 },
    ], landings[index] - FLIGHT, FLIGHT);
    if (isPlate) {
      move(thing, Array(2).fill({ transform: `translate(${x}px, ${y}px) scale(${size})` }), landings[index], done - landings[index]);
    }
    hold(thing, 0, isPlate ? done : landings[index], end);
    move(thing, [{ opacity: 0 }, { opacity: 1 }], end, 300);
  });

  // The bowl fills, or the thing lies on the counter.
  const shown = hasStart ? [0, ...landings] : landings;
  stages.forEach((stage, index) => {
    hold(stage, 1, shown[index], index + 1 < stages.length ? shown[index + 1] : done);
  });
  landings.forEach((time, index) => {
    const stage = stages[Math.min(hasStart ? index + 1 : index, stages.length - 1)];
    if (!isPlate) {
      move(stage, [{ scale: 1 }, { scale: "1.07 0.92" }, { scale: 1 }], time, 200);
    }
  });

  const [worker] = step.dataset.do === "act" ? stages.slice(-1) : all(".place");
  if (workTime) {
    move(worker, step.dataset.do === "act"
      ? Array.from({ length: 13 }, (_, index) => ({ transform: index % 12 ? `rotate(${index % 2 ? 5 : -5}deg) translateY(${index % 2 ? -3 : 0}px)` : "none" }))
      : Array.from({ length: 9 }, (_, index) => ({ scale: index % 2 ? "1.015 0.985" : 1 })), workStart, workTime);
  }
  for (const time of all(".time")) {
    move(time, Array(2).fill({ strokeDashoffset: 100 }), 0, workStart);
    move(time, [{ strokeDashoffset: 100 }, { strokeDashoffset: 0 }], workStart, workTime, "linear");
  }

  for (const element of all(".result, .left, .back")) {
    hold(element, 0, 0, done);
  }
  move(result, [{ scale: 0.85 }, { scale: 1.1 }, { scale: 1 }], done, 350);
  for (const back of all(".back")) {
    const [x] = center(stages[0].getBoundingClientRect());
    move(back, [{ transform: `translateX(${x - center(back.getBoundingClientRect())[0]}px)` }, { transform: "none" }], done, 500);
  }
  return movements;
}

async function playNext() {
  if (current || !root.classList.contains("is-moving") || !visible.size) {
    return;
  }
  const next = [...visible].sort((a, b) => a - b);
  last = next.find((index) => index > last) ?? next[0];
  const step = steps[last];
  current = { index: last, movements: animate(step) };
  step.classList.add("is-playing");
  await Promise.allSettled(current.movements.map((movement) => movement.finished));
  step.classList.remove("is-playing");
  current = null;
  setTimeout(playNext, 250);
}

function stop() {
  for (const movement of current?.movements ?? []) {
    movement.cancel();
  }
}

const watcher = new IntersectionObserver((entries) => {
  for (const { target, isIntersecting } of entries) {
    visible[isIntersecting ? "add" : "delete"](steps.indexOf(target));
  }
  if (current && !visible.has(current.index)) {
    stop();
  }
  playNext();
}, { threshold: 0.75 });

root.addEventListener("movingchange", () => (root.classList.contains("is-moving") ? playNext() : stop()));
for (const step of steps) {
  watcher.observe(step);
}
