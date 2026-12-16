#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""英語ページ /en/premier-league/ を生成する（2026-09-20 Cowork試作・参考実装）。

- 順位の正本: data/teams.json（プレミアEAST/WESTの leagueRank・勝点など。毎朝の自動更新で入る値）
- 英語名の正本: data/en/team_names_en.json（Coworkが公式表記を確認して置く。自動ローマ字化はしない）
  ⚠️ キーは「data/teams.json のチーム名（日本語）」。2026-09-21にチームidから変更した（idは96チームで未設定・ni010が重複していたため）。
- 出力: en/premier-league/・en/prince-leagues/・en/national-team/・en/pro-signings/・en/inter-high/・en/all-japan-high-school-tournament/（2026-10-05）
        ・en/university/・en/university/pro-signings-2027/（2026-10-09）
        ＋ data/en/teams/*.md があればその英語チームページ en/teams/<slug>/ （すべて毎回全体を書き直す）
- 選手名の正本: data/en/player_names_en.json（JFA英語版・J.LEAGUE英語版の表記のみ。無い選手は日本語のまま出す）
- 検算（1つでも合わないリーグがあれば、ページを書き換えずに [要確認] を出して終わる＝誤データを載せない）:
    12チームそろっている / 英語名が全員分ある / 順位が1..12で重複なし /
    勝点=勝×3+分 / 試合数=勝+分+敗 / 順位順で勝点が増えない /
    リーグ内の得点合計=失点合計・勝数合計=敗数合計・引分合計が偶数
- sitemap には触らない（登録は generate_interhigh_page.py の static_pages に足す）。
- 使い方: python generate_en_pages.py [出力先ルート]  ※省略時はリポジトリ直下
"""
import html
import json
import re
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
TEAMS = ROOT / "data" / "teams.json"
NAMES = ROOT / "data" / "en" / "team_names_en.json"
PLAYERS = ROOT / "data" / "en" / "player_names_en.json"
NT_YML = ROOT / "data" / "national-team-players.yml"
IH_MD = ROOT / "data" / "tournaments" / "interhigh-final-2026.md"       # YEARLY: 年度が変わったらファイル名を差し替える
IH_EN = ROOT / "data" / "en" / "inter-high-notes.md"
TEAMS_EN_DIR = ROOT / "data" / "en" / "teams"      # 英語チームページの本文（1チーム1ファイル）
PS_YML = ROOT / "data" / "pro-signings.yml"
DOMAIN = "https://u18-soccer.com"
LEAGUES = [("プレミアリーグEAST", "EAST"), ("プレミアリーグWEST", "WEST")]

# プリンスリーグ：地域ごとに（日本語リーグ名, 英語見出し, 日本語ページのslug）
PRINCE_REGIONS = [
    ("Hokkaido", [("プリンスリーグ北海道", "Prince League Hokkaido", "prince-hokkaido")]),
    ("Tohoku", [("プリンスリーグ東北", "Prince League Tohoku", "prince-tohoku")]),
    ("Kanto", [("プリンスリーグ関東1部", "Prince League Kanto Division 1", "prince-kanto-1"),
                ("プリンスリーグ関東2部", "Prince League Kanto Division 2", "prince-kanto-2")]),
    ("Hokushinetsu", [("プリンスリーグ北信越1部", "Prince League Hokushinetsu Division 1", "prince-hokushinetsu-1"),
                       ("プリンスリーグ北信越2部", "Prince League Hokushinetsu Division 2", "prince-hokushinetsu-2")]),
    ("Tokai", [("プリンスリーグ東海", "Prince League Tokai", "prince-tokai")]),
    ("Kansai", [("プリンスリーグ関西1部", "Prince League Kansai Division 1", "prince-kansai-1"),
                 ("プリンスリーグ関西2部", "Prince League Kansai Division 2", "prince-kansai-2")]),
    ("Chugoku", [("プリンスリーグ中国", "Prince League Chugoku", "prince-chugoku")]),
    ("Shikoku", [("プリンスリーグ四国", "Prince League Shikoku", "prince-shikoku")]),
    ("Kyushu", [("プリンスリーグ九州1部", "Prince League Kyushu Division 1", "prince-kyushu-1"),
                 ("プリンスリーグ九州2部", "Prince League Kyushu Division 2", "prince-kyushu-2")]),
]


def esc(s):
    return html.escape(str(s), quote=True)


def collect(teams_data, league_names=None):
    """リーグ名 → そのリーグのチーム（leagueRank順）"""
    if league_names is None:
        league_names = [jp for jp, _ in LEAGUES]
    out = {jp: [] for jp in league_names}
    for pref_id, pref in teams_data.items():
        if not isinstance(pref, dict):
            continue
        for t in pref.get("teams", []):
            if t.get("league") in out:
                out[t["league"]].append({**t, "_pref": pref_id})
    for jp in out:
        out[jp].sort(key=lambda t: t.get("leagueRank") or 99)
    return out


def validate(ts, names, expect=None):
    errs = []
    if expect is not None and len(ts) != expect:
        errs.append(f"チーム数が{expect}ではない（{len(ts)}）")
    if len(ts) < 6:
        errs.append(f"チーム数が少なすぎる（{len(ts)}）")
    missing = [t["name"] for t in ts if t["name"] not in names]
    if missing:
        errs.append("英語名が未登録: " + "、".join(missing))
    ranks = [t.get("leagueRank") for t in ts]
    if sorted(ranks) != list(range(1, len(ts) + 1)):
        errs.append(f"順位が1..{len(ts)}の並びになっていない: {ranks}")
    for t in ts:
        w, d, l = t["won"], t["drawn"], t["lost"]
        if t["points"] != w * 3 + d:
            errs.append(f"勝点不一致: {t['name']}")
        if t["played"] != w + d + l:
            errs.append(f"試合数不一致: {t['name']}")
    for a, b in zip(ts, ts[1:]):
        if a["points"] < b["points"]:
            errs.append(f"勝点が順位順で増えている: {b['name']}")
    if sum(t["goalsFor"] for t in ts) != sum(t["goalsAgainst"] for t in ts):
        errs.append("得点合計≠失点合計")
    if sum(t["won"] for t in ts) != sum(t["lost"] for t in ts):
        errs.append("勝数合計≠敗数合計")
    if sum(t["drawn"] for t in ts) % 2:
        errs.append("引分合計が奇数")
    return errs


EN_TEAM_PAGES = {}   # 日本語チーム名 -> /en/teams/<slug>/


def row(t, names, zones=True):
    n = names[t["name"]]
    r = t["leagueRank"]
    gd = t["goalsFor"] - t["goalsAgainst"]
    gd_s = f"+{gd}" if gd > 0 else str(gd)
    cls = ""
    if zones:
        cls = ' class="en-final"' if r == 1 else (' class="en-releg"' if r >= 11 else "")
    link = EN_TEAM_PAGES.get(t["name"]) or n.get("jp_page")
    name = f'<a href="{esc(link)}">{esc(n["en"])}</a>' if link else esc(n["en"])
    return (f'<tr{cls}><td class="en-c">{r}</td><td class="en-name">{name}</td>'
            f'<td>{esc(t["_pref"].capitalize())}</td><td class="en-c"><strong>{t["points"]}</strong></td>'
            f'<td class="en-c">{t["played"]}</td><td class="en-c">{t["won"]}</td><td class="en-c">{t["drawn"]}</td>'
            f'<td class="en-c">{t["lost"]}</td><td class="en-c">{t["goalsFor"]}</td><td class="en-c">{t["goalsAgainst"]}</td>'
            f'<td class="en-c">{gd_s}</td></tr>')


def table(heading, ts, names, jp_slug, jp_label, anchor, level="h2", extra=""):
    """順位表1つ分のHTML。heading=英語見出し、jp_label=日本語ページのリンク文字、anchor=id"""
    rows = "\n".join(row(t, names, zones=(level == "h2")) for t in ts)
    return f"""
      <section class="lp-section" id="{anchor}">
        <{level}>{heading}</{level}>
        <div class="en-scroll">
        <table class="en-table">
          <thead><tr><th>Pos</th><th class="en-name">Team</th><th>Pref.</th><th>Pts</th><th>P</th><th>W</th><th>D</th><th>L</th><th>GF</th><th>GA</th><th>GD</th></tr></thead>
          <tbody>
{rows}
          </tbody>
        </table>
        </div>
{extra}        <p class="en-note">Japanese version with fixtures, results and top scorers: <a href="/leagues/{jp_slug}/">{jp_label}</a></p>
      </section>"""


PAGE = """<!DOCTYPE html>
<html lang="en">
<head>
  <script async src="https://www.googletagmanager.com/gtag/js?id=G-KTPR94SPYS"></script>
  <script>
    window.dataLayer = window.dataLayer || [];
    function gtag(){{dataLayer.push(arguments);}}
    gtag('js', new Date());
    gtag('config', 'G-KTPR94SPYS');
  </script>
  <script async src="https://pagead2.googlesyndication.com/pagead/js/adsbygoogle.js?client=ca-pub-6953440022497606" crossorigin="anonymous"></script>
  <meta name="google-adsense-account" content="ca-pub-6953440022497606">
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>{title}</title>
  <meta name="description" content="{desc}">
  <meta name="robots" content="index, follow, max-image-preview:large, max-snippet:-1, max-video-preview:-1">
  <link rel="canonical" href="{url}">
  <meta property="og:type" content="website">
  <meta property="og:site_name" content="U-18 Soccer Japan (u18-soccer.com)">
  <meta property="og:title" content="{title}">
  <meta property="og:description" content="{desc}">
  <meta property="og:url" content="{url}">
  <meta property="og:image" content="https://u18-soccer.com/og-image.png">
  <meta property="og:locale" content="en_US">
  <meta name="twitter:card" content="summary_large_image">
  <meta name="twitter:site" content="@DrKazuSoccer">
  <link rel="icon" type="image/png" sizes="32x32" href="/favicon-32x32.png">
  <link rel="apple-touch-icon" sizes="180x180" href="/apple-touch-icon.png">
  <link rel="stylesheet" href="https://cdn.jsdelivr.net/npm/@fortawesome/fontawesome-free@6.4.0/css/all.min.css">
  <link rel="stylesheet" href="/css/style.css">
  <script>
    (function() {{
      try {{
        var t = localStorage.getItem('theme');
        if (t === 'light' || t === 'dark') {{ document.documentElement.setAttribute('data-theme', t); }}
      }} catch (e) {{}}
    }})();
  </script>
  <script type="application/ld+json">{breadcrumb}</script>
  <style>
    .en-scroll {{ overflow-x:auto; -webkit-overflow-scrolling:touch; }}
    .en-table {{ width:100%; border-collapse:collapse; font-size:0.9rem; }}
    .en-table th, .en-table td {{ border-bottom:1px solid var(--border-color,#e2e8f0); padding:8px 6px; text-align:left; white-space:nowrap; }}
    .en-table th {{ font-weight:600; opacity:0.85; }}
    .en-table .en-c {{ text-align:center; }}
    .en-table td.en-name {{ white-space:normal; min-width:180px; }}
    .en-table tr.en-final td:first-child {{ box-shadow:inset 4px 0 0 #d4a017; }}
    .en-table tr.en-releg td:first-child {{ box-shadow:inset 4px 0 0 var(--danger-color,#dc2626); }}
    .en-note {{ font-size:0.85rem; opacity:0.8; margin-top:8px; }}
    .en-legend {{ font-size:0.85rem; line-height:1.9; }}
    .en-legend span {{ display:inline-block; width:12px; height:12px; margin-right:6px; vertical-align:-1px; }}{rr_style}
  </style>
</head>
<body>
  <header class="header">
    <div class="container">
      <div class="header-content">
        <div class="site-title">
          <a href="/en/" style="color:white;text-decoration:none;display:inline-flex;align-items:center;gap:10px">
            <i class="fas fa-futbol"></i> U-18 Soccer Japan
          </a>
        </div>
        <nav class="nav">
          <a href="/en/premier-league/" class="nav-link"><i class="fas fa-trophy"></i> Premier</a>
          <a href="/en/prince-leagues/" class="nav-link"><i class="fas fa-list-ol"></i> Prince</a>
          <a href="/en/national-team/" class="nav-link"><i class="fas fa-flag"></i> Japan squads</a>
          <a href="/en/pro-signings/" class="nav-link"><i class="fas fa-arrow-up-right-dots"></i> Turning pro</a>
          <a href="/" class="nav-link" lang="ja"><i class="fas fa-language"></i> 日本語</a>
        </nav>
      </div>
    </div>
  </header>

  <main class="main-content">
    <div class="container">
      <nav class="breadcrumb" aria-label="Breadcrumb">
        <a href="/en/">English Guide</a>
        <span class="breadcrumb__sep">›</span>
        <span>{crumb}</span>
      </nav>

      <h1 class="lp-title">{h1}</h1>

      <p class="blog-article__summary" style="margin:0 0 20px;padding:14px 18px;background:var(--bg-light,#f1f5fb);border-left:4px solid var(--primary-color,#1e3a8a);border-radius:0 8px 8px 0;font-size:0.97rem;line-height:1.85;">
{intro}
      </p>
{legend}{tables}
{tail}
    </div>
  </main>

  <footer class="footer">
    <div class="container">
      <p>&copy; 2025-2026 u18-soccer.com</p>
      <nav class="footer-nav" style="margin-top:12px;">
        <a href="/about.html" lang="ja">About (Japanese)</a> ・
        <a href="/privacy.html" lang="ja">Privacy Policy (Japanese)</a> ・
        <a href="/contact.html" lang="ja">Contact (Japanese)</a>
      </nav>
    </div>
  </footer>
  <script src="/js/main.js"></script>
</body>
</html>
"""


def render_premier(out_root, teams, names, season, players=None):
    by = collect(teams)
    for jp, label in LEAGUES:
        errs = validate(by[jp], names, expect=12)
        if errs:
            print(f"[要確認] {label}: 検算NGのため英語ページを書き換えません → " + "; ".join(errs))
            return
    tables = "".join(
        table(f"Premier League {label}", by[jp], names, "premier-" + label.lower(), f"プレミアリーグ{label}", label.lower(),
              extra=results_html("premier-" + label.lower(), jp, f"Premier {label}", teams, names, show_next=True)
              + scorers_html("premier-" + label.lower(), jp, f"Premier {label}", teams, names, players))
        for jp, label in LEAGUES)
    url = f"{DOMAIN}/en/premier-league/"
    title = f"Japan U-18 Premier League {season} Standings (EAST & WEST)"
    desc = (f"Live standings of the {season} Prince Takamado Trophy JFA U-18 Premier League in English: "
            "EAST and WEST tables, updated daily from official JFA data, with links to team profiles.")
    intro = ("        The Prince Takamado Trophy JFA U-18 Football Premier League is the top league for under-18 football in Japan.\n"
             "        24 teams — high-school clubs and J.League club academies — play in two divisions of 12 (EAST and WEST),\n"
             "        home and away, from April to December. The standings, latest results and next fixtures below are updated daily from official JFA data.")
    legend = ('      <div class="en-legend">\n'
              '        <div><span style="background:#d4a017"></span>1st place: plays the Premier League Final (EAST winner vs WEST winner) in December to decide the national champion.</div>\n'
              '        <div><span style="background:var(--danger-color,#dc2626)"></span>11th–12th: relegated to the regional Prince Leagues.</div>\n'
              '      </div>\n')
    tail = ('''      <section class="lp-section">
        <h2>How to read these tables</h2>
        <p>Pos = position, Pts = points (3 for a win, 1 for a draw), P = played, W/D/L = won/drawn/lost, GF/GA = goals for/against, GD = goal difference. Pref. is the prefecture where the team is based.
        Team names link to our English team profiles; the Japanese profiles linked from each of them add history, notable alumni and current squads.</p>
'''
            '        <p>One level below: <a href="/en/prince-leagues/">Prince League standings</a> — the 13 regional leagues that feed into this one.</p>\n'
            '        <p>New to Japanese youth football? See <a href="/en/japan-youth-football-system/">how youth football works in Japan</a> — school clubs, J.League academies, the league pyramid and the national tournaments.</p>\n'
            '      </section>')
    breadcrumb = json.dumps({"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": [
        {"@type": "ListItem", "position": 1, "name": "English Guide", "item": f"{DOMAIN}/en/"},
        {"@type": "ListItem", "position": 2, "name": f"Premier League {season}", "item": url}]}, ensure_ascii=False)
    page = PAGE_RR_SC.format(title=esc(title), desc=esc(desc), url=url, breadcrumb=breadcrumb,
                       crumb=f"Premier League {season}", h1=f"Japan U-18 Premier League {season} Standings",
                       intro=intro, legend=legend, tables=tables, tail=tail)
    dest = out_root / "en" / "premier-league" / "index.html"
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(page, encoding="utf-8")
    print(f"OK: {dest} を書きました（EAST {len(by['プレミアリーグEAST'])}・WEST {len(by['プレミアリーグWEST'])}チーム）")


def render_prince(out_root, teams, names, season, players=None):
    jp_names = [jp for _, lgs in PRINCE_REGIONS for jp, _, _ in lgs]
    by = collect(teams, jp_names)
    blocks, jump, skipped, shown = [], [], [], 0
    for region, lgs in PRINCE_REGIONS:
        parts = []
        for jp, label, slug in lgs:
            ts = by.get(jp, [])
            errs = validate(ts, names)
            if errs:
                skipped.append(label)
                print(f"[要確認] {label}: 検算NGのためこのリーグだけ描画しません → " + "; ".join(errs))
                continue
            parts.append(table(label, ts, names, slug, jp, slug, level="h3",
                               extra=results_html(slug, jp, label, teams, names, show_next=False, htag="h4")
                               + scorers_html(slug, jp, label, teams, names, players, htag="h4", collapsible=True)))
            shown += 1
        if not parts:
            continue
        anchor = region.lower()
        jump.append(f'        <a href="#{anchor}" style="display:inline-block;padding:7px 14px;border-radius:999px;'
                    f'background:var(--primary-color,#1e3a8a);color:#fff;text-decoration:none;font-size:0.9rem;font-weight:600;">{region}</a>')
        blocks.append(f'      <div id="{anchor}">\n        <h2 style="margin:26px 0 6px;">{region}</h2>\n' + "".join(parts) + "      </div>")
    if shown == 0:
        print("[要確認] プリンスリーグは1つも描画できませんでした。ページは書き換えません。")
        return
    tables = ('      <div style="display:flex;flex-wrap:wrap;gap:8px;margin:6px 0 12px;">\n'
              + "\n".join(jump) + "\n      </div>\n" + "\n".join(blocks))
    url = f"{DOMAIN}/en/prince-leagues/"
    title = f"Japan U-18 Prince Leagues {season} Standings (all 13 regional leagues)"
    desc = (f"Standings of the {season} Prince Takamado Trophy JFA U-18 Prince Leagues in English — all 13 leagues "
            "in 9 regions, the second tier of Japanese youth football, updated daily from official JFA data.")
    intro = ("        The Prince Leagues are the second tier of under-18 football in Japan: 13 leagues across 9 regions,\n"
             "        played from April to December by high-school clubs and J.League academies alike.\n"
             "        Most of the schools that reach the winter All Japan High School Soccer Tournament play here,\n"
             "        so these tables are the best guide to how strong those teams are. Standings and the latest results are updated daily from official JFA data.")
    legend = ('      <p class="en-note" style="margin:0 0 10px;">In December the leading Prince League teams enter a play-off for four places in the\n'
              '        <a href="/en/premier-league/">Premier League</a>, and the bottom teams are relegated to their prefectural leagues. The number of places\n'
              '        changes from year to year, so no promotion or relegation zones are marked here.</p>\n')
    tail = ('''      <section class="lp-section">
        <h2>How to read these tables</h2>
        <p>Pos = position, Pts = points (3 for a win, 1 for a draw), P = played, W/D/L = won/drawn/lost, GF/GA = goals for/against, GD = goal difference. Pref. is the prefecture where the team is based.
        Team names link to our English team profiles; the Japanese profiles linked from each of them add history, notable alumni and current squads.</p>
'''
            '        <p>One level above: <a href="/en/premier-league/">Premier League standings</a> (EAST and WEST).</p>\n'
            '        <p>New to Japanese youth football? See <a href="/en/japan-youth-football-system/">how youth football works in Japan</a> — school clubs, J.League academies, the league pyramid and the national tournaments.</p>\n'
            '      </section>')
    breadcrumb = json.dumps({"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": [
        {"@type": "ListItem", "position": 1, "name": "English Guide", "item": f"{DOMAIN}/en/"},
        {"@type": "ListItem", "position": 2, "name": f"Prince Leagues {season}", "item": url}]}, ensure_ascii=False)
    page = PAGE_RR_SC.format(title=esc(title), desc=esc(desc), url=url, breadcrumb=breadcrumb,
                       crumb=f"Prince Leagues {season}", h1=f"Japan U-18 Prince Leagues {season} Standings",
                       intro=intro, legend=legend, tables=tables, tail=tail)
    dest = out_root / "en" / "prince-leagues" / "index.html"
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(page, encoding="utf-8")
    n = sum(len(by[jp]) for _, lgs in PRINCE_REGIONS for jp, _, _ in lgs)
    print(f"OK: {dest} を書きました（{shown}リーグ・{n}チーム" + (f"／スキップ {', '.join(skipped)}" if skipped else "") + "）")


# ---------------------------------------------------------------------
# 代表・プロ内定ページ（YAML → 英語ページ）
# ---------------------------------------------------------------------
MONTHS = ["January", "February", "March", "April", "May", "June",
          "July", "August", "September", "October", "November", "December"]


# ---------------------------------------------------------------------
# 直近の試合結果（英語）  2026-09-27 追加（Kei依頼：プレミア・プリンスの英語ページにも出す）
# ---------------------------------------------------------------------
# - どの節を出すかは日本語リーグページと同じ部品（recent_results.pick_rounds）で決める
#   ＝日本語ページと英語ページで「直近の節」が食い違わない。
# - 試合データ（data/league_matches/<slug>.json）のチーム名は JFA の短い表記（「流通経済大柏」
#   「近江(B)」など）で、teams.json の名前（英語名辞書のキー）と違う。そこで
#   そのリーグのチームの name＋aliases を正規化して突き合わせる（_resolver）。
# - ⚠️ 1チームでも英語名に解決できなければ、そのリーグの試合結果ブロックだけ出さない
#   （[要確認] を出す）。順位表は今まで通り出る＝日本語が英語ページに混ざらない。
# - プリンスは直近節のみ（13リーグあるので次節まで出すとページが長くなりすぎる／
#   延期分の再試合だけの節が「次節」に選ばれることがあり英語だと説明しにくい）。
# - 会場名は日本語しか無いので出さない。キックオフ時刻は次節にだけ「JST」付きで出す。
import unicodedata                                    # noqa: E402
from datetime import date as _date                    # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
from recent_results import pick_rounds, _is_played    # noqa: E402

# 正規化だけでは届かない略称（試合データ側の表記 → teams.json の名前）
MATCH_NAME_FIX = {
    "旭川実": "旭川実業高校",
    "ジェフユナイテッド千葉U-18": "ジェフユナイテッド市原・千葉U-18",
}
_WD_EN = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


def _nk(s):
    """チーム名の正規化キー。2nd/3rd/(B) は別チームなので落とさず「2nd」にそろえる。"""
    s = unicodedata.normalize("NFKC", str(s))
    s = re.sub(r"[\s・．\.]", "", s)
    s = s.replace("(B)", "2nd").replace("セカンド", "2nd")
    return re.sub(r"(高等学校|高等部|高校|学校)(?=(2nd|3rd)?$)", "", s)


def _resolver(teams_data, league_jp):
    """試合データのチーム名 → teams.json の名前（解決できなければ None）を返す関数を作る。"""
    in_league, anywhere = {}, {}
    for pref in teams_data.values():
        if not isinstance(pref, dict):
            continue
        for t in pref.get("teams", []):
            for k in [t["name"]] + list(t.get("aliases") or []):
                anywhere.setdefault(_nk(k), t["name"])
                if t.get("league") == league_jp:
                    in_league.setdefault(_nk(k), t["name"])

    def resolve(name):
        k = _nk(MATCH_NAME_FIX.get(name, name))
        if k in in_league:
            return in_league[k]
        m = re.fullmatch(r"(.+?)(2nd|3rd)", k)
        if m and m.group(1) in anywhere:          # 例: 流通経済大柏(B) → 流通経済大学付属柏高校 + 2nd
            return in_league.get(_nk(anywhere[m.group(1)]) + m.group(2))
        return None
    return resolve


def _en_day(iso):
    try:
        y, mo, d = (int(x) for x in str(iso).split("-")[:3])
        return _date(y, mo, d)
    except Exception:
        return None


def _en_range(isos):
    ds = sorted({d for d in (_en_day(x) for x in isos) if d})
    if not ds:
        return ""
    a, b = ds[0], ds[-1]
    if a == b:
        return f"{_WD_EN[a.weekday()]} {a.day} {MONTHS[a.month - 1]} {a.year}"
    if a.month == b.month:
        return f"{a.day}&ndash;{b.day} {MONTHS[a.month - 1]} {a.year}"
    return f"{a.day} {MONTHS[a.month - 1]} &ndash; {b.day} {MONTHS[b.month - 1]} {b.year}"


def _en_short(iso):
    d = _en_day(iso)
    return f"{_WD_EN[d.weekday()]} {d.day} {MONTHS[d.month - 1][:3]}" if d else "Date TBC"


def _en_team(jp, names):
    n = names[jp]
    link = EN_TEAM_PAGES.get(jp) or n.get("jp_page")
    # 「U-18」の途中（ハイフン）でスマホ改行されないよう、U-18 だけ改行禁止で包む
    txt = re.sub(r"(U-\d+)", r'<span class="en-nw">\1</span>', esc(n["en"]))
    return f'<a href="{esc(link)}">{txt}</a>' if link else txt


def _en_match_row(m, names, resolve, with_ko=False, note=""):
    h, a = _en_team(resolve(m["home"]), names), _en_team(resolve(m["away"]), names)
    if _is_played(m):
        hs, as_ = int(m["hs"]), int(m["as"])
        hc = " en-rr-win" if hs > as_ else ""
        ac = " en-rr-win" if as_ > hs else ""
        mid = f'<span class="en-rr-score">{hs}<span class="en-rr-dash">-</span>{as_}</span>'
        sub = ""
    else:
        hc = ac = ""
        mid = '<span class="en-rr-vs">vs</span>'
        ko = str(m.get("kickoff") or "").strip() if with_ko else ""
        bits = [esc(note)] if note else []
        if re.fullmatch(r"\d{1,2}:\d{2}", ko):
            bits.append(f"Kick-off {esc(ko)} JST")
        sub = f'<span class="en-rr-sub">{" &middot; ".join(bits)}</span>' if bits else ""
    return (f'<li class="en-rr-row"><span class="en-rr-date">{_en_short(m.get("date"))}</span>'
            f'<span class="en-rr-team en-rr-home{hc}">{h}</span>{mid}'
            f'<span class="en-rr-team en-rr-away{ac}">{a}</span>{sub}</li>')


def results_html(slug, league_jp, label, teams_data, names, show_next, htag="h3"):
    """リーグ1つ分の「Latest results（＋Next fixtures）」。出せないときは ''。"""
    r = pick_rounds(slug)
    if r is None:
        return ""
    resolve = _resolver(teams_data, league_jp)
    shown = r["last_matches"] + (r["next_matches"] if show_next and r["next_md"] is not None else []) \
        + ((r.get("makeups") or []) if show_next else [])
    bad = sorted({n for m in shown for n in (m["home"], m["away"])
                  if not resolve(n) or resolve(n) not in names})
    if bad:
        print(f"[要確認] {label}: 試合結果のチーム名を英語名に解決できないため、試合結果だけ出しません → " + "、".join(bad))
        return ""
    played, pending = r["last_played"], r["pending"]
    rows = [_en_match_row(m, names, resolve) for m in played]
    rows += [_en_match_row(m, names, resolve) for m in pending]
    meta = [_en_range([m.get("date") for m in played]),
            f"{len(played)} match" + ("es" if len(played) != 1 else "")]
    if pending:
        meta.append(f"{len(pending)} not yet played")
    out = [f'        <{htag} class="en-rr-h">Latest results &mdash; Matchday {r["last_md"]}</{htag}>',
           f'        <p class="en-note" style="margin:0 0 8px;">{" &middot; ".join(x for x in meta if x)}</p>',
           '        <ul class="en-rr-list">', "\n".join("          " + x for x in rows), "        </ul>"]
    if show_next and r["next_md"] is not None:
        nxt = [m for m in r["next_matches"] if not _is_played(m)]
        if nxt:
            rng = _en_range([m.get("date") for m in nxt]) or "dates to be confirmed"
            out += [f'        <{htag} class="en-rr-h">Next fixtures &mdash; Matchday {r["next_md"]} <span class="en-note">({rng})</span></{htag}>',
                    '        <ul class="en-rr-list">',
                    "\n".join("          " + _en_match_row(m, names, resolve, with_ko=True) for m in nxt),
                    "        </ul>"]
    mk = (r.get("makeups") or []) if show_next else []
    if mk:
        out += [f'        <{htag} class="en-rr-h">Rescheduled matches <span class="en-note">(played before the next matchday)</span></{htag}>',
                '        <ul class="en-rr-list">',
                "\n".join("          " + _en_match_row(m, names, resolve, with_ko=True, note=f"Matchday {m['md']}, rescheduled") for m in mk),
                "        </ul>"]
    upd = r["data"].get("lastUpdated", "")
    src = r["data"].get("source", "")
    host = str(src).split("//")[-1].split("/")[0].removeprefix("www.") if src else ""
    bits = []
    if host:
        bits.append(f'Source: <a href="{esc(src)}" target="_blank" rel="nofollow noopener">{esc(host)}</a>'
                    + (" (official JFA data)" if host == "jfa.jp" else ""))
    if upd:
        bits.append(f"updated {esc(str(upd)[:10])}")
    if bits:
        out.append(f'        <p class="en-note">{" &middot; ".join(bits)}</p>')
    return "\n".join(out) + "\n"


# ---------------------------------------------------------------------
# 得点ランキング（2026-10-04 Kei依頼）
# - データは日本語リーグページと同じ data/scorers/<slug>.json（毎朝自動更新）
# - 表示も日本語と同じ「3得点以上・上位20名」
# - 選手名：player_names_en.json にある選手だけ英語（SURNAME Given）。無い選手は
#   ローマ字化せず日本語のまま <span lang="ja"> で出す（Kei決定 2026-10-04・代表ページと同じルール）
# - チーム名：1人でも英語名に引けなければ、そのリーグの得点ランキングだけ出さない（[要確認]）
# ---------------------------------------------------------------------
SCORERS_DIR = ROOT / "data" / "scorers"
LM_DIR = ROOT / "data" / "league_matches"
GEKISAKA_CFG = ROOT / "data" / "prince_gekisaka.json"
SCORER_MIN_GOALS, SCORER_LIMIT = 3, 20       # 日本語リーグページ（generate_league_pages.py）と同じ
_VS = re.compile("[\U000E0100-\U000E01EF︀-️]")


def _pk(s):
    """選手名の照合キー：異体字セレクタと空白を落とす（「吉田 湊海」と「吉田湊海」を同じにする）"""
    return re.sub(r"[\s　]", "", _VS.sub("", unicodedata.normalize("NFC", str(s))))


def _scorer_team_resolver(slug, league_jp, teams_data):
    """得点ランキングのチーム表記（略称）→ teams.json の名前。"""
    base = _resolver(teams_data, league_jp)
    alias = {}
    try:   # プレミア等：league_matches の teams[].short → name
        for t in json.loads((LM_DIR / f"{slug}.json").read_text(encoding="utf-8")).get("teams") or []:
            if t.get("short") and t.get("name"):
                alias.setdefault(t["short"], t["name"])
    except Exception:
        pass
    try:   # プリンス：prince_gekisaka.json の display（ゲキサカ表記→表示略称）を逆引き
        cfg = json.loads(GEKISAKA_CFG.read_text(encoding="utf-8"))["leagues"].get(slug) or {}
        for gek, disp in (cfg.get("display") or {}).items():
            alias.setdefault(disp, (cfg.get("teams") or {}).get(gek, gek))
    except Exception:
        pass

    def resolve(label):
        return base(label) or (base(alias[label]) if label in alias else None)
    return resolve


def scorers_html(slug, league_jp, label, teams_data, names, players, htag="h3", collapsible=False):
    """リーグ1つ分の「Top scorers」。出せないときは ''。"""
    path = SCORERS_DIR / f"{slug}.json"
    if not path.exists():
        return ""
    try:
        d = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        print(f"[要確認] {label}: 得点ランキングのJSONが読めないため、得点ランキングだけ出しません")
        return ""
    rows = [s for s in d.get("scorers") or [] if s.get("goals", 0) >= SCORER_MIN_GOALS][:SCORER_LIMIT]
    if not rows:
        return ""
    resolve = _scorer_team_resolver(slug, league_jp, teams_data)
    bad = sorted({s.get("team", "") for s in rows if not resolve(s.get("team", "")) or resolve(s.get("team", "")) not in names})
    if bad:
        print(f"[要確認] {label}: 得点ランキングのチーム名を英語名に解決できないため、得点ランキングだけ出しません → " + "、".join(bad))
        return ""
    pmap = {_pk(k): v["en"] for k, v in (players or {}).items() if isinstance(v, dict) and v.get("en")}
    trs, n_ja = [], 0
    for s in rows:
        en = pmap.get(_pk(s["name"]))
        if en:
            nm = esc(en)
        else:
            nm = f'<span lang="ja">{esc(s["name"])}</span>'
            n_ja += 1
        trs.append(f'<tr><td class="en-c">{int(s["rank"])}</td><td class="en-name">{nm}</td>'
                   f'<td class="en-name">{_en_team(resolve(s["team"]), names)}</td>'
                   f'<td class="en-c"><strong>{int(s["goals"])}</strong></td></tr>')
    notes = [f"Players with {SCORER_MIN_GOALS} or more goals (top {SCORER_LIMIT}); own goals are not counted."]
    if n_ja:
        notes.append("Names are given in English only where an official English spelling exists (JFA, J.League or club); "
                     "the others are shown in Japanese.")
    if any(c.get("missing", 0) > 0 for c in d.get("coverage") or []):
        notes.append("The source does not list every scorer, so a few goals are missing from these totals.")
    src = d.get("source", "")
    host = str(src).split("//")[-1].split("/")[0].removeprefix("www.") if src else ""
    bits = []
    if host:
        bits.append(f'Source: <a href="{esc(src)}" target="_blank" rel="nofollow noopener">{esc(host)}</a>'
                    + (" (official JFA match records)" if host == "jfa.jp" else " (match reports)"))
    if d.get("lastUpdated"):
        bits.append(f"updated {esc(str(d['lastUpdated'])[:10])}")
    tbl = ('        <div class="en-scroll">\n        <table class="en-table en-sc-table">\n'
           '          <thead><tr><th>Rank</th><th class="en-name">Player</th><th class="en-name">Team</th><th>Goals</th></tr></thead>\n'
           '          <tbody>\n' + "\n".join("          " + x for x in trs) + '\n          </tbody>\n        </table>\n        </div>\n'
           f'        <p class="en-note" style="margin:6px 0 0;">{" ".join(notes)}</p>\n'
           + (f'        <p class="en-note">{" &middot; ".join(bits)}</p>\n' if bits else ""))
    if collapsible:
        return (f'        <details class="en-sc">\n          <summary class="en-rr-h">Top scorers</summary>\n'
                + tbl + '        </details>\n')
    return f'        <{htag} class="en-rr-h">Top scorers</{htag}>\n' + tbl


RR_STYLE = """
    .en-rr-h {{ font-size:1.02rem; margin:22px 0 4px; }}
    .en-rr-list {{ list-style:none; margin:0 0 6px; padding:0; border:1px solid var(--border-color,#e2e8f0); border-radius:10px; overflow:hidden; background:var(--bg-white,#fff); }}
    .en-rr-row {{ display:grid; grid-template-columns:92px 1fr auto 1fr; align-items:center; gap:8px; padding:10px 14px; border-bottom:1px solid var(--border-color,#e2e8f0); }}
    .en-rr-list .en-rr-row:last-child {{ border-bottom:none; }}
    .en-rr-date {{ font-size:0.82rem; opacity:0.75; white-space:nowrap; }}
    .en-rr-team {{ font-size:0.95rem; line-height:1.35; }}
    .en-rr-home {{ text-align:right; }}
    .en-rr-away {{ text-align:left; }}
    .en-rr-team a {{ color:inherit; text-decoration:none; border-bottom:1px dotted var(--border-color,#cbd5e1); }}
    .en-rr-win {{ font-weight:700; }}
    .en-rr-score {{ font-weight:700; font-size:1.08rem; color:var(--accent-color,#2563eb); white-space:nowrap; min-width:58px; text-align:center; }}
    .en-rr-dash {{ margin:0 5px; opacity:0.6; font-weight:400; }}
    .en-rr-vs {{ font-size:0.85rem; opacity:0.7; min-width:58px; text-align:center; }}
    .en-rr-sub {{ grid-column:1 / -1; font-size:0.78rem; opacity:0.7; text-align:center; }}
    .en-nw {{ white-space:nowrap; }}
    @media (max-width:600px) {{
      .en-rr-row {{ grid-template-columns:1fr auto 1fr; gap:6px; padding:9px 10px; row-gap:2px; }}
      .en-rr-date {{ grid-column:1 / -1; order:-1; }}
      .en-rr-team {{ font-size:0.9rem; }}
    }}"""
SC_STYLE = """
    .en-sc-table {{ max-width:560px; }}
    .en-sc-table td.en-name {{ min-width:0; }}
    @media (max-width:600px) {{
      .en-sc-table th, .en-sc-table td {{ padding:7px 4px; }}
    }}
    details.en-sc {{ margin:14px 0 6px; }}
    details.en-sc > summary {{ cursor:pointer; font-weight:700; margin:8px 0; }}"""
PAGE_RR_SC = PAGE.replace("{rr_style}", RR_STYLE + SC_STYLE)   # 得点ランキングも載せる2ページ（プレミア・プリンス）だけ
PAGE_RR = PAGE.replace("{rr_style}", RR_STYLE)   # 試合結果を載せるページ（プレミア・プリンス）だけCSSを足す
PAGE = PAGE.replace("{rr_style}", "")           # それ以外の英語ページは今までと1文字も変えない


def club_html(jp_name, names, extra):
    """クラブ名（日本語表記）→ 英語名のHTML。英語名が無ければ None を返す（＝ページを作らない）。"""
    rec = names.get(jp_name) or extra.get(jp_name)
    if not rec:
        return None
    en = esc(rec["en"])
    # [2026-09-25] リンク先は ①英語チームページ → ②日本語チームページ（jp_page）→ ③リンクなし。
    #   順位表の row() と同じ考え方。別名（source: "alias-of:◯◯"）は別名の先の名前でも英語ページを引く
    #   （例: 大津高 → 大津高校、流通経済大学付属柏高 → 流通経済大学付属柏高校）。
    page = EN_TEAM_PAGES.get(jp_name)
    src = rec.get("source") or ""
    if not page and isinstance(src, str) and src.startswith("alias-of:"):
        page = EN_TEAM_PAGES.get(src[len("alias-of:"):])
    page = page or rec.get("jp_page")
    return f'<a href="{esc(page)}">{en}</a>' if page else en


def player_html(jp_name, players):
    rec = players.get(jp_name)
    if rec:
        return esc(rec["en"]), False
    return f'<span lang="ja">{esc(jp_name)}</span>', True


def timing_en(s):
    """加入時期の日本語表記を英語に。想定外の書き方は空欄にする（推測しない）。"""
    if not s:
        return ""
    m = re.fullmatch(r"(\d{4})年(\d{1,2})月プロ契約", s)
    if m:
        return f"Signed pro contract in {MONTHS[int(m.group(2)) - 1]} {m.group(1)}"
    m = re.fullmatch(r"(\d{4})年(\d{1,2})月", s)
    if m:
        return f"{MONTHS[int(m.group(2)) - 1]} {m.group(1)}"
    m = re.fullmatch(r"(\d{4})/(\d{2})シーズン(昇格|加入)?", s)
    if m:
        base = f"{m.group(1)}/{m.group(2)} season"
        return base + (" (promoted from the academy)" if m.group(3) == "昇格" else "")
    m = re.fullmatch(r"(\d{4})/(\d{2})シーズン中", s)   # ガンバ大阪の「2026/27シーズン中のトップチーム昇格」
    if m:
        return f"During the {m.group(1)}/{m.group(2)} season"
    m = re.fullmatch(r"(\d{4})シーズン加入", s)
    if m:
        return f"{m.group(1)} season"
    if s == "時期未発表":
        return "Not announced"
    if re.fullmatch(r"(\d{4})年", s):
        return s[:4]
    return ""


def _same_name(a, b):
    """日本語版（generate_national_team_page._same）と同じ比較：NFKC・空白除去で同じ名前か"""
    import national_team as nt
    return bool(a) and nt._norm(a) == nt._norm(b or "")


def render_national_team(out_root, names, extra, players, season):
    data = yaml.safe_load(NT_YML.read_text(encoding="utf-8"))
    blocks, jump, jp_only = [], [], 0
    # [2026-09-25] label_en の無いカテゴリ（SAMURAI BLUE・U-21・U-19）は英語ページに出さない。
    #   所属が海外クラブ・大学で英語名が未登録のため、そのまま回すと下の「未登録なら書き換えない」で
    #   英語の代表ページ全体が更新されなくなる。英語名をそろえたら label_en を足せば出る。
    skipped = [c["code"] for c in data["categories"] if not c.get("label_en")]
    if skipped:
        print(f"[en] 代表ページ: 英語名未設定のため飛ばした: {', '.join(skipped)}")
    for cat in data["categories"]:
        if not cat.get("label_en"):
            continue
        label = cat.get("label_en") or cat["code"].upper()
        # [2026-09-25] 経歴型（table: career＝SAMURAI BLUE・U-21・U-19）は日本語版と同じく
        #   Club／University／U-18 の列にする。U-15 列は英語版では出さない（Kei決定：町クラブ・市立中学は
        #   公式の英語表記がほぼ無い）。ユース型（U-18・U-17・U-16）の表は従来のまま。
        career = cat.get("table") == "career"
        has_univ = career and any(pl.get("univ") for pl in cat["players"])
        # [2026-10-14] 全員に "no" が無いカテゴリ（背番号がJFA未発表）は No. 列を見出しごと出さない。日本語版と同じ。
        show_no = any(pl.get("no") not in (None, "") for pl in cat["players"])
        no_th = "<th>No.</th>" if show_no else ""
        rows = []
        for pl in cat["players"]:
            club = club_html(pl["club"], names, extra)
            if club is None:
                print(f"[要確認] 代表ページ: クラブの英語名が未登録 → {pl['club']}（ページは書き換えません）")
                return
            if career:
                cells = [club]
                if has_univ:
                    uv = pl.get("univ")
                    if uv:
                        rec = names.get(uv) or extra.get(uv)
                        if not rec:
                            print(f"[要確認] 代表ページ: 大学の英語名が未登録 → {uv}（ページは書き換えません）")
                            return
                        cell = esc(rec["en"])            # 大学はリンクしない
                        if _same_name(uv, pl["club"]):
                            cell += ' <span class="en-note">(current)</span>'
                    else:
                        cell = "&ndash;"
                    cells.append(cell)
                if pl.get("u18"):
                    u18 = club_html(pl["u18"], names, extra)
                    if u18 is None:
                        print(f"[要確認] 代表ページ: クラブの英語名が未登録 → {pl['u18']}（ページは書き換えません）")
                        return
                elif _same_name(pl.get("u15"), pl["club"]):
                    u18 = "&ndash;"                      # いま U-15 在籍＝U-18 の所属は無い
                else:
                    u18 = f'{club} <span class="en-note">(current)</span>'
                cells.append(u18)
                name, is_jp = player_html(pl["name"], players)
                jp_only += 1 if is_jp else 0
                no = pl.get("no", "")
                no_td = f'<td class="en-c">{esc(no) if no != "" else "&ndash;"}</td>' if show_no else ""
                rows.append(f'<tr>{no_td}'
                            f'<td class="en-c">{esc(pl["pos"])}</td><td class="en-name">{name}</td>'
                            + "".join(f"<td>{c}</td>" for c in cells) + "</tr>")
                continue
            # 2026-09-25 以降は u18 に書く（origin は互換のため読むだけ）
            origin = pl.get("u18") or pl.get("origin")
            if origin:
                org = club_html(origin, names, extra)
                if org is None:
                    print(f"[要確認] 代表ページ: クラブの英語名が未登録 → {origin}（ページは書き換えません）")
                    return
                club = f"{club} <span class=\"en-note\">← {org}</span>"
            name, is_jp = player_html(pl["name"], players)
            jp_only += 1 if is_jp else 0
            no = pl.get("no", "")
            no_td = f'<td class="en-c">{esc(no) if no != "" else "&ndash;"}</td>' if show_no else ""
            rows.append(f'<tr>{no_td}'
                        f'<td class="en-c">{esc(pl["pos"])}</td><td class="en-name">{name}</td><td>{club}</td></tr>')
        anchor = cat["code"]
        jump.append(f'        <a href="#{anchor}" style="display:inline-block;padding:7px 14px;border-radius:999px;'
                    f'background:var(--primary-color,#1e3a8a);color:#fff;text-decoration:none;font-size:0.9rem;font-weight:600;">{esc(label)}</a>')
        meta = " &middot; ".join(x for x in [esc(cat.get("event_en", "")), esc(cat.get("period_en", ""))] if x)
        note = f'<p class="en-note">{esc(cat["age_note_en"])}</p>' if cat.get("age_note_en") else ""
        src = f'<p class="en-note">Source: <a href="{esc(cat["source"])}" target="_blank" rel="noopener">JFA official announcement (in Japanese)</a></p>'
        head = ("<th>Club</th>" + ("<th>University</th>" if has_univ else "")
                + "<th>U-18 (high school / academy)</th>") if career else "<th>Club / school</th>"
        blocks.append(f"""
      <section class="lp-section" id="{anchor}">
        <h2>{esc(label)}</h2>
        <p class="en-note">{meta}</p>
        {note}
        <div class="en-scroll">
        <table class="en-table">
          <thead><tr>{no_th}<th>Pos</th><th class="en-name">Player</th>{head}</tr></thead>
          <tbody>
{chr(10).join("            " + r for r in rows)}
          </tbody>
        </table>
        </div>
        {src}
      </section>""")
    url = f"{DOMAIN}/en/national-team/"
    title = f"Japan National Team Squads {season}: SAMURAI BLUE, U-21, U-19, U-18, U-17 and U-16"
    desc = ("The latest Japan national team squads from SAMURAI BLUE down to U-16, in English — with each player's current club, "
            "university and the high school or J.League academy he came through. Compiled from JFA official announcements.")
    intro = ("        These are the most recent call-ups for every Japan men's national team, from SAMURAI BLUE down to the U-16s, compiled from the JFA's official announcements.\n"
             "        For SAMURAI BLUE, the U-21s and the U-19s, the table also shows the university (if any) and the U-18 team — a high school club or a J.League academy — each player came through, so you can trace which schools and academies produce Japan internationals.\n"
             "        For the U-18 and younger squads, a player listed with a professional club and an arrow (&larr;) came through the youth team shown after the arrow.")
    legend = ""
    tail = ('''      <section class="lp-section">
        <h2>Notes</h2>
'''
            '        <p>Where a player has no official English spelling published by the JFA or the J.League, the name is shown in Japanese.</p>\n'
            '        <p>See also: <a href="/en/pro-signings/">players turning professional</a>, <a href="/en/premier-league/">Premier League standings</a> and '
            '<a href="/en/japan-youth-football-system/">how youth football works in Japan</a>.</p>\n      </section>')
    breadcrumb = json.dumps({"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": [
        {"@type": "ListItem", "position": 1, "name": "English Guide", "item": f"{DOMAIN}/en/"},
        {"@type": "ListItem", "position": 2, "name": "Japan national team squads", "item": url}]}, ensure_ascii=False)
    tables = ('      <div style="display:flex;flex-wrap:wrap;gap:8px;margin:6px 0 12px;">\n'
              + "\n".join(jump) + "\n      </div>" + "".join(blocks))
    page = PAGE.format(title=esc(title), desc=esc(desc), url=url, breadcrumb=breadcrumb,
                       crumb="Japan national teams", h1="Japan National Team Squads — SAMURAI BLUE to U-16",
                       intro=intro, legend=legend, tables=tables, tail=tail)
    dest = out_root / "en" / "national-team" / "index.html"
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(page, encoding="utf-8")
    shown = [c for c in data["categories"] if c.get("label_en")]
    n = sum(len(c["players"]) for c in shown)
    print(f"OK: {dest} を書きました（{len(shown)}カテゴリ・{n}人／うち日本語表記のまま {jp_only}人）")


def render_pro_signings(out_root, names, extra, players, season):
    data = yaml.safe_load(PS_YML.read_text(encoding="utf-8"))
    groups = [("naitei", "Provisional signings (joining after graduation)",
               "These players are still at their high school or club academy. Their professional clubs have announced that they will join."),
              ("pro", "Already under professional contract",
               "These players have already signed professional contracts while still in the U-18 age group. Most are registered as type-2 players, "
               "which lets them play for the first team while remaining with the academy.")]
    blocks, jp_only = [], 0
    for status, heading, lead in groups:
        rows = []
        # [2026-11-14] 特例「中学」（中学生年代のチームからの内定）は英語ページに出さない。
        #   所属の町クラブに公式の英語表記が無く、英語名の辞書はローマ字を推測しない決まりのため
        #   （入れると「英語名が未登録」でページ全体が更新されなくなる）。日本語版には出る。
        # [2026-12-16] 特例「海外クラブ」（日本の高校・ユース→海外のプロクラブ）も英語ページに出さない（Kei決定）。
        #   海外クラブの英語名・選手のローマ字が公式に無いことが多く、未登録だとページ全体が更新されなくなるため。
        for pl in [p for p in data["signings"] if p["status"] == status and p.get("cat") not in ("中学", "海外クラブ")]:
            team = club_html(pl["team"], names, extra)
            dest_club = club_html(pl["dest"], names, extra)
            if team is None or dest_club is None:
                print(f"[要確認] プロ内定ページ: クラブの英語名が未登録 → {pl['team'] if team is None else pl['dest']}（ページは書き換えません）")
                return
            name, is_jp = player_html(pl["name"], players)
            jp_only += 1 if is_jp else 0
            cat = {"高体連": "High school", "海外": "High school (outside Japan)*"}.get(pl.get("cat"), "Club academy")
            num = f'#{pl["num"]}' if pl.get("num") else ""
            extra_mark = ' <span class="en-note">type-2</span>' if pl.get("type2") else ""
            rows.append(f'<tr><td class="en-c">{esc(pl["pos"])}</td><td class="en-name">{name}{extra_mark}</td>'
                        f'<td>{team}</td><td class="en-c">{cat}</td><td>{dest_club} {esc(num)}</td>'
                        f'<td>{esc(timing_en(pl.get("timing", "")))}</td></tr>')
        blocks.append(f"""
      <section class="lp-section" id="{status}">
        <h2>{heading} <span class="en-note">({len(rows)})</span></h2>
        <p>{lead}</p>
        <div class="en-scroll">
        <table class="en-table">
          <thead><tr><th>Pos</th><th class="en-name">Player</th><th>Current team</th><th>Route</th><th>Joining</th><th>When</th></tr></thead>
          <tbody>
{chr(10).join("            " + r for r in rows)}
          </tbody>
        </table>
        </div>
      </section>""")
    url = f"{DOMAIN}/en/pro-signings/"
    title = f"Japanese Youth Players Turning Professional ({data.get('season', season)})"
    desc = (f"Players from Japanese high schools and J.League academies joining professional clubs for {data.get('season', season)}, in English: "
            "provisional signings and those already under contract, each checked against the clubs' own announcements.")
    intro = ("        Every year dozens of players sign for professional clubs straight out of the U-18 age group in Japan.\n"
             "        The list below separates players who will join after graduating from those who have already signed a professional contract\n"
             "        while still playing for their high school or academy. Each entry has been checked against the club's own announcement.")
    legend = ""
    # [2026-10-04] 特例「海外」の説明は、海外の高校の選手が1人以上いるときだけ出す（日本語版の説明書きと同じ考え方）
    overseas_note = ('        <p>* Listed as an exception: this page covers Japan&rsquo;s U-18 age group, but players joining a J.League club '
                     'straight from a high school outside Japan are included for reference.</p>\n'
                     if any(p.get("cat") == "海外" for p in data["signings"]) else "")
    tail = ('''      <section class="lp-section">
        <h2>Notes</h2>
'''
            '        <p>&ldquo;type-2&rdquo; marks a player registered to play J.League matches for the first team while remaining in the academy. '
            'That list is not complete: clubs announce type-2 registrations in batches.</p>\n'
            f'{overseas_note}'
            '        <p>Where a player has no official English spelling published by the JFA or the J.League, the name is shown in Japanese.</p>\n'
            '        <p>See also: <a href="/en/national-team/">Japan national team squads (SAMURAI BLUE to U-16)</a> and <a href="/en/japan-youth-football-system/">how youth football works in Japan</a>.</p>\n'
            '      </section>')
    breadcrumb = json.dumps({"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": [
        {"@type": "ListItem", "position": 1, "name": "English Guide", "item": f"{DOMAIN}/en/"},
        {"@type": "ListItem", "position": 2, "name": "Players turning professional", "item": url}]}, ensure_ascii=False)
    page = PAGE.format(title=esc(title), desc=esc(desc), url=url, breadcrumb=breadcrumb,
                       crumb="Players turning professional", h1=f"Japanese Youth Players Turning Professional ({data.get('season', season)})",
                       intro=intro, legend=legend, tables="".join(blocks), tail=tail)
    dest = out_root / "en" / "pro-signings" / "index.html"
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(page, encoding="utf-8")
    print(f"OK: {dest} を書きました（{len(data['signings'])}人／うち日本語表記のまま {jp_only}人）")


PREFS_EN = {
    "北海道": "Hokkaido", "青森": "Aomori", "岩手": "Iwate", "宮城": "Miyagi", "秋田": "Akita", "山形": "Yamagata",
    "福島": "Fukushima", "茨城": "Ibaraki", "栃木": "Tochigi", "群馬": "Gunma", "埼玉": "Saitama", "千葉": "Chiba",
    "東京": "Tokyo", "神奈川": "Kanagawa", "新潟": "Niigata", "富山": "Toyama", "石川": "Ishikawa", "福井": "Fukui",
    "山梨": "Yamanashi", "長野": "Nagano", "岐阜": "Gifu", "静岡": "Shizuoka", "愛知": "Aichi", "三重": "Mie",
    "滋賀": "Shiga", "京都": "Kyoto", "大阪": "Osaka", "兵庫": "Hyogo", "奈良": "Nara", "和歌山": "Wakayama",
    "鳥取": "Tottori", "島根": "Shimane", "岡山": "Okayama", "広島": "Hiroshima", "山口": "Yamaguchi",
    "徳島": "Tokushima", "香川": "Kagawa", "愛媛": "Ehime", "高知": "Kochi", "福岡": "Fukuoka", "佐賀": "Saga",
    "長崎": "Nagasaki", "熊本": "Kumamoto", "大分": "Oita", "宮崎": "Miyazaki", "鹿児島": "Kagoshima", "沖縄": "Okinawa",
}


def _ordinal(n):
    if 10 <= n % 100 <= 20:
        return f"{n}th"
    return f"{n}{ {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th') }"


def appearance_en(note):
    """「(4大会連続10回目)」→「10th appearance」／「(初出場)」→「First appearance」。読めない書き方は空欄。"""
    if not note:
        return ""
    if "初出場" in note:
        return "First appearance"
    m = re.search(r"(\d+)(?:回目|度目)", note)
    return f"{_ordinal(int(m.group(1)))} appearance" if m else ""


def md_to_html(text):
    """英語メモの簡易Markdown（段落・「- 」箇条書き・表・**太字**）をHTMLに。"""
    out, bullets, rows = [], [], []

    def inline(t):
        t = esc(t).replace("&amp;", "&")
        return re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", t)

    def flush_bullets():
        if bullets:
            out.append('<ul style="padding-left:1.5em;">' + "".join(f"<li>{b}</li>" for b in bullets) + "</ul>")
            bullets.clear()

    def flush_table():
        if not rows:
            return
        head, body = rows[0], [r for r in rows[1:] if not re.fullmatch(r"[\s|:-]+", "|".join(r))]
        th = "".join(f"<th>{inline(c)}</th>" for c in head)
        tb = "".join("<tr>" + "".join(f"<td>{inline(c)}</td>" for c in r) + "</tr>" for r in body)
        out.append('<div class="en-scroll"><table class="en-table"><thead><tr>' + th
                   + "</tr></thead><tbody>" + tb + "</tbody></table></div>")
        rows.clear()

    for raw in text.strip().splitlines():
        line = raw.strip()
        if not line:
            flush_bullets(); flush_table(); continue
        if line.startswith("|") and line.endswith("|"):
            flush_bullets()
            rows.append([c.strip() for c in line.strip("|").split("|")])
            continue
        flush_table()
        if line.startswith("- "):
            bullets.append(inline(line[2:]))
        else:
            flush_bullets()
            out.append(f"<p>{inline(line)}</p>")
    flush_bullets(); flush_table()
    return "\n        ".join(out)


def _section(md, heading):
    m = re.search(r"^##\s*" + re.escape(heading) + r".*?$(.*?)(?=^##\s|\Z)", md, re.M | re.S)
    return m.group(1) if m else ""


def render_interhigh(out_root, names, extra, season):
    src = IH_MD.read_text(encoding="utf-8")
    fm = yaml.safe_load(src.split("---")[1])
    body = src
    en_src = IH_EN.read_text(encoding="utf-8")
    en_fm = yaml.safe_load(en_src.split("---")[1])
    year = en_fm.get("title_year", season)

    def team(jp):
        h = club_html(jp, names, extra)
        if h is None:
            print(f"[要確認] インターハイ英語ページ: 学校の英語名が未登録 → {jp}（ページは書き換えません）")
        return h

    # 各県代表
    reps = []
    for line in _section(body, "各県代表").splitlines():
        m = re.match(r"-\s*([^:：]+)[:：]\s*(.+)", line.strip())
        if not m:
            continue
        pref = PREFS_EN.get(m.group(1).strip(), m.group(1).strip())
        for chunk in m.group(2).split("、"):
            note = re.search(r"[(（](.+?)[)）]\s*$", chunk)
            jp = re.sub(r"[(（].*?[)）]\s*$", "", chunk).strip()
            h = team(jp)
            if h is None:
                return
            reps.append((pref, h, appearance_en(note.group(1) if note else "")))

    # ラウンド（準々決勝以降）
    rounds = []
    for jp_head, en_head in [("準々決勝", "Quarter-finals"), ("準決勝", "Semi-finals"), ("決勝", "Final")]:
        rows = []
        for line in _section(body, jp_head).splitlines():
            m = re.match(r"-\s*(.+?)\s+([0-9]+-[0-9]+(?:\(PK[0-9]+-[0-9]+\))?)\s+(.+)", line.strip())
            if not m:
                continue
            a, sc, b = team(m.group(1).strip()), m.group(2), team(m.group(3).strip())
            if a is None or b is None:
                return
            sc = sc.replace("(PK", " (pens ")
            rows.append(f'<tr><td class="en-name" style="text-align:right;">{a}</td>'
                        f'<td class="en-c"><strong>{esc(sc)}</strong></td><td class="en-name">{b}</td></tr>')
        if rows:
            rounds.append((en_head, rows))

    results_html = ""
    for head, rows in rounds:
        results_html += f"""
      <section class="lp-section">
        <h2>{head}</h2>
        <div class="en-scroll">
        <table class="en-table">
          <tbody>
{chr(10).join("            " + r for r in rows)}
          </tbody>
        </table>
        </div>
      </section>"""

    rep_rows = "\n".join(
        f'            <tr><td>{esc(p)}</td><td class="en-name">{h}</td><td class="en-note">{esc(a)}</td></tr>'
        for p, h, a in reps)
    reps_html = f"""
      <section class="lp-section" id="teams">
        <h2>The {len(reps)} qualified schools</h2>
        <p>One school per prefecture, with a second place for Tokyo, Kanagawa, Osaka and the host prefecture.</p>
        <div class="en-scroll">
        <table class="en-table">
          <thead><tr><th>Prefecture</th><th class="en-name">School</th><th>Appearances</th></tr></thead>
          <tbody>
{rep_rows}
          </tbody>
        </table>
        </div>
      </section>"""

    # [2026-11-16] 日本語版インハイと同じトーナメント表（表示だけ英語）。失敗してもページは止めない。
    bracket_html = ""
    try:
        import generate_interhigh_page as gi
        _meta, b_sections = gi.parse_source()
        b_reps = b_sections.get("各県代表", [])
        by_pref, flat = _school_index(json.loads(TEAMS.read_text(encoding="utf-8")), names, extra)
        b_missing = []
        svg = gi.render_bracket_svg(b_sections, b_reps,
                                    loc=_bracket_loc(b_reps, names, extra, by_pref, flat, b_missing))
        if svg:
            bracket_html = f"""
      <section class="lp-section" id="bracket">
        <h2>Bracket</h2>
        {svg}
      </section>"""
        for m in sorted(set(b_missing)):
            print(f"[英語名待ち] インターハイ英語ページのトーナメント表: 英語名が辞書に無いので漢字のまま → {m}")
    except Exception as e:  # noqa: BLE001
        print(f"[要確認] インターハイ英語ページ: トーナメント表の生成で例外 {type(e).__name__}: {e}（表だけ出さない）")
        bracket_html = ""

    origins_html = f"""
      <section class="lp-section" id="where-players-come-from">
        <h2>Where the players come from</h2>
        {md_to_html(_section(en_src, "origins"))}
      </section>"""

    url = f"{DOMAIN}/en/inter-high/"
    title = f"Inter-High {year}: Japan's Summer High School Football Championship"
    desc = (f"The {year} Inter-High School Championships in English: how Japan's summer high-school tournament works, "
            "the results from the quarter-finals on, all qualified schools, and where their players were developed.")
    intro = "        " + re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", md_to_html(_section(en_src, "intro")))).strip()
    facts = ""
    if en_fm.get("period_en"):
        facts = (f'      <p class="en-note">{esc(en_fm["period_en"])} &middot; {esc(en_fm.get("venue_en", ""))} &middot; '
                 f'{len(reps)} schools, knockout, 70-minute matches</p>\n')
    result_html = f"""
      <section class="lp-section" id="result">
        <h2>The {year} final</h2>
        {md_to_html(_section(en_src, "result"))}
      </section>"""
    tail = ('''      <section class="lp-section">
        <h2>Notes</h2>
'''
            '        <p>Full bracket, every round and the top scorers (in Japanese): '
            f'<a href="/tournaments/interhigh-{year}/" lang="ja">インターハイ{year}</a>.</p>\n'
            '        <p>Next up: the winter <a href="/en/all-japan-high-school-tournament/">All Japan High School Soccer Tournament</a>, with qualifying in all 47 prefectures.</p>\n'
            '        <p>See also: <a href="/en/japan-youth-football-system/">how youth football works in Japan</a> and '
            '<a href="/en/premier-league/">Premier League standings</a>.</p>\n      </section>')
    breadcrumb = json.dumps({"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": [
        {"@type": "ListItem", "position": 1, "name": "English Guide", "item": f"{DOMAIN}/en/"},
        {"@type": "ListItem", "position": 2, "name": f"Inter-High {year}", "item": url}]}, ensure_ascii=False)
    page = PAGE.format(title=esc(title), desc=esc(desc), url=url, breadcrumb=breadcrumb,
                       crumb=f"Inter-High {year}", h1=f"Inter-High {year}: Japan's Summer High School Championship",
                       intro=intro, legend=facts, tables=result_html + bracket_html + results_html + origins_html + reps_html, tail=tail)
    dest = out_root / "en" / "inter-high" / "index.html"
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(page, encoding="utf-8")
    print(f"OK: {dest} を書きました（{len(reps)}校・{sum(len(r) for _, r in rounds)}試合）")


# teams.json のリーグ名が「◯◯県1部」の形でない県リーグ（英語チームページの順位の文で使う）
PREF_LEAGUE_EN = {
    "山形U-18Yリーグ": "Yamagata Prefectural League Division 1 (the Y League)",
    "秋田U-18リーグ": "Akita Prefectural League Division 1",          # 2026-10-02 v9
    "大分県OFAリーグ1部": "Oita Prefectural League Division 1 (the OFA League)",  # 2026-10-02 v9
    "和歌山県JFA U-18サッカーリーグ": "Wakayama Prefectural League Division 1",  # 初芝橋本。県リーグ1部（Kei決定 2026-11-16）
    # 以下4つも県リーグ1部（Kei決定 2026-11-16）
    "東京T1リーグ": "Tokyo Prefectural League Division 1",            # 堀越
    "奈良県NFAサッカーリーグ": "Nara Prefectural League Division 1",  # 生駒
    "沖縄県波布リーグ1部": "Okinawa Prefectural League Division 1",   # 興南
    "愛媛県E1リーグ": "Ehime Prefectural League Division 1",          # 済美
}


def render_team_pages(out_root, teams, names, extra, season):
    """data/en/teams/*.md から英語のチーム紹介ページを作る。"""
    if not TEAMS_EN_DIR.exists():
        return
    live = {}
    for pref_id, pref in teams.items():
        if not isinstance(pref, dict):
            continue
        for t in pref.get("teams", []):
            live[t["name"]] = {**t, "_pref": pref_id}
    done = 0
    for md_path in sorted(TEAMS_EN_DIR.glob("*.md")):
        raw = md_path.read_text(encoding="utf-8")
        fm = yaml.safe_load(raw.split("---")[1])
        jp = fm["jp_name"]
        rec = names.get(jp) or extra.get(jp)
        if not rec:
            print(f"[要確認] 英語チームページ: 英語名が辞書にない -> {jp}（{md_path.name} は作りません）")
            continue
        slug = fm.get("slug") or md_path.stem
        t = live.get(jp)
        facts = [fm.get("prefecture_en", ""),
                 f"founded {fm['founded']}" if fm.get("founded") else "",
                 f"{fm['squad_size']} players" if fm.get("squad_size") else "",
                 f"head coach {fm['head_coach_en']}" if fm.get("head_coach_en") else ""]
        facts = " &middot; ".join(esc(x) for x in facts if x)
        legend = f'      <p class="en-note">{facts}</p>\n' if facts else ""
        standing = ""
        if t and t.get("leagueRank"):
            lg = t.get("league", "")
            lg_en = ("Premier League EAST" if lg == "プレミアリーグEAST" else
                     "Premier League WEST" if lg == "プレミアリーグWEST" else
                     "Prince League" if "プリンス" in lg else lg)
            # 2026-09-30：都道府県リーグ所属のチーム（例：近畿大学附属＝大阪府1部）に手書きページを作ったため、
            # 「大阪府1部」のような日本語が英語ページに出ないよう英語にする。読めない書き方は出さない。
            m = re.fullmatch(r".+?[都道府県](\d)部", lg)
            if lg in PREF_LEAGUE_EN:                        # 2026-10-02：「1部」と書かない県リーグの名前
                lg_en = PREF_LEAGUE_EN[lg]
            elif m:
                pref_en = t.get("_pref", "").capitalize()
                lg_en = f"{pref_en} Prefectural League Division {m.group(1)}"
            elif re.search(r"[\u3040-\u30ff\u4e00-\u9fff]", lg_en):
                print(f"[要確認] 英語チームページ {jp}: リーグ名 {lg} を英語にできないので、リーグ名を出さずに順位だけ書きます")
                lg_en = "league"
            lg_link = ("/en/premier-league/" if "プレミア" in lg else
                       "/en/prince-leagues/" if "プリンス" in lg else "")
            if "プリンス" in lg and lg in _league_info():      # 2026-09-30：プリンスは「Prince League Tokai」まで書き、地域の表へ飛ばす
                lg_en, _, lg_link, _ = _league_info()[lg]
            where = f'<a href="{lg_link}">{esc(lg_en)}</a>' if lg_link else esc(lg_en)
            r = t["leagueRank"]
            suf = "st" if r == 1 else "nd" if r == 2 else "rd" if r == 3 else "th"
            standing = f"""
      <section class="lp-section">
        <h2>{season} season</h2>
        <p>Currently <strong>{r}{suf}</strong> in the {where} with <strong>{t.get('points', 0)} points</strong>
        from {t.get('played', 0)} matches ({t.get('won', 0)}W {t.get('drawn', 0)}D {t.get('lost', 0)}L,
        {t.get('goalsFor', 0)}-{t.get('goalsAgainst', 0)}). Updated daily.</p>
      </section>"""
        blocks = [("style", "Playing style"), ("honours", "Honours"), ("history", "History"),
                  ("model", "The Ryukei model" if slug == "ryukei-kashiwa" else "Development pathway"),
                  ("alumni", "Former players"), ("squad", f"Players to watch in {season}")]
        body = standing
        for key, head in blocks:
            sec = _section(raw, key)
            if not sec.strip():
                continue
            body += f"""
      <section class="lp-section" id="{key}">
        <h2>{head}</h2>
        {md_to_html(sec)}
      </section>"""
        url = f"{DOMAIN}/en/teams/{slug}/"
        jp_link = rec.get("jp_page") or f"/teams/{slug}/"
        tail = ('      <section class="lp-section">\n        <h2>Notes</h2>\n'
                f'        <p>Full profile in Japanese, with the current squad list and every result: '
                f'<a href="{esc(jp_link)}" lang="ja">{esc(jp)}</a>.</p>\n'
                '        <p>Where a player has no official English spelling published by the JFA or the J.League, the name is shown in Japanese.</p>\n'
                '        <p>See also: <a href="/en/premier-league/">Premier League standings</a> and '
                '<a href="/en/japan-youth-football-system/">how youth football works in Japan</a>.</p>\n'
                '      </section>')
        breadcrumb = json.dumps({"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": [
            {"@type": "ListItem", "position": 1, "name": "English Guide", "item": f"{DOMAIN}/en/"},
            {"@type": "ListItem", "position": 2, "name": rec["en"], "item": url}]}, ensure_ascii=False)
        intro = "        " + re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", md_to_html(_section(raw, "intro")))).strip()
        page = PAGE.format(title=esc(fm.get("title") or rec["en"]), desc=esc(fm.get("description", "")),
                           url=url, breadcrumb=breadcrumb, crumb=esc(rec["en"]), h1=esc(rec["en"]),
                           intro=intro, legend=legend, tables=body, tail=tail)
        dest = out_root / "en" / "teams" / slug / "index.html"
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(page, encoding="utf-8")
        done += 1
        print(f"OK: {dest} を書きました")


# ---------------------------------------------------------------------
# プリンスリーグ所属チームの「短い英語チームページ」  2026-09-29 追加（Kei依頼・二段構えの1段目）
# ---------------------------------------------------------------------
# - data/en/teams/<slug>.md（手書きの詳しいページ）が無いプリンス所属チームについて、
#   データだけから自動で1枚作る。手書きの文章は一切ない＝事実の誤りが入り込む余地を作らない。
# - 載せるもの：①定型の紹介2文 ②今季の順位 ③今季のリーグ戦の全試合（英語名に引けないチームが
#   1つでもあればこのブロックだけ出さない） ④全国大会の記録（tournaments_data.yml・
#   premier_final_history.yml・league_history_full.yml から自動抽出。記録が0件なら節ごと出さない）
# - 人名は1つも出さない（Kei決定 2026-09-29：公式英語表記がある人だけ＝短いページには人名の欄が無い）。
# - slug は日本語チームページと同じ（英語名辞書の jp_page の末尾）。
# - 2nd/3rd は作らない。英語ページ内のリンクは親チームの英語ページへ向ける（Kei決定 2026-09-29）。
# - あとで data/en/teams/<slug>.md を置けば、そのチームはこの短いページではなく詳しいページになる（2段目）。
TOURN_YML = ROOT / "data" / "tournaments_data.yml"
PFINAL_YML = ROOT / "data" / "premier_final_history.yml"
LHIST_YML = ROOT / "data" / "league_history_full.yml"
PROFILES_DIR = ROOT / "data" / "team-profiles"

TOURN_EN = {
    "all_japan_highschool": "All Japan High School Soccer Tournament",
    "interhigh": "Inter-High School Championships",
    "club_youth_u18": "Japan Club Youth (U-18) Championship",
    "j_youth_cup": "J.League Youth Cup",
}
STAGE_EN = [("優勝", "Winners"), ("準優勝", "Runners-up"), ("ベスト4", "Semi-finals"),
            ("ベスト8", "Quarter-finals"), ("都道府県代表", "Qualified")]
SHORT_PAGES = {}   # 日本語チーム名 -> slug（短いページを作るチーム）


def _league_info():
    """日本語リーグ名 -> (英語名, 試合データのslug, 英語順位表のリンク, 段の説明)。
    プレミアも入れておく＝12月の参入戦でプリンスから上がったチームに手書きページが無くても、
    翌年そのURLが消えない（短いページのまま Premier League として出続ける）。"""
    info = {"プレミアリーグEAST": ("Premier League EAST", "premier-east", "/en/premier-league/#east", "premier"),
            "プレミアリーグWEST": ("Premier League WEST", "premier-west", "/en/premier-league/#west", "premier")}
    for region, lgs in PRINCE_REGIONS:
        for jp, label, slug in lgs:
            info[jp] = (label, slug, f"/en/prince-leagues/#{region.lower()}", "prince")
    return info


def _jp_slug(rec):
    return str(rec.get("jp_page") or "").strip("/").split("/")[-1]


def _is_second(jp):
    return bool(re.search(r"(2nd|3rd)$", jp.replace(" ", "")))


def _parent_of(jp):
    return re.sub(r"\s*(2nd|3rd)$", "", jp)


def english_team_urls() -> set:
    """英語チームページのURLの集合（2026-10-06・日本語チームページの「English」1行リンク用）。
    main() と同じデータ源（data/en/teams/*.md の手書き＋plan_short_pages の短いページ）で決める。
    出力フォルダの状態は見ない（/tmp で生成しても結果が変わらないように）。ファイルは書かない。"""
    import contextlib
    import io
    teams = json.loads(TEAMS.read_text(encoding="utf-8"))
    names = json.loads(NAMES.read_text(encoding="utf-8"))["teams"]
    if TEAMS_EN_DIR.exists():
        for md_path in TEAMS_EN_DIR.glob("*.md"):
            fm0 = yaml.safe_load(md_path.read_text(encoding="utf-8").split("---")[1])
            EN_TEAM_PAGES[fm0["jp_name"]] = f"/en/teams/{fm0.get('slug') or md_path.stem}/"
    with contextlib.redirect_stdout(io.StringIO()):          # [要確認] の行はここでは出さない（英語ページ生成時に出る）
        plan_short_pages(teams, names, hand_written=set(EN_TEAM_PAGES))
    return set(EN_TEAM_PAGES.values())


def plan_short_pages(teams, names, hand_written):
    """短いページを作るチームと、2nd/3rd のリンク先を EN_TEAM_PAGES に登録する（main の最初で呼ぶ）。"""
    for pref in teams.values():
        if not isinstance(pref, dict):
            continue
        for t in pref.get("teams", []):
            jp = t["name"]
            if t.get("league") not in _league_info() or jp in hand_written or _is_second(jp):
                continue
            rec = names.get(jp)
            slug = _jp_slug(rec or {})
            if not rec or not slug:
                print(f"[要確認] 短い英語チームページ: 英語名または日本語ページが辞書にない -> {jp}（作りません）")
                continue
            SHORT_PAGES[jp] = slug
            EN_TEAM_PAGES[jp] = f"/en/teams/{slug}/"
    # 2nd/3rd は親チームの英語ページへ（親に英語ページが無ければ今まで通り日本語ページ）
    for pref in teams.values():
        if not isinstance(pref, dict):
            continue
        for t in pref.get("teams", []):
            jp = t["name"]
            if _is_second(jp) and _parent_of(jp) in EN_TEAM_PAGES:
                EN_TEAM_PAGES[jp] = EN_TEAM_PAGES[_parent_of(jp)]


def _team_keys(jp, teams_rec, slug):
    """全国大会データと突き合わせるための名前キー（teams.json の名前・aliases＋日本語ページの name/short_name/aliases）。"""
    ks = {jp} | set((teams_rec or {}).get("aliases") or [])
    p = PROFILES_DIR / f"{slug}.md"
    if p.exists():
        try:
            fm = yaml.safe_load(p.read_text(encoding="utf-8").split("---")[1]) or {}
            for k in ("name", "short_name"):
                if fm.get(k):
                    ks.add(str(fm[k]))
            ks |= {str(a) for a in (fm.get("aliases") or [])}
        except Exception:
            pass
    keys = {_nk(k) for k in ks if k}
    # 「県立徳島商業高校」⇔「徳島商業高校」のように、設置者の冠だけ違う表記も同じ学校として拾う
    return keys | {re.sub(r"^(県立|府立|都立|道立|市立|私立)", "", k) for k in keys}


def _ranges(years):
    ys, out = sorted(set(years)), []
    for y in ys:
        if out and y == out[-1][1] + 1:
            out[-1][1] = y
        else:
            out.append([y, y])
    return ", ".join(str(a) if a == b else f"{a}&ndash;{b}" for a, b in out)


def national_record(slug, keys, tourn, pfinal, lhist):
    """(year, 大会, 成績) のリストと、Premier League の在籍年、プリンス優勝年を返す。"""
    rows = []
    for tk, label in TOURN_EN.items():
        for year, res in (tourn.get(tk) or {}).items():
            if not isinstance(res, dict):
                continue
            for stage, st_en in STAGE_EN:
                v = res.get(stage)
                vs = v if isinstance(v, list) else [v] if v else []
                if any(_nk(x["name"] if isinstance(x, dict) else x) in keys for x in vs):
                    rows.append((int(year), label, st_en))
                    break          # 1大会1年につき最上位の成績だけ
    for f in (pfinal or {}).get("finals", []):
        ch = (f.get("champion") or {}).get("team")
        for side in ("east_winner", "west_winner"):
            tm = (f.get(side) or {}).get("team")
            if tm and _nk(tm) in keys:
                rows.append((int(f["year"]), "U-18 Premier League Final (national play-off)",
                             "Winners" if ch and _nk(ch) in keys else "Runners-up"))
    premier, prince_titles = [], []
    for key, lg in (lhist or {}).items():
        for era in lg.get("eras", []):
            cols = era.get("cols") or []
            for s in era.get("seasons", []):
                blocks = s.get("rows") or []
                for bi, blk in enumerate(blocks):
                    for pos, tm in enumerate(blk.get("teams", [])):
                        hit = tm.get("link") == slug or _nk(tm.get("name", "")) in keys
                        if not hit or _is_second(str(tm.get("name", ""))):
                            continue
                        if key.startswith("premier"):
                            premier.append(int(s["year"]))
                        # 優勝＝最上位の部（rows[0]）の1番目。A/Bブロック制・2020年の特別大会は
                        # 見出しが「1位」なので対象外（どちらが優勝か表から決められない）。
                        elif (pos == 0 and bi == 0 and cols and cols[0] == "優勝"
                              and (len(blocks) == 1 or "部" in str(era.get("title", "")))):
                            prince_titles.append((int(s["year"]), lg.get("label", "")))
    rows.sort(key=lambda r: (-r[0], r[1]))
    return rows, sorted(set(premier)), sorted(set(prince_titles))


def season_results_html(jp, league_jp, league_slug, teams_data, names):
    """そのチームの今季リーグ戦を新しい順に全部。英語名に引けない相手が1チームでもあれば ''。"""
    path = ROOT / "data" / "league_matches" / f"{league_slug}.json"
    if not path.exists():
        return ""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return ""
    resolve = _resolver(teams_data, league_jp)
    mine = [m for m in data.get("matches", []) if jp in (resolve(m.get("home")), resolve(m.get("away")))]
    if not mine:
        return ""
    bad = sorted({n for m in mine for n in (m["home"], m["away"]) if not resolve(n) or resolve(n) not in names})
    if bad:
        print(f"[要確認] 短い英語チームページ {jp}: 試合のチーム名を英語名に解決できないため試合一覧を出しません → " + "、".join(bad))
        return ""
    played = sorted([m for m in mine if _is_played(m)], key=lambda m: (str(m.get("date") or ""), m.get("md") or 0), reverse=True)
    upcoming = sorted([m for m in mine if not _is_played(m)], key=lambda m: (str(m.get("date") or "9999"), m.get("md") or 0))
    w = d = l = 0
    for m in played:
        mine_s, opp_s = (int(m["hs"]), int(m["as"])) if resolve(m["home"]) == jp else (int(m["as"]), int(m["hs"]))
        w += mine_s > opp_s; d += mine_s == opp_s; l += mine_s < opp_s
    out = []
    if played:
        out += [f'        <h3 class="en-rr-h">Results</h3>',
                f'        <p class="en-note" style="margin:0 0 8px;">{len(played)} played &middot; {w}W {d}D {l}L &middot; newest first</p>',
                '        <ul class="en-rr-list">',
                "\n".join("          " + _en_match_row(m, names, resolve, note="") .replace(
                    '<span class="en-rr-date">', f'<span class="en-rr-date">MD{m.get("md")} &middot; ', 1) for m in played),
                "        </ul>"]
    if upcoming:
        out += ['        <h3 class="en-rr-h">Remaining fixtures</h3>',
                '        <ul class="en-rr-list">',
                "\n".join("          " + _en_match_row(m, names, resolve, with_ko=True).replace(
                    '<span class="en-rr-date">', f'<span class="en-rr-date">MD{m.get("md")} &middot; ', 1) for m in upcoming),
                "        </ul>"]
    src = data.get("source", "")
    host = str(src).split("//")[-1].split("/")[0].removeprefix("www.") if src else ""
    if host:
        out.append(f'        <p class="en-note">Source: <a href="{esc(src)}" target="_blank" rel="nofollow noopener">{esc(host)}</a>'
                   + (" (official JFA data)" if host == "jfa.jp" else "")
                   + (f' &middot; updated {esc(str(data.get("lastUpdated"))[:10])}' if data.get("lastUpdated") else "") + "</p>")
    return "\n".join(out) + "\n"


def render_short_team_pages(out_root, teams, names, season):
    if not SHORT_PAGES:
        return
    tourn = yaml.safe_load(TOURN_YML.read_text(encoding="utf-8")) if TOURN_YML.exists() else {}
    pfinal = yaml.safe_load(PFINAL_YML.read_text(encoding="utf-8")) if PFINAL_YML.exists() else {}
    lhist = yaml.safe_load(LHIST_YML.read_text(encoding="utf-8")) if LHIST_YML.exists() else {}
    league_info = _league_info()
    live = {}
    for pref_id, pref in teams.items():
        if isinstance(pref, dict):
            for t in pref.get("teams", []):
                live[t["name"]] = {**t, "_pref": pref_id}
    done = 0
    for jp, slug in sorted(SHORT_PAGES.items(), key=lambda x: x[1]):
        rec, t = names[jp], live.get(jp) or {}
        en = rec["en"]
        lg_jp = t.get("league", "")
        if lg_jp not in league_info:
            print(f"[要確認] 短い英語チームページ {jp}: リーグ {lg_jp} が PRINCE_REGIONS にない（作りません）")
            continue
        lg_en, lg_slug, lg_link, tier = league_info[lg_jp]
        pref_en = t["_pref"].capitalize()            # 辞書 _meta.prefecture_rule と同じ
        pref_where = pref_en if t["_pref"] in ("hokkaido", "tokyo") else f"{pref_en} Prefecture"
        is_club = bool(re.search(r"U-1\d|U1\d|Youth", en)) and "School" not in en
        kind = "J.League club academy" if is_club else "High school team"
        if is_club:
            intro = (f"{esc(en)} (<span lang=\"ja\">{esc(jp)}</span>) is the under-18 academy team of a professional club "
                     f"based in {esc(pref_where)}, Japan.")
        else:
            intro = (f"{esc(en)} (<span lang=\"ja\">{esc(jp)}</span>) is a high school football team "
                     f"from {esc(pref_where)}, Japan.")
        if tier == "prince":
            intro += (f" In {season} it plays in the <a href=\"{lg_link}\">{esc(lg_en)}</a>, "
                      "one of the regional Prince Leagues that form the second tier of under-18 league football in Japan, "
                      "directly below the national <a href=\"/en/premier-league/\">Premier League</a>.")
        else:
            intro += (f" In {season} it plays in the <a href=\"{lg_link}\">{esc(lg_en)}</a>, "
                      "the top tier of under-18 league football in Japan.")
        legend = f'      <p class="en-note">{esc(pref_en)} &middot; {esc(lg_en)} &middot; {kind}</p>\n'
        body = ""
        if t.get("leagueRank"):
            r = t["leagueRank"]
            suf = "st" if r == 1 else "nd" if r == 2 else "rd" if r == 3 else "th"
            body += f"""
      <section class="lp-section">
        <h2>{season} season</h2>
        <p>Currently <strong>{r}{suf}</strong> in the <a href="{lg_link}">{esc(lg_en)}</a> with <strong>{t.get('points', 0)} points</strong>
        from {t.get('played', 0)} matches ({t.get('won', 0)}W {t.get('drawn', 0)}D {t.get('lost', 0)}L,
        {t.get('goalsFor', 0)}-{t.get('goalsAgainst', 0)}). Updated daily.</p>
{season_results_html(jp, lg_jp, lg_slug, teams, names)}      </section>"""
        keys = _team_keys(jp, t, slug)
        rows, premier, titles = national_record(slug, keys, tourn, pfinal, lhist)
        if rows or premier or titles:
            parts = []
            if premier:
                parts.append(f"<p><strong>Premier League (top tier):</strong> {_ranges(premier)}.</p>")
            if titles:
                parts.append("<p><strong>Prince League champions:</strong> " + ", ".join(str(y) for y, _ in titles) + ".</p>")
            if rows:
                tb = "".join(f"<tr><td>{y}</td><td class=\"en-name\">{esc(c)}</td><td>{esc(s)}</td></tr>" for y, c, s in rows)
                parts.append('<div class="en-scroll"><table class="en-table"><thead><tr><th>Year</th><th>Competition</th>'
                             f'<th>Result</th></tr></thead><tbody>{tb}</tbody></table></div>')
            parts.append('<p class="en-note">National tournaments are listed from 2016 (the years recorded on this site); '
                         '&ldquo;Qualified&rdquo; means the team won its prefectural qualifying tournament. '
                         'Premier League seasons are listed from the league&rsquo;s start in 2011, Prince League titles from 2003.</p>')
            body += f"""
      <section class="lp-section" id="record">
        <h2>National record</h2>
        {chr(10).join('        ' + p for p in parts).strip()}
      </section>"""
        url = f"{DOMAIN}/en/teams/{slug}/"
        jp_link = rec.get("jp_page")
        tail = ('      <section class="lp-section">\n        <h2>Notes</h2>\n'
                f'        <p>This is a short English profile built from the data on this site. The full profile in Japanese — history, playing style, notable alumni and the current squad — is here: '
                f'<a href="{esc(jp_link)}" lang="ja">{esc(jp)}</a>.</p>\n'
                f'        <p>See also: <a href="{lg_link}">all {"Prince League" if tier == "prince" else "Premier League"} standings</a> and '
                '<a href="/en/japan-youth-football-system/">how youth football works in Japan</a>.</p>\n'
                '      </section>')
        title = f"{en} — {season} season, results and national record"
        desc = (f"{en} ({pref_en}) in English: {season} {lg_en} position and every league result, updated daily, "
                "plus the team's record in Japan's national youth tournaments.")
        # パンくず：画面の表示と検索エンジン向け（JSON-LD）を同じ3段にそろえる（2026-09-30 Kei指示）
        mid_name = f"Prince Leagues {season}" if tier == "prince" else f"Premier League {season}"
        mid_path = "/en/prince-leagues/" if tier == "prince" else "/en/premier-league/"
        breadcrumb = json.dumps({"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": [
            {"@type": "ListItem", "position": 1, "name": "English Guide", "item": f"{DOMAIN}/en/"},
            {"@type": "ListItem", "position": 2, "name": mid_name, "item": f"{DOMAIN}{mid_path}"},
            {"@type": "ListItem", "position": 3, "name": en, "item": url}]}, ensure_ascii=False)
        # テンプレートは「English Guide › <span>{crumb}</span>」なので、真ん中の段をここで差し込む
        crumb = (f'<a href="{mid_path}">{esc(mid_name)}</a></span>\n'
                 f'        <span class="breadcrumb__sep">›</span>\n        <span>{esc(en)}')
        page = PAGE_RR.format(title=esc(title), desc=esc(desc), url=url, breadcrumb=breadcrumb, crumb=crumb,
                              h1=esc(en), intro="        " + intro, legend=legend, tables=body, tail=tail)
        dest = out_root / "en" / "teams" / slug / "index.html"
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(page, encoding="utf-8")
        done += 1
    print(f"OK: 短い英語チームページ {done} 枚を書きました（en/teams/<slug>/）")



# ===================== 選手権（冬）の英語ページ（2026-10-05 Cowork・参考実装v11） =====================
# - データ: 日本語の 47県 data/tournaments/senshuken-{SENSHUKEN_YEAR}/{pref}-senshuken-{SENSHUKEN_YEAR}.md（botが毎朝更新）を
#   scraper/generate_senshuken_page.py の analyze() でそのまま読む＝日本語の特設ページと判定が食い違わない。
#   英語の文章は data/en/senshuken-notes.md、歴代優勝は data/tournaments_data.yml の all_japan_highschool。
# - Kei決定（2026-10-05）: 代表校に公式の英語名が無い学校は、ページを止めずに漢字のまま出す（得点ランキングの選手名と同じ）。
#   ログに [英語名待ち] を出すので、Cowork が team_names_en.json の clubs_extra に足すと翌朝から英語になる。
# - 安全装置（ページを書き換えない）: 47県のmdが揃わない／代表が48を超える／notes が無い。
SENSHUKEN_YEAR = 2026                                   # YEARLY
SS_EN = ROOT / "data" / "en" / "senshuken-notes.md"
SS_SLUG = "all-japan-high-school-tournament"
REGIONS_EN = {"北海道": "Hokkaido", "東北": "Tohoku", "関東": "Kanto", "北信越": "Hokushinetsu", "東海": "Tokai",
              "関西": "Kansai", "中国": "Chugoku", "四国": "Shikoku", "九州": "Kyushu"}


def _strip_owner(k):
    return re.sub(r"^(県立|府立|都立|道立|市立|私立)", "", k)


def _school_index(teams, names, extra):
    """県slug -> {正規化キー: 辞書のキー}。koko の略称（「東福岡」「九州国際大付」）を英語名辞書に引く。
    同名の学校が別の県にある（海星＝長崎・三重）ので、必ず同じ県の中だけで引く。"""
    by_pref = {}
    for slug, pref in teams.items():
        if not isinstance(pref, dict):
            continue
        idx = by_pref.setdefault(slug, {})
        for t in pref.get("teams", []):
            if t["name"] not in names and t["name"] not in extra:
                continue
            for a in [t["name"]] + list(t.get("aliases") or []):
                for k in (_nk(a), _strip_owner(_nk(a))):
                    idx.setdefault(k, t["name"])
    flat = {}
    for jp in list(names) + list(extra):
        for k in (_nk(jp), _strip_owner(_nk(jp))):
            flat.setdefault(k, jp)
    return by_pref, flat


def _school_html(jp, pref_slug, names, extra, by_pref, flat, missing):
    k = _nk(jp)
    key = (by_pref.get(pref_slug, {}).get(k) or by_pref.get(pref_slug, {}).get(_strip_owner(k))
           or (jp if (jp in names or jp in extra) else None))
    h = club_html(key, names, extra) if key else None
    if h is None:
        missing.append(f"{jp}（{pref_slug}）")
        return f'<span lang="ja">{esc(jp)}</span>'
    return h


def _md_en(md, year):
    """(月, 日) -> 'Sun 8 Nov'。6〜12月は予選の年、1〜5月は翌年。"""
    from datetime import date as _d
    m, d = md
    try:
        dt = _d(year + (1 if m <= 5 else 0), m, d)
    except ValueError:
        return f"{d} {MONTHS[m - 1][:3]}"
    return f"{_WD_EN[dt.weekday()]} {dt.day} {MONTHS[m - 1][:3]}"


# ---- [2026-11-16] 英語版のトーナメント表（日本語版と同じ描画関数に「表示だけ英語」の口 loc を渡す）----
#   勝敗・名寄せは日本語の校名のまま（スコアの照合を壊さない）。英語名が無い学校は漢字のまま＋[英語名待ち]。
#   リンクは英語チームページ（EN_TEAM_PAGES）がある学校だけ。日本語ページへは飛ばさない（Kei 2026-11-16）。
BRACKET_CAPTION_EN = (
    '<p class="en-note" style="margin:0 0 8px;">On a phone, scroll the bracket sideways. '
    '<span style="color:var(--danger-color,#dc2626);font-weight:700;">Red line</span> = winners&rsquo; path; '
    '<span style="border:1.5px solid var(--danger-color,#dc2626);border-radius:3px;padding:0 5px;">red box</span> = still in. '
    'QF = quarter-finals, SF = semi-finals.</p>')


# 名前に「N部」が無いが県リーグの1部と確認できたもの（英語の組み合わせ一覧で使う）
BRACKET_LEAGUE_DIV1 = {
    "和歌山県JFA U-18サッカーリーグ",   # 初芝橋本。県リーグ1部（Kei確認 2026-11-16）
}
# 県リーグではない地区リーグの英語名（公式の英語表記なし。ヘボン式で Kei決定 2026-11-16）
BRACKET_LEAGUE_OTHER = {
    "東播・淡路リーグ1部（兵庫）": "Toban-Awaji League Division 1",   # AIE国際
}


def _short_en(en):
    """表の中だけの短い英語名（「High School」→「HS」）。"""
    return re.sub(r"\bHigh School\b", "HS", en).strip()


def _en_key(jp, pref_jp, names, extra, by_pref, flat):
    """日本語の校名（県名つき）→ 英語名辞書のキー。同じ県の中だけで引く（_school_html と同じ考え方）。"""
    import generate_interhigh_page as gi
    slug = gi.PREF_SLUG.get(pref_jp, "")
    k = _nk(jp)
    hit = by_pref.get(slug, {}).get(k) or by_pref.get(slug, {}).get(_strip_owner(k))
    if hit:
        return hit
    # 県リーグの表に無い学校（例：AIE国際＝地区リーグ）は辞書のキーそのもので引く。「高校」の有無だけ吸収（完全一致のみ）
    base = re.sub(r"(高等学校|高校)$", "", jp)
    for c in (jp, base + "高校", base + "高", base):
        if c in names or c in extra:
            return c
    return None


def _en_page_of(key, names, extra):
    """英語チームページのURL（別名 alias-of の先でも引く）。無ければ ''。jp_page は使わない。"""
    if not key:
        return ""
    page = EN_TEAM_PAGES.get(key)
    rec = names.get(key) or extra.get(key) or {}
    src = rec.get("source") or ""
    if not page and isinstance(src, str) and src.startswith("alias-of:"):
        page = EN_TEAM_PAGES.get(src[len("alias-of:"):])
    return page or ""


def _bracket_loc(reps_lines, names, extra, by_pref, flat, missing):
    import generate_interhigh_page as gi
    pref_map = gi.parse_pref_map(reps_lines)

    def key_of(jp):
        return _en_key(jp, pref_map.get(gi._norm_team(jp), ""), names, extra, by_pref, flat)

    def label(jp):
        key = key_of(jp)
        rec = (names.get(key) or extra.get(key)) if key else None
        if not rec:
            missing.append(jp)
            return gi._short_label(jp)
        return _short_en(rec["en"])

    def round_names(n):
        tail = ["QF", "SF", "Final"]
        if n <= 3:
            return tail[-n:]
        return [f"Round {i + 1}" for i in range(n - 3)] + tail

    return {"label": label, "pref": lambda p: PREFS_EN.get(p, p) if p else "",
            "link": lambda jp: _en_page_of(key_of(jp), names, extra),
            "round_names": round_names, "champion": lambda l: f"Winners: {l}",
            "aria": "Tournament bracket", "caption": BRACKET_CAPTION_EN, "pref_wrap": (" [", "]")}


def _league_en(jp, names, extra, by_pref, flat, pref_jp):
    """（県・リーグ）の英語のリーグ名と英語順位表へのリンク。分からなければ ('', '')。
    日本語版の一覧と同じ表（SCHOOL_LEAGUE_MAP）・同じ別名の引き方（佐野日本大学高校→佐野日大高校）。"""
    import generate_interhigh_page as gi
    cands = [jp, jp + "高校"] + [k for k, v in gi.TEAM_MAP.items() if v == gi.TEAM_MAP.get(jp) and k != jp]
    short = ""
    for c in cands:
        meta = gi.SCHOOL_LEAGUE_MAP.get(gi._norm_team(c))
        if meta:
            short = meta[1]
            break
    if not short:
        return "", ""
    m = re.fullmatch(r"プレミア(EAST|WEST)", short)
    if m:
        return f"Premier League {m.group(1)}", f"/en/premier-league/#{m.group(1).lower()}"
    if short.startswith("プリンス"):
        info = _league_info().get("プリンスリーグ" + short[len("プリンス"):])
        return (info[0], info[2]) if info else ("", "")
    # 県リーグは日本語の短縮（読めないと「県1部」にする）ではなく、元のリーグ名から英語にする。
    #   元の名前に「◯◯県N部」が無いもの（和歌山県JFA U-18サッカーリーグ、東播・淡路リーグ1部 など）は空ける（推測しない）
    raw = ""
    tid = gi.TEAM_MAP.get(jp)
    prof = PROFILES_DIR / f"{tid}.md" if tid else None
    if prof and prof.exists():
        try:
            raw = str((yaml.safe_load(prof.read_text(encoding="utf-8").split("---")[1]) or {}).get("league") or "")
        except Exception:  # noqa: BLE001
            raw = ""
    if raw in BRACKET_LEAGUE_OTHER:
        return BRACKET_LEAGUE_OTHER[raw], ""
    if raw in PREF_LEAGUE_EN or raw in BRACKET_LEAGUE_DIV1:
        return "Prefectural League Division 1", ""
    m = re.search(r"[都道府県](\d)部", raw)
    if m:
        return f"Prefectural League Division {m.group(1)}", ""
    return "", ""


def _first_round_en(rows, reps_lines, opening, names, extra, by_pref, flat, missing):
    """選手権の「1回戦の組み合わせ」英語版（日本語版と同じ16カード・同じ順）＋シード16校。"""
    import generate_interhigh_page as gi
    pref_map = gi.parse_pref_map(reps_lines)
    li = 'style="padding:9px 4px;border-bottom:1px solid var(--border-color,#e5e7eb);"'

    def school(jp):
        pref_jp = pref_map.get(gi._norm_team(jp), "")
        key = _en_key(jp, pref_jp, names, extra, by_pref, flat)
        rec = (names.get(key) or extra.get(key)) if key else None
        if rec:
            nm = esc(rec["en"])
        else:
            missing.append(jp)
            nm = f'<span lang="ja">{esc(jp)}</span>'
        page = _en_page_of(key, names, extra)
        h = f'<a href="{esc(page)}">{nm}</a>' if page else nm
        lg, lg_url = _league_en(jp, names, extra, by_pref, flat, pref_jp)
        bits = [esc(PREFS_EN.get(pref_jp, pref_jp))] if pref_jp else []
        if lg:
            bits.append(f'<a href="{esc(lg_url)}">{esc(lg)}</a>' if lg_url else esc(lg))
        note = (' <span class="en-note" style="font-size:0.85em;">(' + " &middot; ".join(bits) + ")</span>") if bits else ""
        return h + note

    tag = ('<span style="display:inline-block;margin-left:6px;padding:1px 8px;border-radius:10px;font-size:0.78em;'
           'font-weight:600;color:#fff;background:var(--accent-color,#2563eb);">Opening match (28 Dec, National Stadium)</span>')
    out, seeds = ['        <h3>Round 1 (29 December)</h3>'], []
    for bi, blk in enumerate("ABCD"):
        items = []
        for ln in rows[bi * 8:(bi + 1) * 8]:
            sides = [s.strip() for s in re.split(r"\s+vs\s+", ln.strip()[2:].strip())]
            if len(sides) == 2:
                mark = tag if set(sides) == opening else ""
                items.append(f'<li {li}>{school(sides[0])} <span style="color:#888;">vs</span> {school(sides[1])}{mark}</li>')
            else:
                seeds.append((blk, sides[0]))
        out.append(f'        <h4 style="margin:16px 0 2px;">Block {blk}</h4><ul style="list-style:none;padding:0;margin:0;">{"".join(items)}</ul>')
    out.append('        <h3>Seeded into round 2 (16 schools)</h3><ul style="list-style:none;padding:0;margin:0;">'
               + "".join(f'<li {li}><span style="color:#888;font-size:0.85em;">{b}</span> {school(n)}</li>' for b, n in seeds)
               + "</ul>")
    return "\n".join(out)


def render_senshuken(out_root, teams, names, extra, season):
    import generate_senshuken_page as gs
    from jst import today
    if not SS_EN.exists():
        print("[要確認] 選手権英語ページ: data/en/senshuken-notes.md が無い（ページは書き換えません）")
        return
    gs.TDIR = ROOT / "data" / "tournaments"
    en_src = SS_EN.read_text(encoding="utf-8")
    fm = yaml.safe_load(en_src.split("---")[1]) or {}
    by_pref, flat = _school_index(teams, names, extra)
    missing = []

    infos = {}
    for _, prefs in gs.REGIONS:
        for slug, _jp in prefs:
            path = (ROOT / "data" / "tournaments" / f"senshuken-{SENSHUKEN_YEAR}"  # [2026-10-10] 大会フォルダへ移動
                    / f"{slug}-senshuken-{SENSHUKEN_YEAR}.md")
            if not path.exists():
                print(f"[要確認] 選手権英語ページ: {path.name} が無い（ページは書き換えません）")
                return
            info = gs.analyze(slug)
            info["tokyo"] = slug == "tokyo"
            infos[slug] = info

    rows, n_reps, n_started, rep_names = [], 0, 0, []
    for region, prefs in gs.REGIONS:
        first = True
        for slug, jp_pref in prefs:
            info = infos[slug]
            pref_en = PREFS_EN[jp_pref]
            if info["n_played"] > 0:
                n_started += 1
            decided = [(lb, w) for lb, w in info["reps"] if w and w != "確認中"]
            n_reps += len(decided)
            need = 2 if info["tokyo"] else 1
            if len(decided) >= need:
                status, cls = "Qualified", "ss-done"
            elif info["n_played"] > 0:
                status, cls = f'{info["n_played"]} matches played', "ss-live"
            elif info["first_date"]:
                fd = _md_en(info["first_date"], SENSHUKEN_YEAR).split(" ", 1)[1]   # 曜日は省く（列を狭く）
                td = today()
                started = gs.season_key(info["first_date"]) <= gs.season_key((td.month, td.day))
                status, cls = (f"Started {fd}" if started else f"Starts {fd}"), "ss-pre"
            else:
                status, cls = "Not started", "ss-pre"
            if info["reps"]:
                parts = []
                for lb, w in info["reps"]:
                    if not w:
                        continue
                    blk = re.sub(r"[^A-Za-zＡ-Ｚ]", "", lb or "")       # 東京「Aブロック」→「A」
                    lab = f"Block {blk}: " if blk else ""
                    if w == "確認中":
                        parts.append(lab + "to be confirmed")
                    else:
                        h = _school_html(w, slug, names, extra, by_pref, flat, missing)
                        parts.append(lab + h)
                        rep_names.append(re.sub(r"<[^>]+>", "", h))
                rep = " / ".join(parts)
            elif info["final_dates"]:
                rep = '<span class="en-note">Final: ' + ", ".join(_md_en(d, SENSHUKEN_YEAR) for d in info["final_dates"]) + "</span>"
            else:
                rep = '<span class="en-note">Final date TBC</span>'
            if first:   # スマホで代表校の列が画面外に出ないよう、地域は列ではなく見出し行にする
                rows.append(f'            <tr class="ss-regrow"><th colspan="3">{REGIONS_EN[region]}</th></tr>')
            first = False
            rows.append(f'            <tr><td><a href="/prefectures/{slug}/">{pref_en}</a></td>'
                        f'<td class="ss-st"><span class="ss-badge {cls}">{status}</span></td><td class="en-name">{rep}</td></tr>')
    if n_reps > gs.TOTAL_REPS:
        print(f"[要確認] 選手権英語ページ: 代表が{n_reps}校と48を超えた（ページは書き換えません）")
        return

    # 歴代（直近10大会）
    hist = (yaml.safe_load(TOURN_YML.read_text(encoding="utf-8")) or {}).get("all_japan_highschool") or {}
    hrows = []
    for y in sorted((int(k) for k in hist), reverse=True)[:10]:
        r = hist.get(y) or hist.get(str(y)) or {}
        win, ru = r.get("優勝"), r.get("準優勝")
        if not win:
            continue
        w_h = _school_html(win, "", names, extra, {}, flat, missing)
        r_h = _school_html(ru, "", names, extra, {}, flat, missing) if ru else ""
        hrows.append(f'            <tr><td>{_ordinal(y - 1921)}</td><td>{y}&ndash;{str(y + 1)[2:]}</td>'
                     f'<td class="en-name">{w_h}</td><td class="en-name">{r_h}</td></tr>')

    for m in sorted(set(missing)):
        print(f"[英語名待ち] 選手権英語ページ: 英語名が辞書に無いので漢字のまま表示 → {m}")

    t = today()
    stamp = f"As of {t.day} {MONTHS[t.month - 1]} {t.year}"
    if n_reps == 0:
        status_txt = (f"{stamp}, results are in from {n_started} of the 47 prefectures and none of the 48 places "
                      "has been decided yet.")
    else:
        shown = ", ".join(rep_names[:4]) + (" and others" if len(rep_names) > 4 else "")
        status_txt = f"{stamp}, {n_reps} of the 48 places have been decided ({esc(shown)})."
    intro_static = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", md_to_html(_section(en_src, "intro")))).strip()
    intro = f"        {intro_static} <strong>{status_txt}</strong>"

    season_en = fm.get("season_en", f"{SENSHUKEN_YEAR}–{str(SENSHUKEN_YEAR + 1)[2:]}")
    edition = int(fm.get("edition", SENSHUKEN_YEAR - 1921))
    facts = (f'      <p class="en-note">{esc(fm.get("period_en", ""))} &middot; {esc(fm.get("venue_en", ""))} &middot; '
             '48 schools, knockout</p>\n')
    sec = lambda sid, h, body: (f'\n      <section class="lp-section" id="{sid}">\n        <h2>{h}</h2>\n'
                                f'        {body}\n      </section>')
    table_html = ("\n".join([
        '        <div class="en-scroll">',
        '        <table class="en-table ss-table">',
        '          <thead><tr><th>Prefecture</th><th>Status</th><th class="en-name">Qualified school / final</th></tr></thead>',
        '          <tbody>'] + rows + ['          </tbody>', '        </table>', '        </div>']))
    hist_html = "\n".join([
        '        <div class="en-scroll">',
        '        <table class="en-table">',
        '          <thead><tr><th>Edition</th><th>Season</th><th class="en-name">Winners</th><th class="en-name">Runners-up</th></tr></thead>',
        '          <tbody>'] + hrows + ['          </tbody>', '        </table>', '        </div>',
        f'        <p class="en-note">Every winner since 2008–09, in Japanese: <a href="{esc(fm.get("jp_history", "/tournaments/senshuken-history/"))}" lang="ja">選手権 歴代優勝校一覧</a>.</p>'])
    style = """
      <style>
        .ss-table tr.ss-regrow th { padding-top:18px; font-size:0.95rem; opacity:1; }
        .ss-table th { white-space:normal; }       /* 見出しは折り返す（「Qualified school / final」が1行で186pxになりスマホで表が9pxはみ出した） */
        .ss-table td.en-name { min-width:150px; }
        .ss-table td.ss-st { white-space:normal; width:8.5em; }
        .ss-badge { display:inline-block; font-size:0.8em; padding:2px 9px; border-radius:8px; line-height:1.45; color:#fff; }
        .ss-done { background:#16a34a; } .ss-live { background:#b45309; } .ss-pre { background:#64748b; }
      </style>"""
    # [2026-11-16] 組み合わせ決定後（日本語版と同じ判定 gs.drawn_bracket()）だけ、トーナメント表と1回戦の一覧を出す。
    #   失敗してもページ全体は止めない（表だけ出さない）。
    bracket_sec = ""
    try:
        drawn = gs.drawn_bracket()
        if drawn:
            import generate_interhigh_page as gi
            b_sections, b_rows = drawn
            b_reps = b_sections.get("各県代表", [])
            b_missing = []
            svg = gi.render_bracket_svg(b_sections, b_reps,
                                        loc=_bracket_loc(b_reps, names, extra, by_pref, flat, b_missing))
            lst = _first_round_en(b_rows, b_reps, gs._opening_pair(), names, extra, by_pref, flat, b_missing)
            if svg:
                bracket_sec = sec("bracket", "The draw: bracket and round 1",
                                  '<p>The draw was made on 16 November 2026. 16 matches in round 1, '
                                  'with 16 schools seeded into round 2.</p>\n        ' + svg + "\n" + lst)
            for m in sorted(set(b_missing)):
                print(f"[英語名待ち] 選手権英語ページのトーナメント表: 英語名が辞書に無いので漢字のまま → {m}")
    except Exception as e:  # noqa: BLE001
        print(f"[要確認] 選手権英語ページ: トーナメント表の生成で例外 {type(e).__name__}: {e}（表だけ出さない）")
        bracket_sec = ""
    tables = (style
              + sec("about", "What the tournament is", md_to_html(_section(en_src, "about")))
              + sec("format", f"The {season_en} tournament", md_to_html(_section(en_src, "format")))
              + bracket_sec
              + sec("storylines", "Storylines", md_to_html(_section(en_src, "storylines")))
              + sec("qualifying", "Qualifying in all 47 prefectures", md_to_html(_section(en_src, "qualifying")) + "\n" + table_html)
              + sec("winners", "Recent winners", hist_html))
    tail = ('      <section class="lp-section">\n        <h2>Notes</h2>\n'
            '        <p>Status and qualified schools are read every morning from the prefectural brackets on our Japanese pages. '
            'School names appear in Japanese until we have confirmed the school&rsquo;s own English spelling.</p>\n'
            f'        <p>The same page in Japanese, with every prefectural bracket: <a href="{esc(fm.get("jp_page", ""))}" lang="ja">選手権{SENSHUKEN_YEAR}（第{edition}回）</a>.</p>\n'
            '        <p>See also: <a href="/en/inter-high/">Inter-High 2026</a> (the summer tournament), '
            '<a href="/en/japan-youth-football-system/">how youth football works in Japan</a> and '
            '<a href="/en/premier-league/">Premier League standings</a>.</p>\n      </section>')
    url = f"{DOMAIN}/en/{SS_SLUG}/"
    title = f"All Japan High School Soccer Tournament {season_en}: Qualifiers & Results"
    desc = (f"The {_ordinal(edition)} All Japan High School Soccer Tournament ({season_en}) in English: dates and format, "
            "the qualifying status of all 47 prefectures updated daily, the 48 qualified schools and recent winners.")
    crumb = f"High School Tournament {season_en}"
    breadcrumb = json.dumps({"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": [
        {"@type": "ListItem", "position": 1, "name": "English Guide", "item": f"{DOMAIN}/en/"},
        {"@type": "ListItem", "position": 2, "name": crumb, "item": url}]}, ensure_ascii=False)
    page = PAGE.format(title=esc(title), desc=esc(desc), url=url, breadcrumb=breadcrumb, crumb=crumb,
                       h1=f"All Japan High School Soccer Tournament {season_en}", intro=intro, legend=facts,
                       tables=tables, tail=tail)
    dest = out_root / "en" / SS_SLUG / "index.html"
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(page, encoding="utf-8")
    print(f"OK: {dest} を書きました（結果あり{n_started}都道府県・代表{n_reps}/48・英語名待ち{len(set(missing))}校）")


# ============================================================================
# [2026-10-09] 大学サッカーの英語ページ（Kei依頼）
#   /en/university/                    … 仕組みの解説＋全国大会＋9地域の1部リーグ順位表（data/university/leagues-2026.json）
#   /en/university/pro-signings-2027/  … 大学からのJ内定選手（data/university/pro-signings-2027.json）
#   文章は data/en/university-notes.md。大学・クラブの英語名は team_names_en.json の clubs_extra、選手名は player_names_en.json。
#   安全装置：
#     - 順位表は「リーグごと」に検算（勝点=勝×3+分・試合数=勝+分+敗・得失点差=得点-失点）と英語名の有無を見る。
#       合わないリーグだけ出さずに [要確認]（プリンスと同じ考え方）。1部が1つも出せなければハブは書き換えない。
#     - 内定ページは「大学」「内定先クラブ」の英語名が1つでも無ければ書き換えない（[要確認]）。
#       選手名が辞書に無ければ日本語のまま（既存ルール）。U-18の出身チームが辞書に無ければ漢字のまま出して
#       [英語名待ち] をログに出す（選手権ページと同じ扱い＝ページは止めない）。
# ============================================================================
UNIV_LEAGUES = ROOT / "data" / "university" / "leagues-2026.json"      # YEARLY: 年度が変わったらファイル名
UNIV_SIGN = ROOT / "data" / "university" / "pro-signings-2027.json"    # YEARLY
UNIV_EN = ROOT / "data" / "en" / "university-notes.md"
UNIV_REGION_EN = {"hokkaido": "Hokkaido", "tohoku": "Tohoku", "kanto": "Kanto", "hokushinetsu": "Hokushinetsu",
                  "tokai": "Tokai", "kansai": "Kansai", "chugoku": "Chugoku", "shikoku": "Shikoku", "kyushu": "Kyushu"}
UNIV_LEAGUE_EN = {  # pro-signings-2027.json の league 欄 → 英語
    "関東1部": "Kanto Division 1", "関東2部": "Kanto Division 2", "関東3部": "Kanto Division 3",
    "神奈川県": "Kanagawa Prefectural League", "北信越": "Hokushinetsu", "東海": "Tokai", "関西": "Kansai",
    "中国": "Chugoku", "九州": "Kyushu", "北海道": "Hokkaido", "東北": "Tohoku", "四国": "Shikoku"}
UNIV_STYLE = """
    .uv-route {{ font-size:0.82rem; opacity:0.75; }}
    .uv-home {{ font-size:0.78rem; white-space:nowrap; }}
    .uv-stats {{ display:flex; flex-wrap:wrap; gap:8px 18px; margin:6px 0 4px; font-size:0.92rem; }}
    .uv-src {{ font-size:0.78rem; opacity:0.72; margin:6px 0 0; }}"""
PAGE_UV = None   # main() の前に PAGE から作る（下の _page_uv）


def _page_uv():
    global PAGE_UV
    if PAGE_UV is None:
        # PAGE は "{rr_style}" を空にした後の文字列なので、<style> の最後に足す
        PAGE_UV = PAGE.replace("{{ display:inline-block; width:12px; height:12px; margin-right:6px; vertical-align:-1px; }}",
                               "{{ display:inline-block; width:12px; height:12px; margin-right:6px; vertical-align:-1px; }}" + UNIV_STYLE, 1)
    return PAGE_UV


def _univ_md():
    raw = UNIV_EN.read_text(encoding="utf-8")
    parts = raw.split("---", 2)
    return yaml.safe_load(parts[1]), parts[2]


def _plain_en(jp, names, extra):
    """英語名（リンクなしの文字列）。無ければ None。"""
    rec = names.get(jp) or extra.get(jp)
    return rec["en"] if rec else None


def _asof_en(s):
    """'10月3日現在（公式記録）' → 'as of 3 October'。'前期終了…' → 'end of the first half'。読めなければ空。"""
    m = re.search(r"(\d{1,2})月(\d{1,2})日", s or "")
    if m:
        return f"as of {int(m.group(2))} {MONTHS[int(m.group(1)) - 1]}"
    if "最終結果" in (s or ""):
        return "final standings"
    if "前期終了" in (s or ""):
        return "end of the first half of the season"
    return ""


def _univ_ok(lg):
    """検算：試合数=勝+分+敗・勝点=勝×3+分・得失点差=得点-失点・順位が1から並ぶ。"""
    errs = []
    for t in lg["teams"]:
        if t["g"] != t["w"] + t["d"] + t["l"]:
            errs.append(f"{t['name']} 試合数")
        if t["p"] != t["w"] * 3 + t["d"]:
            errs.append(f"{t['name']} 勝点")
        if t["gd"] != t["gf"] - t["ga"]:
            errs.append(f"{t['name']} 得失点差")
    ranks = [t["rank"] for t in lg["teams"]]
    if ranks != sorted(ranks) or ranks[0] != 1:
        errs.append("順位の並び")
    if sum(t["gf"] for t in lg["teams"]) != sum(t["ga"] for t in lg["teams"]):
        errs.append("得点合計≠失点合計")
    return errs


def _univ_table(lg, names, extra):
    rows = []
    for t in lg["teams"]:
        en = _plain_en(t["name"], names, extra)
        if en is None:
            return None, t["name"]
        rows.append(f'<tr><td class="en-c">{t["rank"]}</td><td class="en-name">{esc(en)}</td>'
                    f'<td class="en-c">{t["g"]}</td><td class="en-c">{t["w"]}</td><td class="en-c">{t["d"]}</td><td class="en-c">{t["l"]}</td>'
                    f'<td class="en-c">{t["gf"]}</td><td class="en-c">{t["ga"]}</td><td class="en-c">{t["gd"]:+d}</td>'
                    f'<td class="en-c"><strong>{t["p"]}</strong></td></tr>')
    return rows, None


def render_university(out_root, names, extra, players, season):
    if not (UNIV_EN.exists() and UNIV_LEAGUES.exists() and UNIV_SIGN.exists()):
        print("[要確認] 大学の英語ページ: data/en/university-notes.md か大学データが無いので作りません")
        return
    fm, md = _univ_md()
    data = json.loads(UNIV_LEAGUES.read_text(encoding="utf-8"))
    sign = json.loads(UNIV_SIGN.read_text(encoding="utf-8"))

    # ---- 1部リーグの順位表（9地域） ----
    blocks, shown, skipped = [], 0, []
    for lg in data["leagues"]:
        if not lg["id"].endswith("-1"):
            continue
        region = UNIV_REGION_EN.get(lg["id"].rsplit("-", 1)[0], lg["region"])
        errs = _univ_ok(lg)
        rows, missing = _univ_table(lg, names, extra) if not errs else (None, None)
        if errs or rows is None:
            why = "検算NG " + "・".join(errs) if errs else f"英語名が未登録 → {missing}"
            print(f"[要確認] 大学ハブ（英語）: {lg['name']} を出しません（{why}）")
            skipped.append(region)
            continue
        shown += 1
        asof = _asof_en(lg.get("asof"))
        computed = ("<br>Positions calculated by u18-soccer.com from the federation&rsquo;s match results "
                    "(points, then goal difference, then goals scored; the federation&rsquo;s own tie-breakers may differ)."
                    if lg["id"].startswith("kansai") else "")
        blocks.append(f"""
        <h3 id="{esc(lg['id'])}" style="margin:22px 0 8px;">{esc(region)} &mdash; Division 1 <span class="en-note">({len(rows)} teams{', ' + esc(asof) if asof else ''})</span></h3>
        <div class="en-scroll">
        <table class="en-table">
          <thead><tr><th class="en-c">Pos</th><th class="en-name">University</th><th class="en-c">P</th><th class="en-c">W</th><th class="en-c">D</th><th class="en-c">L</th><th class="en-c">GF</th><th class="en-c">GA</th><th class="en-c">GD</th><th class="en-c">Pts</th></tr></thead>
          <tbody>
{chr(10).join("            " + r for r in rows)}
          </tbody>
        </table>
        </div>
        <p class="uv-src">Source: <a href="{esc(lg['sourceUrl'])}" target="_blank" rel="noopener">{esc(region)} regional university football federation</a> (Japanese).{computed}</p>""")
    if shown == 0:
        print("[要確認] 大学ハブ（英語）: 1部の順位表が1つも出せないので書き換えません")
        return

    # ---- W杯の7人 ----
    wc_rows = []
    for pj, school, univ in fm.get("wc_players") or []:
        nm, _ = player_html(pj, players)
        sc = club_html(school, names, extra) or f'<span lang="ja">{esc(school)}</span>'
        un = _plain_en(univ, names, extra)
        if un is None:
            print(f"[要確認] 大学ハブ（英語）: W杯の表の大学名が未登録 → {univ}（表を出しません）")
            wc_rows = []
            break
        wc_rows.append(f'<tr><td class="en-name">{nm}</td><td>{sc}</td><td>{esc(un)}</td></tr>')
    wc_table = ("""
        <div class="en-scroll">
        <table class="en-table">
          <thead><tr><th class="en-name">Player</th><th>High school</th><th>University</th></tr></thead>
          <tbody>
""" + "\n".join("            " + r for r in wc_rows) + """
          </tbody>
        </table>
        </div>""") if wc_rows else ""

    pw = _section(md, "pathway").strip().split("\n", 1)   # 1段落目（W杯の7人の話）の直後に表を置く
    pw_first, pw_rest = pw[0], (pw[1] if len(pw) > 1 else "")
    n_sign = len(sign["players"])
    # [2026-11-14] 加入年ごとのページ（日本語版と同じ。data/university/pro-signings-{年}.json があれば全部作る）
    later = _univ_sign_years(exclude=fm.get("signings_year"))
    later_txt = "".join(
        f' Players who have already agreed to join in {y}: <a href="/en/university/pro-signings-{y}/">{y} J.League signings from university '
        f'({len(json.loads(_univ_sign_path(y).read_text(encoding="utf-8"))["players"])} players)</a>.' for y in later)
    url = f"{DOMAIN}/en/university/"
    title = f"Japanese University Football {season}: Leagues, Tables and the Road to the J.League"
    desc = (f"Japanese university football in English: how the nine regional leagues and two national competitions work, "
            f"the current Division 1 tables in all nine regions, and the {fm.get('signings_year')} J.League signings from university.")
    intro = "        " + esc(_section(md, "intro").strip())
    sections = f"""
      <section class="lp-section" id="structure">
        <h2>How university football is organised</h2>
        {md_to_html(_section(md, "structure"))}
      </section>

      <section class="lp-section" id="pathway">
        <h2>The road to the professional game</h2>
        {md_to_html(pw_first)}{wc_table}
        {md_to_html(pw_rest)}
        <p>We list every university player who has agreed to join a J.League club for {esc(fm.get('signings_year'))}, with the academy or high school each one came from: <a href="/en/university/pro-signings-{esc(fm.get('signings_year'))}/">{esc(fm.get('signings_year'))} J.League signings from university ({n_sign} players)</a>.{later_txt}</p>
      </section>

      <section class="lp-section" id="competitions">
        <h2>National competitions</h2>
        <h3 style="margin:14px 0 6px;">Prime Minister Cup {esc(season)}</h3>
        <p>{esc(fm.get('pmc_summary'))}</p>
        <h3 style="margin:14px 0 6px;">All Japan University Football Championship ({esc(fm.get('incolle_edition'))})</h3>
        <p>The winter championship runs from {esc(fm.get('incolle_dates'))}. {esc(fm.get('incolle_last'))}</p>
        <p class="en-note">Full brackets, results and past winners are on our Japanese pages: <a href="/tournaments/prime-minister-cup-{esc(season)}/" lang="ja">総理大臣杯{esc(season)}</a> ・ <a href="/tournaments/incolle-{esc(season)}/" lang="ja">インカレ</a>.</p>
      </section>

      <section class="lp-section" id="standings">
        <h2>Division 1 tables in all nine regions</h2>
        <p>The top division of each regional league. Every table is checked before it is published (points = 3 &times; wins + draws, games = wins + draws + losses, goal difference = goals for &minus; goals against); a table that does not add up is left out rather than shown wrongly. Updated on Mondays and Thursdays. Lower divisions (Kanto and Kansai have three each) are on the <a href="/university/" lang="ja">Japanese page</a>.</p>{''.join(blocks)}
      </section>"""
    tail = ('''      <section class="lp-section">
        <h2>Notes</h2>
        <p>University names follow each university&rsquo;s own English usage (for example St. Andrew&rsquo;s University for 桃山学院大学, and the National Institute of Fitness and Sports in Kanoya for 鹿屋体育大学). Player names are shown in English only where the JFA, the J.League or the club has published an official spelling.</p>
        <p>See also: <a href="/en/japan-youth-football-system/">how youth football works in Japan</a> ・ <a href="/en/pro-signings/">players turning professional from high schools and academies</a>.</p>
      </section>''')
    breadcrumb = json.dumps({"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": [
        {"@type": "ListItem", "position": 1, "name": "English Guide", "item": f"{DOMAIN}/en/"},
        {"@type": "ListItem", "position": 2, "name": "University football", "item": url}]}, ensure_ascii=False)
    page = _page_uv().format(title=esc(title), desc=esc(desc), url=url, breadcrumb=breadcrumb, crumb="University football",
                             h1=f"Japanese University Football {esc(season)}", intro=intro, legend="", tables=sections, tail=tail)
    dest = out_root / "en" / "university" / "index.html"
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(page, encoding="utf-8")
    print(f"OK: {dest} を書きました（1部 {shown}/9地域" + (f"／スキップ {', '.join(skipped)}" if skipped else "") + "）")

    render_university_signings(out_root, names, extra, players, fm, sign)
    for y in later:
        render_university_signings(out_root, names, extra, players, fm,
                                   json.loads(_univ_sign_path(y).read_text(encoding="utf-8")), year=y)


def _univ_sign_path(year):
    return ROOT / "data" / "university" / f"pro-signings-{year}.json"


def _univ_sign_years(exclude=None):
    """data/university/pro-signings-{年}.json がある加入年（exclude の年を除く・昇順）"""
    ys = sorted(int(m.group(1)) for f in (ROOT / "data" / "university").glob("pro-signings-*.json")
                if (m := re.fullmatch(r"pro-signings-(\d{4})\.json", f.name)))
    return [y for y in ys if str(y) != str(exclude)]


def _u18_index(names, extra):
    """出身チーム名（日本語）→ 英語名辞書のキー。teams.json の aliases も見る。2つの名前に当たる略称は使わない（同名校）。"""
    teams = json.loads(TEAMS.read_text(encoding="utf-8"))
    idx, clash = {}, set()

    def en_of(k):
        return (names.get(k) or extra.get(k) or {}).get("en")

    def put(k, v):
        if k in idx and en_of(idx[k]) != en_of(v):   # 同じ略称が「英語名の違う」2校に当たるときだけ使わない
            clash.add(k)
        idx.setdefault(k, v)
    for pref in teams.values():
        if not isinstance(pref, dict):
            continue
        for t in pref.get("teams", []):
            if t["name"] not in names and t["name"] not in extra:
                continue
            for a in [t["name"]] + list(t.get("aliases") or []):
                put(_nk(a), t["name"])
    for jp in list(names) + list(extra):
        put(_nk(jp), jp)
    for k in clash:
        idx.pop(k, None)
    return idx


def _join_en(note, year):
    """note（日本語）から加入時期を英語に。書いていなければ '{year}'（＝一覧の前提の年）。"""
    note = note or ""
    m = re.search(r"(\d{4})年(\d{1,2})月(?:\d{1,2}日)?に前倒し加入", note)
    if m:
        return f"Joined early ({MONTHS[int(m.group(2)) - 1]} {m.group(1)})"
    m = re.search(r"(\d{4})年(\d{1,2})月に完全移籍", note)
    if m:
        return f"Transferred ({MONTHS[int(m.group(2)) - 1]} {m.group(1)})"
    m = re.search(r"(\d{4})/(\d{2})シーズン", note)
    if m:
        return f"{m.group(1)}/{m.group(2)} season"
    m = re.search(r"(\d{4})年(\d{1,2})月加入", note)
    if m:
        return f"{MONTHS[int(m.group(2)) - 1]} {m.group(1)}"
    m = re.search(r"(\d{4})年加入", note)
    if m:
        return m.group(1)
    if "未発表" in note:
        return "Not announced"
    return str(year)


def render_university_signings(out_root, names, extra, players, fm, sign, year=None):
    import generate_university_signings as gus
    year = year or fm.get("signings_year")
    others = _univ_sign_years(exclude=year)
    others_html = "".join(f' ・ <a href="/en/university/pro-signings-{y}/">{y} signings</a>' for y in others)
    ps = sign["players"]
    u18idx = _u18_index(names, extra)
    missing, jp_only = [], 0
    by_league = {}
    for p in ps:
        by_league.setdefault(p["league"], []).append(p)
    order = [lg for lg in gus.LEAGUE_ORDER if lg in by_league] + [lg for lg in by_league if lg not in gus.LEAGUE_ORDER]
    blocks = []
    for lg in order:
        lg_en = UNIV_LEAGUE_EN.get(lg)
        if lg_en is None:
            print(f"[要確認] 大学内定（英語）: リーグ名の英語が未登録 → {lg}（ページは書き換えません）")
            return
        rows = []
        for p in by_league[lg]:
            un = _plain_en(p["univ"], names, extra)
            cl = club_html(p["club"], names, extra)
            if un is None or cl is None:
                print(f"[要確認] 大学内定（英語）: 英語名が未登録 → {p['univ'] if un is None else p['club']}（ページは書き換えません）")
                return
            nm = players.get(p["name"]) or players.get(p["name"].replace(" ", ""))
            if nm:
                name_html = esc(nm["en"])
            else:
                name_html, jp_only = f'<span lang="ja">{esc(p["name"])}</span>', jp_only + 1
            key = p["u18"] if (p["u18"] in names or p["u18"] in extra) else u18idx.get(_nk(p["u18"]))
            u18 = club_html(key, names, extra) if key else None
            if u18 is None:
                missing.append(p["u18"])
                u18 = f'<span lang="ja">{esc(p["u18"])}</span>'
            route = "Club academy" if gus.is_youth(p["u18"]) else "High school"
            home = ' <span class="uv-home">&#127968; back to his academy club</span>' if p.get("homecoming") else ""
            rows.append(f'<tr><td class="en-name">{name_html}</td><td class="en-c">{esc(p["pos"])}</td><td>{esc(un)}</td>'
                        f'<td>{cl}{home}</td><td>{esc(_join_en(p.get("note"), year))}</td>'
                        f'<td>{u18}<br><span class="uv-route">{route}</span></td></tr>')
        blocks.append(f"""
      <section class="lp-section" id="{esc(re.sub(r'[^a-z0-9]+', '-', lg_en.lower()).strip('-'))}">
        <h2>{esc(lg_en)} <span class="en-note">({len(rows)})</span></h2>
        <div class="en-scroll">
        <table class="en-table">
          <thead><tr><th class="en-name">Player</th><th class="en-c">Pos</th><th>University</th><th>Joining</th><th>When</th><th>U-18 team</th></tr></thead>
          <tbody>
{chr(10).join("            " + r for r in rows)}
          </tbody>
        </table>
        </div>
      </section>""")
    youth = sum(1 for p in ps if gus.is_youth(p["u18"]))
    home = sum(1 for p in ps if p.get("homecoming"))
    upd = sign.get("updated", "")
    m = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})", upd)
    upd_en = f"{int(m.group(3))} {MONTHS[int(m.group(2)) - 1]} {m.group(1)}" if m else upd
    url = f"{DOMAIN}/en/university/pro-signings-{year}/"
    title = f"{year} J.League Signings from Japanese Universities"
    desc = (f"Every Japanese university player who has agreed to join a J.League club for {year}, in English, with university, "
            "joining club and the high school or academy each player came from. Checked against the clubs' own announcements.")
    intro = (f"        University players in Japan usually agree their first professional contract a year or more before they graduate. "
             f"This list covers the players joining J.League clubs for {esc(year)}, grouped by the league their university plays in, "
             "with the U-18 team each one came from. Every entry has been checked against the joining club&rsquo;s own announcement.")
    legend = (f'      <div class="uv-stats"><span><strong>{len(ps)}</strong> players (as of {esc(upd_en)})</span>'
              f'<span>From high school clubs: <strong>{len(ps) - youth}</strong></span>'
              f'<span>From club academies: <strong>{youth}</strong></span>'
              f'<span>Returning to their academy club: <strong>{home}</strong></span></div>\n')
    tail = ('''      <section class="lp-section">
        <h2>Notes</h2>
        <p>&ldquo;When&rdquo; is January of the year shown unless stated. Most players join in January '''
            f'{esc(year)} for the {int(year) - 1}/{str(year)[2:]} season' ''', which runs on an autumn-to-spring calendar.</p>
        <p>Where the JFA, the J.League or the club has not published an official English spelling, the player&rsquo;s name is shown in Japanese. U-18 teams without an established English name are also shown in Japanese.</p>
        <p>See also: <a href="/en/university/">Japanese university football: leagues and tables</a> ・ <a href="/en/pro-signings/">players turning professional straight from high schools and academies</a>''' f'{others_html}' ''' ・ <a href="/university/pro-signings-''' f'{esc(year)}' '''/" lang="ja">日本語版</a>.</p>
      </section>''')
    breadcrumb = json.dumps({"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": [
        {"@type": "ListItem", "position": 1, "name": "English Guide", "item": f"{DOMAIN}/en/"},
        {"@type": "ListItem", "position": 2, "name": "University football", "item": f"{DOMAIN}/en/university/"},
        {"@type": "ListItem", "position": 3, "name": f"{year} J.League signings", "item": url}]}, ensure_ascii=False)
    page = _page_uv().format(title=esc(title), desc=esc(desc), url=url, breadcrumb=breadcrumb,
                             crumb=f'<a href="/en/university/">University football</a> <span class="breadcrumb__sep">›</span> {esc(year)} J.League signings',
                             h1=esc(title), intro=intro, legend=legend, tables="".join(blocks), tail=tail)
    dest = out_root / "en" / "university" / f"pro-signings-{year}" / "index.html"
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(page, encoding="utf-8")
    for jp in sorted(set(missing)):
        print(f"[英語名待ち] 大学内定（英語）のU-18チーム → {jp}")
    print(f"OK: {dest} を書きました（{len(ps)}人／選手名が日本語のまま {jp_only}人／U-18チームが漢字のまま {len(set(missing))}チーム）")



def main():
    out_root = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT
    teams = json.loads(TEAMS.read_text(encoding="utf-8"))
    names_all = json.loads(NAMES.read_text(encoding="utf-8"))
    names = names_all["teams"]
    extra = names_all.get("clubs_extra", {})
    players = json.loads(PLAYERS.read_text(encoding="utf-8"))["players"]
    season = str(teams["_meta"]["year"])  # teams.json の _meta.year（年度切替で自動追従）
    if TEAMS_EN_DIR.exists():
        for md_path in TEAMS_EN_DIR.glob("*.md"):
            fm0 = yaml.safe_load(md_path.read_text(encoding="utf-8").split("---")[1])
            EN_TEAM_PAGES[fm0["jp_name"]] = f"/en/teams/{fm0.get('slug') or md_path.stem}/"
    plan_short_pages(teams, names, hand_written=set(EN_TEAM_PAGES))   # 2026-09-29 プリンスの短いページ（先にリンク先を登録）
    render_premier(out_root, teams, names, season, players)
    render_prince(out_root, teams, names, season, players)
    render_national_team(out_root, names, extra, players, season)
    render_pro_signings(out_root, names, extra, players, season)
    render_interhigh(out_root, names, extra, season)
    render_senshuken(out_root, teams, names, extra, season)   # 2026-10-05 選手権（冬）の英語ページ
    render_university(out_root, names, extra, players, season)   # 2026-10-09 大学サッカー（ハブ＋J内定）
    render_team_pages(out_root, teams, names, extra, season)
    render_short_team_pages(out_root, teams, names, season)


if __name__ == "__main__":
    main()
