#!/usr/bin/env python3
"""
昇格・降格まとめページ生成スクリプト（2026-11-29 新設）
==========================================================
data/promotion_history.yml から /leagues/promotion-relegation/index.html を作る。
1シーズン（例：2025年→2026年）ごとに、
  ① プレミアリーグの入れ替わり
  ② プレミア参入戦（プレーオフ）の結果
  ③ 地域ごとの入れ替わり（プリンスリーグ）と各地域のプリンス参入戦の結果
  ④ 去年と今年の顔ぶれ（全リーグ）
を並べる。新しいシーズンを上に、年ごとに見出しを分ける。

■ 自己点検（1つでも合わなければページを書き換えずに止まる＝終了コード1）
  A. 「残留＋新加入」の集合が、data/league_matches/<slug>.json の official_standings と一致
     （その season の今年＝league_matches の season のときだけ。年が違う season は飛ばす）
  B. リーグ間の移動（prev の to と joined の from）が全部対になっている
  C. 試合ごとに「スコア（同点ならPK）」と winner が矛盾しない（プレミア参入戦・プリンス参入戦とも）
  D. プレミア参入戦の各ブロック決勝の勝者＝プレミアの joined（how: playoff_win）
  E. プリンス参入戦の決定戦（decides: true）の勝者＝promoted
     ＝その地域のリーグに県から入ったチーム（joined の from_pref）

チーム名はチームページがあればリンク（generate_league_pages の対応表をそのまま使う）。
sitemap.xml に /leagues/promotion-relegation/ を登録（idempotent）。
generate_league_pages.py が sitemap を作り直すので、ワークフローではそれより後に走らせる。
"""

import json
import re
import sys
from datetime import datetime, timezone, timedelta
from html import escape as e
from pathlib import Path

import yaml

import generate_league_pages as glp

BASE_DIR = Path(__file__).parent.parent
DATA_FILE = BASE_DIR / "data" / "promotion_history.yml"
LM_DIR = BASE_DIR / "data" / "league_matches"
OUTPUT_DIR = BASE_DIR / "leagues" / "promotion-relegation"
SITEMAP_FILE = BASE_DIR / "sitemap.xml"

GA_ID = "G-KTPR94SPYS"
ADSENSE_CLIENT = "ca-pub-6953440022497606"
DOMAIN = "https://u18-soccer.com"
PATH = "/leagues/promotion-relegation/"
JST = timezone(timedelta(hours=9))

PREF_LEAGUE = "県リーグ"


# ------------------------------------------------------------
# 自己点検
# ------------------------------------------------------------
def _parse_score(s):
    m = re.fullmatch(r"\s*(\d+)\s*-\s*(\d+)\s*", str(s or ""))
    return (int(m.group(1)), int(m.group(2))) if m else None


def _winner_name(m):
    return m["home"] if m.get("winner") == "home" else m["away"]


def check_match(m, where, errors):
    sc = _parse_score(m.get("score"))
    if sc is None:
        errors.append(f"{where}：スコア「{m.get('score')}」が読めない")
        return
    if m.get("winner") not in ("home", "away"):
        errors.append(f"{where}：winner が home/away でない")
        return
    a, b = sc
    if a == b:
        pk = _parse_score(m.get("pk"))
        if pk is None or pk[0] == pk[1]:
            errors.append(f"{where}：{a}-{b} の同点なのに PK の勝敗が無い")
            return
        a, b = pk
    expect = "home" if a > b else "away"
    if m["winner"] != expect:
        errors.append(f"{where}：スコア {m.get('score')}{'（PK ' + str(m.get('pk')) + '）' if m.get('pk') else ''} と winner={m['winner']} が合わない")


def self_check(seasons):
    errors = []
    for S in seasons:
        sid = S.get("id", "?")
        L = S.get("leagues") or []
        by_name = {x["name"]: x for x in L}
        end_year = str(sid).split("-")[-1]
        prog = is_in_progress(S)
        if prog:
            # 進行中の season：A（集合の一致）・B（to/from の対）は leagues が出そろってから。
            # ここでは参入戦の出場枠（決定数が枠を超えない・同じチームが2回出ない）を見る。
            print(f"  [点検] {sid} は進行中：集合の一致・to/from の対は飛ばす")
            if L:
                errors.append(f"[{sid}] 進行中（status: in_progress）なのに leagues が入っている。出そろったら status を外す")
            seen = set()
            for x in ((S.get("playoff") or {}).get("entrants") or []):
                got = [t["team"] for t in x.get("teams") or []]
                if len(got) > int(x.get("slots", 0)):
                    errors.append(f"[{sid}] 参入戦の出場：{x.get('league')} は {x.get('slots')} 枠なのに {len(got)} チーム決定になっている")
                for t in got:
                    if t in seen:
                        errors.append(f"[{sid}] 参入戦の出場：{t} が2回出ている")
                    seen.add(t)

        # A. 集合の一致
        for x in ([] if prog else L):
            f = LM_DIR / f"{x['slug']}.json"
            if not f.exists():
                errors.append(f"[{sid}] {x['name']}：{f.name} が無い")
                continue
            lm = json.loads(f.read_text(encoding="utf-8"))
            if str(lm.get("season")) != end_year:
                print(f"  [点検A] {sid} {x['name']}：league_matches は {lm.get('season')} 年なので集合の照合は飛ばす")
                continue
            now = {r["team"] for r in lm.get("official_standings") or []}
            stay = [t["team"] for t in x["prev"] if not t.get("to")]
            new = [t["team"] for t in x.get("joined") or []]
            mine = set(stay) | set(new)
            if len(stay) + len(new) != len(mine):
                errors.append(f"[{sid}] {x['name']}：残留と新加入に同じチームが重なっている")
            if mine != now:
                errors.append(f"[{sid}] {x['name']}：yml にだけある {sorted(mine - now)} ／ 順位表にだけある {sorted(now - mine)}")

        # B. to / from の対
        for x in ([] if prog else L):
            for t in x["prev"]:
                to = t.get("to")
                if not to or to == PREF_LEAGUE:
                    continue
                dst = by_name.get(to)
                if not dst:
                    errors.append(f"[{sid}] {x['name']} の {t['team']}：行き先「{to}」が yml のリーグに無い")
                    continue
                if not any(j["team"] == t["team"] and j.get("from") == x["name"] for j in dst.get("joined") or []):
                    errors.append(f"[{sid}] {t['team']}：{x['name']}→{to} の joined（from: {x['name']}）が無い")
            for j in x.get("joined") or []:
                fr = j.get("from")
                if j.get("from_pref"):
                    continue
                src = by_name.get(fr)
                if not src:
                    errors.append(f"[{sid}] {x['name']} の {j['team']}：出どころ「{fr}」が yml のリーグに無い")
                    continue
                if not any(t["team"] == j["team"] and t.get("to") == x["name"] for t in src["prev"]):
                    errors.append(f"[{sid}] {j['team']}：{fr} の prev に to: {x['name']} が無い")

        # C・D. プレミア参入戦
        P = S.get("playoff")
        if P:
            champs = set()
            for b in P.get("blocks") or []:
                for i, m in enumerate(b.get("r1") or [], 1):
                    if prog and not m.get("score"):
                        continue          # 進行中：まだ試合をしていない（日時だけ）
                    check_match(m, f"[{sid}] プレーオフ{b['block']} 1回戦{i}", errors)
                f = b.get("final")
                if prog and f and not f.get("score"):
                    f = None
                if f:
                    check_match(f, f"[{sid}] プレーオフ{b['block']} 決勝", errors)
                    champs.add(_winner_name(f))
                    r1w = {_winner_name(m) for m in b.get("r1") or []}
                    if {f["home"], f["away"]} != r1w:
                        errors.append(f"[{sid}] プレーオフ{b['block']}：決勝の2チームが1回戦の勝者と違う")
            up = {j["team"] for x in L if x.get("tier") == "premier"
                  for j in x.get("joined") or [] if j.get("how") == "playoff_win"}
            if not prog and champs != up:
                errors.append(f"[{sid}] プレーオフ：決勝の勝者 {sorted(champs)} とプレミア昇格 {sorted(up)} が違う")

        # C・E. プリンス参入戦
        for R in S.get("prince_playoffs") or []:
            reg = R["region"]
            if R.get("none"):
                continue
            dec = []
            for rd in R.get("rounds") or []:
                for i, m in enumerate(rd.get("matches") or [], 1):
                    check_match(m, f"[{sid}] {reg} {rd['name']} {i}試合目", errors)
                    if rd.get("decides"):
                        dec.append(_winner_name(m))
            promoted = R.get("promoted") or []
            if sorted(dec) != sorted(promoted):
                errors.append(f"[{sid}] {reg}：決定戦の勝者 {sorted(dec)} と promoted {sorted(promoted)} が違う")
            frp = [j["team"] for x in L if x.get("region") == reg
                   for j in x.get("joined") or [] if j.get("from_pref")]
            if not prog and sorted(frp) != sorted(promoted):
                errors.append(f"[{sid}] {reg}：promoted {sorted(promoted)} と県から入ったチーム {sorted(frp)} が違う")
    return errors


# ------------------------------------------------------------
# 表示
# ------------------------------------------------------------
def is_in_progress(S):
    return S.get("status") == "in_progress"


def tag(kind, text):
    return f'<span class="prh-tg prh-{kind}">{e(text)}</span>'


def short(n):
    return n.replace("プリンス", "").replace("プレミア", "")


def team(name):
    return glp.render_team_name_with_link(name)


class Ctx:
    def __init__(self, S, slug_all=None):
        self.S = S
        self.L = S.get("leagues") or []
        # 進行中の season は leagues が空なので、ほかの season のリーグ名→slug も使う
        self.slug = dict(slug_all or {})
        self.slug.update({x["name"]: x["slug"] for x in self.L})

    def league(self, name, label=None):
        label = e(label if label is not None else name)
        s = self.slug.get(name)
        return f'<a href="/leagues/{s}/">{label}</a>' if s else label


def match_premier(m, fin=False):
    if not m.get("score"):
        # まだ試合をしていない（組み合わせ発表後〜試合まで）：日時・会場だけ出す
        when = "<br>".join(e(str(m[k])) for k in ("date", "time", "venue") if m.get(k)) or "vs"
        h = (f"<span class='prh-a'>{team(m['home']) if m.get('home') else '未定'}"
             f"<br><span class='prh-sub'>{e(m.get('home_slot', ''))}</span></span>")
        a = (f"<span>{team(m['away']) if m.get('away') else '未定'}"
             f"<br><span class='prh-sub'>{e(m.get('away_slot', ''))}</span></span>")
        return (f"<div class='prh-m{' prh-fin' if fin else ''}'>{h}"
                f"<span class='prh-sc prh-when'>{when}</span>{a}</div>")
    hw = m["winner"] == "home"
    sc = e(m["score"]) + (f"<br><span class='prh-sub'>PK {e(m['pk'])}</span>" if m.get("pk") else "")
    h = (f"<span class='prh-a {'prh-win' if hw else 'prh-lose'}'>{team(m['home'])}"
         f"<br><span class='prh-sub'>{e(m.get('home_slot', ''))}</span></span>")
    a = (f"<span class='{'prh-lose' if hw else 'prh-win'}'>{team(m['away'])}"
         f"<br><span class='prh-sub'>{e(m.get('away_slot', ''))}</span></span>")
    return f"<div class='prh-m{' prh-fin' if fin else ''}'>{h}<span class='prh-sc'>{sc}</span>{a}</div>"


def match_prince(m, dec):
    hw = m["winner"] == "home"
    sc = e(m["score"]) + ("（延長）" if m.get("et") else "") + (f"<br>PK {e(m['pk'])}" if m.get("pk") else "")

    def nm(t, slot, w):
        return f"<span class='{'prh-win' if w else 'prh-lose'}'>{team(t)}</span> <span class='prh-sub'>{e(slot)}</span>"
    return (f"<div class='prh-mm{' prh-dec' if dec else ''}'><span class='prh-a'>{nm(m['home'], m.get('home_slot', ''), hw)}</span>"
            f"<span class='prh-sc'>{sc}</span><span>{nm(m['away'], m.get('away_slot', ''), not hw)}</span></div>")


def sec_premier(c, out):
    w = out.append
    prem = [x for x in c.L if x.get("tier") == "premier"]
    down = [(t, x, i) for x in prem for i, t in enumerate(x["prev"], 1)
            if t.get("to") and t.get("how") != "realign"]
    up = [(t, x) for x in prem for t in x.get("joined") or [] if t.get("how") == "playoff_win"]
    w("<h3 class='prh-h3'>① プレミアリーグの入れ替わり</h3><div class='prh-grid prh-g2'>")
    w(f"<div class='prh-card prh-down'><h4>プレミアから降格（{len(down)}チーム）</h4>")
    for t, x, i in down:
        w(f"<div class='prh-row'><span>{team(t['team'])}</span>"
          f"<span class='prh-sub'>{e(short(x['name']))}{i}位 → {c.league(t['to'])}</span></div>")
    w(f"</div><div class='prh-card prh-up'><h4>プレミアへ昇格（{len(up)}チーム）</h4>")
    for t, x in up:
        w(f"<div class='prh-row'><span>{team(t['team'])}</span>"
          f"<span class='prh-sub'>{c.league(t['from'])} → {c.league(x['name'], short(x['name']))}</span></div>")
    w("</div></div>")
    mv = [(t["team"], x["name"], t["to"]) for x in prem for t in x["prev"] if t.get("how") == "realign"]
    if mv:
        w("<div class='prh-card prh-mv' style='margin-top:12px'><h4>EAST・WESTの振り分けが変わったチーム</h4>")
        for t, a, b in mv:
            w(f"<div class='prh-row'><span>{team(t)}</span><span class='prh-sub'>{c.league(a)} → {c.league(b)}</span></div>")
        w("<p class='prh-note'>昇格・降格とは別に、EASTとWESTの振り分けが変わったチームです。</p></div>")


def render_blocks(blocks, out):
    w = out.append
    for b in blocks:
        f = b.get("final")
        champ = (f"　{team(_winner_name(f))}{tag('u', '昇格')}"
                 if f and f.get("score") and f.get("winner") else "")
        w(f"<div class='prh-card'><h4>{e(b['block'])}ブロック{champ}</h4>"
          f"<p class='prh-rd'>1回戦</p>")
        for m in b.get("r1") or []:
            w(match_premier(m))
        w(("<p class='prh-rd'>決勝</p>" + match_premier(f, True) if f else "") + "</div>")


def sec_progress(c, out):
    """進行中の season（status: in_progress）の枠。結果が出るたびに yml を書き足す。"""
    S = c.S
    w = out.append
    kinds = {"down": ("d", "降格"), "up": ("u", "昇格"), "new": ("n", "県から昇格"), "info": ("p", "参入戦")}
    as_of = str(S.get("as_of", ""))
    m = re.fullmatch(r"(\d{4})-(\d{1,2})-(\d{1,2})", as_of)
    as_of_j = f"{int(m.group(1))}年{int(m.group(2))}月{int(m.group(3))}日" if m else as_of
    w(f"<p class='prh-lead'>{e(as_of_j)}時点。結果が出るたびに書き足していきます。"
      f"リーグごとの最終順位がすべて出そろったら、下の年と同じ形（①〜④）にまとめ直します。</p>")
    w("<div class='prh-grid prh-g2'>")
    w("<div class='prh-card'><h4>もう決まったこと</h4>")
    for d in S.get("decided") or []:
        k, lb = kinds.get(d.get("kind"), ("x", "決定"))
        w(f"<div class='prh-row prh-dl'><span>{tag(k, lb)}</span><span>{e(d['text'])}</span></div>")
    w("</div><div class='prh-card'><h4>これから決まること</h4>")
    for u in S.get("upcoming") or []:
        w(f"<div class='prh-up-item'><b>{e(u.get('date', ''))}</b><br>{e(u['text'])}</div>")
    w("</div></div>")

    P = S.get("playoff") or {}
    ent = P.get("entrants") or []
    if ent:
        tot = sum(int(x.get("slots", 0)) for x in ent)
        got = sum(len(x.get("teams") or []) for x in ent)
        w(f"<h3 class='prh-h3'>プレミア参入戦の出場チーム（{got} ／ {tot} 決定）</h3>"
          f"<p class='prh-lead'>{e(P.get('dates', ''))}。組み合わせの発表後、ブロックごとの勝ち上がりをここに載せます。</p>"
          f"<div class='prh-grid prh-g2 prh-ent'>")
        for x in ent:
            rest = int(x.get("slots", 0)) - len(x.get("teams") or [])
            names = "、".join(team(t["team"]) for t in x.get("teams") or [])
            if rest:
                names += f"{'　' if names else ''}<span class='prh-sub'>あと{rest}枠</span>"
            w(f"<div class='prh-row prh-entrow'><span class='prh-sub'>{c.league(x['league'])}（{x.get('slots')}枠）</span>"
              f"<span class='prh-r'>{names}</span></div>")
        w("</div>")
    blocks = P.get("blocks") or []
    if blocks:
        w("<h3 class='prh-h3'>プレミア参入戦（プレーオフ）の組み合わせと結果</h3><div class='prh-grid prh-g2'>")
        render_blocks(blocks, out)
        w("</div>")
    if P.get("source"):
        w(f"<p class='prh-note'>出典：<a href='{e(P['source'])}' rel='noopener' target='_blank'>{e(P.get('name', 'JFA'))}（JFA）</a></p>")

    PP = [R for R in S.get("prince_playoffs") or [] if not R.get("none")]
    if PP:
        w("<h3 class='prh-h3'>終わった地域のプリンス参入戦</h3><div class='prh-grid prh-g2'>")
        for R in PP:
            w(f"<div class='prh-card'><h4>{e(R['region'])}<span class='prh-sub prh-lg'>昇格：{'、'.join(team(t) for t in R.get('promoted') or [])}</span></h4>")
            w(f"<p class='prh-rd'>{e(R.get('dates', ''))}</p>")
            for rd in R.get("rounds") or []:
                w(f"<p class='prh-rd'>{e(rd['name'])}</p>")
                for mt in rd.get("matches") or []:
                    w(match_prince(mt, rd.get("decides")))
            if R.get("note"):
                w(f"<p class='prh-note'>{e(R['note'])}</p>")
            if R.get("source"):
                w(f"<p class='prh-note'>出典：<a href='{e(R['source'])}' rel='noopener' target='_blank'>{e(R.get('source_name', R['source']))}</a></p>")
            w("</div>")
        w("</div>")


def sec_playoff(c, out):
    P = c.S.get("playoff")
    if not P:
        return
    w = out.append
    blocks = P.get("blocks") or []
    w(f"<h3 class='prh-h3'>② プレミア参入戦（プレーオフ）の結果</h3>"
      f"<p class='prh-lead'>{e(P.get('dates', ''))}。{len(blocks) * 4}チームを{len(blocks)}ブロックに分け、"
      f"各ブロックを勝ち抜いた{len(blocks)}チームがプレミアリーグへ昇格しました。</p><div class='prh-grid prh-g2'>")
    render_blocks(blocks, out)
    w(f"</div><p class='prh-note'>出典：<a href='{e(P['source'])}' rel='noopener' target='_blank'>{e(P.get('name', 'JFA 日程・結果'))}（JFA 日程・結果）</a></p>")


def sec_regions(c, out):
    w = out.append
    L = c.L
    PP = {r["region"]: r for r in c.S.get("prince_playoffs") or []}
    w("<h3 class='prh-h3'>③ 地域ごとの入れ替わり（プリンスリーグ）と参入戦の結果</h3>"
      "<p class='prh-lead'>各地域の下に、県リーグからプリンスリーグへ上がるための参入戦の全試合を載せています。"
      "緑の行が昇格の決まった試合です。</p><div class='prh-grid prh-g2'>")
    regions = []
    for x in L:
        if x.get("region") and x["region"] not in regions:
            regions.append(x["region"])
    for r in regions:
        xs = [x for x in L if x.get("region") == r]
        toP = [t["team"] for x in xs for t in x["prev"] if str(t.get("to", "")).startswith("プレミア")]
        frP = [t["team"] for x in xs for t in x.get("joined") or [] if str(t.get("from", "")).startswith("プレミア")]
        po = [t["team"] for x in xs for t in x["prev"] if t.get("how") == "playoff"]
        up12 = [t["team"] for x in xs for t in x["prev"] if "1部" in str(t.get("to", "")) and "2部" in x["name"]]
        dn12 = [t["team"] for x in xs for t in x["prev"] if "2部" in str(t.get("to", "")) and "1部" in x["name"]]
        frK = [(t["team"], t["from_pref"]) for x in xs for t in x.get("joined") or [] if t.get("from_pref")]
        toK = [t["team"] for x in xs for t in x["prev"] if t.get("to") == PREF_LEAGUE]
        links = "・".join(c.league(x["name"]) for x in xs)
        w(f"<div class='prh-card'><h4>{e(r)}<span class='prh-sub prh-lg'>{links}</span></h4>")

        def line(lbl, kind, items):
            if items:
                w(f"<div class='prh-row'><span>{tag(kind, lbl)}</span><span class='prh-r'>{'、'.join(items)}</span></div>")
        # Keiの指定（11/29）：プレーオフ出場（昇格ならず）はプレミア昇格・降格のすぐ下
        line("プレミアへ昇格", "u", [team(t) for t in toP])
        line("プレミアから降格", "d", [team(t) for t in frP])
        line("プレーオフ出場（昇格ならず）", "p", [team(t) for t in po])
        line("2部から1部へ", "u", [team(t) for t in up12])
        line("1部から2部へ", "d", [team(t) for t in dn12])
        line("県リーグから昇格", "n", [f"{team(t)}（{e(p)}）" for t, p in frK])
        line("県リーグへ降格", "d", [team(t) for t in toK])
        R = PP.get(r)
        if R:
            w("<div class='prh-po'><h5>参入戦の結果</h5>")
            if R.get("none"):
                w(f"<p class='prh-note'>{e(R['none'])}</p>")
            else:
                w(f"<p class='prh-rd'>{e(R.get('dates', ''))}</p>")
                for rd in R.get("rounds") or []:
                    w(f"<p class='prh-rd'>{e(rd['name'])}</p>")
                    for m in rd.get("matches") or []:
                        w(match_prince(m, rd.get("decides")))
                if R.get("note"):
                    w(f"<p class='prh-note'>{e(R['note'])}</p>")
                if R.get("source"):
                    w(f"<p class='prh-note'>出典：<a href='{e(R['source'])}' rel='noopener' target='_blank'>{e(R.get('source_name', R['source']))}</a></p>")
            w("</div>")
        w("</div>")
    w("</div>")


def sec_rosters(c, out, prev_year, this_year):
    w = out.append
    w(f"<h3 class='prh-h3'>④ 去年と今年の顔ぶれ（全リーグ）</h3>"
      f"<p class='prh-lead'>左が{e(prev_year)}年の最終順位、右が{e(this_year)}年の所属チームです"
      f"（右は、残ったチームを去年の順位順に、新しく入ったチームをその下に並べています）。</p><div class='prh-grid prh-g2'>")
    for x in c.L:
        w(f"<div class='prh-card'><h4>{c.league(x['name'])}</h4><div class='prh-cols'>"
          f"<div><h5>{e(prev_year)}年（最終順位）</h5><ol>")
        for t in x["prev"]:
            to = t.get("to")
            if not to:
                w(f"<li>{team(t['team'])}{tag('p', 'PO') if t.get('how') == 'playoff' else ''}</li>")
                continue
            if t.get("how") == "realign":
                k, lb = "x", "→" + short(to)
            elif to == PREF_LEAGUE:
                k, lb = "d", "県へ降格"
            elif to.startswith("プレミア"):
                k, lb = "u", "プレミア昇格"
            elif "1部" in to and "2部" in x["name"]:
                k, lb = "u", "1部へ"
            else:
                k, lb = "d", ("2部へ" if "2部" in to else "降格")
            w(f"<li class='prh-gone'>{team(t['team'])}{tag(k, lb)}</li>")
        w(f"</ol></div><div><h5>{e(this_year)}年</h5><ul>")
        for t in x["prev"]:
            if not t.get("to"):
                w(f"<li>{team(t['team'])}</li>")
        for t in x.get("joined") or []:
            fr = t.get("from", "")
            if t.get("how") == "realign":
                k, lb = "x", short(fr) + "から"
            elif t.get("from_pref"):
                k, lb = "n", f"{t['from_pref']}から昇格"
            elif fr.startswith("プレミア"):
                k, lb = "d", "プレミアから"
            elif x.get("tier") == "premier":
                k, lb = "u", short(fr) + "から昇格"
            elif "2部" in fr:
                k, lb = "u", "2部から"
            else:
                k, lb = "d", "1部から"
            w(f"<li><b>{team(t['team'])}</b>{tag(k, lb)}</li>")
        w("</ul></div></div></div>")
    w("</div><p class='prh-note'>PO＝プレミア参入戦（プレーオフ）に出場し、昇格できなかったチーム。</p>")


def build_season(S, slug_all=None):
    c = Ctx(S, slug_all)
    years = str(S.get("id", "")).split("-")
    prev_year, this_year = (years + ["", ""])[:2]
    if is_in_progress(S):
        out = [f"<section class='prh-season prh-prog' id='season-{e(S.get('id', ''))}'>"
               f"<h2 class='prh-h2'><i class='fas fa-hourglass-half'></i> {e(S.get('label', ''))}（進行中）</h2>"]
        sec_progress(c, out)
        out.append("</section>")
        return "\n".join(out)
    out = [f"<section class='prh-season' id='season-{e(S.get('id', ''))}'>"
           f"<h2 class='prh-h2'><i class='fas fa-right-left'></i> {e(S.get('label', ''))}</h2>"]
    sec_premier(c, out)
    sec_playoff(c, out)
    sec_regions(c, out)
    sec_rosters(c, out, prev_year, this_year)
    out.append("</section>")
    return "\n".join(out)


def build_schema(title, desc):
    data = [
        {
            "@context": "https://schema.org",
            "@type": "BreadcrumbList",
            "itemListElement": [
                {"@type": "ListItem", "position": 1, "name": "ホーム", "item": f"{DOMAIN}/"},
                {"@type": "ListItem", "position": 2, "name": "リーグ一覧", "item": f"{DOMAIN}/leagues/"},
                {"@type": "ListItem", "position": 3, "name": "昇格・降格まとめ", "item": f"{DOMAIN}{PATH}"},
            ],
        },
        {
            "@context": "https://schema.org",
            "@type": "WebPage",
            "name": title,
            "description": desc,
            "url": f"{DOMAIN}{PATH}",
            "inLanguage": "ja",
            "isPartOf": {"@type": "WebSite", "name": "高校サッカー順位確認システム", "url": f"{DOMAIN}/"},
        },
    ]
    return json.dumps(data, ensure_ascii=False, indent=2)


CSS = """
    .prh-hero{background:linear-gradient(135deg,var(--primary-color),var(--primary-deep, #16295f));color:#fff;padding:24px;border-radius:12px;margin:16px 0 20px;box-shadow:var(--shadow);}
    .prh-hero h1{font-size:1.5rem;color:#fff;margin:0 0 10px;line-height:1.4;font-weight:700;}
    .prh-hero p{margin:0;opacity:.95;line-height:1.7;font-size:.95rem;}
    .prh-season{margin:0 0 32px;}
    .prh-h2{font-size:1.35rem;color:var(--primary-color);border-bottom:3px solid var(--primary-color);padding-bottom:8px;margin:28px 0 8px;}
    .prh-h3{font-size:1.1rem;margin:28px 0 8px;padding-bottom:5px;border-bottom:2px solid #2e8b57;color:var(--text-dark);}
    .prh-lead{color:var(--text-light);font-size:.9rem;margin:0 0 10px;line-height:1.7;}
    .prh-grid{display:grid;gap:12px;}
    /* Keiの指定（11/29）：③は2列。広い画面でも2列まで、狭い画面は1列 */
    .prh-g2{grid-template-columns:repeat(2,minmax(0,1fr));}
    @media(max-width:720px){.prh-g2{grid-template-columns:minmax(0,1fr);}}
    .prh-card{background:var(--bg-white);border:1px solid var(--border-color);border-radius:10px;padding:12px 14px;min-width:0;box-shadow:var(--shadow);}
    .prh-card h4{font-size:1rem;margin:0 0 8px;color:var(--text-dark);}
    .prh-card h5{margin:0 0 4px;font-size:.82rem;color:var(--text-light);font-weight:600;}
    .prh-up{border-left:5px solid var(--prh-up-line);}.prh-down{border-left:5px solid var(--prh-down-line);}.prh-mv{border-left:5px solid var(--prh-mv-line);}
    .prh-row{display:flex;justify-content:space-between;gap:8px;padding:4px 0;font-size:.92rem;border-bottom:1px dashed var(--border-color);}
    .prh-row:last-child{border-bottom:none;}
    .prh-r{text-align:right;}
    .prh-sub{color:var(--text-light);font-size:.8rem;}
    .prh-row>.prh-sub{white-space:nowrap;}
    .prh-lg{margin-left:8px;font-weight:400;}
    .prh-tg{display:inline-block;font-size:.72rem;font-weight:700;line-height:1.5;padding:1px 7px;border-radius:10px;margin-left:6px;white-space:nowrap;vertical-align:middle;}
    .prh-row .prh-tg{margin-left:0;}
    .prh-u{background:var(--prh-u-bg);color:var(--prh-u-fg);}.prh-d{background:var(--prh-d-bg);color:var(--prh-d-fg);}
    .prh-n{background:var(--prh-n-bg);color:var(--prh-n-fg);}.prh-p{background:var(--prh-p-bg);color:var(--prh-p-fg);}
    .prh-x{background:var(--prh-x-bg);color:var(--prh-x-fg);}
    .prh-m,.prh-mm{display:grid;grid-template-columns:minmax(0,1fr) auto minmax(0,1fr);gap:6px;font-size:.88rem;padding:4px 0;border-bottom:1px dashed var(--border-color);}
    .prh-m{align-items:center;}.prh-mm{align-items:baseline;font-size:.84rem;padding:3px 4px;}
    .prh-a{text-align:right;}
    .prh-sc{font-weight:700;white-space:nowrap;text-align:center;}
    .prh-mm .prh-sc{font-size:.82rem;}
    .prh-win{font-weight:700;}.prh-lose{color:var(--text-light);}
    .prh-fin{background:var(--prh-p-bg);border-radius:6px;padding:4px 6px;border-bottom:none;}
    .prh-dec{background:var(--prh-u-bg);border-radius:6px;}
    .prh-po{margin-top:10px;padding-top:8px;border-top:1px solid var(--border-color);}
    .prh-po h5{margin:0;font-size:.88rem;color:var(--text-dark);}
    .prh-rd{font-size:.76rem;color:var(--text-light);margin:6px 0 0;}
    .prh-cols{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr);gap:10px;}
    .prh-cols ol{margin:0;padding-left:1.6em;font-size:.88rem;}
    .prh-cols ul{margin:0;padding-left:1.1em;font-size:.88rem;}
    .prh-cols li{padding:1px 0;}
    .prh-gone{color:var(--text-light);}
    .prh-note{font-size:.8rem;color:var(--text-light);margin:8px 0 0;line-height:1.7;}
    .prh-card a,.prh-note a{color:var(--accent-color,#2563eb);}
    /* チーム名リンクは文字の色・太さをそのまま使う（勝ち＝太字／負け＝灰色を残す）。共通CSSのダーク用の指定より強くするため !important */
    .prh-season a.team-profile-link{color:inherit!important;font-weight:inherit;border-bottom:1px dotted currentColor!important;padding-bottom:0;}
    .prh-season a.team-profile-link::after{font-weight:400;}
    .prh-prog{border:2px solid var(--prh-prog-line);border-radius:12px;padding:6px 16px 16px;background:var(--bg-white);}
    .prh-prog .prh-h2{color:var(--prh-p-fg);border-bottom-color:var(--prh-prog-line);margin-top:10px;}
    .prh-prog .prh-h3{border-bottom-color:var(--prh-prog-line);}
    .prh-dl{justify-content:flex-start;align-items:baseline;}
    .prh-dl .prh-tg{min-width:4.6em;text-align:center;}
    .prh-up-item{padding:5px 0;border-bottom:1px dashed var(--border-color);font-size:.9rem;line-height:1.6;}
    .prh-up-item:last-child{border-bottom:none;}
    .prh-up-item b{font-size:.82rem;color:var(--prh-p-fg);}
    .prh-ent{gap:6px;}
    .prh-entrow{border:1px solid var(--border-color);border-radius:8px;padding:6px 10px;align-items:baseline;}
    .prh-entrow:last-child{border-bottom:1px solid var(--border-color);}
    .prh-when{font-weight:400;font-size:.78rem;color:var(--text-light);white-space:normal;}
    .prh-legend{display:flex;flex-wrap:wrap;gap:6px 10px;font-size:.82rem;margin:0 0 6px;}
    .prh-legend .prh-tg{margin-left:0;}
    :root{--prh-u-bg:#EAF3DE;--prh-u-fg:#27500A;--prh-d-bg:#FCEBEB;--prh-d-fg:#791F1F;--prh-n-bg:#E6F1FB;--prh-n-fg:#0C447C;
      --prh-p-bg:#FAEEDA;--prh-p-fg:#633806;--prh-x-bg:#F1EFE8;--prh-x-fg:#444441;--prh-up-line:#3B6D11;--prh-down-line:#A32D2D;--prh-mv-line:#888780;--prh-prog-line:#BA7517;}
    [data-theme="dark"]{--prh-u-bg:#1f3a14;--prh-u-fg:#bfe3a0;--prh-d-bg:#4a1d1d;--prh-d-fg:#f7c1c1;--prh-n-bg:#16324d;--prh-n-fg:#b5d6f5;
      --prh-p-bg:#45321a;--prh-p-fg:#f3d6a6;--prh-x-bg:#33322e;--prh-x-fg:#d6d4cc;--prh-up-line:#6fae3f;--prh-down-line:#e06a6a;--prh-mv-line:#a3a29a;--prh-prog-line:#d9963a;}
    @media (prefers-color-scheme: dark){:root:not([data-theme]){--prh-u-bg:#1f3a14;--prh-u-fg:#bfe3a0;--prh-d-bg:#4a1d1d;--prh-d-fg:#f7c1c1;--prh-n-bg:#16324d;--prh-n-fg:#b5d6f5;
      --prh-p-bg:#45321a;--prh-p-fg:#f3d6a6;--prh-x-bg:#33322e;--prh-x-fg:#d6d4cc;--prh-up-line:#6fae3f;--prh-down-line:#e06a6a;--prh-mv-line:#a3a29a;--prh-prog-line:#d9963a;}}
    @media(max-width:768px){.prh-hero h1{font-size:1.2rem;}.prh-card{padding:10px 10px;}.prh-row{flex-wrap:wrap;}.prh-row>.prh-sub{white-space:normal;}.prh-cols{gap:6px;}.prh-cols ol,.prh-cols ul{font-size:.82rem;}}
"""

TEMPLATE = """<!DOCTYPE html>
<html lang="ja">
<head>
  <script async src="https://www.googletagmanager.com/gtag/js?id=__GA__"></script>
  <script>window.dataLayer=window.dataLayer||[];function gtag(){dataLayer.push(arguments);}gtag('js',new Date());gtag('config','__GA__');</script>
  <script async src="https://pagead2.googlesyndication.com/pagead/js/adsbygoogle.js?client=__AD__" crossorigin="anonymous"></script>
  <meta name="google-adsense-account" content="__AD__">
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>__TITLE__</title>
  <meta name="description" content="__DESC__">
  <meta name="keywords" content="高校サッカー,昇格,降格,プレミアリーグ,プリンスリーグ,参入戦,プレーオフ,入れ替え,U-18">
  <meta name="robots" content="index, follow, max-image-preview:large, max-snippet:-1, max-video-preview:-1">
  <link rel="canonical" href="__CANON__">
  <meta property="og:type" content="website">
  <meta property="og:site_name" content="高校サッカー順位確認システム">
  <meta property="og:title" content="__TITLE__">
  <meta property="og:description" content="__DESC__">
  <meta property="og:url" content="__CANON__">
  <meta property="og:image" content="__DOMAIN__/og-image.png">
  <meta property="og:image:width" content="1200">
  <meta property="og:image:height" content="630">
  <meta property="og:locale" content="ja_JP">
  <meta name="twitter:card" content="summary_large_image">
  <meta name="twitter:site" content="@DrKazuSoccer">
  <meta name="twitter:title" content="__TITLE__">
  <meta name="twitter:description" content="__DESC__">
  <meta name="twitter:image" content="__DOMAIN__/og-image.png">
  <link rel="icon" type="image/png" sizes="32x32" href="/favicon-32x32.png">
  <link rel="icon" type="image/png" sizes="16x16" href="/favicon-16x16.png">
  <link rel="apple-touch-icon" sizes="180x180" href="/apple-touch-icon.png">
  <link rel="manifest" href="/site.webmanifest">
  <meta name="theme-color" content="#1e40af">
  <script type="application/ld+json">
__SCHEMA__
  </script>
  <link rel="preconnect" href="https://fonts.googleapis.com">
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
  <link href="https://fonts.googleapis.com/css2?family=Noto+Sans+JP:wght@400;500;600;700&display=swap" rel="stylesheet">
  <link rel="stylesheet" href="https://cdn.jsdelivr.net/npm/@fortawesome/fontawesome-free@6.4.0/css/all.min.css">
  <link rel="stylesheet" href="/css/style.css">
  <script>(function(){try{var t=localStorage.getItem('theme');if(t==='dark'||t==='light'){document.documentElement.setAttribute('data-theme',t);}}catch(e){}})();</script>
  <style>__CSS__</style>
</head>
<body>
  <header class="header"><div class="container"><div class="header-content">
    <div class="site-title"><a href="/" style="color:#fff;text-decoration:none;display:inline-flex;align-items:center;gap:10px"><i class="fas fa-futbol"></i> 高校サッカー順位確認システム</a></div>
    <nav class="nav">
      <a href="/" class="nav-link"><i class="fas fa-home"></i> ホーム</a>
      <a href="/leagues/" class="nav-link"><i class="fas fa-trophy"></i> リーグ</a>
      <a href="/blog/" class="nav-link"><i class="fas fa-newspaper"></i> ブログ</a>
      <a href="/en/" class="nav-link" lang="en" aria-label="English"><i class="fas fa-globe"></i> English</a>
      <button class="theme-toggle" id="themeToggleBtn" aria-label="ダークモード切替" title="ダークモード切替"><i class="fas fa-moon" id="themeToggleIcon"></i></button>
    </nav>
  </div></div></header>
  <main class="container">
    <nav class="breadcrumb" aria-label="パンくずリスト"><a href="/">ホーム</a><span class="breadcrumb__sep">›</span><a href="/leagues/">リーグ一覧</a><span class="breadcrumb__sep">›</span><span aria-current="page">昇格・降格まとめ</span></nav>
    <section class="prh-hero">
      <h1>高校サッカー 昇格・降格まとめ</h1>
      <p>前の年のリーグ最終順位と、次の年の所属チームを並べて、プレミアリーグと9地域のプリンスリーグで起きた入れ替わりを1ページにまとめました。プレミア参入戦（プレーオフ）と、各地域のプリンス参入戦の結果も載せています。</p>
    </section>
    <div class="prh-legend">__LEGEND__</div>
    __SEASONS__
    <section class="lp-section">
      <h2>関連リンク</h2>
      <ul class="lp-related-links">
        <li><a href="/tournaments/promotion-playoff-2026/">プレミアリーグ参入戦2026（プレーオフ）特設ページ</a></li>
        <li><a href="/blog/posts/promotion-playoff-flow-2026/">【図解】プレミア参入戦とプリンス参入戦の流れ2026（ブログ）</a></li>
        <li><a href="/blog/posts/premier-league-guide-2026/">プレミアリーグとは？仕組み・昇格降格・ファイナルを完全解説（ブログ）</a></li>
        <li><a href="/leagues/">リーグ一覧（プレミア・プリンスの順位表）</a></li>
        <li><a href="/leagues/premier-final/">プレミアファイナル 歴代結果</a></li>
      </ul>
    </section>
    <p style="font-size:.82rem;color:var(--text-light);margin:8px 0 30px;line-height:1.8">
      ※前年の順位は各リーグの公式最終順位、プレミア参入戦はJFA公式、プリンス参入戦は地域ごとに記した出典によります。
    </p>
  </main>
  <footer class="footer"><div class="container">
    <p>&copy; 2025-2026 高校サッカー順位確認システム</p>
    <nav class="footer-nav" style="margin-top:12px;"><a href="/about.html">運営者情報</a> ・ <a href="/privacy.html">プライバシーポリシー</a> ・ <a href="/contact.html">お問い合わせ</a> ・ <a href="/en/" lang="en">English</a></nav>
    <p class="footer-note" style="margin-top:10px;"><i class="fas fa-database"></i> 順位データは毎日自動更新 ・ X: <a href="https://x.com/DrKazuSoccer" style="color:#93c5fd;">@DrKazuSoccer</a> ・ Instagram: <a href="https://www.instagram.com/drkazusoccer/" style="color:#93c5fd;">@drkazusoccer</a> ・ Threads: <a href="https://www.threads.com/@drkazusoccer" style="color:#93c5fd;">@drkazusoccer</a></p>
  </div></footer>
  <script>
    (function(){var b=document.getElementById('themeToggleBtn'),i=document.getElementById('themeToggleIcon');if(!b||!i)return;
    function cur(){var a=document.documentElement.getAttribute('data-theme');if(a==='dark'||a==='light')return a;return(window.matchMedia&&window.matchMedia('(prefers-color-scheme: dark)').matches)?'dark':'light';}
    function upd(){i.className=(cur()==='dark')?'fas fa-sun':'fas fa-moon';}
    b.addEventListener('click',function(){var n=(cur()==='dark')?'light':'dark';document.documentElement.setAttribute('data-theme',n);try{localStorage.setItem('theme',n);}catch(e){}upd();});upd();})();
  </script>
</body>
</html>
"""


def update_sitemap():
    if not SITEMAP_FILE.exists():
        print("[WARN] sitemap.xml が無いのでスキップ")
        return
    content = SITEMAP_FILE.read_text(encoding="utf-8")
    content = re.sub(r'\s*<url>\s*<loc>' + re.escape(f"{DOMAIN}{PATH}") + r'</loc>.*?</url>', '', content, flags=re.DOTALL)
    today = datetime.now(JST).strftime("%Y-%m-%d")
    entry = (f"  <url>\n    <loc>{DOMAIN}{PATH}</loc>\n    <lastmod>{today}</lastmod>\n"
             f"    <changefreq>weekly</changefreq>\n    <priority>0.7</priority>\n  </url>\n")
    content = content.replace("</urlset>", entry + "</urlset>")
    SITEMAP_FILE.write_text(content, encoding="utf-8")
    print(f"  → sitemap.xml に {PATH} を登録")


def main() -> int:
    if not DATA_FILE.exists():
        print(f"[promotion-history] {DATA_FILE.name} が無いのでスキップ")
        return 0
    seasons = (yaml.safe_load(DATA_FILE.read_text(encoding="utf-8")) or {}).get("seasons") or []
    if not seasons:
        print("[promotion-history] season が無いのでスキップ")
        return 0

    errors = self_check(seasons)
    if errors:
        print("[エラー] 昇格・降格まとめの自己点検が合いません。ページは書き換えません：")
        for x in errors:
            print("  - " + x)
        return 1
    print(f"  [点検OK] {len(seasons)}シーズン：集合の一致・to/from の対・スコアと勝者・昇格チームの対応")

    done = [S for S in seasons if not is_in_progress(S)]
    prog = [S for S in seasons if is_in_progress(S)]
    latest = done[0] if done else seasons[0]
    span = latest.get('id', '').replace('-', '→')
    if prog:
        span += f"・{prog[0].get('id', '').replace('-', '→')}（進行中）"
    title = f"高校サッカー 昇格・降格まとめ {span}｜プレミア・プリンスリーグの入れ替わりとプレーオフ結果"
    L = latest.get("leagues") or []
    n_up = sum(1 for x in L if x.get("tier") == "premier" for j in x.get("joined") or [] if j.get("how") == "playoff_win")
    desc = (f"{latest.get('label', '')}の高校サッカー（U-18）プレミアリーグ・プリンスリーグ全{len(L)}リーグの昇格・降格を1ページに。"
            f"プレミア参入戦（プレーオフ）全試合の結果とプレミア昇格{n_up}チーム、各地域のプリンス参入戦の全スコア、"
            f"去年と今年の顔ぶれを並べて比べられます。")
    if prog:
        ent = (prog[0].get("playoff") or {}).get("entrants") or []
        tot = sum(int(x.get("slots", 0)) for x in ent)
        got = sum(len(x.get("teams") or []) for x in ent)
        head = f"{prog[0].get('label', '')}は進行中"
        if ent:
            head += f"（プレミア参入戦の出場{got}／{tot}チーム決定）"
        desc = head + "。" + desc
    legend = "".join([tag("u", "昇格"), tag("d", "降格"), tag("n", "県リーグから昇格"),
                      tag("p", "PO＝プレーオフ出場（昇格ならず）"), tag("x", "EAST・WESTの振り分け変更")])
    slug_all = {x["name"]: x["slug"] for S in seasons for x in S.get("leagues") or []}
    body = "\n".join(build_season(S, slug_all) for S in seasons)

    html = (TEMPLATE
            .replace("__GA__", GA_ID).replace("__AD__", ADSENSE_CLIENT).replace("__DOMAIN__", DOMAIN)
            .replace("__TITLE__", e(title)).replace("__DESC__", e(desc))
            .replace("__CANON__", f"{DOMAIN}{PATH}")
            .replace("__SCHEMA__", build_schema(title, desc))
            .replace("__CSS__", CSS)
            .replace("__LEGEND__", legend)
            .replace("__SEASONS__", body))

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    (OUTPUT_DIR / "index.html").write_text(html, encoding="utf-8")
    print(f"  [OK] {PATH} を生成（{len(seasons)}シーズン・最新 {latest.get('label', '')}・{len(L)}リーグ）")
    update_sitemap()
    return 0


if __name__ == "__main__":
    sys.exit(main())
