#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""選手権2026特設ページ /tournaments/senshuken-2026/ の自動更新部分を生成する（2026-10-04 新設）。

- データの正本: data/tournaments/senshuken-2026/{pref}-senshuken-2026.md（47ファイル。botが毎日koko-soccerから結果を書き込む）
- tournaments/senshuken-2026/index.html の次の2区間だけを書き換える（それ以外は手書きのまま）:
    <!-- SENSHUKEN_SUMMARY_START --> 〜 <!-- SENSHUKEN_SUMMARY_END -->  H1直下のAI引用向け一文要約
    <!-- SENSHUKEN_PREFS_START -->   〜 <!-- SENSHUKEN_PREFS_END -->    47都道府県の予選状況・代表校の一覧
    <!-- SENSHUKEN_BRACKET_START --> 〜 <!-- SENSHUKEN_BRACKET_END -->  本大会のトーナメント表（2026-10-07 追加）
- 本大会のトーナメント表: data/tournaments/senshuken-final-2026.md の「## トーナメント表（組み合わせ）」が
  ちょうど32行（48代表＝1回戦16試合＋シード16校）のときだけ、インハイと同じ描画関数で SVG を出す。
  0行（抽選前）・md無しは区間を空に。1〜31行／33行以上は書きかけとみなして描かずに [要確認]。
  表の区間は上の2区間と独立して更新する（47県のmdが揃わない等で2区間を止めても、表は止めない。逆も同じ）。
- 背景: 9/11の週次SEOで「8月時点の内容のまま・県ページへのリンク0本・AI要約なし」が見つかった。
  Googleで選手権予選の検索が増える10〜11月に、47県ページへの入口と「どこまで決まったか」を毎日自動で出す。
- 安全装置: 47県のmdが揃わない／マーカーが1組ずつ無い場合はページを書き換えずに [要確認] を出して終わる。
  決勝に結果があるのに勝者を読めない県も [要確認]（その県の代表欄は「確認中」と出す。誤った校名は載せない）。
- 代表の判定: 見出しが「決勝」ちょうどのラウンド（括弧の日付は除く）。東京だけは「Aブロック決勝」「Bブロック決勝」の2つ
  （東京の1次予選の「ブロック決勝」や、群馬の「A〜Hブロック決勝」は代表決定戦ではないので数えない）。
- sitemap には触らない（このURLは generate_interhigh_page.py の static_pages で登録済み）。
- [2026-10-28] 決勝日は md の見出し「## 決勝（11/8）」が無い県でも frontmatter の
  `round_dates: 準々決勝=10/31, 準決勝=11/7, 決勝=11/14`（県ページのトーナメント表と同じ書き方）から補う。
  見出しの日付が優先。どちらも無い県は従来どおり何も出さない。
- [2026-10-28] 47県一覧の先頭に「今週の準決勝・決勝」（今日から7日以内に日付がある準決勝・決勝で、まだ全試合
  終わっていないもの）を日付順に自動で出す。該当が無い日は見出しごと出さない。
- [2026-10-28] 代表校の行に「所属リーグ（teams.json・インハイページと同じ短縮）」「県内総合順位（県ページと同じ
  pref_order の並び）」「直近10大会の出場歴（tournaments_data.yml の都道府県代表 2016〜2025 から
  ◯年連続／◯大会ぶり／直近10大会は出場なし）」を自動で付ける。通算の「◯回目」は10大会分しか無いので書かない
  （JFA公式の「◯年ぶり◯回目」は抽選後に senshuken-final-2026.md の各県代表欄で入れる）。名寄せできない校は校名だけ。
- [2026-11-08] 出場歴は senshuken-final-2026.md の「## 各県代表」（`- 県名: 校名(2大会ぶり5回目)`）に行があれば
  その括弧内をそのまま出し、自動計算は使わない（10大会分の自動計算は「11年連続」＝実際は30年連続、
  「直近10大会は出場なし」＝実際は15大会ぶり／初出場、のように誤る。Keiの指摘）。校名が代表と合わない行は使わず
  [要確認]を出して自動計算に戻す（別の学校の回数を載せない）。自動計算も、10大会すべて出場なら「11年以上連続」と書く。
- [2026-11-11] 抽選後（トーナメント表が描けたとき＝render_bracket() が空でないとき）だけ、要約を「組み合わせ決定後」の
  文に切り替える。開幕戦のカードは組み合わせの並びから分からないので、senshuken-final-2026.md の frontmatter
  `opening_match: A高校 vs B高校` から読み、県名は「## 各県代表」から引く。無い・読めない・名寄せできないときは
  開幕戦の一文だけ省く（名寄せできないときは [要確認]）。抽選前は今までの文のまま。
- [2026-11-17] 1回戦の組み合わせ一覧の各カードに「両校のデータを比べる」（開くと表）を付ける。中身は
  senshuken_matchup.py（出場歴・所属リーグと成績・県予選・インハイ2026・プロ内定。すべて既存データから自動）。
  比較表の生成で例外が出ても、カードの行（校名・県・リーグ）はそのまま出す。
- [2026-11-17] 公式トーナメント表の日程・会場（マッチナンバー入り）を senshuken-final-2026.md の
  「## 日程と会場（マッチナンバー）」47行に入れ、senshuken_schedule.py で読む。トーナメント表の32行と山が
  食い違わないときだけ、①1回戦カード・シード校に「日時・会場」の印、②表の区間の最後に「試合日程と会場（全47試合）」
  を出す。勝者は各回戦の結果行（インハイと同じ collect_results）から自動で埋まる。食い違い・読めない行があれば
  日程だけ出さずに [要確認]（表と1回戦一覧はそのまま）。
- [2026-11-17] 「2回戦から登場（シード16校）」の一覧を「2回戦の組み合わせ（12月31日）」16カードに置き換え（日程が読めるとき）。
  シード同士は今すぐ比較表つき。1回戦の勝者待ちは「A／Bの勝者」で、「## 1回戦」に結果行が入ると自動で差し替わる。
  日程が読めないときは従来どおりシード16校の一覧。
- [2026-12-29 Kei依頼] 1回戦・2回戦のカードは、結果行が入ったら「vs」をスコアに替え、下に得点者を出す。
  得点者は試合行の直下の「  得点：左 ／ 右」（クラブユースU-18と同じ書き方）。人数がスコアと合わなければ出さず [要確認]。
- [2027-01-02 Kei依頼] 3回戦〜決勝はカードが無いので、「試合日程と会場」の一覧のスコアの下に得点者を出す（書き方・確認は同じ）。
"""
import re
import unicodedata
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from jst import today  # noqa: E402
from home_senshuken import round_kind  # noqa: E402  回戦名→決勝/準決勝の判定（トップの帯と共通）

ROOT = Path(__file__).resolve().parent.parent
TDIR = ROOT / "data" / "tournaments"
PAGE = ROOT / "tournaments" / "senshuken-2026" / "index.html"
S_START, S_END = "<!-- SENSHUKEN_SUMMARY_START -->", "<!-- SENSHUKEN_SUMMARY_END -->"
P_START, P_END = "<!-- SENSHUKEN_PREFS_START -->", "<!-- SENSHUKEN_PREFS_END -->"
B_START, B_END = "<!-- SENSHUKEN_BRACKET_START -->", "<!-- SENSHUKEN_BRACKET_END -->"
FINAL_MD = TDIR / "senshuken-final-2026.md"
BRACKET_ROWS = 32  # 48代表＝1回戦16試合（開幕戦を含む）＋シード16校
PENDING = "抽選待ち"  # 抽選会の途中でまだ決まっていない枠（リンク・県名なしの文字で描く）

# 地域順（9地域）。(地域, [(slug, 表示名), ...])
REGIONS = [
    ("北海道", [("hokkaido", "北海道")]),
    ("東北", [("aomori", "青森"), ("iwate", "岩手"), ("miyagi", "宮城"), ("akita", "秋田"),
              ("yamagata", "山形"), ("fukushima", "福島")]),
    ("関東", [("ibaraki", "茨城"), ("tochigi", "栃木"), ("gunma", "群馬"), ("saitama", "埼玉"),
              ("chiba", "千葉"), ("tokyo", "東京"), ("kanagawa", "神奈川"), ("yamanashi", "山梨")]),
    ("北信越", [("niigata", "新潟"), ("toyama", "富山"), ("ishikawa", "石川"), ("fukui", "福井"),
                ("nagano", "長野")]),
    ("東海", [("shizuoka", "静岡"), ("aichi", "愛知"), ("mie", "三重"), ("gifu", "岐阜")]),
    ("関西", [("shiga", "滋賀"), ("kyoto", "京都"), ("osaka", "大阪"), ("hyogo", "兵庫"),
              ("nara", "奈良"), ("wakayama", "和歌山")]),
    ("中国", [("tottori", "鳥取"), ("shimane", "島根"), ("okayama", "岡山"), ("hiroshima", "広島"),
              ("yamaguchi", "山口")]),
    ("四国", [("tokushima", "徳島"), ("kagawa", "香川"), ("ehime", "愛媛"), ("kochi", "高知")]),
    ("九州", [("fukuoka", "福岡"), ("saga", "佐賀"), ("nagasaki", "長崎"), ("kumamoto", "熊本"),
              ("oita", "大分"), ("miyazaki", "宮崎"), ("kagoshima", "鹿児島"), ("okinawa", "沖縄")]),
]
TOTAL_REPS = 48  # 47都道府県＋東京2

HEAD_RE = re.compile(r"^##\s+(?P<key>[^（(]+?)\s*(?:[（(](?P<dates>[^）)]*)[）)])?\s*$")
SCORE_RE = re.compile(r"^-\s+(?P<a>.+?)\s+(?P<sa>\d+)-(?P<sb>\d+)(?:\(PK(?P<pa>\d+)-(?P<pb>\d+)\))?\s+(?P<b>.+?)\s*$")
VS_RE = re.compile(r"^-\s+.+\s+vs\s+.+$")
MD_RE = re.compile(r"(\d{1,2})/(\d{1,2})")

warnings = []


def esc(s):
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


def parse_md(path):
    text = path.read_text(encoding="utf-8")
    meta, body = {}, text
    if text.startswith("---"):
        parts = text.split("---", 2)
        if len(parts) >= 3:
            for ln in parts[1].splitlines():
                if ":" in ln and not ln.startswith(" "):
                    k, v = ln.split(":", 1)
                    meta[k.strip()] = v.strip()
            body = parts[2]
    rounds = []  # [{key, dates:[(m,d)], played:[(a,b,winner)], pending:int}]
    cur = None
    for raw in body.splitlines():
        s = raw.strip()
        m = HEAD_RE.match(s)
        if m:
            dates = [(int(a), int(b)) for a, b in MD_RE.findall(m.group("dates") or "")]
            cur = {"key": m.group("key").strip(), "dates": dates, "played": [], "pending": 0}
            rounds.append(cur)
            continue
        if cur is not None and s.startswith("<!-- 勝者") and cur["played"]:
            # [2026-10-29] 試合行の直下の「<!-- 勝者: 校名 -->」＝その試合の進出校を手で指定（主催者判断など）
            om = re.match(r"<!--\s*勝者\s*[:：]\s*(.+?)\s*-->", s)
            if om:
                a, b, _w, score = cur["played"][-1]
                cur["played"][-1] = (a, b, om.group(1).strip(), score)
            continue
        if cur is None or not s.startswith("- "):
            continue
        sm = SCORE_RE.match(s)
        if sm:
            sa, sb = int(sm.group("sa")), int(sm.group("sb"))
            winner = None
            if sa != sb:
                winner = sm.group("a") if sa > sb else sm.group("b")
            elif sm.group("pa") is not None:
                pa, pb = int(sm.group("pa")), int(sm.group("pb"))
                if pa != pb:
                    winner = sm.group("a") if pa > pb else sm.group("b")
            score = f"{sa}-{sb}" + (f"(PK{sm.group('pa')}-{sm.group('pb')})" if sm.group("pa") is not None else "")
            cur["played"].append((sm.group("a"), sm.group("b"), winner, score))  # [2026-10-28] 4つ目＝スコア文字列
        elif VS_RE.match(s):
            cur["pending"] += 1
    return meta, rounds


def parse_round_dates(meta):
    """frontmatter `round_dates: 準々決勝=10/31・11/1, 準決勝=11/8, 決勝=11/14` → {回戦名: [(m,d),...]}
    （generate_prefecture_pages._parse_round_dates と同じ区切り方。日付の読み方だけ MD_RE に合わせる）"""
    out = {}
    for part in (meta.get("round_dates") or "").split(","):
        if "=" not in part:
            continue
        k, v = part.split("=", 1)
        dates = [(int(a), int(b)) for a, b in MD_RE.findall(v)]
        if k.strip() and dates:
            out[k.strip()] = dates
    return out


UPCOMING_DAYS = 7  # 「今週の準決勝・決勝」に出す範囲（今日から何日先まで）


def is_semi(key):
    # [2026-10-28] 回戦名のゆれ（「決勝トーナメント準決勝」「2次予選準決勝」）も準決勝。判定はトップの帯と共通
    return round_kind(None, key) == "semi"


def season_key(md):
    """予選は6月〜翌1月にまたがらないが、念のため 1〜5月は翌年扱いにして並べる"""
    m, d = md
    return (m + 12 if m <= 5 else m, d)


def is_final(slug, key):
    # [2026-10-28] 「決勝トーナメント決勝」「2次予選決勝」「決勝戦」も決勝（福岡・群馬・神奈川・岐阜で代表が出なかった）。
    #   「ブロック決勝」（広島・兵庫などの1次ラウンド）は決勝ではない。東京の A/Bブロック決勝は従来どおり決勝
    return round_kind(slug, key) == "final"


def fmt_dates(dates):
    return "・".join(f"{m}/{d}" for m, d in dates)


def rep_link(name):
    """代表校名。チーム詳細ページがあれば /teams/{id}/ へリンク（県ページ・インハイと同じ名寄せ＝team-profiles の name/short_name/aliases）。"""
    from generate_interhigh_page import team_link  # noqa: E402  import時は読むだけで書き込まない
    if name == "確認中":
        return esc(name)
    html = team_link(name)
    if "team-profile-link" not in html:
        # [2026-11-14] 県予選mdは「流通経済大学付属柏」のように「高校」なしで書くことがある → 「高校」付きでも探す（表示名は元のまま）
        alt = team_link(name + "高校")
        if "team-profile-link" in alt:
            return alt.replace(">" + esc(name + "高校") + "<", ">" + esc(name) + "<", 1)
    return html


# ---- [2026-10-28] 代表校の付記（所属リーグ・県内総合順位・直近10大会の出場歴） ----
_REP_INFO_CACHE = {}


def _norm(n):
    import unicodedata
    n = unicodedata.normalize("NFKC", n or "")
    return n.replace(" ", "").replace("\u3000", "")


def _name_keys(name):
    """照合用：そのまま＋「高校」等を外した形。"""
    n = _norm(name)
    base = re.sub(r"(高等学校|高等部|高校|高)$", "", n)
    keys = {n, base} if base else {n}
    # [2026-11-14] 「佐野日本大学高校」（各県代表の正式名）と「佐野日大高校」（teams.json）を同じ校として扱う
    keys |= {k.replace("日本大学", "日大") for k in keys if "日本大学" in k}
    return keys


PREF_NAME = {slug: name for _, prefs in REGIONS for slug, name in prefs}  # slug → 「青森」等（各県代表の県名と照合）


def _load_official_notes():
    """[2026-11-08] 本大会md の「## 各県代表」から {県名: [(校名, 括弧内の付記)]}。
    行の書き方はインハイと同じ `- 県名: 校名(◯大会ぶり◯回目)`（東京は「、」区切りで2校）。括弧が無い校は付記なし扱い。"""
    out = {}
    if not FINAL_MD.exists():
        return out
    try:
        lines = parse_sections(FINAL_MD).get("各県代表", [])
    except Exception as e:  # 付記が読めなくても特設ページ本体は止めない
        warnings.append(f"各県代表（senshuken-final-2026.md）の読み込みに失敗（出場歴は自動計算で続行）: {type(e).__name__}: {e}")
        return out
    for ln in lines:
        m = re.match(r"^\s*-\s*([^:：]+)[:：]\s*(.+)$", ln)
        if not m:
            continue
        pref = m.group(1).strip()
        pref = "東京" if pref == "東京都" else re.sub(r"[県府]$", "", pref)  # 「京都」の「都」は外さない
        for token in re.split(r"[、,]", m.group(2).strip()):
            token = token.strip()
            rm = re.search(r"[（(]([^（）()]*)[）)]\s*$", token)
            if not token or not rm or not rm.group(1).strip():
                continue
            out.setdefault(pref, []).append((token[:rm.start()].strip(), rm.group(1).strip()))
    return out


def _official_note(info, slug, name):
    """代表校 name の公式の付記。各県代表に同じ校（表記ゆれは teams.json の name/aliases で同一判定）が無ければ None。"""
    entries = info["official"].get(PREF_NAME.get(slug, ""), [])
    if not entries:
        return None
    ident = info["rank"].get(slug, {})  # 照合名 → 県内の何番目のチームか（同じ番号＝同じチーム）
    keys = _name_keys(name)
    ids = {ident.get(k) for k in keys} - {None}
    for nm, note in entries:
        ks = _name_keys(nm)
        if ks & keys or ids & ({ident.get(k) for k in ks} - {None}):
            return note
    warnings.append(f"{slug}: 各県代表（senshuken-final-2026.md）に代表「{name}」の行が無い（校名の書き方違いを含む）"
                    " → 出場歴は自動計算で表示")
    return None


def _load_rep_info():
    """{ 'rank': {slug: {照合名: 県内順位}}, 'history': {照合名: set(年)} , 'years': [年...] }"""
    if _REP_INFO_CACHE:
        return _REP_INFO_CACHE
    import json
    rank = {}
    try:
        from pref_order import pref_sort_key  # 県内総合順位の並べ替え（正本）
        teams_data = json.loads((ROOT / "data" / "teams.json").read_text(encoding="utf-8"))
        for slug, pref in teams_data.items():
            if not isinstance(pref, dict) or "teams" not in pref:
                continue
            m = {}
            for i, t in enumerate(sorted(pref["teams"], key=pref_sort_key), 1):
                for nm in [t.get("name")] + list(t.get("aliases") or []):
                    for k in _name_keys(nm or ""):
                        m.setdefault(k, i)
            rank[slug] = m
    except Exception as e:  # 付記が作れなくても特設ページ本体は止めない
        warnings.append(f"県内順位の読み込みに失敗（付記なしで続行）: {type(e).__name__}: {e}")
    history, years = {}, []
    try:
        import yaml
        d = yaml.safe_load((ROOT / "data" / "tournaments_data.yml").read_text(encoding="utf-8"))
        for y, info in (d.get("all_japan_highschool") or {}).items():
            reps = (info or {}).get("都道府県代表") or []
            if not reps:
                continue
            years.append(int(y))
            for r in reps:
                nm = r.get("name") if isinstance(r, dict) else r
                for k in _name_keys(nm or ""):
                    history.setdefault(k, set()).add(int(y))
    except Exception as e:
        warnings.append(f"歴代代表（tournaments_data.yml）の読み込みに失敗（出場歴なしで続行）: {type(e).__name__}: {e}")
    _REP_INFO_CACHE.update({"rank": rank, "history": history, "years": sorted(years),
                            "official": _load_official_notes()})
    return _REP_INFO_CACHE


def rep_note(slug, name):
    """代表校の後ろに付ける小さな付記のHTML。何も分からなければ空文字。"""
    if not name or name == "確認中":
        return ""
    info = _load_rep_info()
    parts = []
    # 所属リーグ（インハイページと同じ表・同じ短縮名。県名は行頭にあるので省く）
    try:
        from generate_interhigh_page import SCHOOL_LEAGUE_MAP, _norm_team
        meta = SCHOOL_LEAGUE_MAP.get(_norm_team(name)) or SCHOOL_LEAGUE_MAP.get(_norm_team(name + "高校"))
        if meta:
            lg, url = meta[1], (meta[2] if len(meta) > 2 else "")
            parts.append(f'<a href="{esc(url)}" style="text-decoration:none;">{esc(lg)}</a>' if url else esc(lg))
    except Exception:
        pass
    # 県内総合順位
    r = None
    for k in _name_keys(name):
        r = info["rank"].get(slug, {}).get(k)
        if r:
            break
    if r and r < 99:
        parts.append(f"県内{r}位")
    # 出場歴：公式の回数（各県代表）があればそれ。無ければ直近10大会（tournaments_data.yml にある年だけ）から判定
    official = _official_note(info, slug, name)
    years = info["years"]
    if official:
        parts.append(esc(official))
    elif years:
        app = set()
        for k in _name_keys(name):
            app |= info["history"].get(k, set())
        last = years[-1]
        n = len(years)
        if last in app:
            streak = 1
            y = last
            while y - 1 in years and y - 1 in app:
                streak += 1
                y -= 1
            # 10大会すべて出場なら、それより前も続いている可能性がある（青森山田は実際30年連続）
            parts.append(f"{streak + 1}年以上連続" if streak == n else f"{streak + 1}年連続")
        elif app:
            parts.append(f"{SEASON_YEAR - max(app)}大会ぶり")
        else:
            parts.append(f"直近{n}大会は出場なし")
    if not parts:
        return ""
    # [2026-11-16] 括弧全体を折り返し禁止にすると、320px幅で「（プリンス北信越1部・県内1位・3大会ぶり33回目）」が
    #   画面の外へ11pxはみ出した（星稜・丸岡）。項目ごとに折り返し禁止にし、「・」の後ろでは改行できるようにする。
    items = [f'<span style="white-space:nowrap;">{p}</span>' for p in parts]
    items[0] = items[0].replace(">", ">（", 1)
    items[-1] = items[-1][:-len("</span>")] + "）</span>"
    return ('<wbr><span style="font-size:0.82em;font-weight:400;color:var(--text-light,#64748b);">'
            + "・<wbr>".join(items) + "</span>")


SEASON_YEAR = 2026  # 第105回＝2026年度


def analyze(slug):
    path = TDIR / "senshuken-2026" / f"{slug}-senshuken-2026.md"  # [2026-10-10] 大会フォルダへ移動
    if not path.exists():
        return None
    meta, rounds = parse_md(path)
    finals = [r for r in rounds if is_final(slug, r["key"])]
    reps = []  # [(label, winner or None)]
    final_matches = []  # [2026-10-28] [(label, a, b, winner, score, dates)] チームページの代表バッジ用
    for r in finals:
        label = r["key"].replace("決勝", "") if slug == "tokyo" else ""
        if r["played"]:
            w = r["played"][0][2]
            if w is None:
                warnings.append(f"{slug}: 「{r['key']}」に結果があるが勝者を判定できない → 代表欄は「確認中」")
            reps.append((label, w if w else "確認中"))
            a, b, _, score = r["played"][0]
            final_matches.append((label, a, b, w, score, r["dates"]))
    # [2026-12-09] 東京の代表欄は JFA の呼び方（東京A／東京B）で出す。都の予選の「A/Bブロック」と
    #   JFA の「東京A/B」は一致しない（2026年度：堀越＝予選Aブロック優勝だが JFA では東京B）。
    #   md の frontmatter `jfa_labels: 帝京=東京A, 堀越=東京B` で校名ごとに指定し、A→B の順に並べる。
    #   チームページのバッジ用 final_matches は予選の見出しのまま（県予選の事実なので変えない）。
    jfa = dict(p.split("=", 1) for p in (s.strip() for s in meta.get("jfa_labels", "").split(",")) if "=" in p)
    if jfa:
        jfa = {k.strip(): v.strip() for k, v in jfa.items()}
        reps = sorted(((jfa.get(w, lb), w) for lb, w in reps), key=lambda x: x[0])
    played_rounds = [r for r in rounds if r["played"]]
    n_played = sum(len(r["played"]) for r in rounds)
    latest = None
    if played_rounds:
        # 日付が分かるラウンドは日付の新しい方、日付が無ければファイル内で後ろの方
        latest = max(enumerate(played_rounds),
                     key=lambda t: (max((season_key(x) for x in t[1]["dates"]), default=(0, 0)), t[0]))[1]["key"]
    final_dates = sorted({d for r in finals for d in r["dates"]}, key=season_key)
    rd = parse_round_dates(meta)
    if not final_dates and rd.get("決勝"):
        final_dates = sorted(set(rd["決勝"]), key=season_key)  # [2026-10-28] 見出しが無ければ round_dates で補う
    first_dates = sorted({d for r in rounds for d in r["dates"]}, key=season_key)
    # [2026-10-28] 「今週の準決勝・決勝」用：まだ全試合終わっていない準決勝・決勝とその日付
    upcoming = []  # [(dates, label, pending_or_None)]
    seen = set()
    for r in rounds:
        if not (is_final(slug, r["key"]) or is_semi(r["key"])):
            continue
        # 東京以外の決勝は「決勝」に揃える（下の round_dates 補完の seen と突き合わせるため）
        label = "準決勝" if is_semi(r["key"]) else (r["key"] if slug == "tokyo" else "決勝")
        dates = r["dates"] or rd.get("準決勝" if is_semi(r["key"]) else "決勝") or []
        done = bool(r["played"]) and r["pending"] == 0
        if dates and not done:
            upcoming.append((dates, label))
            seen.add(label)
    # 見出し自体がまだ無い県は round_dates だけで出す（決勝の見出しは直前にしか作られない県が多い）
    for name in ("準決勝", "決勝"):
        if name in seen or not rd.get(name):
            continue
        if name == "決勝" and slug == "tokyo":
            continue  # 東京は A/Bブロック決勝の見出しで数える
        upcoming.append((rd[name], name))
    return {
        "upcoming": upcoming,
        "final_matches": final_matches,
        "status": meta.get("status", ""),
        "n_played": n_played,
        "latest": latest,
        "reps": reps,
        "final_dates": final_dates,
        "first_date": first_dates[0] if first_dates else None,
        "has_final_heading": bool(finals),
    }


def state_label(info):
    need = 2 if info.get("tokyo") else 1
    decided = [w for _, w in info["reps"] if w and w != "確認中"]
    if len(decided) >= need:
        return "代表決定", "done"
    if info["n_played"] == 0:
        if info["first_date"]:
            m, d = info["first_date"]
            td = today()
            if season_key((m, d)) <= season_key((td.month, td.day)):
                # 開幕日は過ぎたが、koko側にまだスコアが無い（翌日以降の自動更新で入る）
                return f"結果反映待ち（{m}/{d}開幕）", "pre"
            return f"開幕前（{m}/{d}〜）", "pre"
        return "開幕前", "pre"
    return f"{info['latest']}まで終了", "live"


def render_upcoming(all_info):
    """今日から UPCOMING_DAYS 日以内に日付がある準決勝・決勝を日付順に。該当なしなら空文字。"""
    td = today()
    lo = season_key((td.month, td.day))
    import datetime as _dt
    end = _dt.date(td.year, td.month, td.day) + _dt.timedelta(days=UPCOMING_DAYS)
    hi = season_key((end.month, end.day))
    by_date = {}  # (m,d) -> [(name, label)]
    for _, prefs in REGIONS:
        for slug, name in prefs:
            for dates, label in all_info[slug].get("upcoming", []):
                for d in dates:
                    if lo <= season_key(d) <= hi:
                        by_date.setdefault(d, []).append((slug, name, label))
    if not by_date:
        return ""
    out = ['      <div class="senshuken-upcoming" style="margin:0 0 18px;padding:10px 14px;'
           'border:1px solid var(--border-color,#e2e8f0);border-radius:6px;">',
           f'        <p style="margin:0 0 6px;font-weight:700;">今週の準決勝・決勝（{td.month}/{td.day}から{UPCOMING_DAYS}日以内）</p>',
           '        <ul style="list-style:none;padding:0;margin:0;font-size:0.92em;line-height:1.9;">']
    for d in sorted(by_date, key=season_key):
        finals = [(s_, n) for s_, n, lb in by_date[d] if lb != "準決勝"]
        semis = [(s_, n) for s_, n, lb in by_date[d] if lb == "準決勝"]
        parts = []
        if finals:
            parts.append("決勝：" + "・".join(f'<a href="/prefectures/{s_}/">{n}</a>' for s_, n in finals))
        if semis:
            parts.append("準決勝：" + "・".join(f'<a href="/prefectures/{s_}/">{n}</a>' for s_, n in semis))
        out.append(f'          <li><span style="font-weight:600;min-width:3.2em;display:inline-block;">{d[0]}/{d[1]}</span>'
                   + "　".join(parts) + '</li>')
    out.append('        </ul>')
    out.append('      </div>')
    return "\n".join(out)


def render_prefs(all_info):
    out = []
    up = render_upcoming(all_info)
    if up:
        out.append(up)
    out.append('      <div class="senshuken-prefs">')
    for region, prefs in REGIONS:
        out.append(f'        <h3 style="margin:22px 0 8px;font-size:1.02rem;">{region}</h3>')
        out.append('        <ul style="list-style:none;padding:0;margin:0;">')
        for slug, name in prefs:
            info = all_info[slug]
            label, kind = state_label(info)
            # 2026-10-24 色つきの丸いバッジをやめ、文字だけにした（KeiがAIっぽいと判断）。代表決定だけ文字を濃くする
            color = {"done": "var(--text-color,#1f2937)", "live": "var(--text-light,#64748b)", "pre": "var(--text-light,#64748b)"}[kind]
            if info["reps"] and any(w for _, w in info["reps"]):
                rep_txt = " ／ ".join(
                    (f"{lb}：" if lb else "") + rep_link(w) + rep_note(slug, w) for lb, w in info["reps"] if w)
                rep_html = f'<span style="font-weight:700;">代表：{rep_txt}</span>'
            elif info["final_dates"]:
                rep_html = f'<span style="font-size:0.85em;color:var(--text-light,#64748b);">決勝 {fmt_dates(info["final_dates"])}</span>'
            else:
                rep_html = ""
            out.append(
                '          <li style="display:flex;flex-wrap:wrap;align-items:center;gap:6px 10px;'
                'padding:7px 2px;border-bottom:1px solid var(--border-color,#e2e8f0);">'
                # 1行に収める（スマホで47行×2段になると4,000px超になったため、右端の文字リンクは「›」だけにした）
                f'<a href="/prefectures/{slug}/" style="font-weight:600;min-width:5.5em;">{name}予選</a>'
                f'<span style="font-size:0.85em;color:{color};">{esc(label)}</span>'
                f'{rep_html}'
                f'<a href="/prefectures/{slug}/" aria-label="{name}のトーナメント表・県内順位" style="margin-left:auto;text-decoration:none;">›</a>'
                '</li>')
        out.append('        </ul>')
    out.append('      </div>')
    return "\n".join(out)


def _opening_sentence():
    """抽選後の要約に入れる開幕戦の一文。frontmatter の opening_match が無い・読めないときは ''。"""
    if not FINAL_MD.exists():
        return ""
    text = FINAL_MD.read_text(encoding="utf-8")
    parts = text.split("---", 2)
    fm = parts[1] if len(parts) == 3 and text.startswith("---") else ""
    m = re.search(r"^opening_match:\s*(.+?)\s*$", fm, re.M)
    if not m:
        return ""
    teams = [x.strip().strip("\"'") for x in re.split(r"\s+vs\s+", m.group(1).strip().strip("\"'"))]
    if len(teams) != 2 or not all(teams):
        warnings.append(f"opening_match（senshuken-final-2026.md）が「A vs B」の形で読めない → 開幕戦の一文は省く: {m.group(1)}")
        return ""
    # 各県代表の全校（付記の括弧は外す）→ 県名。表記ゆれは teams.json の name/aliases（県内の同じ番号＝同じチーム）で照合
    entries = []
    for ln in parse_sections(FINAL_MD).get("各県代表", []):
        lm = re.match(r"^\s*-\s*([^:：]+)[:：]\s*(.+)$", ln)
        if not lm:
            continue
        pref = lm.group(1).strip()
        pref = "東京" if pref == "東京都" else re.sub(r"[県府]$", "", pref)
        for token in re.split(r"[、,]", lm.group(2).strip()):
            nm = re.sub(r"[（(][^（）()]*[）)]\s*$", "", token.strip()).strip()
            if nm:
                entries.append((pref, nm))
    slug_of = {name: slug for slug, name in PREF_NAME.items()}
    rank = _load_rep_info()["rank"]
    out = []
    for team in teams:
        keys = _name_keys(team)
        hit = None
        for pref, nm in entries:
            ident = rank.get(slug_of.get(pref, ""), {})
            ks = _name_keys(nm)
            if ks & keys or ({ident.get(k) for k in keys} - {None}) & ({ident.get(k) for k in ks} - {None}):
                hit = pref
                break
        if hit is None:
            warnings.append(f"opening_match の「{team}」が各県代表（senshuken-final-2026.md）に見つからない → 開幕戦の一文は省く")
            return ""
        out.append(f"{re.sub(r'(高等学校|高校)$', '', _norm(team))}（{hit}）")
    return f"開幕戦（12月28日・国立競技場）は{out[0]}対{out[1]}。"


def render_summary(all_info, n_reps, n_started, rep_list, drawn=False):
    if drawn:
        # [2026-11-11] 抽選後（トーナメント表が描けたとき）の文。抽選日「11月16日」は今年だけの文なので固定で書く
        text = ("第105回全国高校サッカー選手権大会（2026年度）は2026年12月28日開幕・2027年1月11日決勝。"
                "11月16日の抽選で出場48校の組み合わせが決まりました。"
                f"{_opening_sentence()}"
                "1回戦は12月29日、決勝は2027年1月11日に国立競技場で行われます。"
                "トーナメント表と各校の所属リーグ・出場回数は下に掲載しています。"
                "前回第104回は神村学園（鹿児島）が初優勝し、インターハイとの夏冬2冠を達成しました。")
        return ('      <p class="blog-article__summary" style="margin:0 0 24px;padding:2px 0 2px 14px;'
                'border-left:2px solid var(--border-color,#cbd5e1);font-size:0.97rem;line-height:1.85;">\n'
                f'        {esc(text)}\n      </p>')
    t = today()
    stamp = f"{t.month}月{t.day}日現在、"
    if n_reps == 0:
        # ⚠️「最初の県決勝は◯日」とは書かない：決勝の見出しがmdに入っているのは一部の県だけで、
        #    それより早い決勝の県があっても分からないため（誤った断定をAIに引用させない）。
        status = f"47都道府県のうち{n_started}都道府県で試合結果が出ており、代表はまだ決まっていません。"
    else:
        shown = "、".join(rep_list[:6]) + ("など" if len(rep_list) > 6 else "")
        status = f"出場48代表のうち{n_reps}校が決まりました（{shown}）。"
    text = ("第105回全国高校サッカー選手権大会（2026年度）は2026年12月28日開幕・2027年1月11日決勝。"
            f"{stamp}{status}各都道府県の予選の進み具合と代表校は、下の一覧で毎日更新しています。"
            "前回第104回は神村学園（鹿児島）が初優勝し、インターハイとの夏冬2冠を達成しました。")
    return ('      <p class="blog-article__summary" style="margin:0 0 24px;padding:2px 0 2px 14px;'
            'border-left:2px solid var(--border-color,#cbd5e1);font-size:0.97rem;line-height:1.85;">\n'
            f'        {esc(text)}\n      </p>')


def replace_between(html, start, end, inner):
    if html.count(start) != 1 or html.count(end) != 1:
        return None
    a = html.index(start) + len(start)
    b = html.index(end)
    if a > b:
        return None
    return html[:a] + "\n" + inner + "\n      " + html[b:]


def parse_sections(path):
    """md を「## 見出し」ごとの行リストにする（generate_interhigh_page.parse_source と同じ分け方）。"""
    text = path.read_text(encoding="utf-8")
    parts = text.split("---", 2)
    body = parts[2] if len(parts) == 3 and text.startswith("---") else text
    body = re.sub(r"<!--.*?-->", "", body, flags=re.S)
    sections, cur = {}, None
    for line in body.splitlines():
        h = re.match(r"^##\s+(.*)$", line)
        if h:
            cur = h.group(1).strip()
            sections[cur] = []
        elif cur is not None:
            sections[cur].append(line)
    return sections


def render_bracket():
    """本大会トーナメント表の区間の中身と、全枠がうまったか、を返す。
    描かない（抽選前・書きかけ）ときは ("", False)。
    [2026-11-16] 抽選会の途中は未決の枠を「抽選待ち」にした32行で表を描く。「抽選待ち」が1つでも残るあいだは
    complete=False（要約・title は抽選前の文のまま）。「抽選待ち」は名寄せされずリンク・県名なしの文字で出る。"""
    if not FINAL_MD.exists():
        return "", False
    sections = parse_sections(FINAL_MD)
    key = next((k for k in sections if k.startswith("トーナメント表")), None)
    rows = [l for l in sections.get(key, []) if l.strip().startswith("- ")] if key else []
    if not rows:
        return "", False
    if len(rows) != BRACKET_ROWS:
        print(f"[要確認] 選手権2026本大会: トーナメント表が{len(rows)}行（{BRACKET_ROWS}行のときだけ描く）。表は出さない。")
        return "", False
    n_pending = sum(len(re.findall(PENDING, l)) for l in rows)
    # 描くときだけ読み込む（import 時に team-profiles 等を読むが、書き込みはしない）
    from generate_interhigh_page import render_bracket_svg  # noqa: E402
    svg = render_bracket_svg(sections, sections.get("各県代表", []))
    if not svg:
        print("[要確認] 選手権2026本大会: トーナメント表を描けなかった。表は出さない。")
        return "", False
    if n_pending:
        print(f"選手権2026本大会: 抽選待ち {n_pending}/{TOTAL_REPS} 枠（全部うまるまで要約は抽選前の文のまま）")
    cards = ""
    if n_pending == 0:
        sched = _load_schedule(sections, rows)
        try:
            cards = render_first_round(rows, sections.get("各県代表", []), sched)
        except Exception as e:  # 一覧の不具合で表まで止めない
            print(f"[要確認] 選手権2026本大会: 1回戦の組み合わせ一覧の生成で例外 {type(e).__name__}: {e}。一覧は出さない。")
            cards = ""
        if sched:
            try:
                cards += render_schedule(sched, sections, rows)
            except Exception as e:
                print(f"[要確認] 選手権2026本大会: 試合日程と会場の生成で例外 {type(e).__name__}: {e}。日程は出さない。")
    return ('      <section class="lp-section" id="bracket">\n'
            '        <h2><i class="fas fa-network-wired"></i> 本大会トーナメント表（組み合わせ）</h2>\n'
            f'        {svg}\n'
            f'{cards}'
            '      </section>'), n_pending == 0


def drawn_bracket():
    """[2026-11-16] 英語版と共通の「組み合わせ決定」の判定。32行そろい・抽選待ち0なら (sections, rows)、それ以外は None。"""
    if not FINAL_MD.exists():
        return None
    sections = parse_sections(FINAL_MD)
    key = next((k for k in sections if k.startswith("トーナメント表")), None)
    rows = [l for l in sections.get(key, []) if l.strip().startswith("- ")] if key else []
    if len(rows) != BRACKET_ROWS or any(PENDING in l for l in rows):
        return None
    return sections, rows


# ---- [2026-11-16] トーナメント表の下の「1回戦の組み合わせ」一覧（校名＋（県・リーグ））----
# インハイ特設ページの「1回戦（7/25）」と同じ見た目（generate_interhigh_page の team_link・league_suffix）。
# 抽選待ちが0のときだけ出す（表の区間の中に入れるので、新しいマーカーは使わない）。
# 32行の並びは第104回の抽選会の表と同じ型＝8行ずつ A〜D ブロック。
BLOCKS = "ABCD"
FIRST_ROUND_DATE = "12月29日"
OPENING_LABEL = "開幕戦・12/28 国立"


def _rep_prefs(reps_lines):
    """「## 各県代表」から {校名: 県名}。付記の括弧は外す。"""
    out = {}
    for ln in reps_lines:
        lm = re.match(r"^\s*-\s*([^:：]+)[:：]\s*(.+)$", ln)
        if not lm:
            continue
        pref = lm.group(1).strip()
        for token in re.split(r"[、,]", lm.group(2).strip()):
            nm = re.sub(r"[（(][^（）()]*[）)]\s*$", "", token.strip()).strip()
            if nm:
                out[nm] = pref
    return out


def _opening_pair():
    """frontmatter の opening_match を {校名A, 校名B} で返す。無い・読めないときは空集合。"""
    text = FINAL_MD.read_text(encoding="utf-8")
    parts = text.split("---", 2)
    fm = parts[1] if len(parts) == 3 and text.startswith("---") else ""
    m = re.search(r"^opening_match:\s*(.+?)\s*$", fm, re.M)
    if not m:
        return set()
    teams = [x.strip().strip("\"'") for x in re.split(r"\s+vs\s+", m.group(1).strip().strip("\"'"))]
    return set(teams) if len(teams) == 2 and all(teams) else set()


def _school_html(name, prefs, no_league):
    """校名リンク＋（県・リーグ）。リーグが分からない学校は（県）だけ。"""
    from generate_interhigh_page import team_link, league_suffix  # noqa: E402
    pref = prefs.get(name, "")
    if not pref:
        warnings.append(f"1回戦の組み合わせ一覧: 「{name}」が各県代表に無い（表記ゆれ？）")
    suffix = league_suffix(name, pref) or league_suffix(name + "高校", pref)
    if not suffix:
        # 正式名（例：佐野日本大学高校）がリーグ表に無くても、同じチームページの別名（佐野日大高校）で引ける
        from generate_interhigh_page import TEAM_MAP  # noqa: E402
        tid = TEAM_MAP.get(name)
        if tid:
            for alias in (k for k, v in TEAM_MAP.items() if v == tid and k != name):
                suffix = league_suffix(alias, pref)
                if suffix:
                    break
    if not suffix:
        no_league.append(name)
        if pref:
            suffix = ('<wbr><span style="font-size:0.82em;color:var(--text-light,#666);white-space:nowrap;">'
                      f'（{esc(pref)}）</span>')
    return f"{team_link(name)}{suffix}"


PREF_SLUG_BY_NAME = {name: slug for _, prefs in REGIONS for slug, name in prefs}


def _matchup_html(a, b, prefs):
    """[2026-11-17] 1回戦カードの下の「両校のデータを比べる」。失敗したら空文字（カードの行は残す）。"""
    try:
        import senshuken_matchup as mu  # noqa: E402
        from generate_interhigh_page import team_link  # noqa: E402
        info = _load_rep_info()
        datas = []
        for nm in (a, b):
            slug = PREF_SLUG_BY_NAME.get(prefs.get(nm, ""))
            if not slug:
                warnings.append(f"両校のデータ比較: 「{nm}」の県が分からない → このカードの比較表は出さない")
                return ""
            datas.append(mu.school_data(nm, slug, _official_note(info, slug, nm)))
        html = mu.render_matchup(team_link(a), team_link(b), datas[0], datas[1], prefs.get(a), prefs.get(b),
                                 names=(a, b))
        for w in mu.warnings:
            if w not in warnings:
                warnings.append(w)
        return html
    except Exception as e:  # 比較表の不具合で一覧まで止めない
        warnings.append(f"両校のデータ比較: {a} vs {b} で例外 {type(e).__name__}: {e} → このカードの比較表は出さない")
        return ""


CHIP = ('<span style="display:inline-block;margin-left:6px;padding:1px 8px;border-radius:10px;font-size:0.78em;'
        'color:var(--accent-color,#2563eb);border:1px solid var(--accent-color,#2563eb);max-width:100%;box-sizing:border-box;">{}</span>')
# 2026-11-17：nowrap をやめた。inline-block なので、収まる幅では1行のまま・収まらないとき（320pxの長い会場名）だけ印の中で折り返す


def _load_schedule(sections, rows):
    """[2026-11-17] 日程と会場（47試合）。書いていない・食い違いがあれば None（食い違いは [要確認]）。"""
    try:
        import senshuken_schedule as ss  # noqa: E402
        matches, probs = ss.load(sections, rows)
    except Exception as e:
        print(f"[要確認] 選手権2026本大会: 日程と会場の読み込みで例外 {type(e).__name__}: {e}。日程は出さない。")
        return None
    for pr in probs:
        print(f"[要確認] 選手権2026本大会 日程と会場: {pr}（日程は出さない）")
    return matches


def _find_result(a, b, prefs, results):
    """a vs b の結果行（a を左にそろえた (a点, b点, PK, 左右を入れ替えたか, 元の行のキー)）の一覧。校名は短縮名でもよい。"""
    import senshuken_matchup as mu  # noqa: E402
    ka = mu.keys_of(a, PREF_SLUG_BY_NAME.get(prefs.get(a, "")))
    kb = mu.keys_of(b, PREF_SLUG_BY_NAME.get(prefs.get(b, "")))
    hits = []
    for key, (ra, ga, gb, pk, rb) in results.items():
        if mu.same(ra, ka) and mu.same(rb, kb):
            hits.append((ga, gb, pk, False, key))
        elif mu.same(ra, kb) and mu.same(rb, ka):
            hits.append((gb, ga, (pk[1], pk[0]) if pk else None, True, key))
    return hits


def _load_scorers(sections):
    """{結果行のキー（collect_results と同じ）: "左 ／ 右"}。試合行の直下の「得点：」行だけを拾う。"""
    from generate_interhigh_page import collect_results  # noqa: E402
    out = {}
    for name, lines in sections.items():
        last = None
        for ln in lines:
            m = re.match(r"^\s*得点(?:者)?[：:]\s*(.+?)\s*$", ln)
            if m:
                if last is None:
                    warnings.append(f"得点者: 「{name}」で試合行の直下にない行がある: {ln.strip()}")
                else:
                    out[last] = m.group(1)
                last = None
            elif ln.strip():
                last = next(iter(collect_results({name: [ln]})), None)
    return out


VS_HTML = '<span style="color:#888;">vs</span>'


def _result_parts(a, b, prefs, results, scorers):
    """(真ん中のHTML, 得点者の行のHTML)。結果が無ければ ("vs", "")。"""
    from generate_interhigh_page import _short_label  # noqa: E402
    hits = _find_result(a, b, prefs, results) if a and b else []
    if len(hits) != 1:
        return VS_HTML, ""
    ga, gb, pk, swapped, key = hits[0]
    pk_html = f'<span style="font-size:0.82em;">（PK{pk[0]}-{pk[1]}）</span>' if pk else ""
    mid = f'<strong style="white-space:nowrap;margin:0 4px;">{ga}-{gb}{pk_html}</strong>'
    if key not in scorers:
        return mid, ""
    from build_club_youth_bracket import count_goals, parse_scorer_line  # noqa: E402
    sc = parse_scorer_line(scorers[key])
    if sc and swapped:
        sc = (sc[1], sc[0])
    if not sc or (count_goals(sc[0]), count_goals(sc[1])) != (ga, gb):
        warnings.append(f"得点者: {a} {ga}-{gb} {b} の得点者の人数か書き方がスコアと合わない → 得点者は出さない")
        return mid, ""
    parts = [f'<strong>{esc(_short_label(nm))}</strong> {esc(x)}' for nm, x in ((a, sc[0]), (b, sc[1])) if x]
    if not parts:
        return mid, ""
    return mid, ('<div style="margin-top:4px;font-size:0.86em;line-height:1.7;color:var(--text-light,#64748b);">'
                 f'得点：{" ／ ".join(parts)}</div>')


def render_first_round(rows, reps_lines, sched=None):
    prefs = _rep_prefs(reps_lines)
    opening = _opening_pair()
    no_league = []
    li_style = "padding:10px 12px;border-bottom:1px solid var(--border-color,#e5e7eb);font-size:1.05em;"
    tag = ('<span style="display:inline-block;margin-left:6px;padding:1px 8px;border-radius:10px;font-size:0.78em;'
           'font-weight:600;color:#fff;background:var(--accent-color,#2563eb);white-space:nowrap;">'
           f'{esc(OPENING_LABEL)}</span>')
    out = [f'        <h3 style="margin-top:28px;color:var(--accent-color,#2563eb);">1回戦の組み合わせ（{FIRST_ROUND_DATE}）</h3>\n']
    try:
        from senshuken_matchup import MU_STYLE  # noqa: E402
        out.append("        " + MU_STYLE)
    except Exception as e:
        warnings.append(f"両校のデータ比較: 読み込みに失敗（比較表なしで続行）: {type(e).__name__}: {e}")
    first_by_row, second_by_row = {}, {}
    if sched:
        import senshuken_schedule as ss  # noqa: E402
        first_by_row, second_by_row = ss.by_row(sched, rows)
    from generate_interhigh_page import collect_results  # noqa: E402
    sections = parse_sections(FINAL_MD)
    results, scorers = collect_results(sections), _load_scorers(sections)
    seeds = []
    n_cards = n_done = n_scorers = 0
    for bi, blk in enumerate(BLOCKS):
        items = []
        for ri, ln in enumerate(rows[bi * 8:(bi + 1) * 8], start=bi * 8):
            sides = [s.strip() for s in re.split(r"\s+vs\s+", ln.strip()[2:].strip())]
            if len(sides) == 2:
                a, b = sides
                mark = tag if {a, b} == opening else ""
                mt = first_by_row.get(ri)
                if mt:
                    if mark:  # 開幕戦は日時・会場を印に出すので、開幕戦の札は「開幕戦」だけにする
                        mark = tag.replace(esc(OPENING_LABEL), "開幕戦")
                    mark += CHIP.format(esc(f"【{mt['no']}】{ss.when(mt)}"))
                mid, goals = _result_parts(a, b, prefs, results, scorers)
                n_done += mid != VS_HTML
                n_scorers += bool(goals)
                items.append(f'<li style="{li_style}">{_school_html(a, prefs, no_league)} '
                             f'{mid} {_school_html(b, prefs, no_league)}{mark}'
                             f'{goals}{_matchup_html(a, b, prefs)}</li>')
                n_cards += 1
            else:
                mt = second_by_row.get(ri)
                seeds.append((blk, sides[0], CHIP.format(esc(f"【{mt['no']}】{ss.when(mt)}")) if mt else ""))
        out.append(f'        <h4 style="margin:18px 0 4px;">{blk}ブロック</h4>'
                   f'<ul style="list-style:none;padding:0;margin:0;">{"".join(items)}</ul>\n')
    print(f"選手権2026本大会: 1回戦のカード 結果あり {n_done}・得点者あり {n_scorers}")
    # [2026-11-17] 日程（マッチナンバー）が読めるときは「2回戦の組み合わせ」16カード（シード同士は今すぐ比較表、
    #   1回戦の勝者待ちの枠は結果が入ると自動で校名＋比較表に差し替え）。読めないときは従来のシード16校一覧。
    seeds_done = False
    if sched:
        try:
            out.append(render_second_round(rows, sched, prefs, no_league))
            seeds_done = True
        except Exception as e:
            warnings.append(f"2回戦の組み合わせ: 例外 {type(e).__name__}: {e} → 従来のシード16校一覧を出す")
    # 2回戦から登場（シード16校）
    seed_items = "" if seeds_done else "".join(f'<li style="{li_style}"><span style="color:#888;font-size:0.85em;">{blk}</span> '
                         f'{_school_html(nm, prefs, no_league)}{chip}</li>' for blk, nm, chip in seeds)
    if not seeds_done:
        out.append('        <h3 style="margin-top:28px;color:var(--accent-color,#2563eb);">2回戦から登場（シード16校）</h3>'
                   f'<ul style="list-style:none;padding:0;margin:0;">{seed_items}</ul>\n')
    if n_cards != 16 or len(seeds) != 16:
        warnings.append(f"1回戦の組み合わせ一覧: カード{n_cards}・シード{len(seeds)}（16・16のはず）")
    if opening and not any(tag in o or tag.replace(esc(OPENING_LABEL), "開幕戦") in o for o in out):
        warnings.append(f"1回戦の組み合わせ一覧: opening_match {sorted(opening)} が1回戦のカードに無い → 開幕戦の印なし")
    if no_league:
        print(f"選手権2026本大会: 所属リーグが分からず（県）だけの学校 {len(no_league)}校: {'、'.join(no_league)}")
    return "".join(out)


def first_round_winner(a, b, prefs, results):
    """[2026-11-17] 1回戦 a vs b の勝者（結果行が無ければ None）。結果行の校名は短縮名でもよい
    （「日大藤沢 2-1 生駒高校」）。名寄せは senshuken_matchup の keys_of（チームページ・teams.json の別名）。"""
    hits = _find_result(a, b, prefs, results)
    if len(hits) != 1:
        if len(hits) > 1:
            warnings.append(f"2回戦の組み合わせ: 1回戦 {a} vs {b} の結果行が{len(hits)}本ある → 勝者は出さない")
        return None
    ga, gb, pk = hits[0][:3]
    if ga != gb:
        return a if ga > gb else b
    if pk and pk[0] != pk[1]:
        return a if pk[0] > pk[1] else b
    warnings.append(f"2回戦の組み合わせ: 1回戦 {a} vs {b} が引き分けでPKも無い → 勝者は出さない")
    return None


def render_second_round(rows, sched, prefs, no_league):
    """[2026-11-17 Kei依頼] 「2回戦の組み合わせ（12月31日）」16カード。
    - シード同士（抽選番号どうし）のカードは、今すぐ校名＋「両校のデータを比べる」。
    - 1回戦の勝者どうしのカードは「A／Bの勝者」と出し、md の「## 1回戦」に結果行（- A 2-1 B）が入ったら
      自動で勝ち上がった学校に差し替える。両方そろったら比較表も出る（片方だけなら比較表は出さない）。
    - 並びは各ブロックの上から（トーナメント表と同じ順）。左右もトーナメント表の上側を左に。"""
    import senshuken_schedule as ss  # noqa: E402
    from generate_interhigh_page import collect_results  # noqa: E402
    sections = parse_sections(FINAL_MD)
    results, scorers = collect_results(sections), _load_scorers(sections)
    cells = [[x.strip() for x in re.split(r"\s+vs\s+", ln.strip()[2:].strip()) if x.strip()] for ln in rows]
    drows = ss.draw_rows()
    same_row = {}
    for n, r in drows.items():
        same_row.setdefault(r, []).append(n)

    def draw_name(n):
        r = drows[n]
        ns = sorted(same_row[r])
        return cells[r][ns.index(n)] if len(cells[r]) == len(ns) else None

    def side_info(side):
        """(行番号, 校名 or None, 待ちの表示)"""
        kind, n = side
        if kind == "draw":
            return drows[n], draw_name(n), ""
        prev = sched[n]
        r = min(prev["rows"])
        if not all(x[0] == "draw" for x in prev["sides"]) or len(cells[r]) != 2:
            return r, None, f"【{n}】の勝者"
        a, b = cells[r]  # 左右はトーナメント表の並び
        return r, first_round_winner(a, b, prefs, results), f"{a}／{b}の勝者"

    li_style = "padding:10px 12px;border-bottom:1px solid var(--border-color,#e5e7eb);font-size:1.05em;"
    wait_style = "color:var(--text-light,#64748b);font-size:0.92em;"
    r2 = sorted((m for m in sched.values() if m["round"] == "2回戦"), key=lambda m: min(m["rows"]))
    if len(r2) != 16:
        raise ValueError(f"2回戦が{len(r2)}試合（16のはず）")
    out = ['        <h3 style="margin-top:28px;color:var(--accent-color,#2563eb);">2回戦の組み合わせ（12月31日）</h3>\n'
           '        <p style="font-size:0.9em;color:var(--text-light,#666);margin:4px 0 8px;">シード校（16校）は2回戦から登場します。'
           '「〇〇／〇〇の勝者」の枠は、1回戦の結果が入ると勝ち上がった学校に自動で入れ替わり、両校のデータも比べられるようになります。</p>\n']
    n_full = 0
    for bi, blk in enumerate(BLOCKS):
        items = []
        for mt in (m for m in r2 if min(m["rows"]) // 8 == bi):
            sides = sorted((side_info(sd) for sd in mt["sides"]), key=lambda t: t[0])
            html_sides = [(_school_html(nm, prefs, no_league) if nm else f'<span style="{wait_style}">{esc(wait)}</span>')
                          for _, nm, wait in sides]
            chip = CHIP.format(esc(f"【{mt['no']}】{ss.when(mt)}"))
            a, b = sides[0][1], sides[1][1]
            table = _matchup_html(a, b, prefs) if a and b else ""
            n_full += bool(table)
            mid, goals = _result_parts(a, b, prefs, results, scorers)
            items.append(f'<li style="{li_style}">{html_sides[0]} {mid} '
                         f'{html_sides[1]}{chip}{goals}{table}</li>')
        out.append(f'        <h4 style="margin:18px 0 4px;">{blk}ブロック</h4>'
                   f'<ul style="list-style:none;padding:0;margin:0;">{"".join(items)}</ul>\n')
    print(f"選手権2026本大会: 2回戦の組み合わせ 16試合（両校そろって比較表あり {n_full}）")
    return "".join(out)


def render_schedule(sched, sections, rows):
    """[2026-11-17] 表の区間の最後に「試合日程と会場（全47試合）」。日ごとに見出し、1行＝1試合。
    勝者は各回戦の結果行から自動で埋まる（未決は「【n】の勝者」、1回戦の勝者待ちは「A／Bの勝者」）。"""
    import senshuken_schedule as ss  # noqa: E402
    from generate_interhigh_page import team_link, collect_results, _norm_team  # noqa: E402
    prefs = _rep_prefs(sections.get("各県代表", []))
    results, scorers = collect_results(sections), _load_scorers(sections)
    names = {}
    for n, r in ss.draw_rows().items():
        cell = [x.strip() for x in re.split(r"\s+vs\s+", rows[r].strip()[2:].strip()) if x.strip()]
        # 同じ行に2校＝抽選番号の小さい方が左
        same = sorted(k for k, v in ss.draw_rows().items() if v == r)
        names[n] = cell[same.index(n)] if len(cell) == len(same) else None
    if any(v is None for v in names.values()):
        print("[要確認] 選手権2026本大会: 抽選番号と校名の対応が取れない。日程は出さない。")
        return ""
    winners = {}

    def who(side):
        kind, n = side
        return names[n] if kind == "draw" else winners.get(n)

    def score(mt):
        a, b = who(mt["sides"][0]), who(mt["sides"][1])
        if not a or not b:
            return a, b, None
        r = results.get(frozenset((_norm_team(a), _norm_team(b))))
        if not r:
            return a, b, None
        ra, ga, gb, pk, rb = r
        if _norm_team(ra) != _norm_team(a):
            ga, gb, pk = gb, ga, (pk[1], pk[0]) if pk else None
        win = a if (ga, pk[0] if pk else 0) > (gb, pk[1] if pk else 0) else b
        winners[mt["no"]] = win
        txt = f"{ga}-{gb}" + (f"(PK{pk[0]}-{pk[1]})" if pk else "")
        return a, b, txt

    def label(side, nm):
        if nm:
            pref = prefs.get(nm, "")
            return team_link(nm) + (f'<span style="font-size:0.82em;color:var(--text-light,#666);">（{esc(pref)}）</span>' if pref else "")
        n = side[1]
        prev = sched[n]
        if all(s[0] == "draw" for s in prev["sides"]):
            return (f'<span style="color:var(--text-light,#666);">{esc(names[prev["sides"][0][1]])}／'
                    f'{esc(names[prev["sides"][1][1]])}の勝者</span>')
        return f'<span style="color:var(--text-light,#666);">【{n}】の勝者</span>'

    li_style = "padding:8px 12px;border-bottom:1px solid var(--border-color,#e5e7eb);line-height:1.7;"
    out = ['        <h3 id="schedule" style="margin-top:28px;color:var(--accent-color,#2563eb);">試合日程と会場（全47試合）</h3>\n',
           '        <p style="font-size:0.9em;color:var(--text-light,#666);margin:4px 0 8px;">【 】はマッチナンバー。'
           '会場：' + "／".join(f"{esc(k)}＝{esc(v)}" for k, v in ss.VENUES.items() if k != v) +
           '。結果が入ると勝ち上がった学校が自動で入ります。</p>\n']
    for day, wday, rnd in ss.DAYS:
        ms = sorted((m for m in sched.values() if m["day"] == day), key=lambda m: (m["time"], m["no"]))
        if not ms:
            continue
        items = []
        for mt in sorted(ms, key=lambda m: m["no"]):
            a, b, sc = score(mt)
            mid = f'<strong>{esc(sc)}</strong>' if sc else '<span style="color:#888;">vs</span>'
            # 1・2回戦の得点者は上のカードに出ている
            goals = _result_parts(a, b, prefs, results, scorers)[1] if sc and rnd not in ("1回戦", "2回戦") else ""
            items.append(f'<li style="{li_style}"><span style="display:inline-block;min-width:11em;color:var(--accent-color,#2563eb);'
                         f'font-weight:600;">【{mt["no"]}】{esc(mt["time"])} {esc(mt["venue"])}</span> '
                         f'{label(mt["sides"][0], a)} {mid} {label(mt["sides"][1], b)}{goals}</li>')
        out.append(f'        <h4 style="margin:18px 0 4px;">{esc(day)}（{esc(wday)}）{esc(rnd)}</h4>'
                   f'<ul style="list-style:none;padding:0;margin:0;">{"".join(items)}</ul>\n')
    return "".join(out)


# ---- [2026-12-30 Kei依頼] 得点ランキング ----
# 結果行の直下の「得点：」行から毎回数え直す（順位は手で書かない）。2回戦の結果が1試合でも入ったら出す。
# 1回戦から決勝までの得点を合計。オウンゴールとPK戦のキックは数えない。得点者が無い・人数が合わない試合は
# 数えずに、その試合数を表の注記に出す。見た目はクラブユースU-18の得点ランキングと同じ部品。
RANKING_MIN_GOALS = 2
RANKING_ROUNDS = [("1回戦", 16), ("2回戦", 16), ("3回戦", 8), ("準々決勝", 4), ("準決勝", 2), ("決勝", 1)]
RANKING_SOURCE = "https://www.jfa.jp/match/alljapan_highschool_2026/"


def _player_key(name):
    """同じ選手の書き方の揺れ（空白・﨑/崎・髙/高）をそろえる。表示には最初に出てきた書き方を使う。"""
    s = re.sub(r"\s+", "", unicodedata.normalize("NFKC", name))
    return s.replace("﨑", "崎").replace("髙", "高")


def tally_scorers(sections):
    """{ranked: [(順位, 選手, 校名, 得点)]（全員）, done: {回戦: 試合数}, missing: 得点者を数えられない試合数}"""
    import senshuken_matchup as mu  # noqa: E402
    from generate_interhigh_page import collect_results  # noqa: E402
    from build_club_youth_bracket import count_goals, iter_scorer_items, parse_scorer_line  # noqa: E402
    prefs = _rep_prefs(sections.get("各県代表", []))
    keys = {nm: mu.keys_of(nm, PREF_SLUG_BY_NAME.get(pf)) for nm, pf in prefs.items()}

    def rep_name(nm):
        """結果行の校名（短縮名でもよい）→ 各県代表の校名。1校に決まらなければ None。"""
        if nm in keys:
            return nm
        hits = [k for k, v in keys.items() if mu.same(nm, v)]
        return hits[0] if len(hits) == 1 else None

    goals, shown, done, missing = {}, {}, {}, 0
    for sec, lines in sections.items():
        rnd = next((r for r, _ in RANKING_ROUNDS if sec.startswith(r)), None)
        if not rnd:
            continue
        results, scorers = collect_results({sec: lines}), _load_scorers({sec: lines})
        for key, (a, ga, gb, _pk, b) in results.items():
            done[rnd] = done.get(rnd, 0) + 1
            if ga + gb == 0:
                continue
            sc = parse_scorer_line(scorers[key]) if key in scorers else None
            teams = (rep_name(a), rep_name(b))
            if not sc or (count_goals(sc[0]), count_goals(sc[1])) != (ga, gb) or None in teams:
                why = "校名が各県代表と合わない" if sc and None in teams else "得点者が無いか、人数がスコアと合わない"
                warnings.append(f"得点ランキング: {rnd} {a} {ga}-{gb} {b} は{why} → この試合は数えない")
                missing += 1
                continue
            for team, side in zip(teams, sc):
                for name, g in iter_scorer_items(side):
                    if name.startswith("オウンゴール"):
                        continue
                    k = (_player_key(name), team)
                    shown.setdefault(k, name)
                    goals[k] = goals.get(k, 0) + g
    order = {nm: i for i, nm in enumerate(prefs)}  # 同点は各県代表の並び（北から）
    ranked = []
    for k, g in sorted(goals.items(), key=lambda x: (-x[1], order[x[0][1]], x[0][0])):
        rank = ranked[-1][0] if ranked and ranked[-1][3] == g else len(ranked) + 1
        ranked.append((rank, shown[k], k[1], g))
    return {"ranked": ranked, "done": done, "missing": missing}


def render_scorer_ranking(sections):
    """得点ランキングの1区画。2回戦の結果がまだ無い・該当者がいないときは空文字。"""
    from build_club_youth_bracket import SCORER_RANKING_CSS  # noqa: E402
    from generate_interhigh_page import team_link  # noqa: E402
    t = tally_scorers(sections)
    played = [(r, n) for r, n in RANKING_ROUNDS if t["done"].get(r)]
    top = [x for x in t["ranked"] if x[3] >= RANKING_MIN_GOALS]
    print(f"選手権2026本大会: 得点ランキング {sum(t['done'].values())}試合・{RANKING_MIN_GOALS}得点以上{len(top)}人"
          f"・数えられない試合{t['missing']}")
    if not any(r != "1回戦" for r, _ in played) or not top:
        return ""
    prefs = _rep_prefs(sections.get("各県代表", []))
    rnd, full = played[-1]
    total = sum(t["done"].values()) - t["missing"]
    if t["done"][rnd] < full:
        status = f"{rnd}の途中・{total}試合を集計"
    else:
        status = "大会終了・最終結果" if rnd == "決勝" else f"{rnd}終了時点・{total}試合を集計"
    medal = {1: " cy-rk-gold", 2: " cy-rk-silver", 3: " cy-rk-bronze"}
    rows = "\n".join(
        f'              <tr><td class="cy-rk-pos{medal.get(rank, "")}">{rank}</td>'
        f'<td class="cy-rk-name">{esc(name)}</td>'
        f'<td class="cy-rk-team">{team_link(team)}（{esc(prefs[team])}）</td>'
        f'<td class="cy-rk-goals">{g}</td></tr>' for rank, name, team, g in top)
    miss = f'※得点者をまだ集計できていない試合が{t["missing"]}試合あります。' if t["missing"] else ""
    return (
        '\n      <section class="lp-section" id="scorer-ranking">\n'
        f'        {SCORER_RANKING_CSS}\n'
        '        <h2><i class="fas fa-futbol"></i> 得点ランキング</h2>\n'
        f'        <p class="cy-rk-meta">{esc(status)}　出典：<a href="{RANKING_SOURCE}" target="_blank" rel="noopener">'
        'JFA公式の試合記録</a></p>\n'
        f'        <p class="cy-rk-note">1回戦からの合計で{RANKING_MIN_GOALS}得点以上の選手を掲載'
        f'（オウンゴール・PK戦のキックは含みません）。{miss}</p>\n'
        '        <div class="cy-rk-wrap">\n          <table class="cy-rk-table">\n'
        '            <thead><tr><th class="cy-rk-pos">順</th><th>選手</th><th>チーム</th>'
        '<th class="cy-rk-goals">得点</th></tr></thead>\n'
        f'            <tbody>\n{rows}\n            </tbody>\n          </table>\n        </div>\n      </section>')


RANKING_JUMP = ('      <p style="margin:4px 0 16px;"><a href="#scorer-ranking">'
                '<i class="fas fa-futbol"></i> 得点ランキングを見る</a></p>\n')


def update_prefs(html, drawn=False):
    """要約・47県一覧の2区間を書き換えた html を返す。安全装置で止めるときは None。
    drawn＝トーナメント表が描けた（抽選後）。要約を組み合わせ決定後の文にする。"""
    all_info = {}
    missing = []
    for _, prefs in REGIONS:
        for slug, name in prefs:
            info = analyze(slug)
            if info is None:
                missing.append(slug)
                continue
            info["tokyo"] = slug == "tokyo"
            all_info[slug] = info
    if missing or len(all_info) != 47:
        print(f"[要確認] 選手権2026: mdが揃っていない（不足: {', '.join(missing)}）。要約・47県一覧は書き換えない。")
        return None
    n_reps = 0
    rep_list = []
    for _, prefs in REGIONS:
        for slug, name in prefs:
            for lb, w in all_info[slug]["reps"]:
                if w and w != "確認中":
                    n_reps += 1
                    lb_txt = lb if lb.startswith(name) else f"{name}{lb}"  # JFA表記「東京A」は県名入り
                    rep_list.append(f"{lb_txt}・{w}" if lb else f"{name}・{w}")
    n_started = sum(1 for i in all_info.values() if i["n_played"] > 0)
    if n_reps > TOTAL_REPS:
        print(f"[要確認] 選手権2026: 代表が{n_reps}校と48を超えた。要約・47県一覧は書き換えない。")
        return None

    new = replace_between(html, S_START, S_END, render_summary(all_info, n_reps, n_started, rep_list, drawn))
    new = replace_between(new, P_START, P_END, render_prefs(all_info)) if new else None
    if new is None:
        print("[要確認] 選手権2026: 要約・47県一覧のマーカーが1組ずつ見つからない。この2区間は書き換えない。")
        return None
    for w in warnings:
        print(f"[要確認] {w}")
    print(f"選手権2026: 結果あり{n_started}都道府県・代表{n_reps}/{TOTAL_REPS}")
    return new


def main():
    html = PAGE.read_text(encoding="utf-8")
    new = html
    # 本大会トーナメント表（独立。失敗しても下の2区間は止めない）
    try:
        bracket, complete = render_bracket()
    except Exception as e:  # 表の不具合で毎日の更新全体を止めない
        print(f"[要確認] 選手権2026本大会: トーナメント表の生成で例外 {type(e).__name__}: {e}。表は出さない。")
        bracket, complete = "", False
    if bracket and complete:  # 得点ランキングはトーナメント表の区画のすぐ後ろ（表の上に飛び先のリンク）
        try:
            ranking = render_scorer_ranking(parse_sections(FINAL_MD))
            if ranking:
                bracket = RANKING_JUMP + bracket + ranking
        except Exception as e:  # ランキングの不具合で表まで止めない
            warnings.append(f"得点ランキング: 例外 {type(e).__name__}: {e} → 得点ランキングは出さない")
    b = replace_between(new, B_START, B_END, bracket)
    if b is None:
        print("[要確認] 選手権2026: トーナメント表のマーカーが1組ずつ見つからない。表の区間は書き換えない。")
    else:
        new = b
    p = update_prefs(new, drawn=bool(bracket) and complete)
    if p is not None:
        new = p
    if new != html:
        PAGE.write_text(new, encoding="utf-8")
        print("選手権2026特設ページを更新")
    else:
        print("選手権2026特設ページ: 変更なし")
    return 0


if __name__ == "__main__":
    sys.exit(main())
