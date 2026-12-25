// The switch between the day look and the evening look of the page.
const root = document.documentElement;
const prefersEvening = matchMedia("(prefers-color-scheme: dark)");
const prefersLessMotion = matchMedia("(prefers-reduced-motion: reduce)");
const switches = document.querySelectorAll(".time-switch");
const eveningSources = document.querySelectorAll("source[data-evening]");

const isEvening = () => (root.dataset.time ? root.dataset.time === "evening" : prefersEvening.matches);

function showLabels() {
  root.classList.toggle("is-evening", isEvening());
  for (const button of switches) {
    button.hidden = false;
    button.querySelector(".label").textContent = isEvening() ? "Show the day" : "Show the evening";
  }
}

// The old and the new look blend. So wait for the new pictures on the screen, but not for long.
function loadVisiblePictures() {
  const visible = [...document.images].filter((image) => {
    const box = image.getBoundingClientRect();
    return box.bottom > 0 && box.top < innerHeight;
  });
  const loaded = Promise.allSettled(visible.map((image) => image.decode()));
  return Promise.race([loaded, new Promise((resolve) => setTimeout(resolve, 1500))]);
}

function changeTime() {
  root.dataset.time = isEvening() ? "day" : "evening";
  for (const source of eveningSources) {
    source.media = isEvening() ? "all" : "not all";
  }
  showLabels();
  return loadVisiblePictures();
}

for (const button of switches) {
  button.addEventListener("click", () => {
    if (document.startViewTransition && !prefersLessMotion.matches) {
      document.startViewTransition(changeTime);
    } else {
      changeTime();
    }
  });
}

prefersEvening.addEventListener("change", showLabels);
showLabels();
