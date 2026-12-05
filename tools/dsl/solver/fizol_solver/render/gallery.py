"""`--gallery`: one self-contained HTML page to watch every built motion (a review tool, not app media).

Each motion's animated SVG is inlined, so the page works from `file://` and as a single file. The page
script pauses the SMIL clock of every figure and drives it itself (`setCurrentTime`): play / pause, a
scrubber, slow motion, and the step list, which jumps to a key pose and highlights the current step.
Everything shown comes from the build — the exercise and step names from the documents, the keys and
the timing from the frames, the props from the frames — nothing about a particular motion is here.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from html import escape
from pathlib import Path

SPEEDS = (0.25, 0.5, 1.0)  # playback rates offered by the page


@dataclass
class Entry:
    slug: str
    name: str
    ok: bool
    diagnostics: list[dict]
    fps: float = 10.0
    frames: int = 0
    keys: list[dict] = field(default_factory=list)  # {name, frame}
    props: list[str] = field(default_factory=list)  # prop ids held or standing in the scene
    svg: str | None = None  # the animated figure, inlined
    image: str | None = None  # fallback when no SVG was built: a file next to the page
    sheet: str | None = None  # the contact sheet, a file next to the page
    svg_bytes: int = 0

    @property
    def seconds(self) -> float:
        return self.frames / self.fps if self.fps else 0.0


def entry_from(slug: str, name: str, ok: bool, diagnostics: list[dict], frames_doc: dict | None, files: dict[str, Path]) -> Entry:
    e = Entry(slug, name, ok, diagnostics)
    if frames_doc is not None:
        e.fps = float(frames_doc["fps"])
        e.frames = len(frames_doc["frames"])
        e.keys = [{"name": k["name"], "frame": k["frame"]} for k in frames_doc.get("keys", [])]
        e.props = sorted({p["prop"] for f in frames_doc["frames"] for p in f.get("props", [])})
    if "svg-anim" in files:
        e.svg = files["svg-anim"].read_text()
        e.svg_bytes = files["svg-anim"].stat().st_size
    elif "stick-2d" in files:
        e.image = files["stick-2d"].name
    if "sheet" in files:
        e.sheet = files["sheet"].name
    return e


def _prop_label(prop_id: str) -> str:
    return prop_id.split("@", 1)[0]


def _card(i: int, e: Entry) -> str:
    errors = [d for d in e.diagnostics if d["level"] == "error"]
    warnings = [d for d in e.diagnostics if d["level"] == "warning"]
    tags = "".join(f'<span class="tag">{escape(_prop_label(p))}</span>' for p in e.props)
    status = '<span class="tag bad">ошибки</span>' if errors else ('<span class="tag warn">предупреждения</span>' if warnings else "")
    if e.svg:
        figure = f'<div class="fig">{e.svg}</div>'
    elif e.image:
        figure = f'<div class="fig"><img src="{escape(e.image)}" alt=""></div>'
    else:
        figure = '<div class="fig empty">нет иллюстрации</div>'
    steps = "".join(
        f'<li><button type="button" data-t="{k["frame"] / e.fps:.3f}"><span class="t">{k["frame"] / e.fps:.1f} с</span>{escape(k["name"])}</button></li>'
        for k in e.keys
    )
    controls = ""
    if e.svg:
        speeds = "".join(f'<option value="{s}"{" selected" if s == 1.0 else ""}>×{s:g}</option>' for s in SPEEDS)
        controls = (
            '<div class="controls">'
            '<button type="button" class="play" aria-label="Пауза">❚❚</button>'
            f'<input type="range" class="scrub" min="0" max="{e.seconds:.3f}" step="0.01" value="0" aria-label="Время">'
            f'<select class="speed" aria-label="Скорость">{speeds}</select>'
            "</div>"
        )
    diag = ""
    if e.diagnostics:
        lines = "".join(f'<li class="{escape(d["level"])}"><code>{escape(d["code"])}</code> [{escape(str(d["where"]))}] {escape(d["message"])}</li>' for d in e.diagnostics)
        diag = f'<details><summary>Диагностика: {len(errors)} ошибок, {len(warnings)} предупреждений, {len(e.diagnostics) - len(errors) - len(warnings)} заметок</summary><ul class="diag">{lines}</ul></details>'
    sheet = f'<details><summary>Ключевые позы: центр масс и опора</summary><img class="sheet" loading="lazy" src="{escape(e.sheet)}" alt=""></details>' if e.sheet else ""
    meta = f'{e.seconds:.1f} с · {len(e.keys) - 1 if e.keys else 0} шагов · {e.fps:g} к/с' + (f" · SVG {e.svg_bytes / 1024:.1f} КиБ" if e.svg else "")
    props = escape(" ".join(e.props) or "-")
    return (
        f'<article class="card" id="{escape(e.slug)}" data-i="{i}" data-props="{props}" data-dur="{e.seconds:.3f}">'
        f'<header><h2>{escape(e.name)}</h2><div class="sub"><code>{escape(e.slug)}</code> {tags}{status}</div><div class="sub">{meta}</div></header>'
        f"{figure}{controls}<ol class=\"steps\">{steps}</ol>{diag}{sheet}</article>"
    )


STYLE = """
:root{--bg:#fff;--fg:#111827;--muted:#6b7280;--card:#f3f4f6;--line:#e5e7eb;--accent:#059669;--warn:#b45309;--bad:#dc2626}
html.dark{--bg:#0b1120;--fg:#e5e7eb;--muted:#9ca3af;--card:#111827;--line:#1f2937;--accent:#34d399;--warn:#fbbf24;--bad:#f87171}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--fg);font:15px/1.5 system-ui,sans-serif}
body>header{position:sticky;top:0;z-index:2;background:var(--bg);border-bottom:1px solid var(--line);padding:10px 16px;display:flex;flex-wrap:wrap;gap:8px 16px;align-items:center}
h1{font-size:18px;margin:0}
.muted{color:var(--muted);font-size:13px}
button,select{font:inherit;color:var(--fg);background:var(--card);border:1px solid var(--line);border-radius:8px;padding:4px 10px;cursor:pointer}
.chips{display:flex;gap:6px;flex-wrap:wrap}
.chips button[aria-pressed=true]{border-color:var(--accent);color:var(--accent)}
.spacer{flex:1}
main{display:grid;grid-template-columns:repeat(auto-fill,minmax(min(100%,340px),1fr));gap:16px;padding:16px;max-width:1400px;margin:0 auto}
.card{scroll-margin-top:64px;background:var(--card);border:1px solid var(--line);border-radius:14px;padding:12px;display:flex;flex-direction:column;gap:8px}
.card[hidden]{display:none}
.card h2{font-size:16px;margin:0}
.sub{color:var(--muted);font-size:13px;display:flex;flex-wrap:wrap;gap:6px;align-items:center}
.tag{border:1px solid var(--line);border-radius:999px;padding:0 8px;font-size:12px}
.tag.warn{color:var(--warn);border-color:var(--warn)}.tag.bad{color:var(--bad);border-color:var(--bad)}
.fig{background:var(--bg);border-radius:10px;overflow:hidden}
.fig svg,.fig img{display:block;width:100%;height:auto}
.fig.empty{padding:40px;text-align:center;color:var(--muted)}
.controls{display:flex;gap:8px;align-items:center}
.controls .scrub{flex:1;accent-color:var(--accent)}
.controls .play{width:44px}
.steps{list-style:none;margin:0;padding:0;display:flex;flex-direction:column;gap:2px;font-size:13px}
.steps button{all:unset;cursor:pointer;display:flex;gap:8px;width:100%;padding:2px 6px;border-radius:6px;box-sizing:border-box}
.steps button:hover{background:var(--bg)}
.steps .t{color:var(--muted);min-width:44px;font-variant-numeric:tabular-nums}
.steps li.now button{background:var(--bg);color:var(--accent)}
details summary{cursor:pointer;color:var(--muted);font-size:13px}
.diag{margin:4px 0 0;padding-left:18px;font-size:12px}.diag .error{color:var(--bad)}.diag .warning{color:var(--warn)}
.sheet{width:100%;height:auto;margin-top:6px;border-radius:8px;background:#fff}
.toc{max-width:1400px;margin:0 auto;padding:8px 16px 0}.toc summary{color:var(--muted);cursor:pointer}
.toc ol{columns:3 260px;margin:8px 0;padding-left:22px;font-size:13px}.toc a{color:var(--fg)}.toc code{color:var(--muted);font-size:11px}
"""

SCRIPT = """
const root = document.documentElement;
const themeBtn = document.getElementById('theme');
const setTheme = (dark) => { root.classList.toggle('dark', dark); themeBtn.textContent = dark ? 'Светлая тема' : 'Тёмная тема'; };
themeBtn.onclick = () => setTheme(!root.classList.contains('dark'));
setTheme(true);

const players = [...document.querySelectorAll('.card')].map((card) => {
  const svg = card.querySelector('.fig svg');
  const p = { card, svg, dur: +card.dataset.dur, t: 0, playing: !!svg, speed: 1, visible: false,
    play: card.querySelector('.play'), scrub: card.querySelector('.scrub'), speedSel: card.querySelector('.speed'),
    steps: [...card.querySelectorAll('.steps li')], now: -1 };
  if (!svg) return p;
  svg.pauseAnimations();
  p.play.onclick = () => setPlaying(p, !p.playing);
  p.scrub.oninput = () => { setPlaying(p, false); seek(p, +p.scrub.value); };
  p.speedSel.onchange = () => { p.speed = +p.speedSel.value; };
  p.steps.forEach((li) => { li.querySelector('button').onclick = (ev) => { setPlaying(p, false); seek(p, +ev.currentTarget.dataset.t); }; });
  return p;
});

function setPlaying(p, on) {
  if (!p.svg) return;
  p.playing = on;
  p.play.textContent = on ? '❚❚' : '▶';
  p.play.setAttribute('aria-label', on ? 'Пауза' : 'Играть');
}

function seek(p, t) {
  p.t = p.dur ? ((t % p.dur) + p.dur) % p.dur : 0;
  p.svg.setCurrentTime(p.t);
  p.scrub.value = p.t.toFixed(2);
  let now = -1;
  p.steps.forEach((li, i) => { if (+li.querySelector('button').dataset.t <= p.t + 1e-3) now = i; });
  if (now !== p.now) { p.steps[p.now]?.classList.remove('now'); p.steps[now]?.classList.add('now'); p.now = now; }
}

const seen = new IntersectionObserver((items) => items.forEach((it) => {
  const p = players[+it.target.dataset.i]; p.visible = it.isIntersecting;
}));
players.forEach((p) => seen.observe(p.card));

let last = performance.now();
function tick(now) {
  const dt = Math.min(0.1, (now - last) / 1000); last = now;
  for (const p of players) if (p.svg && p.playing && p.visible) seek(p, p.t + dt * p.speed * globalSpeed);
  requestAnimationFrame(tick);
}
let globalSpeed = 1;
requestAnimationFrame(tick);

document.getElementById('all-play').onclick = () => players.forEach((p) => { setPlaying(p, true); });
document.getElementById('all-pause').onclick = () => players.forEach((p) => { setPlaying(p, false); });
document.getElementById('all-restart').onclick = () => players.forEach((p) => { if (p.svg) { seek(p, 0); setPlaying(p, true); } });
document.getElementById('global-speed').onchange = (ev) => { globalSpeed = +ev.target.value; };

const chips = [...document.querySelectorAll('.chips button')];
chips.forEach((b) => b.onclick = () => {
  chips.forEach((c) => c.setAttribute('aria-pressed', String(c === b)));
  const want = b.dataset.filter;
  players.forEach((p) => { p.card.hidden = !(want === '*' || p.card.dataset.props.split(' ').includes(want)); });
});
"""


def _contents(entries: list[Entry]) -> str:
    """Every motion by name, a link to its card: a long page is found by name, not by scrolling."""
    items = "".join(
        f'<li><a href="#{escape(e.slug)}">{escape(e.name)}</a> <code>{escape(e.slug)}</code>{"" if e.ok else " ⚠"}</li>' for e in entries
    )
    return f'<nav class="toc"><details><summary>Содержание: {len(entries)}</summary><ol>{items}</ol></details></nav>'


def render_gallery(entries: list[Entry], path: Path, title: str = "Fizol — анимации движений") -> int:
    """Write the page; returns its size in bytes."""
    props = sorted({p for e in entries for p in e.props})
    chips = '<button type="button" data-filter="*" aria-pressed="true">Все</button>'
    chips += "".join(f'<button type="button" data-filter="{escape(p)}" aria-pressed="false">С {escape(_prop_label(p))}</button>' for p in props)
    chips += '<button type="button" data-filter="-" aria-pressed="false">Без снаряда</button>' if any(not e.props for e in entries) and props else ""
    failed = sum(not e.ok for e in entries)
    total = f"{len(entries)} движений" + (f", с ошибками: {failed}" if failed else "")
    speeds = "".join(f'<option value="{s}"{" selected" if s == 1.0 else ""}>×{s:g}</option>' for s in SPEEDS)
    page = (
        '<!doctype html><html lang="ru" class="dark"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        f"<title>{escape(title)}</title><style>{STYLE}</style></head><body>"
        f'<header><h1>{escape(title)}</h1><span class="muted">{total}</span><div class="chips">{chips}</div><span class="spacer"></span>'
        '<button type="button" id="all-play">▶ Все</button><button type="button" id="all-pause">❚❚ Все</button>'
        '<button type="button" id="all-restart">⟲ С начала</button>'
        f'<select id="global-speed" aria-label="Общая скорость">{speeds}</select>'
        '<button type="button" id="theme">Светлая тема</button></header>'
        + _contents(entries)
        + "<main>" + "".join(_card(i, e) for i, e in enumerate(entries)) + "</main>"
        f"<script>{SCRIPT}</script>"
        "</body></html>"
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(page)
    return path.stat().st_size


__all__ = ["Entry", "entry_from", "render_gallery"]
