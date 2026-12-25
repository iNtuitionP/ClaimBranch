const clips = {
  create: {
    title: 'Add a subclaim with Claude Code',
    description: 'Ask for a child of the selected claim. Review the proposed wording and parent, then save a draft. The dashed line shows where it belongs.',
    jump: [14, 'Jump to draft review'],
  },
  revision: {
    title: 'Revise a claim without losing its evidence',
    description: 'Narrow the statement to the essays tested. Compare both versions, write a reason and confirm the change. The same observations still connect to the claim.',
    jump: [13.52, 'Jump to edit review'],
  },
  claude: {
    title: 'Ask what the results support',
    description: 'Follow the selected claim into the prompt. Claude Code explains why the rubric score alone cannot establish that readers preferred the longer essays.',
    jump: [13.4, 'Jump to answer'],
  },
  trace: {
    title: 'Follow one observation to two claims',
    description: 'The same blind vote supports the case for concise writing and limits what the higher rubric score tells us. Follow the links back to the experiment.',
  },
  draft: {
    title: 'Keep an open question on the graph',
    description: 'Use Add node to sketch an idea beside a claim. A private draft can stay unfinished while you decide what evidence would answer the question.',
  },
  edit: {
    title: 'Refine the scope of a claim',
    description: 'Press Enter to open a card and Tab to reach Scope. Edit the field with the surrounding argument still in view.',
  },
};

const player = document.querySelector('video');
const items = Array.from(document.querySelectorAll('nav a'));
const next = document.querySelector('#next');
const jump = document.querySelector('#jump');
const error = document.querySelector('#error');

function play() {
  player.play().catch(() => {
    if (player.error) error.hidden = false;
  });
}

function selectClip(autoplay) {
  const active = items.find(item => item.hash === location.hash) || items[0];
  const clip = clips[active.hash.slice(1)];
  const file = 'media/' + active.dataset.file;
  for (const item of items) item.removeAttribute('aria-current');
  active.setAttribute('aria-current', 'true');
  error.hidden = true;
  player.poster = file + '.png';
  player.src = file + '.mp4';
  player.setAttribute('aria-label', clip.title);
  document.querySelector('#title').textContent = clip.title;
  document.querySelector('#description').textContent = clip.description;
  document.querySelector('#download').href = player.src;
  jump.hidden = !clip.jump;
  if (clip.jump) {
    jump.textContent = clip.jump[1];
    jump.onclick = () => {
      player.currentTime = clip.jump[0];
      play();
    };
  }
  next.hidden = false;
  next.onclick = () => { location.hash = items[(items.indexOf(active) + 1) % items.length].hash; };
  if (autoplay) play();
}

player.addEventListener('error', () => { error.hidden = false; });
window.addEventListener('hashchange', () => {
  selectClip(true);
  if (matchMedia('(max-width: 870px)').matches) player.scrollIntoView({block: 'nearest'});
});
for (const item of items) {
  item.addEventListener('click', () => {
    if (item.hash === location.hash) {
      player.currentTime = 0;
      play();
      player.scrollIntoView({block: 'nearest'});
    }
  });
}
selectClip(items.some(item => item.hash === location.hash));
