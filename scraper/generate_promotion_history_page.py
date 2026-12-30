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
ENDED = "活動終了"          # チームの活動終了（例：JFAアカデミー福島U-18＝2023年度で男子の活動終了）。降格には数えない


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


_SUFFIX_RE = re.compile(r"\s*(2nd|3rd|セカンド|サード|\(B\)|（B）|B)$")


def same_team_key(name):
    """年をまたいだ表記ゆれの吸収用。（チームページの id か正規化した名前, 2nd/3rd/B の別）を返す。
    2nd・(B) などは親チームと別のチームなので、末尾の別は必ず残す。"""
    n = str(name)
    m = _SUFFIX_RE.search(n)
    suf = ""
    if m:
        suf = {"セカンド": "2nd", "サード": "3rd", "(B)": "B", "（B）": "B"}.get(m.group(1), m.group(1))
        n = n[:m.start()]
    tmap = glp.get_team_profile_map()
    tid = tmap.get(n) or glp._TEAM_PROFILE_NORM_CACHE.get(glp._norm_team_key(n))
    return (tid or glp._norm_team_key(n), suf)


def playoff_statuses(P):
    """進行中の season の playoff.blocks から、各チームの状態（win / r2 / lose）を返す。"""
    st = {}
    for b in (P or {}).get("blocks") or []:
        for m in b.get("r1") or []:
            if m.get("score") and m.get("winner") in ("home", "away"):
                w = _winner_name(m)
                l = m["away"] if m["winner"] == "home" else m["home"]
                st[w] = "r2"
                st[l] = "lose"
        f = b.get("final")
        if f and f.get("score") and f.get("winner") in ("home", "away"):
            w = _winner_name(f)
            l = f["away"] if f["winner"] == "home" else f["home"]
            st[w] = "win"
            st[l] = "lose"
    return st


def self_check(seasons):
    errors = []
    # 次の年の確定済み season（「2024-2025」の次＝「2025-2026」）。leagues の続き具合の点検に使う
    done_by_start = {str(S.get("id", "")).split("-")[0]: S for S in seasons if not is_in_progress(S)}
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
        #   次の年の season が yml にあれば、その prev（最終順位）と突き合わせる（過去の年・凍結後の年）。
        #   無ければ data/league_matches の今の順位表と突き合わせる（いちばん新しい確定年）。
        nxt = None if prog else done_by_start.get(end_year)
        if nxt:
            nl = {x["name"]: x for x in nxt.get("leagues") or []}
            for x in L:
                mine = {t["team"] for t in x["prev"] if not t.get("to")} | {t["team"] for t in x.get("joined") or []}
                y = nl.get(x["name"])
                if not y:
                    errors.append(f"[{sid}] {x['name']}：次の年（{nxt['id']}）の season にこのリーグが無い")
                    continue
                theirs = {t["team"] for t in y["prev"]}
                if mine != theirs:
                    # 年によって表記が違う（「青森山田2nd」と「青森山田セカンド」など）。同じチームと分かるものは同じとみなす
                    a_only = {same_team_key(t): t for t in mine - theirs}
                    b_only = {same_team_key(t): t for t in theirs - mine}
                    for k in set(a_only) & set(b_only):
                        print(f"  [点検A・表記ゆれ] {sid} {x['name']}：{a_only[k]} ＝ 次の年の {b_only[k]}")
                    ra = sorted(v for k, v in a_only.items() if k not in b_only)
                    rb = sorted(v for k, v in b_only.items() if k not in a_only)
                    if ra or rb or len(mine) != len(theirs):
                        errors.append(f"[{sid}] {x['name']}：次の年の prev と違う　こちらだけ {ra} ／ 次の年だけ {rb}")
            for name, y in nl.items():
                if y["prev"] and name not in {x["name"] for x in L}:
                    errors.append(f"[{sid}] 次の年（{nxt['id']}）の {name} に prev があるのに、この年にリーグが無い")
        for x in ([] if (prog or nxt) else L):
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
                if not to or to in (PREF_LEAGUE, ENDED):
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
                    # 進行中で2回戦が未実施でも、1回戦が終わっていて対戦カードが入っていれば勝者一致を点検
                    r1_done = [m for m in b.get("r1") or [] if m.get("score") and m.get("winner") in ("home", "away")]
                    if f.get("home") and f.get("away") and len(r1_done) == len(b.get("r1") or []) and r1_done:
                        r1w = {_winner_name(m) for m in r1_done}
                        if not r1w <= {f["home"], f["away"]}:
                            errors.append(f"[{sid}] プレーオフ{b['block']}：1回戦の勝者が2回戦（未実施）の対戦カードと合わない")
                    f = None
                if f:
                    check_match(f, f"[{sid}] プレーオフ{b['block']} 決勝", errors)
                    champs.add(_winner_name(f))
                    r1w = {_winner_name(m) for m in b.get("r1") or []}
                    # 4ブロック制は「1回戦の勝者2チーム」が決勝。6ブロック制（2021・2022）は1回戦の勝者＋シードのチーム
                    if not r1w <= {f["home"], f["away"]}:
                        errors.append(f"[{sid}] プレーオフ{b['block']}：1回戦の勝者が決勝（2回戦）に出ていない")
            if not prog:
                prem = [x for x in L if x.get("tier") == "premier"]
                prem_stay = {t["team"] for x in prem for t in x["prev"] if not t.get("to")}
                prem_all = {t["team"] for x in prem for t in x["prev"]}
                up = {j["team"] for x in prem for j in x.get("joined") or [] if j.get("how") == "playoff_win"}
                # プレミア所属のチームがブロックを勝った年（2022 の市立船橋）は「残留」なので昇格から除く
                if champs - prem_stay != up:
                    errors.append(f"[{sid}] プレーオフ：ブロック勝者（残留を除く） {sorted(champs - prem_stay)} とプレミア昇格 {sorted(up)} が違う")
                ent = set()
                for b in P.get("blocks") or []:
                    for m in (b.get("r1") or []) + ([b["final"]] if b.get("final") else []):
                        ent |= {m.get("home"), m.get("away")}
                ent = {t for t in ent if t} - prem_all
                po = {t["team"] for x in L if x.get("tier") != "premier"
                      for t in x["prev"] if t.get("how") in ("playoff", "playoff_win")}
                if ent != po:
                    errors.append(f"[{sid}] プレーオフ：出場チーム（プレミア所属を除く）と how: playoff／playoff_win が違う　"
                                  f"試合だけ {sorted(ent - po)} ／ 印だけ {sorted(po - ent)}")

        # C・E. プリンス参入戦
        for R in S.get("prince_playoffs") or []:
            reg = R["region"]
            if R.get("none"):
                continue
            r_prog = prog and R.get("status") == "in_progress"
            dec = []
            for rd in R.get("rounds") or []:
                for i, m in enumerate(rd.get("matches") or [], 1):
                    if r_prog and not m.get("score"):
                        continue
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
# 進行中の season：いまの順位から「確定／暫定」を組み立てる（2026-11-30 追加）
# ------------------------------------------------------------
# 順位は毎日変わるので yml には書かず、毎回 data/league_matches と data/league_zones.yml から計算する。
# 判定は Cowork の build_provisional.py（2026-11-30）と同じ：
#   参入戦へ … promotion_history.yml の entrants に載っていれば確定。いまの順位で出場圏なら暫定（セカンドチームは飛ばす）
#   降格・1部⇔2部 … ①残り試合を全部勝っても／負けても枠の内外が動かない（同勝点になりうるなら確定にしない）
#                   かつ ②その枠が league_zones.yml で confidence: confirmed → 確定。それ以外は暫定
#   降格枠が league_zones.yml に無いリーグ … 何も付けない
ZONES_FILE = BASE_DIR / "data" / "league_zones.yml"
# セカンドチームの見分け（league_zones の skipSecondTeams 用）。build_provisional.py と同じ式
_SECOND_RE = re.compile(r"(2nd|3rd|セカンド|\(B\)|（B）|B$)")


def _prov_dest(name, ztype, label):
    if ztype == "relegation":
        if name.startswith("プレミア"):
            return "プリンスリーグ"
        if "2部へ" in label:
            return name.replace("1部", "2部")
        return PREF_LEAGUE
    return name.replace("2部", "1部")


def build_provisional(S, seasons, errors):
    """進行中の season S の「いまの見通し」を返す（作れないときは None）。
    返り値：{"as_of": "YYYY-MM-DD", "leagues": [...]}。leagues の形は build_provisional.py の出力と同じ
    （prev＝いまの順位の順に team/rank/pts/played と how/zone/to/certainty、joined＝2027年に入ることが決まったチーム）。
    データの食い違い（出場決定なのに圏外・枠を超える 等）は errors に入れる（＝ページを書き換えずに止まる）。"""
    sid = S.get("id", "?")
    prev_year = str(sid).split("-")[0]
    done = [x for x in seasons if not is_in_progress(x) and x.get("leagues")]
    if not done:
        return None
    try:
        Z = (yaml.safe_load(ZONES_FILE.read_text(encoding="utf-8")) or {}).get("leagues") or {}
    except Exception as ex:          # 色分けの定義が読めないときは見通しを出さない（ほかの部分はそのまま）
        print(f"  [WARN] {ZONES_FILE.name} が読めないので {sid} の見通しは出さない：{ex}")
        return None
    P = S.get("playoff") or {}
    ent_by = {x["league"]: [t["team"] for t in x.get("teams") or []] for x in P.get("entrants") or []}
    decided = {t for v in ent_by.values() for t in v}
    po_st = playoff_statuses(P)
    out = []
    for base in done[0]["leagues"]:          # リーグの並びと地域は、いちばん新しい確定年と同じ
        slug, name = base["slug"], base["name"]
        f = LM_DIR / f"{slug}.json"
        if not f.exists():
            print(f"  [WARN] {sid} の見通し：{f.name} が無いので {name} は飛ばす")
            continue
        d = json.loads(f.read_text(encoding="utf-8"))
        if str(d.get("season")) != prev_year:
            print(f"  [WARN] {sid} の見通し：{f.name} は {d.get('season')} 年なので {name} は飛ばす")
            continue
        st = d.get("official_standings") or []
        rem = {t["team"]: 0 for t in st}
        md_left, last_day, odd = set(), "", []
        for m in d.get("matches") or []:
            if m.get("hs") is None:
                md_left.add(m.get("md"))
                last_day = max(last_day, str(m.get("date") or ""))
                for k in ("home", "away"):
                    if m.get(k) in rem:
                        rem[m[k]] += 1
                    else:
                        odd.append(m.get(k))
        if odd:
            # 試合と順位表でチーム名が合わない＝残り試合が数えられない。このリーグは計算での「確定」を出さない
            print(f"  [WARN] {sid} の見通し：{name} の試合のチーム名が順位表に無い {sorted(set(map(str, odd)))}（このリーグは確定を出さない）")
        pt = {t["team"]: t.get("pts", t.get("points", 0)) for t in st}
        mx = {t: pt[t] + 3 * rem[t] for t in pt}
        n = len(st)

        def sure_top(tm, r):        # 必ず r 位以内（同勝点になりうるなら不可）
            return not odd and sum(1 for o in pt if o != tm and mx[o] >= pt[tm]) <= r - 1

        def sure_bottom(tm, k):     # 必ず下から k 位以内
            return not odd and sum(1 for o in pt if o != tm and pt[o] <= mx[tm]) <= k - 1

        rows = {t["team"]: {"team": t["team"], "rank": t["rank"], "pts": pt[t["team"]], "played": t.get("played")} for t in st}
        for z in (Z.get(slug) or {}).get("zones") or []:
            ty = z.get("type")
            if ty not in ("playoff", "relegation", "promotion"):
                continue
            if z.get("ranks"):
                ranks = list(z["ranks"])
            else:
                ranks = []
                for t in st:
                    if len(ranks) >= int(z.get("slots", 0)):
                        break
                    if z.get("skipSecondTeams") and _SECOND_RE.search(t["team"]):
                        continue
                    ranks.append(t["rank"])
            zc = z.get("confidence") == "confirmed"
            for t in st:
                if t["rank"] not in ranks:
                    continue
                r = rows[t["team"]]
                if ty == "playoff":
                    r["how"] = "playoff"
                    r["certainty"] = "confirmed" if t["team"] in decided else "provisional"
                    if t["team"] in po_st:
                        r["po_status"] = po_st[t["team"]]
                    if t["team"] not in decided and sure_top(t["team"], int(z.get("slots", 0))):
                        print(f"  [点検] {name} の {t['team']}：勝点の計算では出場圏が動かないが、出場決定（entrants）にはまだ無い")
                else:
                    k = n - min(ranks) + 1
                    math = sure_bottom(t["team"], k) if ty == "relegation" else sure_top(t["team"], max(ranks))
                    r["to"] = _prov_dest(name, ty, z.get("label", ""))
                    r["zone"] = "down" if ty == "relegation" else "up"
                    r["certainty"] = "confirmed" if (math and zc) else "provisional"
        miss = [t for t in ent_by.get(name, []) if rows.get(t, {}).get("how") != "playoff"]
        if miss:
            errors.append(f"[{sid}] 見通し：{name} の {miss} は参入戦の出場決定（entrants）なのに、いまの順位で出場圏にいない")
        left = sum(rem.values()) // 2
        L = {"slug": slug, "name": name}
        L.update({"tier": "premier"} if base.get("tier") == "premier" else {"region": base.get("region")})
        per_team = sorted(v for v in rem.values() if v)   # 1チームあたりの残り試合数（0のチームは除く）
        L.update({"finished": left == 0, "remaining_matches": left, "remaining_rounds": len(md_left),
                  "per_team": per_team, "teams_total": len(rem),
                  "last_day": last_day, "updated": str(d.get("lastUpdated", ""))[:10],
                  "prev": list(rows.values()), "joined": []})
        out.append(L)
    if not out:
        return None
    by = {x["name"]: x for x in out}
    # 確認済みの新加入（yml の joined_confirmed）
    for j in S.get("joined_confirmed") or []:
        dst = by.get(j.get("league"))
        if not dst:
            errors.append(f"[{sid}] joined_confirmed：{j.get('team')} の行き先「{j.get('league')}」がリーグに無い")
            continue
        item = {"team": j["team"], "certainty": "confirmed"}
        if j.get("from_pref"):
            item["from_pref"] = j["from_pref"]
        else:
            item["from"] = j.get("from", "")
            src = by.get(item["from"])
            row = next((r for r in (src or {}).get("prev", []) if r["team"] == j["team"]), None)
            if not row:
                errors.append(f"[{sid}] joined_confirmed：{j['team']} が {item['from']} の順位表に無い")
                continue
            # yml に書いた確認済みの事実を正とする（勝点の計算で確定できない枠＝standard・同勝点でも「確定」にする）
            row["to"] = dst["name"]
            row["zone"] = "up" if ("2部" in src["name"] and "1部" in dst["name"]) else "down"
            row["certainty"] = "confirmed"
            row.pop("how", None)
        dst["joined"].append(item)
    # 当サイトの予想（yml の forecast.moves）：順位と枠からは計算できない移動だけ。確定・暫定がすでにある行には書けない
    for mv in (S.get("forecast") or {}).get("moves") or []:
        src = by.get(mv.get("from"))
        row = next((r for r in (src or {}).get("prev", []) if r["team"] == mv.get("team")), None)
        if not row or (mv.get("to") != PREF_LEAGUE and mv.get("to") not in by):
            errors.append(f"[{sid}] forecast：{mv.get('team')}（{mv.get('from')}→{mv.get('to')}）のチームかリーグが見つからない")
            continue
        if row.get("to") or row.get("how"):
            errors.append(f"[{sid}] forecast：{mv['team']} には、順位や確認済みの行き先がすでにある（forecast から消す）")
            continue
        row["to"] = mv["to"]
        row["zone"] = "up" if ("2部" in src["name"] and "1部" in mv["to"]) else "down"
        row["certainty"] = "forecast"
    # リーグ間の移動で確定したもの（1部⇔2部）は、行き先のリーグの「入ることが決まったチーム」にも出す
    for x in out:
        for r in x["prev"]:
            to = r.get("to")
            if to in by and r.get("certainty") == "confirmed" and not any(j["team"] == r["team"] for j in by[to]["joined"]):
                by[to]["joined"].append({"team": r["team"], "from": x["name"], "certainty": "confirmed"})
    # 参入戦の出場：決定＋出場圏が枠を超えていないか
    for x in P.get("entrants") or []:
        lx = by.get(x["league"])
        if lx:
            k = sum(1 for r in lx["prev"] if r.get("how") == "playoff")
            if k > int(x.get("slots", 0)):
                errors.append(f"[{sid}] 見通し：{x['league']} の参入戦の出場（決定＋出場圏）が {k} で、{x.get('slots')} 枠を超えている")
    as_of = max((x["updated"] for x in out if x["updated"]), default="")
    return {"as_of": as_of, "leagues": out,
            "next": build_next(S, out, errors) if S.get("forecast") else None}


def build_next(S, leagues, errors):
    """来年の予想チーム一覧。残るチーム＋上のリーグから降りるチーム＋下から上がるチームを、見通しの行から組み立てる。
    返り値：{"premier_up": [...], "leagues": [{name, slug, region/tier, teams, out, sure}]}
    teams の各行＝{team, src, sure}（src は入ってくるチームだけ）。人数が合わないときは errors に入れて止める。"""
    sid = S.get("id", "?")
    res, prem_up = [], []
    for x in leagues:
        above, stay, below, gone = [], [], [], []
        for r in x["prev"]:
            if r.get("po_status") == "win":
                prem_up.append({"team": r["team"], "from": x["name"]})
                gone.append({"team": r["team"], "to": "プレミア", "sure": True})
            elif r.get("to"):
                gone.append({"team": r["team"], "to": r["to"], "sure": r["certainty"] == "confirmed"})
            else:
                stay.append({"team": r["team"], "sure": True})
        have = set()
        for j in x["joined"]:
            have.add(j["team"])
            if j.get("from_pref"):
                below.append({"team": j["team"], "src": f"{j['from_pref']}から昇格", "sure": True})
            elif j["from"].startswith("プレミア"):
                above.append({"team": j["team"], "src": "プレミアから降格", "sure": True})
            elif "2部" in j["from"]:
                below.append({"team": j["team"], "src": "2部から昇格", "sure": True})
            else:
                above.append({"team": j["team"], "src": "1部から降格", "sure": True})
        for y in leagues:                      # まだ決まっていない1部⇔2部の移動
            for r in y["prev"]:
                if r.get("to") == x["name"] and r["team"] not in have:
                    (below if r["zone"] == "up" else above).append(
                        {"team": r["team"], "src": "2部から昇格" if r["zone"] == "up" else "1部から降格", "sure": False})
        teams = above + stay + below
        n = {"name": x["name"], "slug": x["slug"], "teams": teams, "out": gone,
             "sure": all(t["sure"] for t in teams + gone)}
        n.update({"tier": "premier"} if x.get("tier") == "premier" else {"region": x.get("region")})
        res.append(n)
        if x.get("tier") != "premier" and len(teams) != len(x["prev"]):
            errors.append(f"[{sid}] 予想一覧：{x['name']} が {len(teams)} チーム（今年は {len(x['prev'])}）")
    p_now = sum(len(x["prev"]) for x in leagues if x.get("tier") == "premier")
    p_next = sum(len(x["teams"]) for x in res if x.get("tier") == "premier") + len(prem_up)
    if p_now != p_next:
        errors.append(f"[{sid}] 予想一覧：プレミアが計 {p_next} チーム（今年は {p_now}）")
    seen = [t["team"] for x in res for t in x["teams"]] + [t["team"] for t in prem_up]
    dup = sorted({t for t in seen if seen.count(t) > 1})
    if dup:
        errors.append(f"[{sid}] 予想一覧：2つのリーグに入っているチーム {dup}")
    return {"premier_up": prem_up, "leagues": res, "total": len(seen)}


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
    sc = (e(m["score"])
          + ("<br><span class='prh-sub'>延長</span>" if m.get("et") else "")
          + (f"<br><span class='prh-sub'>PK {e(m['pk'])}</span>" if m.get("pk") else ""))
    h = (f"<span class='prh-a {'prh-win' if hw else 'prh-lose'}'>{team(m['home'])}"
         f"<br><span class='prh-sub'>{e(m.get('home_slot', ''))}</span></span>")
    a = (f"<span class='{'prh-lose' if hw else 'prh-win'}'>{team(m['away'])}"
         f"<br><span class='prh-sub'>{e(m.get('away_slot', ''))}</span></span>")
    return f"<div class='prh-m{' prh-fin' if fin else ''}'>{h}<span class='prh-sc'>{sc}</span>{a}</div>"


def match_prince(m, dec):
    if not m.get("score"):
        when = e(str(m.get("when") or "vs"))

        def nm0(t, slot):
            return f"<span>{team(t)}</span> <span class='prh-sub'>{e(slot)}</span>"
        return (f"<div class='prh-mm{' prh-dec' if dec else ''}'><span class='prh-a'>{nm0(m['home'], m.get('home_slot', ''))}</span>"
                f"<span class='prh-sc prh-when'>{when}</span><span>{nm0(m['away'], m.get('away_slot', ''))}</span></div>")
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


def render_blocks(blocks, out, ups=None, r1_label="1回戦", final_label="決勝"):
    """ups＝プレミアへ昇格したチームの集合。ブロック勝者が入っていなければ「残留」（プレミア所属が勝った年）。
    None のとき（進行中の年）は勝者＝昇格として扱う。"""
    w = out.append
    for b in blocks:
        f = b.get("final")
        champ = ""
        if f and f.get("score") and f.get("winner"):
            cw = _winner_name(f)
            champ = f"　{team(cw)}{tag('u', '昇格') if ups is None or cw in ups else tag('x', '残留')}"
        w(f"<div class='prh-card'><h4>{e(b['block'])}ブロック{champ}</h4>"
          f"<p class='prh-rd'>{e(r1_label)}</p>")
        for m in b.get("r1") or []:
            w(match_premier(m))
        w((f"<p class='prh-rd'>{e(final_label)}</p>" + match_premier(f, True) if f else "") + "</div>")


def ptag(kind, text, certainty="confirmed"):
    """確定＝塗りつぶしの札／暫定＝枠線だけの札（文字の後ろに「（暫定）」）"""
    if certainty == "confirmed":
        return tag(kind, text)
    lb = "予想" if certainty == "forecast" else "暫定"
    return f'<span class="prh-tg prh-{kind} prh-pv">{e(text)}（{lb}）</span>'


def _jdate(s):
    """2026-11-30 → 11月30日"""
    m = re.fullmatch(r"(\d{4})-(\d{1,2})-(\d{1,2})", str(s or ""))
    return f"{int(m.group(2))}月{int(m.group(3))}日" if m else str(s or "")


def _playoff_when(P):
    """「2026年12月11日（金）・13日（日）／広島」→（"12月11日・13日", "広島", "12月13日"）。読めなければ None"""
    m = re.search(r"(\d{1,2})月(\d{1,2})日[^・／]*・(\d{1,2})日[^／]*／?\s*(.*)$", str(P.get("dates") or ""))
    if not m:
        return None
    mo, d1, d2, place = m.groups()
    return f"{mo}月{d1}日・{d2}日", place.strip(), f"{mo}月{d2}日"


def _prince_po_range(S):
    """upcoming のうち地域の参入戦（プレミア参入戦以外）の日付から「12月12日〜23日」を作る。読めなければ空"""
    days = []
    for u in S.get("upcoming") or []:
        if "の参入戦" not in str(u.get("text", "")):      # 「東海の参入戦」など。「プレミア参入戦」は数えない
            continue
        m = re.match(r"\s*(\d{1,2})/(\d{1,2})(.*)$", str(u.get("date", "")))
        if not m:
            continue
        mo = int(m.group(1))
        days.append((mo, int(m.group(2))))
        days += [(mo, int(x)) for x in re.findall(r"[・〜～](\d{1,2})", m.group(3))]
    if not days:
        return ""
    a, b = min(days), max(days)
    return f"{a[0]}月{a[1]}日〜{b[1]}日" if a[0] == b[0] else f"{a[0]}月{a[1]}日〜{b[0]}月{b[1]}日"


def _left_label(x):
    """カードの「残り◯試合」は1チームあたりの数で書く（リーグ全体の試合数ではない）"""
    pt = x.get("per_team") or []
    if not pt:
        return f"残り{x['remaining_matches']}試合"
    hi = max(pt)
    if len(pt) == x.get("teams_total"):          # 全チームに残り試合がある
        return f"各チーム残り{hi}試合" if min(pt) == hi else f"各チーム残り{min(pt)}〜{hi}試合"
    return f"{len(pt)}チームが残り{hi}試合" if min(pt) == hi else f"{len(pt)}チームが残り{min(pt)}〜{hi}試合"


def sec_provisional(c, out, prov):
    """進行中の season の「いまの見通し」：冒頭の注意書き → 1.プレミア → 2.参入戦の出場チーム（＋組み合わせ）
    → 3.地域ごと → 4.全リーグの順位と行き先。見本＝Cowork の preview_provisional.html（2026-11-30）"""
    S = c.S
    w = out.append
    L = prov["leagues"]
    P = S.get("playoff") or {}
    po_st = playoff_statuses(P)
    when = _playoff_when(P)
    y0, y1 = (str(S.get("id", "")).split("-") + ["", ""])[:2]
    prem = [x for x in L if x.get("tier") == "premier"]
    last_prem = max((x["last_day"] for x in prem if x.get("last_day")), default="")
    chg = f"（{_jdate(last_prem)}）" if last_prem else (f"（{when[2]}）" if when else "")
    stay_lg = f"<span>{tag('x', '残留')} PO敗退</span>" if "lose" in po_st.values() else ""
    fc_lg = f"<span>{ptag('d', '降格', 'forecast')} 当サイトの予想</span>" if (S.get("forecast") or {}).get("moves") else ""
    w(f"<div class='prh-banner'><b>{e(_jdate(prov['as_of']))}時点の順位で作った「いまの見通し」です。</b><br>"
      f"<span class='prh-sub'>塗りつぶしの札＝もう決まったこと。枠線だけの札（暫定）＝このままの順位で終わり、通常の枠どおりなら、の見通し。"
      f"降格するチームの数は、プレミアリーグとの入れ替え結果{e(chg)}で変わることがあります。</span>"
      f"<div class='prh-legend prh-blg'><span>{ptag('d', '降格')} 決まり</span><span>{ptag('d', '降格', 'p')} 見通し</span>"
      f"{fc_lg}<span>{ptag('p', '参入戦へ')} 出場決定</span><span>{ptag('p', '参入戦へ', 'p')} 出場圏</span>{stay_lg}</div></div>")

    # ① プレミアリーグの入れ替わり
    down = [(t, x) for x in prem for t in x["prev"] if t.get("zone") == "down"]
    per = sorted({t["rank"] for t, _ in down})
    per_s = "・".join(f"{r}位" for r in per)
    w("<h3 class='prh-h3'>1. プレミアリーグの入れ替わり</h3><div class='prh-grid prh-g2'>")
    w(f"<div class='prh-card prh-down'><h4>プレミアから降格（各リーグ{e(per_s)}の計{len(down)}チーム）</h4>")
    for t, x in down:
        cf = t["certainty"] == "confirmed"
        dest = f" → {c.league(t['to'])}" if cf and t.get("to") != "プリンスリーグ" else ""
        w(f"<div class='prh-row'><span>{team(t['team'])} {ptag('d', '決まり' if cf else '降格圏', t['certainty'])}</span>"
          f"<span class='prh-sub'>{e(short(x['name']))}{t['rank']}位（勝点{t['pts']}）{dest}</span></div>")
    if prem and all(x["finished"] for x in prem):
        w("<p class='prh-note'>EAST・WESTとも全日程終了。</p>")
    elif prem:
        rr = sorted({x["remaining_rounds"] for x in prem if not x["finished"]})
        ld = f"（最終節は{_jdate(last_prem)}）" if last_prem else ""
        lbl = "EAST・WESTとも" if len(prem) > 1 and len(rr) == 1 and not any(x["finished"] for x in prem) else ""
        rs = f"残り{rr[0]}節" if len(rr) == 1 else "残り" + "・".join(f"{short(x['name'])}{x['remaining_rounds']}節" for x in prem if not x["finished"])
        w(f"<p class='prh-note'>{e(lbl + rs + ld)}。</p>")
    n_up = len(P.get("blocks") or []) or (sum(int(x.get("slots", 0)) for x in P.get("entrants") or []) // 4)
    w(f"</div><div class='prh-card prh-up'><h4>プレミアへ昇格（{n_up}チーム）</h4>")
    champs = [_winner_name(b["final"]) for b in P.get("blocks") or [] if (b.get("final") or {}).get("score") and b["final"].get("winner")]
    for cw in champs:
        w(f"<div class='prh-row'><span>{team(cw)} {tag('u', '決まり')}</span><span class='prh-sub'>プレミア参入戦で昇格</span></div>")
    if len(champs) < n_up:
        r2_n = sum(1 for v in po_st.values() if v == "r2")
        if r2_n and when:
            rest = n_up - len(champs)
            prefix = f"残り{rest}枠は" if champs else ""
            w(f"<p class='prh-lead'>{prefix}{e(when[2])}のプレミア参入戦 2回戦（{e(when[1])}）で決まります（{r2_n}チームが進出）。組み合わせは下の2.のとおりです。</p>")
        else:
            ws = f"{when[0]}のプレミア参入戦（{when[1]}）" if when else "プレミア参入戦"
            w(f"<p class='prh-lead'>{e(ws)}で決まります。出場{sum(int(x.get('slots', 0)) for x in P.get('entrants') or [])}チームは下の2.のとおりです。</p>")
    w("</div></div>")

    # ② プレミア参入戦の出場チーム（今までの出場チームの表と1つにまとめたもの）
    ent = P.get("entrants") or []
    if ent:
        by = {x["name"]: x for x in L}
        tot = sum(int(x.get("slots", 0)) for x in ent)
        got = sum(len(x.get("teams") or []) for x in ent)
        w(f"<h3 class='prh-h3'>2. プレミア参入戦（プレーオフ）の出場チーム（{got} ／ {tot} 決定）</h3>"
          f"<p class='prh-lead'>{e(P.get('dates', ''))}。{tot}枠のうち{got}枠が決定。"
          f"{'残りは、いまの順位で出場圏にいるチームを枠線だけの札（暫定）で示しています。' if got < tot else ''}</p>"
          f"<div class='prh-grid prh-g2 prh-ent'>")
        for x in ent:
            have = [t["team"] for t in x.get("teams") or []]
            pv = [t["team"] for t in (by.get(x["league"]) or {}).get("prev", [])
                  if t.get("how") == "playoff" and t["certainty"] != "confirmed" and t["team"] not in have]

            def fmt_ent(t):
                ps = po_st.get(t)
                if ps == "win":
                    return f"<b>{team(t)}</b>{tag('u', '昇格')}"
                if ps == "r2":
                    return f"<b>{team(t)}</b>{tag('p', '2回戦へ')}"
                if ps == "lose":
                    return f"<span class='prh-lose'>{team(t)}</span>{tag('x', '残留')}"
                return f"<b>{team(t)}</b>"

            names = "、".join(fmt_ent(t) for t in have)
            names += "".join(f" {ptag('p', t, 'p').replace(e(t), team(t), 1)}" for t in pv)
            rest = int(x.get("slots", 0)) - len(have) - len(pv)
            if rest > 0:
                names += f"{'　' if names else ''}<span class='prh-sub'>あと{rest}枠</span>"
            w(f"<div class='prh-row prh-entrow'><span class='prh-sub'>{c.league(x['league'])}（{x.get('slots')}枠）</span>"
              f"<span class='prh-r'>{names}</span></div>")
        w("</div>")
    blocks = P.get("blocks") or []
    if blocks:
        w("<h4 class='prh-h4'>組み合わせと結果</h4><div class='prh-grid prh-g2'>")
        render_blocks(blocks, out, None, P.get("r1_label") or "1回戦", P.get("final_label") or "決勝")
        w("</div>")
    else:
        w("<p class='prh-note'>組み合わせの発表後、ブロックごとの勝ち上がりをここに載せます。</p>")
    if P.get("source"):
        w(f"<p class='prh-note'>出典：<a href='{e(P['source'])}' rel='noopener' target='_blank'>{e(P.get('name', 'JFA'))}（JFA）</a></p>")

    # ③ 地域ごとの入れ替わり
    w("<h3 class='prh-h3'>3. 地域ごとの入れ替わり（プリンスリーグ）</h3><div class='prh-grid prh-g2'>")
    regions = []
    for x in L:
        if x.get("region") and x["region"] not in regions:
            regions.append(x["region"])
    for r in regions:
        xs = [x for x in L if x.get("region") == r]
        links = "・".join(c.league(x["name"]) for x in xs)
        w(f"<div class='prh-card'><h4>{e(r)}<span class='prh-sub prh-lg'>{links}</span></h4>")

        def line(lbl, kind, sel):
            for cc in ("confirmed", "provisional", "forecast"):
                arr = [nm for nm, k in sel if k == cc]
                if arr:
                    w(f"<div class='prh-row'><span>{ptag(kind, lbl, cc)}</span><span class='prh-r'>{'、'.join(arr)}</span></div>")
        line("プレミアへ昇格", "u", [(team(t["team"]), "confirmed") for x in xs for t in x["prev"] if t.get("how") == "playoff" and t.get("po_status") == "win"])
        line("プレミア参入戦（2回戦へ）", "p", [(team(t["team"]), "confirmed") for x in xs for t in x["prev"] if t.get("how") == "playoff" and t.get("po_status") == "r2"])
        line("プレミア参入戦へ", "p", [(team(t["team"]), t["certainty"]) for x in xs for t in x["prev"] if t.get("how") == "playoff" and not t.get("po_status")])
        line("残留（PO敗退）", "x", [(team(t["team"]), "confirmed") for x in xs for t in x["prev"] if t.get("how") == "playoff" and t.get("po_status") == "lose"])
        line("プレミアから降格", "d", [(team(t["team"]), t["certainty"]) for x in xs for t in x["joined"] if str(t.get("from", "")).startswith("プレミア")])
        line("2部から1部へ", "u", [(team(t["team"]), t["certainty"]) for x in xs for t in x["prev"] if t.get("zone") == "up"])
        line("1部から2部へ", "d", [(team(t["team"]), t["certainty"]) for x in xs for t in x["prev"] if t.get("zone") == "down" and "2部" in t["to"]])
        line("県リーグから昇格", "n", [(f"{team(t['team'])}（{e(t['from_pref'])}）", t["certainty"]) for x in xs for t in x["joined"] if t.get("from_pref")])
        line("県リーグへ降格", "d", [(team(t["team"]), t["certainty"]) for x in xs for t in x["prev"] if t.get("to") == PREF_LEAGUE])
        nz = [short(x["name"]) for x in xs if not any(t.get("zone") == "down" for t in x["prev"])]
        if nz:
            w(f"<p class='prh-note'>{e('・'.join(nz))}の降格枠は、年によって数が変わり断定できないため載せていません。</p>")
        w("</div>")
    rng = _prince_po_range(S)
    w(f"</div><p class='prh-note'>県リーグから上がるチームは、各地域の参入戦{e('（' + rng + '）' if rng else '')}で決まります。</p>")

    # ④ 全リーグの順位と行き先
    w(f"<h3 class='prh-h3'>4. {e(y0)}年の順位と、いまの時点の行き先（全リーグ）</h3>"
      "<p class='prh-lead'>順位は各リーグの公式順位表（自動更新）です。色の帯が無いチームは、いまの順位なら残留です。</p><div class='prh-grid prh-g2'>")
    for x in L:
        stt = "全日程終了" if x["finished"] else _left_label(x)
        w(f"<div class='prh-card prh-tcard'><h4>{c.league(x['name'])}<span class='prh-st'>{e(stt)}</span></h4>"
          "<table class='prh-tbl'><thead><tr><th class='prh-c-rk'>順位</th><th>チーム</th>"
          "<th class='prh-c-pt'>勝点</th><th class='prh-c-to'>行き先</th></tr></thead><tbody>")
        for t in x["prev"]:
            z, lb, sub_lb = "", "", ""
            if t.get("how") == "playoff":
                ps = t.get("po_status")
                if ps == "win":
                    z, lb = "u", "プレミア昇格"
                elif ps == "r2":
                    z, lb = "p", "PO 2回戦"
                elif ps == "lose":
                    z, lb, sub_lb = "x", "残留", "PO敗退"
                else:
                    z, lb = "p", "参入戦"
            elif t.get("zone") == "down":
                z, lb = "d", ("県リーグ" if t["to"] == PREF_LEAGUE else ("2部" if "2部" in t["to"] else "降格"))
            elif t.get("zone") == "up":
                z, lb = "u", "1部"
            cf = t.get("certainty") == "confirmed"
            cls = f" class='prh-z-{z}{'' if cf else ' prh-zp'}'" if z else ""
            to = (e(lb) + (f"<small>{e(sub_lb)}</small>" if sub_lb else ("" if cf else f"<small>{'予想' if t.get('certainty') == 'forecast' else '見通し'}</small>"))) if z else ""
            w(f"<tr{cls}><td class='prh-c-rk'>{t['rank']}</td><td>{team(t['team'])}</td>"
              f"<td class='prh-c-pt'>{t['pts']}</td><td class='prh-c-to'>{to}</td></tr>")
        w("</tbody></table>")
        if x["joined"]:
            w(f"<p class='prh-rd'>{e(y1)}年に入ることが決まったチーム</p><ul class='prh-join'>")
            for t in x["joined"]:
                if t.get("from_pref"):
                    lb = f"{t['from_pref']}から昇格"
                elif t["from"].startswith("プレミア"):
                    lb = "プレミアから降格"
                elif "2部" in t["from"]:
                    lb = "2部から昇格"
                else:
                    lb = "1部から降格"
                w(f"<li><span>{team(t['team'])}</span><span class='prh-sub'>{e(lb)}</span></li>")
            w("</ul>")
        w("</div>")
    stay_nt = "、灰＝PO敗退で残留" if "lose" in po_st.values() else ""
    w(f"</div><p class='prh-note'>色の帯は行き先（緑＝昇格、赤＝降格、黄＝プレミア参入戦{stay_nt}）。色が薄く「見通し」とある行は、いまの順位のまま終わった場合です。{'「予想」は、枠の数が未発表のリーグの当サイトの予想です。' if (S.get('forecast') or {}).get('moves') else ''}全リーグの順位が確定し、参入戦が終わったら、ほかの年と同じ「前の年と次の年を並べる形」に切り替えます。</p>")


# 見通しの部分だけで使う CSS（進行中の season を載せるページにだけ足す。確定年のページは今までのまま）
CSS_PROV = """
    /* 進行中の枠だけの見た目（2026-11-30 Kei「もう少し見やすく、AIっぽくなく」）：
       影・丸い札・太い枠を減らし、順位表は普通の表＋行き先の色の帯にする */
    .prh-prog{border:none;border-top:3px solid var(--text-dark);border-radius:0;padding:4px 0 8px;background:transparent;}
    .prh-prog .prh-h2{color:var(--text-dark);border-bottom:none;margin:12px 0 4px;font-size:1.3rem;}
    .prh-prog .prh-h3{border-bottom:1px solid var(--border-color);color:var(--text-dark);font-size:1.05rem;margin-top:30px;}
    .prh-prog .prh-card{box-shadow:none;border-radius:4px;}
    .prh-prog .prh-up,.prh-prog .prh-down{border-left-width:3px;}
    .prh-prog .prh-tg{border-radius:3px;font-weight:600;padding:0 5px;}
    .prh-prog .prh-tg.prh-pv{background:transparent!important;border:1px solid currentColor;padding:0 4px;}
    .prh-prog .prh-entrow{border-radius:4px;}
    .prh-banner{border-left:3px solid var(--text-light);background:var(--bg-light,rgba(127,127,127,.08));padding:8px 12px;margin:14px 0 4px;line-height:1.7;font-size:.9rem;}
    .prh-banner .prh-sub{white-space:normal;}
    .prh-blg{margin:6px 0 0;gap:4px 14px;align-items:center;}
    .prh-st{font-size:.74rem;font-weight:400;color:var(--text-light);margin-left:10px;white-space:nowrap;}
    .prh-h4{font-size:.95rem;margin:14px 0 6px;color:var(--text-dark);}
    .prh-tcard{padding:10px 12px;}
    .prh-tbl{width:100%;border-collapse:collapse;font-size:.86rem;font-variant-numeric:tabular-nums;}
    .prh-tbl th{font-size:.72rem;font-weight:400;color:var(--text-light);text-align:left;padding:2px 6px 4px;border-bottom:1px solid var(--border-color);}
    .prh-tbl td{padding:4px 6px;border-bottom:1px solid var(--border-color);}
    .prh-tbl tr:last-child td{border-bottom:none;}
    .prh-tbl .prh-c-rk{width:3.2em;white-space:nowrap;text-align:right;padding-right:8px;color:var(--text-light);border-left:4px solid transparent;}
    .prh-tbl .prh-c-pt{width:3em;text-align:right;}
    .prh-tbl .prh-c-to{width:6.2em;font-size:.78rem;white-space:nowrap;}
    .prh-tbl .prh-c-to small{display:block;font-size:.68rem;color:var(--text-light);line-height:1.2;}
    .prh-tbl tr.prh-z-u td{background:var(--prh-u-bg);}.prh-tbl tr.prh-z-u .prh-c-rk{border-left-color:var(--prh-up-line);}
    .prh-tbl tr.prh-z-d td{background:var(--prh-d-bg);}.prh-tbl tr.prh-z-d .prh-c-rk{border-left-color:var(--prh-down-line);}
    .prh-tbl tr.prh-z-p td{background:var(--prh-p-bg);}.prh-tbl tr.prh-z-p .prh-c-rk{border-left-color:var(--prh-prog-line);}
    .prh-tbl tr.prh-z-x td{background:var(--prh-x-bg);}.prh-tbl tr.prh-z-x .prh-c-rk{border-left-color:var(--prh-mv-line);}
    .prh-tbl tr.prh-z-u .prh-c-to{color:var(--prh-u-fg);}.prh-tbl tr.prh-z-d .prh-c-to{color:var(--prh-d-fg);}.prh-tbl tr.prh-z-p .prh-c-to{color:var(--prh-p-fg);}.prh-tbl tr.prh-z-x .prh-c-to{color:var(--prh-x-fg);}
    .prh-tbl tr.prh-zp td{background:transparent;}
    .prh-tbl tr.prh-zp .prh-c-rk{border-left-style:dotted;}
    .prh-tbl tr:not(.prh-zp) .prh-c-to{font-weight:600;}
    .prh-join{list-style:none;margin:2px 0 0;padding:0;font-size:.86rem;}
    .prh-join li{padding:3px 0;display:flex;justify-content:space-between;gap:8px;border-bottom:1px solid var(--border-color);}
    .prh-join li:last-child{border-bottom:none;}
    .prh-jump{display:flex;flex-wrap:wrap;gap:6px 14px;margin:0 0 12px;font-size:.88rem;}
    .prh-jump a{color:var(--accent-color,#2563eb);padding:4px 0;}
    .prh-card[id^=next-],#next,#decided{scroll-margin-top:80px;}
    .prh-nx{list-style:none;margin:0;padding:0;display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:0 14px;font-size:.88rem;}
    .prh-nx li{padding:5px 0 5px 8px;border-bottom:1px solid var(--border-color);border-left:3px solid transparent;min-width:0;overflow-wrap:anywhere;}
    .prh-nx li.prh-nx-in{border-left-color:var(--prh-up-line);}
    .prh-nx li.prh-nx-dn{border-left-color:var(--prh-down-line);}
    .prh-nx small{display:block;font-size:.74rem;color:var(--text-light);}
    @media(min-width:721px){.prh-nx-wide{grid-column:1/-1;}}
"""


def sec_next(c, out, nx):
    """来年の予想チーム一覧（ページのいちばん上）。リーグごとに全チームを並べ、入ってくるチームに札を付ける"""
    S = c.S
    w = out.append
    y1 = (str(S.get("id", "")).split("-") + [""])[1]
    notes = (S.get("forecast") or {}).get("notes") or {}
    ev = "<span class='prh-tg prh-x prh-pv'>予想</span>"
    groups = []
    for x in nx["leagues"]:
        g = "プレミア" if x.get("tier") == "premier" else x["region"]
        if g not in groups:
            groups.append(g)
    w(f"<h3 class='prh-h3' id='next'>{e(y1)}年の予想チーム一覧（プレミア・プリンス全{nx['total']}チーム）</h3>"
      f"<p class='prh-lead'><b>公式発表の前に、当サイトが作った予想です。</b>{e(_jdate(S.get('as_of')))}時点の最終順位・参入戦の結果と、各リーグのチーム数から組み立てました。"
      f"{ev} の印は、昇格・降格がまだ確かめられていないチームです。協会の発表が出たら直します。</p>")
    w("<p class='prh-jump'>" + "".join(f"<a href='#next-{i}'>{e(g)}</a>" for i, g in enumerate(groups))
      + "<a href='#decided'>昇格・降格の結果へ</a></p>")
    w("<div class='prh-grid prh-g2'>")

    def names(teams):
        w("<ul class='prh-nx'>")
        for t in teams:
            sub = (f"<small>{e(t['src'])}{'' if t['sure'] else ev}</small>") if t.get("src") else ""
            cls = "" if not t.get("src") else (" class='prh-nx-in prh-nx-dn'" if "降格" in t["src"] else " class='prh-nx-in'")
            w(f"<li{cls}>{team(t['team'])}{sub}</li>")
        w("</ul>")

    done = set()
    for x in nx["leagues"]:
        g = "プレミア" if x.get("tier") == "premier" else x["region"]
        aid = "" if g in done else f" id='next-{groups.index(g)}'"
        done.add(g)
        prem = x.get("tier") == "premier"
        if prem:
            st = f"残留{len(x['teams'])}チーム＋昇格組"
        else:
            st = f"{len(x['teams'])}チーム・" + ("顔ぶれは決まり" if x["sure"] else "予想を含む")
        w(f"<div class='prh-card'{aid}><h4>{c.league(x['name'])}<span class='prh-st'>{e(st)}</span></h4>")
        names(x["teams"])
        if x["out"]:
            def dest(t):
                d = t["to"]
                return "県リーグへ" if d == PREF_LEAGUE else ("プレミアへ" if d == "プレミア" else ("1部へ" if "1部" in d and "2部" in x["name"] else ("2部へ" if "2部" in d else f"{d}へ")))
            w("<p class='prh-note'>抜けるチーム：" + "、".join(
                f"{team(t['team'])}（{e(dest(t))}{'' if t['sure'] else '・予想'}）" for t in x["out"]) + "</p>")
        w("</div>")
        if prem and x is [y for y in nx["leagues"] if y.get("tier") == "premier"][-1]:
            w(f"<div class='prh-card prh-nx-wide'><h4>プレミアへ昇格する{len(nx['premier_up'])}チーム<span class='prh-st'>EAST・WESTの振り分けは未発表</span></h4>")
            names([{"team": t["team"], "src": f"{t['from']}から昇格", "sure": True} for t in nx["premier_up"]])
            w("<p class='prh-note'>残留したチームも、振り分けの見直しでEASTとWESTが入れ替わることがあります（2026年の帝京長岡など）。</p></div>")
    w("</div>")
    if notes:
        w("<div class='prh-banner'><b>予想の理由</b>")
        for k, v in notes.items():
            w(f"<br><span class='prh-sub'><b>{e(k)}</b>：{e(v)}</span>")
        w("<br><span class='prh-sub'><b>そのほかの地域</b>：最終順位と、大会要項などの枠の数から計算しています。</span></div>")


def sec_progress(c, out, prov=None):
    """進行中の season（status: in_progress）の枠。結果が出るたびに yml を書き足す。
    prov（いまの順位からの見通し）があれば、確定の事実の下に 1.〜4. を足す。参入戦の出場チームの表は 2. にまとめる。"""
    S = c.S
    w = out.append
    kinds = {"down": ("d", "降格"), "up": ("u", "昇格"), "new": ("n", "県から昇格"), "info": ("p", "参入戦"), "stay": ("x", "残留")}
    as_of = str(S.get("as_of", ""))
    m = re.fullmatch(r"(\d{4})-(\d{1,2})-(\d{1,2})", as_of)
    as_of_j = f"{int(m.group(1))}年{int(m.group(2))}月{int(m.group(3))}日" if m else as_of
    w(f"<p class='prh-lead'>{e(as_of_j)}時点。結果が出るたびに書き足していきます。"
      f"リーグごとの最終順位がすべて出そろったら、ほかの年と同じ形（①〜④）にまとめ直します。</p>")
    if prov and prov.get("next"):
        sec_next(c, out, prov["next"])
        w("<h3 class='prh-h3' id='decided'>昇格・降格の結果</h3>")
    w("<div class='prh-grid prh-g2'>")
    w("<div class='prh-card'><h4>もう決まったこと</h4>")
    for d in S.get("decided") or []:
        k, lb = kinds.get(d.get("kind"), ("x", "決定"))
        w(f"<div class='prh-row prh-dl'><span>{tag(k, lb)}</span><span>{e(d['text'])}</span></div>")
    w("</div><div class='prh-card'><h4>これから決まること</h4>")
    for u in S.get("upcoming") or []:
        w(f"<div class='prh-up-item'><b>{e(u.get('date', ''))}</b><br>{e(u['text'])}</div>")
    w("</div></div>")

    if prov:
        # 見通しがあるとき：終わった地域の参入戦 → 見通し（出場チームの表は見通しの 2. にまとめる）
        sec_prince_done(S, out)
        sec_provisional(c, out, prov)
        return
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
        render_blocks(blocks, out, None, P.get("r1_label") or "1回戦", P.get("final_label") or "決勝")
        w("</div>")
    if P.get("source"):
        w(f"<p class='prh-note'>出典：<a href='{e(P['source'])}' rel='noopener' target='_blank'>{e(P.get('name', 'JFA'))}（JFA）</a></p>")

    sec_prince_done(S, out)


def _prince_source_html(R):
    parts = []
    if R.get("source"):
        s = f"<a href='{e(R['source'])}' rel='noopener' target='_blank'>{e(R.get('source_name', R['source']))}</a>"
        if R.get("source_date"):
            s += f"（{e(R['source_date'])}）"
        parts.append(s)
    if R.get("result_source"):
        rs = f"結果：<a href='{e(R['result_source'])}' rel='noopener' target='_blank'>{e(R.get('result_source_name', R['result_source']))}</a>"
        if R.get("result_source2"):
            rs += f"・<a href='{e(R['result_source2'])}' rel='noopener' target='_blank'>{e(R.get('result_source2_name', R['result_source2']))}</a>"
        if R.get("result_source3"):
            rs += f"・<a href='{e(R['result_source3'])}' rel='noopener' target='_blank'>{e(R.get('result_source3_name', R['result_source3']))}</a>"
        if R.get("result_source_date"):
            rs += f"（{e(R['result_source_date'])}）"
        parts.append(rs)
    if not parts:
        return ""
    return f"<p class='prh-note'>出典：{'／'.join(parts)}</p>"


def sec_prince_done(S, out):
    """終わった・進行中の地域のプリンス参入戦（進行中の season）"""
    w = out.append
    PP = [R for R in S.get("prince_playoffs") or [] if not R.get("none")]
    if PP:
        any_ip = any(R.get("status") == "in_progress" for R in PP)
        heading = "各地域のプリンス参入戦（結果・進行中）" if any_ip else "終わった地域のプリンス参入戦"
        w(f"<h3 class='prh-h3'>{heading}</h3><div class='prh-grid prh-g2'>")
        for R in PP:
            if R.get("status") == "in_progress":
                sub = e(R.get("status_label") or "進行中")
            else:
                sub = f"昇格：{'、'.join(team(t) for t in R.get('promoted') or [])}"
            w(f"<div class='prh-card'><h4>{e(R['region'])}<span class='prh-sub prh-lg'>{sub}</span></h4>")
            w(f"<p class='prh-rd'>{e(R.get('dates', ''))}</p>")
            for rd in R.get("rounds") or []:
                w(f"<p class='prh-rd'>{e(rd['name'])}</p>")
                for mt in rd.get("matches") or []:
                    w(match_prince(mt, rd.get("decides")))
            if R.get("note"):
                w(f"<p class='prh-note'>{e(R['note'])}</p>")
            src_html = _prince_source_html(R)
            if src_html:
                w(src_html)
            w("</div>")
        w("</div>")


def sec_playoff(c, out):
    P = c.S.get("playoff")
    if not P:
        return
    w = out.append
    blocks = P.get("blocks") or []
    summary = P.get("summary") or (f"{len(blocks) * 4}チームを{len(blocks)}ブロックに分け、"
                                   f"各ブロックを勝ち抜いた{len(blocks)}チームがプレミアリーグへ昇格しました。")
    ups = {j["team"] for x in c.L if x.get("tier") == "premier"
           for j in x.get("joined") or [] if j.get("how") == "playoff_win"}
    w(f"<h3 class='prh-h3'>② プレミア参入戦（プレーオフ）の結果</h3>"
      f"<p class='prh-lead'>{e(P.get('dates', ''))}。{e(summary)}</p>"
      + (f"<p class='prh-lnote'>{e(P['note'])}</p>" if P.get("note") else "")
      + "<div class='prh-grid prh-g2'>")
    render_blocks(blocks, out, ups, P.get("r1_label") or "1回戦", P.get("final_label") or "決勝")
    w(f"</div><p class='prh-note'>出典：<a href='{e(P['source'])}' rel='noopener' target='_blank'>{e(P.get('name', 'JFA 日程・結果'))}（JFA 日程・結果）</a></p>")


def sec_regions(c, out):
    w = out.append
    L = c.L
    PP = {r["region"]: r for r in c.S.get("prince_playoffs") or []}
    if PP:
        w("<h3 class='prh-h3'>③ 地域ごとの入れ替わり（プリンスリーグ）と参入戦の結果</h3>"
          "<p class='prh-lead'>各地域の下に、県リーグからプリンスリーグへ上がるための参入戦の全試合を載せています。"
          "緑の行が昇格の決まった試合です。</p><div class='prh-grid prh-g2'>")
    else:
        # この年は各地域の参入戦の試合結果がまだ入っていない（取れた地域から足す）
        w("<h3 class='prh-h3'>③ 地域ごとの入れ替わり（プリンスリーグ）</h3>"
          "<p class='prh-lead'>地域ごとに、プレミアとの行き来・1部と2部の入れ替え・県リーグとの入れ替えをまとめています。</p>"
          "<div class='prh-grid prh-g2'>")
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
        end = [t["team"] for x in xs for t in x["prev"] if t.get("to") == ENDED]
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
        line(ENDED, "x", [team(t) for t in end])
        for x in xs:
            if x.get("note"):
                w(f"<p class='prh-note'>{c.league(x['name'])}：{e(x['note'])}</p>")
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
                src_html = _prince_source_html(R)
                if src_html:
                    w(src_html)
            w("</div>")
        w("</div>")
    w("</div>")


def sec_rosters(c, out, prev_year, this_year, relative=True):
    """relative＝入口ページ（いちばん新しい確定年）だけ「去年・今年」。過去の年のページは年で書く。"""
    w = out.append
    a, b = ("去年", "今年") if relative else (f"{prev_year}年", f"{this_year}年")
    w(f"<h3 class='prh-h3'>④ {e(a)}と{e(b)}の顔ぶれ（全リーグ）</h3>"
      f"<p class='prh-lead'>左が{e(prev_year)}年の最終順位、右が{e(this_year)}年の所属チームです"
      f"（右は、残ったチームを{'去年' if relative else '前の年'}の順位順に、新しく入ったチームをその下に並べています）。</p><div class='prh-grid prh-g2'>")
    for x in c.L:
        note = f"<p class='prh-lnote'>{e(x['note'])}</p>" if x.get("note") else ""
        empty = "" if x["prev"] else "<p class='prh-sub'>（この年はまだ無い）</p>"
        w(f"<div class='prh-card'><h4>{c.league(x['name'])}</h4>{note}<div class='prh-cols'>"
          f"<div><h5>{e(prev_year)}年（最終順位）</h5>{empty}<ol>")
        for t in x["prev"]:
            to = t.get("to")
            if not to:
                w(f"<li>{team(t['team'])}{tag('p', 'PO') if t.get('how') == 'playoff' else ''}</li>")
                continue
            if t.get("how") == "realign":
                k, lb = "x", "→" + short(to)
            elif to == ENDED:
                k, lb = "x", ENDED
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


def build_season(S, slug_all=None, relative=True, prov=None):
    c = Ctx(S, slug_all)
    years = str(S.get("id", "")).split("-")
    prev_year, this_year = (years + ["", ""])[:2]
    if is_in_progress(S):
        out = [f"<section class='prh-season prh-prog' id='season-{e(S.get('id', ''))}'>"
               f"<h2 class='prh-h2'>{e(S.get('label', ''))}（進行中）</h2>"]
        sec_progress(c, out, prov)
        out.append("</section>")
        return "\n".join(out)
    out = [f"<section class='prh-season' id='season-{e(S.get('id', ''))}'>"
           f"<h2 class='prh-h2'><i class='fas fa-right-left'></i> {e(S.get('label', ''))}</h2>"]
    sec_premier(c, out)
    sec_playoff(c, out)
    sec_regions(c, out)
    sec_rosters(c, out, prev_year, this_year, relative)
    out.append("</section>")
    return "\n".join(out)


def year_path(S, entrance_ids):
    """入口ページに出す season（進行中の年。無ければいちばん新しい確定年）は入口へ、それ以外は年ごとのページへ"""
    if S["id"] in entrance_ids:
        return PATH
    return f"{PATH}{S['id']}/"


def year_nav(seasons, entrance_ids, current_id):
    items = []
    for S in seasons:
        ip = is_in_progress(S)
        cls = "prh-yr" + (" prh-ip" if ip else "") + (" prh-on" if S["id"] == current_id else "")
        cur = ' aria-current="page"' if S["id"] == current_id else ""
        label = str(S.get("label", S["id"])).replace(" ", "") + ("（進行中）" if ip else "")
        items.append(f'<a class="{cls}" href="{year_path(S, entrance_ids)}"{cur}>{e(label)}</a>')
    return f'<nav class="prh-years" aria-label="年を選ぶ">{"".join(items)}</nav>'


def season_desc(S, relative):
    L = S.get("leagues") or []
    y0, y1 = (str(S.get("id", "")).split("-") + ["", ""])[:2]
    n_up = sum(1 for x in L if x.get("tier") == "premier" for j in x.get("joined") or [] if j.get("how") == "playoff_win")
    pp = "各地域のプリンス参入戦の全スコア、" if S.get("prince_playoffs") else ""
    faces = "去年と今年" if relative else f"{y0}年と{y1}年"
    return (f"{S.get('label', '')}の高校サッカー（U-18）プレミアリーグ・プリンスリーグ全{len(L)}リーグの昇格・降格を1ページに。"
            f"プレミア参入戦（プレーオフ）全試合の結果とプレミア昇格{n_up}チーム、{pp}"
            f"{faces}の顔ぶれを並べて比べられます。")


def build_schema(title, desc, url=None, crumb=None):
    url = url or f"{DOMAIN}{PATH}"
    items = [
        {"@type": "ListItem", "position": 1, "name": "ホーム", "item": f"{DOMAIN}/"},
        {"@type": "ListItem", "position": 2, "name": "リーグ一覧", "item": f"{DOMAIN}/leagues/"},
        {"@type": "ListItem", "position": 3, "name": "昇格・降格まとめ", "item": f"{DOMAIN}{PATH}"},
    ]
    if crumb:
        items.append({"@type": "ListItem", "position": 4, "name": crumb, "item": url})
    data = [
        {
            "@context": "https://schema.org",
            "@type": "BreadcrumbList",
            "itemListElement": items,
        },
        {
            "@context": "https://schema.org",
            "@type": "WebPage",
            "name": title,
            "description": desc,
            "url": url,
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
    .prh-years{display:flex;flex-wrap:wrap;gap:6px;margin:0 0 12px;}
    .prh-yr{border:1.5px solid var(--primary-color);border-radius:18px;padding:4px 13px;color:var(--primary-color);font-weight:700;font-size:.88rem;text-decoration:none;background:var(--bg-white);}
    .prh-yr.prh-on{background:var(--primary-color);color:#fff;}
    .prh-yr.prh-ip{border-style:dashed;}
    .prh-lnote{font-size:.8rem;color:var(--prh-p-fg);background:var(--prh-p-bg);border-radius:6px;padding:3px 8px;margin:0 0 8px;line-height:1.6;}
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
    __BREADCRUMB__
    <section class="prh-hero">
      <h1>__H1__</h1>
      <p>__LEAD__</p>
    </section>
    __YEARS__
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
      __FOOT__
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


def update_sitemap(paths):
    """入口と年ごとのページを登録（idempotent）。/leagues/promotion-relegation/ 以下の行は一度消して入れ直す。"""
    if not SITEMAP_FILE.exists():
        print("[WARN] sitemap.xml が無いのでスキップ")
        return
    content = SITEMAP_FILE.read_text(encoding="utf-8")
    content = re.sub(r'\s*<url>\s*<loc>' + re.escape(f"{DOMAIN}{PATH}") + r'[^<]*</loc>.*?</url>', '', content, flags=re.DOTALL)
    today = datetime.now(JST).strftime("%Y-%m-%d")
    entry = ""
    for pth in paths:
        pri = "0.7" if pth == PATH else "0.5"
        freq = "weekly" if pth == PATH else "monthly"
        entry += (f"  <url>\n    <loc>{DOMAIN}{pth}</loc>\n    <lastmod>{today}</lastmod>\n"
                  f"    <changefreq>{freq}</changefreq>\n    <priority>{pri}</priority>\n  </url>\n")
    content = content.replace("</urlset>", entry + "</urlset>")
    SITEMAP_FILE.write_text(content, encoding="utf-8")
    print(f"  → sitemap.xml に {len(paths)} ページを登録（{', '.join(paths)}）")


def main() -> int:
    if not DATA_FILE.exists():
        print(f"[promotion-history] {DATA_FILE.name} が無いのでスキップ")
        return 0
    seasons = (yaml.safe_load(DATA_FILE.read_text(encoding="utf-8")) or {}).get("seasons") or []
    if not seasons:
        print("[promotion-history] season が無いのでスキップ")
        return 0

    errors = self_check(seasons)
    # 進行中の season：いまの順位からの見通し（データの食い違いは errors に入る）
    provs = {S["id"]: build_provisional(S, seasons, errors) for S in seasons if is_in_progress(S)}
    if errors:
        print("[エラー] 昇格・降格まとめの自己点検が合いません。ページは書き換えません：")
        for x in errors:
            print("  - " + x)
        return 1
    print(f"  [点検OK] {len(seasons)}シーズン：集合の一致・to/from の対・スコアと勝者・昇格チームの対応")

    done = [S for S in seasons if not is_in_progress(S)]
    prog = [S for S in seasons if is_in_progress(S)]
    latest = done[0] if done else seasons[0]
    L = latest.get("leagues") or []
    legend = "".join([tag("u", "昇格"), tag("d", "降格"), tag("n", "県リーグから昇格"),
                      tag("p", "PO＝プレーオフ出場（昇格ならず）"), tag("x", "EAST・WESTの振り分け変更")])
    slug_all = {x["name"]: x["slug"] for S in seasons for x in S.get("leagues") or []}
    pages = []      # (出力先, html)
    # 入口ページ＝進行中の年だけ（Keiの指定 2026-11-30：進行中と確定年を別ページに分ける）。
    # 進行中の年が無いときは、いちばん新しい確定年が入口。それ以外の確定年はすべて年ごとのページ
    if prog:
        P0 = prog[0]
        entrance = [P0]
        span = f"{P0.get('id', '').replace('-', '→')}（進行中）"
        title = f"高校サッカー 昇格・降格まとめ {span}｜プレミア・プリンスリーグの入れ替わりと参入戦の見通し"
        ent = (P0.get("playoff") or {}).get("entrants") or []
        tot = sum(int(x.get("slots", 0)) for x in ent)
        got = sum(len(x.get("teams") or []) for x in ent)
        pv = provs.get(P0["id"])
        nx = (pv or {}).get("next")
        y_next = (str(P0.get("id", "")).split("-") + [""])[1]
        head = f"{P0.get('label', '')}は進行中" + (f"（プレミア参入戦の出場{got}／{tot}チーム決定）" if ent else "")
        nlg = f"全{len(pv['leagues'])}リーグの" if pv else ""
        oldest = (done[-1]["id"] if done else "").replace("-", "→")
        desc = (head + f"。高校サッカー（U-18）プレミアリーグ・プリンスリーグ{nlg}いまの順位から、昇格・降格とプレミア参入戦出場の見通し（確定／暫定）を1ページに。"
                + (f"確定した年（{oldest}〜{latest.get('id', '').replace('-', '→')}）は年ごとのページで見られます。" if done else ""))
        lead = (f"進行中の{P0.get('label', '').replace(' ', '')}の入れ替わりを、もう決まったことと、いまの順位からの見通しに分けて1ページにまとめました。"
                "確定した年は、上の年のボタンから見られます。")
        if nx:
            title = f"高校サッカー 昇格・降格まとめ {P0['id'].replace('-', '→')}｜{y_next}年の予想チーム一覧（プレミア・プリンスリーグ）"
            desc = (f"{y_next}年の高校サッカー（U-18）プレミアリーグ・プリンスリーグ全{len(nx['leagues'])}リーグの予想チーム一覧。"
                    f"最終順位と参入戦の結果から、昇格・降格を「決まり」と「予想」に分けて1ページにまとめました（公式発表前）。")
            lead = (f"{y_next}年のプレミアリーグ・プリンスリーグの予想チーム一覧（公式発表前）と、昇格・降格の結果をまとめました。"
                    "確定した年は、下の年のボタンから見られます。")
        foot = "※順位は各リーグの公式順位表（自動更新）、プレミア参入戦はJFA公式、プリンス参入戦は地域ごとに記した出典によります。"
        body = build_season(P0, slug_all, prov=pv)
        pages.append((OUTPUT_DIR / "index.html", render_page(
            title, desc, f"{DOMAIN}{PATH}", None, "高校サッカー 昇格・降格まとめ", lead,
            year_nav(seasons, {P0["id"]}, P0["id"]), "", body, foot, CSS_PROV if pv else "")))
    else:
        entrance = [latest]
        span = latest.get('id', '').replace('-', '→')
        title = f"高校サッカー 昇格・降格まとめ {span}｜プレミア・プリンスリーグの入れ替わりとプレーオフ結果"
        pages.append((OUTPUT_DIR / "index.html", render_page(
            title, season_desc(latest, True), f"{DOMAIN}{PATH}", None,
            "高校サッカー 昇格・降格まとめ",
            "前の年のリーグ最終順位と、次の年の所属チームを並べて、プレミアリーグと9地域のプリンスリーグで起きた入れ替わりを1ページにまとめました。プレミア参入戦（プレーオフ）と、各地域のプリンス参入戦の結果も載せています。",
            year_nav(seasons, {latest["id"]}, latest["id"]), legend, build_season(latest, slug_all),
            "※前年の順位は各リーグの公式最終順位、プレミア参入戦はJFA公式、プリンス参入戦は地域ごとに記した出典によります。")))
    entrance_ids = {S["id"] for S in entrance}
    others = [S for S in done if S["id"] not in entrance_ids]
    for S in others:
        y0, y1 = (str(S["id"]).split("-") + ["", ""])[:2]
        t = f"高校サッカー 昇格・降格まとめ {y0}→{y1}｜プレミア・プリンスリーグの入れ替わりとプレーオフ結果"
        d = season_desc(S, False)
        pp = "と、各地域のプリンス参入戦の結果" if S.get("prince_playoffs") else "の結果"
        pages.append((OUTPUT_DIR / S["id"] / "index.html", render_page(
            t, d, f"{DOMAIN}{PATH}{S['id']}/", f"{y0}→{y1}",
            f"高校サッカー 昇格・降格まとめ {y0}年→{y1}年",
            f"{y0}年のリーグ最終順位と、{y1}年の所属チームを並べて、プレミアリーグとプリンスリーグで起きた入れ替わりを1ページにまとめました。プレミア参入戦（プレーオフ）{pp}も載せています。",
            year_nav(seasons, entrance_ids, S["id"]), legend, build_season(S, slug_all, relative=False),
            "※前の年の順位は当サイトのリーグ全史（各リーグの公式最終順位）、プレミア参入戦はJFA公式の日程・結果によります。")))

    for out_file, html in pages:
        out_file.parent.mkdir(parents=True, exist_ok=True)
        out_file.write_text(html, encoding="utf-8")
    print(f"  [OK] {PATH} を生成（入口＝{'・'.join(S['id'] for S in entrance)}／年ごとのページ {len(others)} 枚："
          f"{'・'.join(S['id'] for S in others) or 'なし'}・最新の確定年 {latest.get('label', '')}・{len(L)}リーグ）")
    update_sitemap([PATH] + [f"{PATH}{S['id']}/" for S in others])
    return 0


def render_page(title, desc, canon, crumb, h1, lead, years, legend, body, foot, extra_css=""):
    if crumb:
        bc = ('<nav class="breadcrumb" aria-label="パンくずリスト"><a href="/">ホーム</a><span class="breadcrumb__sep">›</span>'
              '<a href="/leagues/">リーグ一覧</a><span class="breadcrumb__sep">›</span>'
              f'<a href="{PATH}">昇格・降格まとめ</a><span class="breadcrumb__sep">›</span><span aria-current="page">{e(crumb)}</span></nav>')
    else:
        bc = ('<nav class="breadcrumb" aria-label="パンくずリスト"><a href="/">ホーム</a><span class="breadcrumb__sep">›</span>'
              '<a href="/leagues/">リーグ一覧</a><span class="breadcrumb__sep">›</span><span aria-current="page">昇格・降格まとめ</span></nav>')
    return (TEMPLATE
            .replace("__GA__", GA_ID).replace("__AD__", ADSENSE_CLIENT).replace("__DOMAIN__", DOMAIN)
            .replace("__TITLE__", e(title)).replace("__DESC__", e(desc))
            .replace("__CANON__", canon)
            .replace("__SCHEMA__", build_schema(title, desc, canon, crumb))
            .replace("__CSS__", CSS + extra_css)
            .replace("__BREADCRUMB__", bc)
            .replace("__H1__", e(h1)).replace("__LEAD__", e(lead))
            .replace("__YEARS__", years)
            .replace("__LEGEND__", legend)
            .replace("__FOOT__", e(foot))
            .replace("__SEASONS__", body))


if __name__ == "__main__":
    sys.exit(main())
