#!/usr/bin/env python3
"""Draw an animated commits + stars history chart for a GitHub repository.

The chart "records" itself: both lines are revealed slowly from left to right,
a dot rides along each curve, and the two counters tick upward in sync.

Usage:
    python scripts/repo_history.py OWNER/REPO OUT_DIR [--seconds 9]

Writes OUT_DIR/repo-history.svg (light) and OUT_DIR/repo-history-dark.svg.
Uses only the Python standard library. Set GITHUB_TOKEN to avoid rate limits.
Pass `demo` instead of OWNER/REPO to render with made-up data (for previewing).
"""

import argparse
import datetime as dt
import json
import os
import random
import urllib.error
import urllib.request
from html import escape

W, H = 840, 320
PAD_L, PAD_R, PAD_T, PAD_B = 60, 66, 96, 52
PX0, PX1 = PAD_L, W - PAD_R
PY0, PY1 = PAD_T, H - PAD_B
FONT = "'Segoe UI',Ubuntu,'Helvetica Neue',sans-serif"

THEMES = {
    "light": dict(bg="#ffffff", border="#d0d7de", text="#1f2328", muted="#656d76",
                  grid="#eaeef2", commits="#9558b2", stars="#d29922"),
    "dark": dict(bg="#0d1117", border="#30363d", text="#e6edf3", muted="#8b949e",
                 grid="#21262d", commits="#b77ed6", stars="#e3b341"),
}


def _request(url, accept, token):
    req = urllib.request.Request(url, headers={"Accept": accept, "User-Agent": "repo-history-svg"})
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


def _get_all(url, accept, pick):
    # The workflow's GITHUB_TOKEN is scoped to this repo and may be refused for
    # other repos; public data can then still be read without a token.
    token = os.environ.get("HISTORY_TOKEN") or os.environ.get("GITHUB_TOKEN")
    out, page = [], 1
    while True:
        full = f"{url}{'&' if '?' in url else '?'}per_page=100&page={page}"
        try:
            batch = _request(full, accept, token)
        except urllib.error.HTTPError as e:
            if token and e.code in (401, 403):
                print(f"token refused for {url} ({e.code}: {e.read().decode(errors='replace')[:200]}); retrying without it")
                token = None
                continue
            raise SystemExit(f"GitHub API error {e.code} for {full}: {e.read().decode(errors='replace')[:300]}")
        if not batch:
            break
        out += [dt.datetime.fromisoformat(pick(x).replace("Z", "+00:00")) for x in batch]
        if len(batch) < 100:
            break
        page += 1
    return sorted(out)


def fetch(repo):
    api = f"https://api.github.com/repos/{repo}"
    stars = _get_all(f"{api}/stargazers", "application/vnd.github.star+json", lambda s: s["starred_at"])
    commits = _get_all(f"{api}/commits", "application/vnd.github+json",
                       lambda c: c["commit"]["committer"]["date"])
    return commits, stars


def demo():
    random.seed(7)
    start = dt.datetime(2023, 5, 13, tzinfo=dt.timezone.utc)

    def gen(n, mean_days):
        out, t = [], start
        for _ in range(n):
            t += dt.timedelta(days=random.expovariate(1 / mean_days))
            out.append(t)
        return out

    return gen(640, 1.6), gen(58, 16)


def nice_max(total):
    for s in (1, 2, 5, 10, 20, 25, 50, 100, 200, 250, 500, 1000, 2000, 5000, 10000):
        if (total * 1.12 + 1) / s <= 5:
            return s, max(s, -(-int(total * 1.12 + 1) // s) * s)
    return 20000, -(-int(total * 1.12 + 1) // 20000) * 20000


def build_svg(repo, commits, stars, theme, seconds, title):
    c = THEMES[theme]
    now = dt.datetime.now(dt.timezone.utc)
    firsts = [d[0] for d in (commits, stars) if d]
    t0 = min(firsts) if firsts else now - dt.timedelta(days=30)
    t1 = max(now, t0 + dt.timedelta(days=1))
    S = seconds

    def X(t):
        return PX0 + (t - t0).total_seconds() / (t1 - t0).total_seconds() * (PX1 - PX0)

    css = [
        f".lbl{{font:12px {FONT};fill:{c['muted']}}}",
        f".t{{font:700 26px {FONT};fill:{c['text']}}}",
        f".s{{font:13px {FONT};fill:{c['muted']}}}",
        f".n{{opacity:0;font:700 30px {FONT}}}",
        f"@keyframes reveal{{from{{transform:translateX(0)}}to{{transform:translateX({PX1 - PX0 + 12}px)}}}}",
        "@keyframes on{from,to{opacity:1}}",
        f".cover{{animation:reveal {S}s linear forwards}}",
    ]
    reduced = [".cover{display:none}", ".n{opacity:0!important;animation:none!important}"]
    body, axes, counters = [], [], []

    # (key, dates, axis side, counter right edge)
    series = [("commits", commits, "left", W - PAD_R - 150), ("stars", stars, "right", W - PAD_R + 30)]
    for key, dates, side, cx in series:
        total, color = len(dates), c[key]
        step, ymax = nice_max(total)

        def Y(v, ymax=ymax):
            return PY1 - v / ymax * (PY1 - PY0)

        def count_at(x, dates=dates):
            lo, hi = 0, len(dates)
            while lo < hi:
                mid = (lo + hi) // 2
                if X(dates[mid]) <= x:
                    lo = mid + 1
                else:
                    hi = mid
            return lo

        pts = [(PX0, Y(0))]
        for i, d in enumerate(dates, 1):
            x = X(d)
            pts += [(x, pts[-1][1]), (x, Y(i))]
        pts.append((PX1, Y(total)))
        line = "M" + " L".join(f"{x:.1f},{y:.1f}" for x, y in pts)
        if key == "commits":
            body.append(f'<path d="{line} L{PX1},{PY1} L{PX0},{PY1} Z" fill="url(#g-{key})"/>')
        body.append(f'<path d="{line}" fill="none" stroke="{color}" stroke-width="2.5" stroke-linejoin="round"/>')

        # axis labels on this series' side
        for v in range(0, ymax + 1, step):
            y = Y(v)
            if side == "left":
                axes.append(f'<line x1="{PX0}" x2="{PX1}" y1="{y:.1f}" y2="{y:.1f}" stroke="{c["grid"]}"/>')
                axes.append(f'<text x="{PX0 - 10}" y="{y + 4:.1f}" text-anchor="end" class="lbl" fill="{color}" style="fill:{color}">{v}</text>')
            else:
                axes.append(f'<text x="{PX1 + 10}" y="{y + 4:.1f}" class="lbl" style="fill:{color}">{v}</text>')

        # dot riding the curve
        samples = 80
        kf = "".join(
            f"{100 * k / samples:.2f}%{{transform:translate({PX0 + (PX1 - PX0) * k / samples:.1f}px,"
            f"{Y(count_at(PX0 + (PX1 - PX0) * k / samples)):.1f}px)}}"
            for k in range(samples + 1))
        css.append(f"@keyframes ride-{key}{{{kf}}}")
        css.append(f".dot-{key}{{animation:ride-{key} {S}s linear forwards}}")
        reduced.append(f".dot-{key}{{animation:none;transform:translate({PX1}px,{Y(total):.1f}px)}}")
        body.append(f'<g class="dot-{key}"><circle r="9" fill="{color}" opacity=".2"/><circle r="4.5" fill="{color}"/></g>')

        # ticking counter
        frames, shown = 120, []
        for k in range(frames + 1):
            v = count_at(PX0 + (PX1 - PX0) * k / frames)
            if not shown or shown[-1][0] != v:
                shown.append((v, S * k / frames))
        for i, (v, start) in enumerate(shown):
            cls = f"{key[0]}{i}"
            if i + 1 < len(shown):
                css.append(f".{cls}{{animation:on {max(shown[i + 1][1] - start, .01):.3f}s {start:.3f}s}}")
            else:
                css.append(f".{cls}{{animation:on 1s {start:.3f}s forwards}}")
                reduced.append(f".{cls}{{opacity:1!important}}")
            counters.append(f'<text class="n {cls}" x="{cx}" y="58" text-anchor="end" fill="{color}">{v:,}</text>')
        counters.append(f'<text x="{cx}" y="78" text-anchor="end" class="s">{"★ stars" if key == "stars" else "● commits"}</text>')

    # time ticks: evenly spaced in time from the first record to today
    ticks = 6
    for k in range(ticks):
        t = t0 + (t1 - t0) * k / (ticks - 1)
        x = X(t)
        anchor = "start" if k == 0 else "end" if k == ticks - 1 else "middle"
        axes.append(f'<line x1="{x:.1f}" x2="{x:.1f}" y1="{PY1}" y2="{PY1 + 5}" stroke="{c["muted"]}"/>')
        axes.append(f'<text x="{x:.1f}" y="{PY1 + 22}" text-anchor="{anchor}" class="lbl">{t:%b %Y}</text>')

    css.append("@media (prefers-reduced-motion: reduce){" + "".join(reduced) + "}")
    grads = "".join(
        f'<linearGradient id="g-{k}" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{c[k]}" stop-opacity=".22"/>'
        f'<stop offset="1" stop-color="{c[k]}" stop-opacity="0"/></linearGradient>' for k in ("commits", "stars"))
    name = escape(repo)
    nl = "\n"
    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" role="img" aria-label="{name}: {len(commits)} commits, {len(stars)} stars">
<title>{name}: {len(commits)} commits, {len(stars)} stars</title>
<style>
{nl.join(css)}
</style>
<defs>{grads}
<clipPath id="plot"><rect x="{PX0}" y="{PY0 - 10}" width="{PX1 - PX0 + 10}" height="{PY1 - PY0 + 10}"/></clipPath>
</defs>
<rect x=".5" y=".5" width="{W - 1}" height="{H - 1}" rx="10" fill="{c["bg"]}" stroke="{c["border"]}"/>
<text x="24" y="58" class="t">{escape(title)}</text>
{"".join(counters)}
<g clip-path="url(#plot)">
{"".join(b for b in body if b.startswith("<path"))}
<rect class="cover" x="{PX0 - 2}" y="{PY0 - 10}" width="{PX1 - PX0 + 14}" height="{PY1 - PY0 + 9}" fill="{c["bg"]}"/>
</g>
{"".join(axes)}
<line x1="{PX0}" x2="{PX1}" y1="{PY1}" y2="{PY1}" stroke="{c["muted"]}"/>
{"".join(b for b in body if b.startswith("<g"))}
</svg>
'''


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("repo", help="OWNER/REPO, or demo")
    ap.add_argument("out_dir")
    ap.add_argument("--title", default="CUDA.jl × Trixi.jl", help="chart title")
    ap.add_argument("--seconds", type=float, default=9.0, help="how long the recording takes")
    a = ap.parse_args()
    if a.repo == "demo":
        repo, (commits, stars) = "trixi-gpu/TrixiCUDA.jl (demo data)", demo()
    else:
        repo, (commits, stars) = a.repo, fetch(a.repo)
    os.makedirs(a.out_dir, exist_ok=True)
    for theme, fn in (("light", "repo-history.svg"), ("dark", "repo-history-dark.svg")):
        with open(os.path.join(a.out_dir, fn), "w") as f:
            f.write(build_svg(repo, commits, stars, theme, a.seconds, a.title))
    print(f"{repo}: {len(commits)} commits, {len(stars)} stars -> {a.out_dir}")


if __name__ == "__main__":
    main()
