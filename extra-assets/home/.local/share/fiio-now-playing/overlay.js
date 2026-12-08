const overlay = document.querySelector('.overlay');
const title = document.querySelector('#title');
const artist = document.querySelector('#artist');
const status = document.querySelector('#status');
const cover = document.querySelector('#cover');
const labels = { playing: 'Now playing', paused: 'Paused', buffering: 'Loading' };
let coverPath;
let lastState = 0;

function render(track) {
  if (!track.title || !Object.hasOwn(labels, track.status)) {
    overlay.hidden = true;
    overlay.dataset.status = '';
    return;
  }

  overlay.dataset.status = track.status;
  const label = labels[track.status];
  if (status.textContent !== label) status.textContent = label;
  if (title.textContent !== track.title) title.textContent = track.title;
  if (artist.textContent !== track.artist) artist.textContent = track.artist;
  artist.hidden = !track.artist;
  overlay.hidden = false;

  const nextCover = track.artwork || '';
  if (nextCover === coverPath) return;
  coverPath = nextCover;
  cover.hidden = true;
  if (nextCover) cover.src = nextCover;
  else cover.removeAttribute('src');
}

cover.addEventListener('load', () => { cover.hidden = false; });
cover.addEventListener('error', () => {
  cover.hidden = true;
  coverPath = undefined;
});

async function refresh() {
  try {
    const response = await fetch('/state', { cache: 'no-store', signal: AbortSignal.timeout(2000) });
    if (!response.ok) throw new Error(`Overlay state: ${response.status}`);
    render(await response.json());
    lastState = performance.now();
  } catch {
    if (performance.now() - lastState >= 4000) render({});
  } finally {
    window.setTimeout(refresh, 1000);
  }
}

refresh();
