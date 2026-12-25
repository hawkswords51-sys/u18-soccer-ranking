# -*- coding: utf-8 -*-
"""内定・代表ニュース（publish_results.py の種類 news）の点検（2026-12-25 新設）。

前後のデータを選手ごとに比べて「足す・変える・外す」を文にし、書き方の間違いを見つけたら Stop で止める。
止めるほどではないが Kei に見てほしい点は ⚠️ で返す（承認の窓に出る）。単独では動かさない。
"""
import datetime
import json
import re
import ssl
import sys
import unicodedata
import urllib.request
from html import unescape
from urllib.parse import urlparse

import yaml

PRO = "data/pro-signings.yml"
NAT = "data/national-team-players.yml"
EN = "data/en/player_names_en.json"
UNIV = {y: f"data/university/pro-signings-{y}.json" for y in (2027, 2028, 2029)}
DATA = [PRO, NAT, *UNIV.values(), EN]

MAX_PEOPLE = 6  # 窓に全部見せられる人数。これより多いときは分けて公開する
MAX_ROSTER = 6  # 代表で1つの年代に入れ替わる人数。これより多いのは新しい招集＝Claude Code
POS = {"GK", "DF", "MF", "FW", "MF/FW"}
PRO_MUST = {"team", "cat", "pos", "name", "dest", "status", "timing"}
PRO_KEYS = PRO_MUST | {"note", "type2", "num"}
NAT_KEYS = {"no", "pos", "name", "club", "u18", "u15", "univ"}
NAT_EDITABLE = {"players", "note", "source", "period", "period_en"}
# 入口として読むのはよいが、値の出典にはできないサイト
NOT_OFFICIAL = ("koko-soccer.com", "gekisaka.jp", "junior-soccer.jp", "starwingblog.com", "wikipedia.org",
                "x.com", "twitter.com", "instagram.com", "facebook.com", "youtube.com", "yahoo.co.jp",
                "soccer-king.jp", "footballchannel.jp", "transfermarkt.com", "transfermarkt.jp", "note.com",
                "u18-soccer.com")
JP = {"team": "所属", "cat": "区分", "pos": "ポジション", "dest": "内定先", "status": "状態", "timing": "加入時期",
      "note": "補足", "type2": "2種登録", "num": "背番号", "no": "背番号", "club": "所属", "univ": "大学",
      "league": "リーグ", "announced": "発表日", "source": "出典", "homecoming": "古巣復帰", "en": "英字",
      "url": "出典URL", "confidence": "確度", "period": "期間", "period_en": "期間（英語）", "name": "氏名",
      "u18": "U-18", "u15": "U-15"}


class Bad(Exception):
    """データの書き方が決まりと違う。"""


class _Loader(yaml.SafeLoader):
    """同じキーの重複と、yes/no と読まれるキー（裸の no など）を見つける。"""

    def construct_mapping(self, node, deep=False):
        seen = set()
        for k, _ in node.value:
            key = self.construct_object(k, deep=deep)
            if not isinstance(key, str):
                raise Bad(f"{node.start_mark.line + 1}行目：項目名「{k.value}」は \"{k.value}\" と引用符で囲みます")
            if key in seen:
                raise Bad(f"{node.start_mark.line + 1}行目の選手（またはまとまり）に「{key}」が2回あります")
            seen.add(key)
        return super().construct_mapping(node, deep)


def _pairs(pairs):
    d = {}
    for k, v in pairs:
        if k in d:
            raise Bad(f"「{k}」が2回あります")
        d[k] = v
    return d


def _load(path, text):
    try:
        if path.endswith(".yml"):
            return yaml.load(text, _Loader)
        return json.loads(text, object_pairs_hook=_pairs)
    except Bad as err:
        raise Bad(f"{path}：{err}") from None
    except (yaml.YAMLError, ValueError) as err:
        raise Bad(f"{path} の書き方が壊れています：{err}") from None


def _flat(s):
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", str(s)))


def _by_name(rows, where):
    d = {}
    for r in rows:
        n = r.get("name")
        if not n:
            raise Bad(f"{where}に氏名の無い行があります")
        if _flat(n) in d:
            raise Bad(f"{where}に「{n}」が2回あります")
        d[_flat(n)] = r
    return d


def _need(cond, who, msg):
    if not cond:
        raise Bad(f"{who}：{msg}")


def _name_ok(who, name, spaced):
    _need(name == unicodedata.normalize("NFKC", name) or "髙" in name or "﨑" in name, who,
          "氏名に見た目が同じ別の文字が混じっています（出典からのコピーを手で打ち直す）")
    if spaced:
        _need(re.fullmatch(r"\S+( \S+)+", name), who, "氏名は姓と名の間に半角スペースを1つ入れます")
    else:
        _need(not re.search(r"\s", name), who, "大学の一覧の氏名はスペース無しで書きます")


def _official(who, url):
    _need(re.match(r"https?://[^\s/]+/\S*$", url or ""), who, f"出典のURLがありません（{url or '空欄'}）")
    host = urlparse(url).hostname or ""
    _need(urlparse(url).path.strip("/") or urlparse(url).query, who,
          f"{url} はトップページです。発表の記事そのもののURLを付けてください")
    _need(not any(host == h or host.endswith("." + h) for h in NOT_OFFICIAL), who,
          f"{host} は公式の発表ではないので出典にできません（クラブ・大学・JFA・Jリーグの公式ページを探す）")
    return host


def _page(url, cache={}):
    """出典ページの文字（空白なし・小文字）。開けなければ None。"""
    if url not in cache:
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=20, context=ssl.create_default_context()) as r:
                raw = r.read(5_000_000)
                enc = r.headers.get_content_charset() or "utf-8"
            text = re.sub(r"(?s)<(script|style)\b.*?</\1>", "", raw.decode(enc, "replace"))
            cache[url] = _flat(unescape(re.sub(r"<[^>]+>", " ", text))).lower()
        except (OSError, ValueError, LookupError):
            cache[url] = None
    return cache[url]


def _on_page(who, url, words, warn):
    """words のそれぞれが出典ページにあるかを見る。無ければ ⚠️（画像やPDFの発表もあるので止めない）。"""
    text = _page(url)
    if text is None:
        warn.append(f"{who}：出典のページを自動で開けませんでした。公開の前に目で確かめてください")
        return
    miss = [w for w in words if _flat(w).lower() not in text]
    if miss:
        warn.append(f"{who}：出典のページに「{'」「'.join(miss)}」が見つかりません")


def _fields(row, keys):
    return "／".join(f"{JP.get(k, k)} {row[k]}" for k in keys if row.get(k) not in (None, "", False))


def _changes(a, b):
    keys = [*a, *(k for k in b if k not in a)]
    return [(k, a.get(k), b.get(k)) for k in keys if a.get(k) != b.get(k)]


def _show_changes(who, ch):
    out = [f"◆変える {who}"]
    for k, x, y in ch:
        x, y = ("（なし）" if v in (None, "") else str(v) for v in (x, y))
        if len(x) + len(y) > 160:  # 長い補足は、同じ書き出しを省いて、変わったところから後ろを全部出す
            i = next((n for n, (p, q) in enumerate(zip(x, y)) if p != q), min(len(x), len(y)))
            x, y = (("…" if i > 15 else "") + v[max(0, i - 15):] for v in (x, y))
        out += [f"　{JP.get(k, k)}　前：{x}", f"　{JP.get(k, k)}　後：{y}"]
    return out


def _outer(path, a, b, skip):
    """選手以外の項目（出典ハブ・説明など）は、更新日のほかは変えさせない。"""
    diff = [k for k, _, _ in _changes(a, b) if k not in skip]
    if diff:
        raise Bad(f"{path} の {'、'.join(diff)} は変えられません（Claude Code に回す）")


def inspect(changed, old_text, new_text, sources, known_team):
    """changed の各ファイルを点検し、窓に出す行・⚠️・ページに増えるはずの文字・出典を返す。"""
    named, plain_src = {}, []
    for s in sources:
        m = re.match(r"([^=:/]+)=(https?://\S+)$", s)
        if m:
            named[_flat(m[1]).lower()] = m[2]
        else:
            plain_src.append(s)
    for s in plain_src:
        _official("--source", s)
    old = {f: _load(f, old_text[f]) for f in old_text}
    new = {f: _load(f, new_text[f]) for f in new_text}
    today = datetime.date.today().isoformat()
    lines, warn, expects, used, people = [], [], [], list(plain_src), 0

    for f in changed:
        if f != EN:
            _need(str(new[f].get("updated")) == today, f, f"updated を今日（{today}）に直してください")

    if PRO in changed:
        _outer(PRO, old[PRO], new[PRO], {"updated", "source_asof", "signings"})
        a, b = (_by_name(d[PRO]["signings"], "プロ内定の一覧") for d in (old, new))
        gone = [a[n]["name"] for n in a if n not in b]
        _need(not gone, "、".join(gone), "プロ内定の一覧から消えています（取り消し・氏名の訂正は Claude Code に回す）")
        for n, r in b.items():
            if a.get(n) == r:
                continue
            who = f"{r['name']}（プロ内定）"
            people += 1
            url = named.get(n.lower())
            _need(url, who, f"--source \"{r['name']}=公式発表のURL\" を付けてください")
            _official(who, url)
            _need(PRO_MUST <= set(r) <= PRO_KEYS, who,
                  f"項目が決まりと違います（足りない：{sorted(PRO_MUST - set(r))}／余分：{sorted(set(r) - PRO_KEYS)}）")
            _name_ok(who, r["name"], True)
            _need(r["pos"] in POS, who, f"ポジション「{r['pos']}」は使えません")
            _need(r["cat"] in ("高体連", "Jユース"), who, f"区分「{r['cat']}」は特例なので Claude Code に回す")
            _need(r["status"] in ("naitei", "pro"), who, f"status「{r['status']}」は naitei か pro です")
            _need(r.get("type2", True) is True, who, "type2 は true だけ使えます（違うなら書かない）")
            if not known_team(r["team"]):
                warn.append(f"{who}：所属「{r['team']}」がサイトのチーム名と結び付きません（表記ちがいかも）")
            _on_page(who, url, [r["name"], r["dest"]], warn)
            used.append(url)
            if n in a:
                lines += _show_changes(who, _changes(a[n], r))
            else:
                state = "これから加入する内定者" if r["status"] == "naitei" else "すでにプロ契約済み"
                lines += [f"◆足す {who} {r['pos']}", f"　{r['team']} → {r['dest']}／{r['timing']}／{state}"
                          + ("／2種登録" if r.get("type2") else "") + (f"／背番号{r['num']}" if r.get("num") else "")]
                if r.get("note"):
                    lines.append(f"　補足 {r['note']}")
                expects.append(r["name"])

    all_univ = {}
    for y, f in UNIV.items():
        for n in _by_name(new[f]["players"], f"大学内定{y}年"):
            _need(n not in all_univ, n, f"大学内定の{all_univ.get(n)}年と{y}年の両方にあります")
            all_univ[n] = y
    leagues = {p["league"] for f in UNIV.values() for p in old[f]["players"]}
    univs = {p["univ"] for f in UNIV.values() for p in old[f]["players"]}
    for y, f in UNIV.items():
        if f not in changed:
            continue
        _outer(f, old[f], new[f], {"updated", "players"})
        a, b = (_by_name(d[f]["players"], f"大学内定{y}年") for d in (old, new))
        gone = [n for n in a if n not in b]
        _need(not gone, "、".join(gone), f"大学内定{y}年から消えています（取り消し・年の移動は Claude Code に回す）")
        keys = set(old[f]["players"][0])
        for n, r in b.items():
            if a.get(n) == r:
                continue
            who = f"{r['name']}（大学内定{y}年）"
            people += 1
            _need(set(r) == keys, who, f"項目が決まりと違います（{sorted(set(r) ^ keys)}）")
            url = named.get(n.lower()) or r["source"]
            for u in {url, r["source"]}:
                _official(who, u)
            _name_ok(who, r["name"], False)
            _need(r["pos"] in POS, who, f"ポジション「{r['pos']}」は使えません")
            _need(r["league"] in leagues, who, f"リーグ「{r['league']}」は一覧で使っていない書き方です")
            _need(isinstance(r["homecoming"], bool), who, "homecoming は true か false です")
            _need(re.fullmatch(r"\d{4}-\d\d-\d\d", r["announced"]) and r["announced"] <= today, who,
                  f"発表日「{r['announced']}」が正しくありません")
            if n not in a:
                _need(f"{y}年" in r["note"], who, f"note に加入の年（{y}年）を書いてください（入れるファイルの間違い防止）")
            if r["univ"] not in univs:
                warn.append(f"{who}：大学「{r['univ']}」は初めて出る書き方です")
            if (r["club"] in r["u18"] + r["u15"]) != r["homecoming"]:
                warn.append(f"{who}：古巣復帰の印（homecoming）が、内定先と出身チームの関係と合わないようです")
            for k in ("u18", "u15"):
                if not r[k]:
                    warn.append(f"{who}：{JP[k]}の出身チームが空欄です")
            _on_page(who, url, [r["name"], r["club"]], warn)
            used.append(url)
            if n in a:
                lines += _show_changes(who, _changes(a[n], r))
            else:
                lines += [f"◆足す {who} {r['pos']}", f"　{r['univ']}（{r['league']}）→ {r['club']}／{r['announced']}発表"
                          + ("／古巣復帰" if r["homecoming"] else ""),
                          f"　U-18 {r['u18'] or '（空欄）'}／U-15 {r['u15'] or '（空欄）'}／{r['note']}"]
                expects.append(r["name"])

    if NAT in changed:
        _outer(NAT, old[NAT], new[NAT], {"updated", "categories"})
        a, b = ({c["code"]: c for c in d[NAT]["categories"]} for d in (old, new))
        _need(list(a) == list(b), NAT, "年代の並びや数は変えられません")
        for code, c in b.items():
            if a[code] == c:
                continue
            label = c["label"]
            bad = [k for k, _, _ in _changes(a[code], c) if k not in NAT_EDITABLE]
            _need(not bad, label, f"{'、'.join(bad)} が変わっています（新しい招集への差し替えは Claude Code に回す）")
            url = named.get(code)
            _need(url, label, f"--source \"{code}=JFAの発表のURL\" を付けてください")
            host = _official(label, url)
            _need(host == "jfa.jp" or host.endswith(".jfa.jp"), label, "代表の出典は JFA（jfa.jp）だけです")
            used.append(url)
            scal = [x for x in _changes(a[code], c) if x[0] != "players"]
            if scal:
                lines += _show_changes(label, scal)
            pa, pb = (_by_name(x["players"], label) for x in (a[code], c))
            add, gone = [n for n in pb if n not in pa], [n for n in pa if n not in pb]
            _need(max(len(add), len(gone)) <= MAX_ROSTER, label, "入れ替わる人数が多すぎます（Claude Code に回す）")
            nums = [r["no"] for r in pb.values() if "no" in r]
            _need(len(nums) == len(set(nums)), label, "背番号が重なっています")
            people += max(len(add), len(gone))  # 入れ替えは2行でも1人分と数える
            for n in gone:
                lines.append(f"◆外す {pa[n]['name']}（{label}）{pa[n]['pos']}・{pa[n]['club']}")
            for n in pb:
                r = pb[n]
                if pa.get(n) == r:
                    continue
                who = f"{r['name']}（{label}）"
                people += n in pa
                _need({"pos", "name", "club"} <= set(r) <= NAT_KEYS, who, f"項目が決まりと違います（{sorted(r)}）")
                _name_ok(who, r["name"], True)
                _need(r["pos"] in POS, who, f"ポジション「{r['pos']}」は使えません")
                if n in pa:
                    lines += _show_changes(who, _changes(pa[n], r))
                    continue
                lines += [f"◆足す {who} {r['pos']}", "　" + _fields(r, ("no", "club", "univ", "u18", "u15"))]
                if not known_team(r.get("u18") or r["club"]):
                    warn.append(f"{who}：「{r.get('u18') or r['club']}」がサイトのチーム名と結び付きません")
                if "u15" not in r:
                    warn.append(f"{who}：U-15の出身チームが未記入です")
                expects.append(r["name"])
            _on_page(label, url, [pb[n]["name"] for n in add] + [pa[n]["name"] for n in gone], warn)

    if EN in changed:
        _outer(EN, old[EN], new[EN], {"players"})
        a, b = old[EN]["players"], new[EN]["players"]
        gone = [n for n in a if n not in b]
        _need(not gone, "、".join(gone), "英字表記の一覧から消えています")
        jp = {r["name"] for r in new[PRO]["signings"]} | {p["name"] for f in UNIV.values() for p in new[f]["players"]}
        jp |= {p["name"] for c in new[NAT]["categories"] for p in c["players"]}
        for n, r in b.items():
            if a.get(n) == r:
                continue
            who = f"{n}（英字表記）"
            _need(set(r) == {"en", "source", "confidence", "url"}, who, "項目は en・source・confidence・url の4つです")
            _need(r["confidence"] == "high", who, "confidence が high でないものは載せません")
            _official(who, r["url"])
            _need(n in jp, who, "内定・代表の一覧に同じ書き方の氏名がありません（スペースの有無も合わせる）")
            _need(re.fullmatch(r"[A-ZÀ-Þ'’-]{2,}( [A-ZÀ-Þ'’-]{2,})*( [A-ZÀ-Þ][a-zà-ÿ'’-]+)+", r["en"]), who,
                  f"「{r['en']}」は SURNAME Given の形ではありません")
            _on_page(who, r["url"], r["en"].split(), warn)
            used.append(r["url"])
            if n in a:
                lines += _show_changes(who, _changes(a[n], r))
            else:
                lines.append(f"◆足す {who} {r['en']}")
                expects.append(r["en"])
    if not lines:
        raise Bad("選手のデータは何も変わっていません")
    if people > MAX_PEOPLE:
        raise Bad(f"{people}人分の変更があります。1回{MAX_PEOPLE}人までに分けてください")
    return {"lines": lines, "warn": warn, "expects": list(dict.fromkeys(expects)),
            "sources": list(dict.fromkeys(used))}


def team_finder(root):
    """チーム名がサイトのページと結び付くかを調べる関数を返す（生成スクリプトと同じ名寄せ）。"""
    sys.path.insert(0, str(root / "scraper"))
    import national_team as nt
    prof, teams = nt.build_profile_index(root), nt.build_teams_index(root)
    return lambda name: nt.resolve_club(name, prof, teams)["tier"] is not None
