const DAYS_PER_PAGE = 7;
const $ = id => document.getElementById(id);
const reducedMotion = matchMedia('(prefers-reduced-motion: reduce)');

// ---------- helpers ----------

/** Make an HTML element. Text goes in as text, never markup, so data can't inject HTML. */
function el(tag, props = {}, ...children) {
  const node = Object.assign(document.createElement(tag), props);
  node.append(...children);
  return node;
}

function svgEl(tag, attrs = {}, text) {
  const node = document.createElementNS('http://www.w3.org/2000/svg', tag);
  for (const [name, value] of Object.entries(attrs)) node.setAttribute(name, value);
  if (text !== undefined) node.textContent = text;
  return node;
}

/** The URL if it's a web address, else null. */
const webUrl = url => (/^https?:\/\//i.test(url ?? '') ? url : null);

const count = (n, one, many = `${one}s`) => `${n} ${n === 1 ? one : many}`;

function formatDate(date, options) {
  return new Date(`${date}T12:00:00`).toLocaleDateString('en-GB', options);
}

/** "Fri 18 Dec", plus the year when it isn't this year. */
function dayHeading(date) {
  const thisYear = date.startsWith(String(new Date().getFullYear()));
  return formatDate(date, {
    weekday: 'short', day: 'numeric', month: 'short', ...(thisYear ? {} : { year: 'numeric' }),
  }).replace(',', '');
}

function groupBy(items, key) {
  const groups = new Map();
  for (const item of items) {
    const k = key(item);
    if (!groups.has(k)) groups.set(k, []);
    groups.get(k).push(item);
  }
  return groups;
}

async function loadJson(path) {
  const response = await fetch(path, { cache: 'no-cache' });
  if (!response.ok) throw new Error(`${path}: ${response.status}`);
  return response.json();
}

async function loadAlbums() {
  const { weeks } = await loadJson('data/index.json');
  const files = await Promise.all(weeks.map(week => loadJson(`data/weeks/${week}.json`)));
  return files.flatMap(file => file.albums);
}

// ---------- album cards and dialog ----------

/** The cover, over a coloured tile that shows if the cover is missing or fails to load. */
function art(album) {
  const hue = [...album.artist].reduce((h, c) => (h * 31 + c.charCodeAt(0)) % 360, 7);
  const tile = el('div', { className: 'art' }, el('div', { dir: 'auto', ariaHidden: 'true' }, album.artist));
  tile.style.background = `hsl(${hue} 45% 38%)`;
  const cover = webUrl(album.cover_url);
  if (cover) {
    const img = el('img', { alt: '', loading: 'lazy', src: cover });
    img.addEventListener('error', () => img.remove());
    tile.append(img);
  }
  return tile;
}

function card(album, { showDate = false } = {}) {
  const place = showDate
    ? `${formatDate(album.release_date, { day: 'numeric', month: 'short' })} · ${album.place_genre}`
    : album.place_genre;
  const button = el('button', { className: 'card' },
    art(album),
    el('b', { dir: 'auto' }, album.title),
    el('span', { dir: 'auto' }, album.artist),
    el('small', {}, place));
  button.addEventListener('click', () => openAlbum(album));
  return button;
}

const grid = (albums, options) =>
  el('div', { className: 'grid' }, ...albums.map(album => card(album, options)));

const newTab = { target: '_blank', rel: 'noopener' };
const onDesktop = matchMedia('(hover: hover) and (pointer: fine)');

/**
 * Links to the album on Spotify. On a computer the button opens the app, with a link for the web player in case it
 * isn't installed. Phones open the app from an ordinary link by themselves.
 */
function spotifyLinks(album) {
  const id = webUrl(album.spotify_url)?.match(/open\.spotify\.com\/album\/(\w+)/)?.[1];
  if (!id) return [];
  const web = `https://open.spotify.com/album/${id}`;
  const label = '▶ Open in Spotify';
  if (!onDesktop.matches) return [el('a', { className: 'spotify', href: web, ...newTab }, label)];
  return [
    el('a', { className: 'spotify', href: `spotify:album:${id}` }, label),
    el('a', { className: 'web-player', href: web, ...newTab }, 'Web player'),
  ];
}

const siteName = url => new URL(url).hostname.replace(/^www\./, '');

function readMore(album) {
  const links = (album.links ?? []).filter(link => webUrl(link.url));
  if (!links.length) return [];
  return [el('div', { className: 'read-more' },
    el('h3', {}, 'Read more'),
    el('ul', {}, ...links.map(({ title, url }) => el('li', {}, el('a', { href: url, ...newTab }, title || siteName(url))))))];
}

function credit(album) {
  const line = el('p', { className: 'credit' }, 'Note written by Claude');
  // Leave out sources that are already under "Read more".
  const shown = new Set((album.links ?? []).map(link => link.url));
  const sources = (album.sources ?? []).filter(url => webUrl(url) && !shown.has(url));
  sources.forEach((url, i) => {
    line.append(i ? ', ' : `. ${shown.size ? 'Other sources' : 'Sources'}: `, el('a', { href: url, ...newTab }, siteName(url)));
  });
  return line;
}

function openAlbum(album) {
  const dialog = $('album');
  const close = el('button', { className: 'close' }, 'Close');
  close.addEventListener('click', () => dialog.close());
  const date = formatDate(album.release_date, { day: 'numeric', month: 'short', year: 'numeric' });
  dialog.replaceChildren(el('div', { className: 'detail' },
    art(album),
    el('div', {},
      // Focus goes to the title, or a phone would scroll straight to the first link.
      el('h2', { id: 'album-title', dir: 'auto', tabIndex: -1, autofocus: true }, album.title),
      el('p', { className: 'artist', dir: 'auto' }, album.artist),
      el('p', { className: 'meta' }, `${date} · ${album.place_genre}`)),
    el('p', { className: 'note' }, album.description),
    ...readMore(album),
    credit(album),
    el('div', { className: 'actions' }, ...spotifyLinks(album), close)));
  dialog.showModal();
}

// The dialog has no padding, so a click on the dialog element itself is on the backdrop.
$('album').addEventListener('click', event => {
  if (event.target === event.currentTarget) event.currentTarget.close();
});

// ---------- Latest ----------

function setUpLatest(albums) {
  const days = [...groupBy(albums, album => album.release_date)].sort(([a], [b]) => (a < b ? 1 : -1));
  const more = $('more');
  let shown = 0;

  function showMore() {
    const sections = days.slice(shown, shown + DAYS_PER_PAGE).map(([date, released]) =>
      el('section', { className: 'day' },
        el('h2', {}, dayHeading(date), el('small', {}, count(released.length, 'album'))),
        grid(released)));
    $('days').append(...sections);
    shown += sections.length;
    const left = days.length - shown;
    more.hidden = left === 0;
    more.textContent = `Load more (${count(left, 'more day')})`;
    return sections;
  }

  $('days').replaceChildren();
  showMore();
  more.addEventListener('click', () => {
    const [first] = showMore();
    first?.querySelector('.card').focus({ preventScroll: true });
  });
}

// ---------- Months ----------

/** Every month from the first release to the last, as "2026-11", including any with no albums. */
function monthsCovered(albums) {
  const used = albums.map(album => album.release_date.slice(0, 7)).sort();
  const months = [];
  if (!used.length) return months;
  let [year, month] = used[0].split('-').map(Number);
  for (let id = used[0]; id <= used.at(-1);) {
    months.push(id);
    month += 1;
    if (month > 12) [year, month] = [year + 1, 1];
    id = `${year}-${String(month).padStart(2, '0')}`;
  }
  return months;
}

/** A bar of months with a draggable handle at each end of the selection. Calls onChange(first, last) with month IDs. */
function setUpMonths(bar, months, onChange) {
  if (months.length < 2) return; // nothing to choose between
  let first = 0, last = months.length - 1;

  const cells = months.map((id, i) => {
    const name = formatDate(`${id}-01`, { month: 'short' });
    const cell = el('div', { className: 'month' }, el('div', {}, name[0], el('span', {}, name.slice(1))));
    if (i === 0 || id.endsWith('-01')) cell.append(el('small', {}, id.slice(0, 4)));
    return cell;
  });

  function makeHandle(label, move) {
    const handle = el('div', { className: 'handle', role: 'slider', tabIndex: 0, ariaLabel: label });
    handle.addEventListener('pointerdown', event => {
      if (event.button !== 0) return;
      handle.setPointerCapture(event.pointerId);
    });
    handle.addEventListener('pointermove', event => {
      if (!handle.hasPointerCapture(event.pointerId)) return;
      const { left, width } = bar.getBoundingClientRect();
      move(() => Math.round((event.clientX - left) / width * months.length));
    });
    handle.addEventListener('keydown', event => {
      const to = {
        ArrowLeft: edge => edge - 1, ArrowDown: edge => edge - 1,
        ArrowRight: edge => edge + 1, ArrowUp: edge => edge + 1,
        Home: () => 0, End: () => months.length,
      }[event.key];
      if (!to) return;
      event.preventDefault();
      move(to);
    });
    return handle;
  }

  // Handles sit on the edges between months, numbered from 0. At least one month always stays selected.
  const clamp = (value, min, max) => Math.min(max, Math.max(min, value));
  const start = makeHandle('First month', to => select(clamp(to(first), 0, last), last));
  const end = makeHandle('Last month', to => select(first, clamp(to(last + 1), first + 1, months.length) - 1));

  function draw() {
    cells.forEach((cell, i) => cell.classList.toggle('selected', i >= first && i <= last));
    for (const [handle, edge, index, min, max] of [
      [start, first, first, 0, last], [end, last + 1, last, first, months.length - 1],
    ]) {
      handle.style.left = `${edge / months.length * 100}%`;
      handle.ariaValueMin = min;
      handle.ariaValueMax = max;
      handle.ariaValueNow = index;
      handle.ariaValueText = formatDate(`${months[index]}-01`, { month: 'long', year: 'numeric' });
    }
  }

  function select(newFirst, newLast) {
    if (newFirst === first && newLast === last) return;
    [first, last] = [newFirst, newLast];
    draw();
    onChange(months[first], months[last]);
  }

  bar.replaceChildren(...cells, start, end);
  bar.hidden = false;
  draw();
}

// ---------- Map ----------

function setUpMap(map, albums) {
  const svg = $('map'), title = $('map-title'), back = $('back'), list = $('map-list');
  const world = [0, 0, map.W, map.H];
  const countries = new Map(map.countries.map(country => [country.iso, country]));
  let byCountry, byContinent;
  let view = world, animation = 0;
  let current = null, selected = null; // the continent and country being shown, if any

  function useAlbums(shown) {
    byCountry = groupBy(shown, album => album.country);
    byContinent = groupBy(shown, album => countries.get(album.country)?.cont);
  }

  function setView(box) {
    view = box;
    svg.setAttribute('viewBox', box.join(' '));
  }

  function flyTo(target) {
    cancelAnimationFrame(animation);
    if (reducedMotion.matches) return setView(target);
    const from = view, start = performance.now(), duration = 450;
    const step = now => {
      const t = Math.min(1, Math.max(0, now - start) / duration);
      const eased = t < .5 ? 2 * t * t : 1 - (2 - 2 * t) ** 2 / 2;
      setView(from.map((value, i) => value + (target[i] - value) * eased));
      if (t < 1) animation = requestAnimationFrame(step);
    };
    animation = requestAnimationFrame(step);
  }

  const mapWidth = () => Math.min(document.documentElement.clientWidth, 1240) - 40; // as in style.css

  /** A badge radius in map units: in proportion to the view, but never too small to tap. */
  const badgeRadius = (viewWidth, proportion) => Math.max(viewWidth / proportion, 12 * viewWidth / mapWidth());

  /** Grow a box to the map's shape, keeping it centred. Small screens get a square, to zoom in closer. */
  function fit([x, y, w, h]) {
    const ratio = mapWidth() < 480 ? 1 : map.W / map.H;
    const width = Math.max(w, h * ratio), height = width / ratio;
    return [x - (width - w) / 2, y - (height - h) / 2, width, height];
  }

  function shape(d, className, label, onClick) {
    const path = svgEl('path', { d, class: className });
    path.append(svgEl('title', {}, label));
    if (onClick) path.addEventListener('click', onClick);
    return path;
  }

  /** A count badge. These are the map's keyboard targets, as well as making tiny countries clickable. */
  function badge({ x, y, r, n, name, key, showName = false, onClick }) {
    const group = svgEl('g', {
      class: 'badge', role: 'button', tabindex: 0, 'data-key': key, 'aria-label': `${name}: ${count(n, 'album')}`,
    });
    group.append(
      svgEl('circle', { cx: x, cy: y, r, 'stroke-width': r / 8 }),
      svgEl('text', { x, y, 'font-size': r * 1.1 }, n));
    if (showName) group.append(svgEl('text', { class: 'name', x, y: y + r * 1.9, 'font-size': r * .85 }, name));
    group.addEventListener('click', onClick);
    group.addEventListener('keydown', event => {
      if (event.key !== 'Enter' && event.key !== ' ') return;
      event.preventDefault();
      onClick();
    });
    return group;
  }

  const badgeFor = key => svg.querySelector(`.badge[data-key="${key}"]`);

  function drawWorld() {
    back.hidden = true;
    title.textContent = 'Albums by continent';
    svg.replaceChildren(
      ...Object.entries(map.conts).map(([name, d]) => {
        const n = byContinent.get(name)?.length ?? 0;
        return shape(d, n ? 'continent has' : 'continent', `${name}: ${count(n, 'album')}`, () => showContinent(name));
      }),
      ...Object.entries(map.lab).filter(([name]) => byContinent.has(name)).map(([name, [x, y]]) =>
        badge({ x, y, r: badgeRadius(map.W, 60), n: byContinent.get(name).length, name, key: name, showName: true, onClick: () => showContinent(name) })));
    list.replaceChildren(el('p', {}, 'Tap a continent to zoom in.'));
    // Some places, such as Guadeloupe, aren't separate countries in the map data.
    const unmapped = byContinent.get(undefined) ?? [];
    if (unmapped.length) {
      list.append(el('h3', {}, 'Not on the map'), el('p', {}, count(unmapped.length, 'album')), grid(unmapped, { showDate: true }));
    }
  }

  function drawContinent(name) {
    back.hidden = false;
    title.textContent = name;
    const [left, top, width, height] = fit(map.zoom[name]);
    const withAlbums = map.countries.filter(country => country.cont === name && byCountry.has(country.iso));
    svg.replaceChildren(
      ...map.countries.map(country => {
        const has = withAlbums.includes(country);
        const node = shape(country.d,
          `country${has ? ' has' : ''}${country.cont === name ? '' : ' outside'}`,
          has ? `${country.name} (${byCountry.get(country.iso).length})` : country.name,
          has ? () => showCountry(country) : null);
        node.dataset.iso = country.iso;
        return node;
      }),
      ...withAlbums.map(country => badge({
        x: country.cx, y: country.cy, r: badgeRadius(width, 55), n: byCountry.get(country.iso).length,
        name: country.name, key: country.iso, onClick: () => showCountry(country),
      })));

    const total = byContinent.get(name)?.length ?? 0;
    const summary = `${count(total, 'album')} from ${count(withAlbums.length, 'country', 'countries')}.`;
    list.replaceChildren(el('p', {}, total ? `${summary} Tap a coloured country to see its albums.` : 'No albums from here in these months.'));

    // The zoom boxes leave out far-flung places, such as French Polynesia, so offer those as buttons.
    const offscreen = withAlbums.filter(({ cx, cy }) =>
      cx < left || cx > left + width || cy < top || cy > top + height);
    if (offscreen.length) {
      list.append(el('div', { className: 'places' }, ...offscreen.map(country => {
        const button = el('button', {}, `${country.name} (${byCountry.get(country.iso).length})`);
        button.addEventListener('click', () => showCountry(country));
        return button;
      })));
    }
  }

  function drawCountry(country) {
    svg.querySelector('.country.selected')?.classList.remove('selected');
    svg.querySelector(`.country[data-iso="${country.iso}"]`).classList.add('selected');
    const released = byCountry.get(country.iso);
    list.replaceChildren(
      el('h3', {}, country.name), el('p', {}, count(released.length, 'album')), grid(released, { showDate: true }));
  }

  /** Redraw the current view in place, such as when the months change. */
  function draw() {
    if (!current) return drawWorld();
    drawContinent(current);
    if (selected && byCountry.has(selected.iso)) drawCountry(selected);
  }

  function showWorld() {
    const cameFrom = current;
    current = selected = null;
    draw();
    badgeFor(cameFrom)?.focus({ preventScroll: true });
    flyTo(world);
  }

  function showContinent(name) {
    current = name;
    selected = null;
    draw();
    back.focus({ preventScroll: true });
    flyTo(fit(map.zoom[name]));
  }

  function showCountry(country) {
    selected = country;
    drawCountry(country);
    list.scrollIntoView({ behavior: reducedMotion.matches ? 'auto' : 'smooth', block: 'nearest' });
  }

  back.addEventListener('click', showWorld);
  setUpMonths($('months'), monthsCovered(albums), (first, last) => {
    useAlbums(albums.filter(({ release_date }) => {
      const month = release_date.slice(0, 7);
      return month >= first && month <= last;
    }));
    draw();
  });
  useAlbums(albums);
  setView(world);
  draw();
}

// ---------- tabs ----------

const tabs = [...document.querySelectorAll('[role=tab]')];

function selectTab(selected) {
  for (const tab of tabs) {
    const on = tab === selected;
    tab.setAttribute('aria-selected', on);
    tab.tabIndex = on ? 0 : -1;
    $(tab.getAttribute('aria-controls')).hidden = !on;
  }
}

for (const [i, tab] of tabs.entries()) {
  tab.addEventListener('click', () => selectTab(tab));
  tab.addEventListener('keydown', event => {
    const move = { ArrowDown: 1, ArrowUp: -1 }[event.key];
    if (!move) return;
    const next = tabs.at((i + move) % tabs.length);
    selectTab(next);
    next.focus();
  });
}

// ---------- start ----------

const showError = (target, message) => error => {
  console.error(error);
  target.replaceChildren(el('p', { className: 'status' }, message));
};

const albumsLoading = loadAlbums();
albumsLoading.then(setUpLatest).catch(showError($('days'), "Couldn't load the albums. Try reloading the page."));
Promise.all([loadJson('map.json'), albumsLoading])
  .then(([map, albums]) => setUpMap(map, albums))
  .catch(showError($('map-list'), "Couldn't load the map. Try reloading the page."));
