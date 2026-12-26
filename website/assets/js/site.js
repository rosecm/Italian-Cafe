// The switch between the day look and the evening look of the page, and the clips.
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

const clips = [...document.querySelectorAll(".clip video")];
const clipSwitch = document.querySelector(".clip-switch");
const clipsOnScreen = new Set();
const startedClips = new Set();
let clipChoice = null;

// The clips do not start by themselves when the visitor wants less motion or less data.
const isPlaying = () => (clipChoice ? clipChoice === "play" : !prefersLessMotion.matches && !navigator.connection?.saveData);
const fitsTime = (video) => !video.dataset.time || video.dataset.time === (isEvening() ? "evening" : "day");

function refreshClips() {
  for (const video of clips) {
    if (isPlaying() && fitsTime(video) && clipsOnScreen.has(video)) {
      video.play().catch(() => {});
    } else {
      video.pause();
    }
    video.classList.toggle("is-shown", fitsTime(video) && startedClips.has(video));
  }
  clipSwitch.classList.toggle("is-playing", isPlaying());
  clipSwitch.querySelector(".label").textContent = `${isPlaying() ? "Pause" : "Play"} the ${clipSwitch.dataset.moving}`;
  root.classList.toggle("is-moving", isPlaying());
  root.dispatchEvent(new Event("movingchange"));
}

// The pictures and the text of the first screen are more important, so the clips wait until the page is complete.
function watchClips() {
  const near = new IntersectionObserver((entries) => {
    for (const { target, isIntersecting } of entries) {
      if (isIntersecting && isPlaying() && fitsTime(target)) {
        target.preload = "auto";
      }
    }
  }, { rootMargin: "50% 0px" });
  const onScreen = new IntersectionObserver((entries) => {
    for (const { target, isIntersecting } of entries) {
      clipsOnScreen[isIntersecting ? "add" : "delete"](target);
    }
    refreshClips();
  }, { threshold: 0.25 });
  for (const video of clips) {
    video.addEventListener("playing", () => {
      startedClips.add(video);
      refreshClips();
    });
    near.observe(video);
    onScreen.observe(video);
  }
  clipSwitch.hidden = !clips.length;
  refreshClips();
}

clipSwitch.addEventListener("click", () => {
  clipChoice = isPlaying() ? "pause" : "play";
  refreshClips();
});
prefersLessMotion.addEventListener("change", refreshClips);
if (document.readyState === "complete") {
  watchClips();
} else {
  addEventListener("load", watchClips);
}

function changeTime() {
  root.dataset.time = isEvening() ? "day" : "evening";
  for (const source of eveningSources) {
    source.media = isEvening() ? source.dataset.evening : "not all";
  }
  showLabels();
  refreshClips();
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

prefersEvening.addEventListener("change", () => {
  showLabels();
  refreshClips();
});
showLabels();
