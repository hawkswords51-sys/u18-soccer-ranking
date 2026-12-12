#!/usr/bin/env python3
"""
SEO 用の都道府県別ランディングページを自動生成するスクリプト。

機能:
    1. data/teams.json を読み込み、47都道府県それぞれの HTML を生成
       → prefectures/<id>/index.html (例: /prefectures/tokyo/index.html)
    2. sitemap.xml を更新して全ページを Google に伝える
    3. 各ページに OGP / 構造化データ / canonical / 内部リンクを完備

Phase 9-A ステップ2 で追加された構造化データ:
    - FAQPage: 各都道府県ごとの Q&A (検索 / AI 検索エンジン対策)
    - ItemList: 順位表をリスト構造として明示
    - SportsTeam (強化版): URL / sport / location / memberOf

使い方:
    cd <repo-root>
    python scraper/generate_prefecture_pages.py

依存ライブラリ: 標準ライブラリのみ (Python 3.8+)
"""
import json
import re
import io as _io
import contextlib as _contextlib
import unicodedata as _ud
from pathlib import Path
from datetime import datetime as _dt, timedelta as _td, timezone as _tz
from cross_table import render_cross_table_html, display_pref_team_name
from recent_results import render_recent_results_by_date_html
from scorer_table import SCORER_RULE_NOTE, render_scorer_ranking_html
from prefecture_intro import render_prefecture_intro_html, render_ranking_method_html
import generate_jyouth_page as _bracket  # トーナメント表(SVG)描画を再利用
from pref_order import league_category, pref_sort_key  # 県内総合順位の並べ替えルール（正本）
from ad_unit import render_ad_block

class _JSTDate:
    """GitHubのサーバーは世界標準時のため、日本時間の「今日」を返す"""
    @staticmethod
    def today():
        return _dt.now(_tz(_td(hours=9))).date()

date = _JSTDate

# 県予選の1回戦などは試合数が非常に多い（神奈川の選手権予選1回戦=68試合）。
# 試合数がこの数以上の回戦は、県ページ上で既定「閉じた状態」の折りたたみにする。
# 数字を変えるだけで畳む範囲を調整できる（小さくすると畳まれる回戦が増える）。
ROUND_COLLAPSE_MIN_MATCHES = 20

# =========================================================================
# Phase D: チーム個別ページへのリンク用 (data/team-profiles/*.md からマップ構築)
# =========================================================================

_TEAM_PROFILE_MAP_CACHE = None


def _load_team_profile_map() -> dict:
    """data/team-profiles/*.md から {チーム名: id} のマップを構築。
    プロフィールページが存在するチームの順位表からのリンク化に使用。"""
    import yaml
    profiles_dir = BASE_DIR / "data" / "team-profiles"
    team_map = {}
    if not profiles_dir.exists():
        return team_map
    for md_file in profiles_dir.glob("*.md"):
        try:
            content = md_file.read_text(encoding="utf-8")
            if not content.startswith("---"):
                continue
            parts = content.split("---", 2)
            if len(parts) < 3:
                continue
            meta = yaml.safe_load(parts[1])
            if not meta:
                continue
            team_id = meta.get("id")
            team_name = meta.get("name")
            if team_id and team_name:
                team_map[team_name] = team_id
                short_name = meta.get("short_name")
                if short_name and short_name != team_name:
                    team_map[short_name] = team_id
                # 表記ゆれ吸収: frontmatter の aliases（teams.json 側の表記など）
                # ⚠ aliases はリスト形式と「A／B／C」の文字列形式が混在している。
                #   文字列をそのまま for で回すと1文字ずつ登録されてしまい、別名が
                #   一度も効かない（2026-08-30にリーグページ側で発覚し同時に修正）。
                raw_aliases = meta.get("aliases") or []
                if isinstance(raw_aliases, str):
                    raw_aliases = re.split(r"[／/、,]", raw_aliases)
                for alias in raw_aliases:
                    alias = str(alias).strip()
                    if len(alias) >= 2:   # 1文字の別名は誤リンクの元なので採用しない
                        team_map[alias] = team_id
        except Exception as e:
            print(f"  [WARN] team-profile {md_file.name} の読み込みエラー: {e}")
    return team_map


def get_team_profile_map() -> dict:
    """初回呼び出し時にマップを構築（遅延読み込み）"""
    global _TEAM_PROFILE_MAP_CACHE
    if _TEAM_PROFILE_MAP_CACHE is None:
        _TEAM_PROFILE_MAP_CACHE = _load_team_profile_map()
        if _TEAM_PROFILE_MAP_CACHE:
            print(f"[Phase D] チームプロフィール: {len(_TEAM_PROFILE_MAP_CACHE)} 件のリンクマップを構築")
    return _TEAM_PROFILE_MAP_CACHE


def render_team_name_with_link(team_name: str) -> str:
    """プロフィールページがあるチームは <a> でラップ、なければ format のみ"""
    formatted = format_team_name(team_name)
    team_map = get_team_profile_map()
    team_id = team_map.get(team_name)
    if team_id:
        return (
            f'<a href="/teams/{team_id}/" class="team-profile-link">'
            f'{formatted}</a>'
        )
    return formatted


# 「直近の試合結果」を出さない県（2026-09-07新設）
# 出典に試合日が無く、**日付を持たない試合のほうが新しい**と分かっている県。
# このセクションは「最新の開催日から±2日」で直近節を決めるので、日付のある古い試合を
# 「直近」として出してしまい、読者に嘘をつくことになる。
#   山口 … 出典(SportsOnline)は全試合の開始日が 2026/04/04 のダミーで実日付が無い。
#          当サイトの日付は既存データから引き継いだものなので、公式で新しく増えた
#          4試合には日付が付かない。日付ありの最新は 7/18 だが実際にはもっと新しい
#          試合が行われている（2026-09-07時点）。
# ※ 戦績表（星取り表）と上部の順位表は日付を使わないので、そちらは通常どおり出る。
# ※【解除条件】SportsOnline が実際の試合日を入れるようになったら、または今季終了で
#   全試合が日付ありになったら、この集合から外す。
NO_RECENT_RESULTS = {"yamaguchi"}


def render_pref_recent_results(pref_id, pref_name):
    """県ページ用「直近の試合結果」（2026-09-06新設）。
    データ＝戦績表と同じ data/league_matches/pref-{id}-1.json。
    県1部は節番号(md)を持たないので、日付ベース版（最新開催日±2日）を使う。
    チーム名は戦績表と同じ表記そろえ（A/B→無印/2nd）をしてから
    チーム詳細ページへのリンクを付ける。データが無い県は空文字＝影響なし。"""
    if pref_id in NO_RECENT_RESULTS:
        return ""

    def _link(raw):
        return render_team_name_with_link(display_pref_team_name(raw))

    return render_recent_results_by_date_html(
        f"pref-{pref_id}-1",
        heading=f"{pref_name}1部 直近の試合結果",
        link_fn=_link,
    )


# ============================================================
# 全都道府県共通の特集記事（インハイ総括など、全国共通の話題）
# 各県ページの「観戦コラム」セクションの先頭に表示される
# ============================================================
COMMON_FEATURED_ARTICLES = [
    {
        "title": '【2026インハイ予選総括】47都道府県の代表校一覧｜W杯OB母校7校・伝統校復活・新興校台頭',
        "url": "/blog/posts/interhigh-2026-summary/",
        "date": "2026-06-17",
    },
]
# ============================================================
# 県ページ → 医学コラムへの常設リンク（2026-10-04 追加・9/11週次SEOの課題③）
# 背景：47県ページから医学コラムへのリンクが0本だった。医学コラムはBing AIでは引用が伸びている
#       （10/4時点の累計：試合前の食事212・足首捻挫169・脳振盪57）が、Google検索はほぼゼロ。
#       サイトで最も見られている県ページから内部リンクを張り、Googleの評価を後押しする。
# ★季節で入れ替える：秋〜冬（選手権予選・新人戦）は脳振盪・試合前の食事・睡眠。
#   春〜夏は熱中症・水分補給などへ差し替える。**slug は blog/posts/ のディレクトリ名**（ファイル名ではない）。
#   公開前の記事を入れると404になるので、公開済みのものだけ書く。
# ============================================================
MEDICAL_COLUMN_LINKS = [
    {"title": "サッカーで頭を打ったら｜脳振盪の危険なサインと復帰までの手順",
     "url": "/blog/posts/concussion-return-to-play-2026/"},
    {"title": "試合前日に何を食べる？｜前日・当日・連戦の食事戦略",
     "url": "/blog/posts/pre-match-meal-strategy-2026/"},
    {"title": "試合前日に眠れない時の対処法｜サッカー選手の睡眠戦略",
     "url": "/blog/posts/2026-05-22-pre-match-sleep-strategy/"},
]
# ⚠️ 一時的に出さない県（効果測定中の県ページを動かさないため）。
#    2026-10-17 解除（香川 title・神奈川 強豪校節の両テストの公開後28日は記録済み）。次のテストでまた使う。
MEDICAL_COLUMN_SKIP_PREFS = set()


def render_medical_columns(pref_id, pref_name):
    """県ページ下部（FAQの直後）に置く医学コラムへの導線。リンクは全県共通。"""
    if pref_id in MEDICAL_COLUMN_SKIP_PREFS or not MEDICAL_COLUMN_LINKS:
        return ""
    items = "\n".join(
        f'          <li><a href="{a["url"]}">【医学コラム】{a["title"]}</a></li>'
        for a in MEDICAL_COLUMN_LINKS
    )
    return (
        '      <section class="lp-section">\n'
        '        <h2><i class="fas fa-heart-pulse"></i> 選手権予選・冬の連戦に備える医学コラム</h2>\n'
        f'        <p class="lp-section-desc">{pref_name}で予選・リーグ戦を戦う選手と、支える保護者・指導者の皆さんへ。'
        '救急科専門医が医学的根拠に基づいて解説しています。</p>\n'
        '        <ul class="lp-related-links">\n'
        f'{items}\n'
        '          <li><a href="/blog/medical/">医学コラムの一覧（熱中症・栄養・けが予防など）</a></li>\n'
        '        </ul>\n'
        '      </section>\n'
    )


# ============================================================
# 都道府県別の特集記事マッピング
# 今後、他県の特集記事を書いたらここに追加していく
# ============================================================
PREFECTURE_FEATURED_ARTICLES = {
    "miyazaki": [
        {
            "title": "【2026最新版】宮崎県高校サッカー3強の力関係｜日章学園・宮崎日大・鵬翔の戦術と育成をDr.Kazu Soccerが読み解く",
            "url": "/blog/posts/2026-05-17-miyazaki-3-powerhouse/",
            "date": "2026-05-17",
        },
        {
            "title": "「鵬翔から日章学園へ」｜Dr.Kazu Soccerが追いかけた宮崎県の高校サッカー",
            "url": "/blog/posts/2026-05-11-miyazaki-soccer-feature/",
            "date": "2026-05-11",
        },
    ],
    "chiba": [
        {
            "title": "【千葉選手権2026決勝】流経大柏と市立船橋、5年ぶりの決勝対決｜2010年度以降の決勝は6勝6敗",
            "url": "/blog/posts/chiba-ryukei-ichifuna-rivalry-2026/",
            "date": "2026-11-14",
        },
    ],
    "aichi": [
        {
            "title": "【愛知選手権2026決勝】豊川が初優勝、インハイに続く県2冠｜長谷川大監督4年目で冬の全国へ",
            "url": "/blog/posts/toyokawa-senshuken-2026/",
            "date": "2026-11-14",
        },
        {
            "title": "【愛知インハイ2026 ベスト4】豊川高校はなぜ強くなったのか｜長谷川大監督と大下蒼生の出会い",
            "url": "/blog/posts/toyokawa-rise-2026/",
            "date": "2026-05-27",
        },
    ],
    "osaka": [
        {
            "title": "【大阪選手権2026決勝】金光大阪が24年ぶりの全国へ｜12年続けて代表校が入れ替わる大阪",
            "url": "/blog/posts/osaka-senshuken-2026/",
            "date": "2026-11-14",
        },
    ],
    "hyogo": [
        {
            "title": "【兵庫選手権2026決勝】AIE国際が初優勝、初の全国へ｜4度目の県決勝で三田学園に3-2",
            "url": "/blog/posts/aie-kokusai-senshuken-2026/",
            "date": "2026-11-14",
        },
        {
            "title": "【兵庫インハイ2026決勝】AIE国際はなぜ滝川第二と3度戦うのか｜上船利徳と「日本で最もブンデスリーガに近い組織」の挑戦",
            "url": "/blog/posts/aie-kokusai-rise-2026/",
            "date": "2026-06-05",
        },
    ],
    "nara": [
        {
            "title": "【奈良インハイ2026決勝】偏差値69の畝傍高校が51年ぶりに全国へ｜公立進学校のサッカーと耳成高校のDNA",
            "url": "/blog/posts/unebi-rise-2026/",
            "date": "2026-06-06",
        },
    ],
    "tokyo": [
        {
            "title": '【東京インハイ2026】帝京の敗退と"戦国東京"｜なぜ覇者は生まれないのか',
            "url": "/blog/posts/tokyo-warring-states-2026/",
            "date": "2026-06-09",
        },
    ],
    "okinawa": [
        {
            "title": '【沖縄初の全国出場】KBC高等学院10年の軌跡｜FC琉球連携と石川研が築いた「真の基準」のハイブリッド育成',
            "url": "/blog/posts/kbc-rise-2026/",
            "date": "2026-06-16",
        },
    ],
}
# =========================================================================
# Phase D: チーム個別ページへのリンク用 (data/team-profiles/*.md からマップ構築)
# =========================================================================

def render_featured_articles(pref_id):
    """都道府県の特集記事HTMLを返す。記事がなければ空文字を返す。"""
    articles = list(COMMON_FEATURED_ARTICLES) + PREFECTURE_FEATURED_ARTICLES.get(pref_id, [])
    if not articles:
        return ""
    
    items = "\n".join([
        f'          <li><a href="{a["url"]}">{a["title"]}</a> '
        f'<span style="color:#999;font-size:0.9em;">（{a["date"]}）</span></li>'
        for a in articles
    ])
    
    return f"""      <section class="lp-section">
        <h2>観戦コラム</h2>
        <ul class="lp-related-links">
{items}
        </ul>
      </section>
"""
def _detect_winner_and_wrap(s):
    """マッチ文字列の勝者を判定してmatch-winnerクラスでラップ
    対応形式:
      - "team1 7-0 team2"     → team1 を勝者強調
      - "team1 0-1 team2"     → team2 を勝者強調
      - "team1 2-2(PK4-2) team2" → PK勝者を強調
      - "team1 vs team2"      → 試合前なのでハイライトなし
    """
    # [2026-10-29] 勝者指定（<!-- 勝者: 校名 -->）があればスコアより優先し、注記を添える
    s, _ovr = _bracket.split_winner_override(s)
    note = ""
    if _ovr:
        note = f' <span class="match-note">※主催者判断により{_ovr}が次回戦進出</span>'
    # [2026-11-02] 不戦勝（「A 不戦勝 B」＝左が勝ち上がり）。バッジの span が挟まっても位置で判定する
    fw_match = re.search(r'(?<=\s)不戦勝(?=\s)', s)
    if fw_match and not re.search(r'\d+\s*-\s*\d+', re.sub(r"<[^>]+>", "", s)):
        left, center, right = s[:fw_match.start()], s[fw_match.start():fw_match.end()], s[fw_match.end():]
        stripped = left.rstrip()
        return f'<span class="match-winner">{stripped}</span>{left[len(stripped):]}{center}{right}{note}'
    # PK付きスコア（より具体的なパターン）を先に検出
    pk_match = re.search(r'(\d+)\s*-\s*(\d+)\s*\(\s*PK\s*(\d+)\s*-\s*(\d+)\s*\)', s)
    if _ovr:
        score_match = pk_match or re.search(r'(\d+)\s*-\s*(\d+)', s)
        if not score_match:
            return s + note
        score_start, score_end = score_match.start(), score_match.end()
        # 左側には順位バッジ（<span …>）が挟まることがあるので、タグを外してから校名を比べる
        _left_txt = re.sub(r"<[^>]+>", "", s[:score_start])
        _ok = _bracket._norm_team(_ovr)
        winner_side = "left" if (_ovr in _left_txt or _bracket._norm_team(
            re.sub(r"[（(].*?[)）]", "", _left_txt).strip()) == _ok) else "right"
    elif pk_match:
        score_start = pk_match.start()
        score_end = pk_match.end()
        pkl = int(pk_match.group(3))
        pkr = int(pk_match.group(4))
        if pkl > pkr:
            winner_side = "left"
        elif pkr > pkl:
            winner_side = "right"
        else:
            return s
    else:
        # 通常スコア
        score_match = re.search(r'(\d+)\s*-\s*(\d+)', s)
        if not score_match:
            return s
        score_start = score_match.start()
        score_end = score_match.end()
        l_score = int(score_match.group(1))
        r_score = int(score_match.group(2))
        if l_score > r_score:
            winner_side = "left"
        elif r_score > l_score:
            winner_side = "right"
        else:
            return s
    left = s[:score_start]
    center = s[score_start:score_end]
    right = s[score_end:]
    if winner_side == "left":
        stripped = left.rstrip()
        trailing_ws = left[len(stripped):]
        return f'<span class="match-winner">{stripped}</span>{trailing_ws}{center}{right}{note}'
    else:
        stripped = right.lstrip()
        leading_ws = right[:len(right) - len(stripped)]
        return f'{left}{center}{leading_ws}<span class="match-winner">{stripped}</span>{note}'

# トーナメント表（手入力）でのT2チーム表記ゆれ → 正式名 の補助マッピング（県ごと）
# 自動で拾えない略称だけをここに足す。例: 「関東一」→「関東第一高校」
DIVISION2_TOURNAMENT_ALIASES = {
    "tokyo": {
        "関東第一高校":            ["関東一", "関東第一"],
        "駒澤大学高校":            ["駒澤大高", "駒澤大学高等学校", "駒大"],
        "東海大学付属高輪台高校":  ["東海大高輪台", "東海大高輪"],
        "日本大学第三高校":        ["日大三"],
        "三菱養和SCユース2nd":     ["養和SC・B", "養和SC", "三菱養和B"],
        "東久留米総合高校":        ["都立東久留米総合高校", "都立東久留米総合"],
    },
}


def _bracket_canon(n):
    """回戦間の校名表記ゆれを吸収するための正規化（末尾の高校/高等学校等を除去）"""
    n = _ud.normalize("NFKC", n or "").strip().replace("　", "").replace(" ", "")
    for suf in ("高等学校", "高校", "中等教育学校", "高"):
        # [2026-10-19] 「日高」は校名そのものが「高」で終わるので、1文字しか残らない外し方はしない
        if n.endswith(suf) and len(n) > len(suf) + (1 if suf == "高" else 0):
            return n[:-len(suf)]
    return n


def _bracket_parse_match(s):
    """「A 2-1 B」「A 0-0(PK4-2) B」形式を {a,b,sc,winner} に。スコアなしは None。"""
    s, ovr = _bracket.split_winner_override(s)   # [2026-10-29] 勝者指定
    # [2026-11-29] 行末の「（延長）」は校名ではない（宮城の新人戦「A 1-0 B（延長）」で B が「B(延長)」になり、勝ち上がりが途切れた）
    s = re.sub(r'\s*[（(]\s*延長\s*[）)]\s*$', '', (s or '').strip())
    m = re.match(r'^(.*?)\s+(\d+)\s*-\s*(\d+)(?:\s*\(\s*PK\s*(\d+)\s*-\s*(\d+)\s*\))?\s+(.*)$', s.strip())
    if not m:
        fw = _bracket.parse_forfeit(s)   # [2026-11-02] 「A 不戦勝 B」＝左が勝ち上がり
        if fw:
            a, b = _bracket_canon(fw[0]), _bracket_canon(fw[1])
            return {"a": a, "b": b, "sc": "不戦勝", "winner": a}
        return None
    a, b = _bracket_canon(m.group(1)), _bracket_canon(m.group(6))
    ga, gb = int(m.group(2)), int(m.group(3))
    pk = (int(m.group(4)), int(m.group(5))) if m.group(4) else None
    if ovr:
        w = a if _bracket_canon(ovr) == a else b
    elif ga > gb:
        w = a
    elif gb > ga:
        w = b
    else:
        w = a if (pk and pk[0] > pk[1]) else b
    sc = f"{ga}-{gb}" + (f"(PK{pk[0]}-{pk[1]})" if pk else "")
    out = {"a": a, "b": b, "sc": sc, "winner": w}
    if ovr:
        out["ovr"] = ovr
        out["sc_line"] = f"{sc} {b} <!-- 勝者: {ovr} -->"   # SVG部品へ渡す結果行の末尾（b を含む）
    return out


def _is_placement_round(name: str) -> bool:
    """「3位決定戦」「5位決定戦」「順位決定戦」など、勝ち上がりの山に属さないラウンドか。
    ※「代表決定戦」は本戦出場をかけた勝ち上がりなので除外しない。"""
    n = (name or "").replace(" ", "").replace("　", "")
    if "代表決定" in n:
        return False
    # [2026-11-29] 「第三シード決定戦」（宮城の新人戦＝東北大会のシード順を決める準決勝敗者同士の1試合）も山の外
    return ("位決定" in n) or ("順位決定" in n) or ("シード決定" in n)


def _heading_date(name):
    """[2026-10-19] 回戦見出しの括弧の中の日付（「3回戦（10/24・10/25）」→「10/24・10/25」）。
    「・シード登場」のような日付以外の語は外す（表の列の幅に収めるため）。無ければ ''。"""
    m = re.search(r"[（(]([^）)]*)[）)]", name or "")
    if not m:
        return ""
    ds = [x.strip() for x in m.group(1).split("・") if re.fullmatch(r"\d{1,2}/\d{1,2}", x.strip())]
    return "・".join(ds)


def _parse_round_dates(s):
    """[2026-10-19] frontmatter `round_dates: 準々決勝=10/31・11/1, 準決勝=11/8, 決勝=11/14` → {列名: 日付}"""
    out = {}
    for part in (s or "").split(","):
        if "=" in part:
            k, v = part.split("=", 1)
            if k.strip() and v.strip():
                out[k.strip()] = v.strip()
    return out


def _col_dates(rounds, i, rd):
    """[2026-10-19] 表の列（外側→決勝）ごとの日付を返す関数を作る（描画部品の round_dates に渡す）。
    列0＝土台の回戦 rounds[i]、そこから内側へ md の後ろの回戦見出しを順に対応させる（順位決定戦は除く・
    試合行0件の見出しも使う）。見出しが足りない／日付が無い列は frontmatter の round_dates を列名で引く。
    rd が None（県ページ以外）なら None＝日付行を出さない。"""
    if rd is None:
        return None
    after = [r for r in rounds[i:] if not _is_placement_round(r.get("name", ""))]

    def f(names):
        out = []
        for k, cn in enumerate(names):
            d = _heading_date(after[k]["name"]) if k < len(after) else ""
            d = d or rd.get(cn, "")
            ds = d.split("・")
            # 3日以上にまたがる回戦（和歌山の2回戦＝10/23・10/24・10/25）は列の幅を超えて隣の日付と重なるので「最初〜最後」に縮める
            out.append(f"{ds[0]}〜{ds[-1]}" if len(ds) >= 3 else d)
        return out
    return f


def render_tournament_bracket_svg(rounds, rank_of=None, rd=None):
    """各回戦の結果(rounds=[{'name','matches':[raw,...]}])から、終盤の山順を自動再構成して
    トーナメント表(SVG)を返す。ベスト16(末尾[8,4,2,1])優先、無理ならベスト8([4,2,1])。
    きれいに組めた時(警告なし・優勝確定・行数=2のべき乗)だけ返し、それ以外は '' （＝一覧表示へ）。

    ※3位決定戦・順位決定戦は勝ち上がりの山に属さない（準決勝の敗者同士の1試合）ため、
      山の再構成からは除外する。含めると末尾の試合数が [4,2,1,1] のようになり
      [8,4,2,1]/[4,2,1] のどちらにも一致せず、トーナメント表が出なくなる。"""
    parsed, pidx = [], []
    for ri, r in enumerate(rounds):
        if _is_placement_round(r.get("name", "")):
            continue
        ms = [_bracket_parse_match(x) for x in r.get("matches", [])]
        ms = [m for m in ms if m]
        if ms:
            parsed.append(ms)
            pidx.append(ri)

    for need, base_n, shape in ((4, 8, [8, 4, 2, 1]), (3, 4, [4, 2, 1])):
        if len(parsed) < need:
            continue
        levels = parsed[-need:]
        if [len(x) for x in levels] != shape:
            continue

        def _won(round_matches, team):
            for m in round_matches:
                if m["winner"] == team:
                    return m
            return None

        def _in_round(round_matches, team):
            for m in round_matches:
                if m["a"] == team or m["b"] == team:
                    return True
            return False

        inconsistent = [False]

        def _expand(match, lvl):
            if lvl == 0:
                return [match]
            out = []
            for team in (match["a"], match["b"]):
                child = _won(levels[lvl - 1], team)
                if child:
                    out.extend(_expand(child, lvl - 1))
                else:
                    # 前ラウンドに出ているのに勝者でない＝結果の矛盾（敗者が次の回戦に居る等）。
                    # 本来のシード（前ラウンドに不在）は許容。矛盾なら表を作らず一覧へ退避。
                    if _in_round(levels[lvl - 1], team):
                        inconsistent[0] = True
                    out.append({"a": team, "b": None})
            return out

        base = _expand(levels[-1][0], need - 1)
        if inconsistent[0] or len(base) != base_n:
            continue

        pair_lines = [f"- {m['a']} vs {m['b']}" if m.get("b") else f"- {m['a']}" for m in base]
        res_lines = [f"- {m['a']} {m['sc']} {m['b']}" for lv in levels for m in lv if m.get("b")]
        sections = {"トーナメント表（組み合わせ）": pair_lines, "_結果": res_lines}

        # 整合チェック（警告が出る＝表記ゆれ等で正しく組めていない → 採用しない）
        buf = _io.StringIO()
        with _contextlib.redirect_stdout(buf):
            pairs = _bracket.parse_bracket_pairs(pair_lines)
            results = _bracket.collect_results(sections)
            tree = _bracket.build_bracket_tree(pairs, results)
        warn = buf.getvalue()
        champ = tree[-1][0].get("winner") if tree and tree[-1] else None
        if warn.strip() or not champ or len(pairs) != base_n:
            continue

        buf2 = _io.StringIO()
        with _contextlib.redirect_stdout(buf2):
            svg = _bracket.render_bracket_svg(sections, rank_of, _col_dates(rounds, pidx[-need], rd), alive=True)
        if svg and "<svg" in svg:
            return svg
    return _render_inprogress_bracket_svg(rounds, rank_of, rd)


def _bracket_parse_line(s):
    """1行を {a,b,sc,winner,sides} に。スコア付き＝確定試合。
    「A vs B」「A/B vs C/D」＝未消化（sides＝左右それぞれの候補校の集合）。どちらでもなければ None。"""
    m = _bracket_parse_match(s)
    if m:
        m["sides"] = ({m["a"]}, {m["b"]})
        m["done"] = True
        return m
    parts = re.split(r'\s+vs\s+', (s or "").strip())
    if len(parts) != 2 or not parts[0].strip() or not parts[1].strip():
        return None
    sa = {_bracket_canon(x) for x in parts[0].split("/") if x.strip()}
    sb = {_bracket_canon(x) for x in parts[1].split("/") if x.strip()}
    a = next(iter(sa)) if len(sa) == 1 else None
    b = next(iter(sb)) if len(sb) == 1 else None
    return {"a": a, "b": b, "sc": None, "winner": None, "sides": (sa, sb), "done": False}


def _render_inprogress_bracket_svg(rounds, rank_of=None, rd=None):
    """大会途中（決勝前）でも、終盤の山が組めればトーナメント表(SVG)を返す。
    条件：
      ・土台の回戦（8試合＝ベスト16 か 4試合＝ベスト8）が全行「A ◯-◯ B」か「A vs B」（校名確定）
      ・その後ろに 4→2（ベスト16時）／2（ベスト8時）の回戦が続き、各行の左右が
        前の回戦のどの試合から来るかを校名（A/B の勝者待ち表記も可）で一意に決められる
      ・決勝の行はまだ無くてもよい（準決勝2試合の勝者同士と決まっている）
    1つでも一意に決まらなければ ''（＝従来の全試合一覧）。"""
    parsed, pidx = [], []
    for ri, r in enumerate(rounds):
        if _is_placement_round(r.get("name", "")):
            continue
        ms = [_bracket_parse_line(x) for x in r.get("matches", [])]
        ms = [m for m in ms if m]
        if ms:
            parsed.append(ms)
            pidx.append(ri)
    counts = [len(x) for x in parsed]

    for base_n, chain in ((8, [8, 4, 2]), (4, [4, 2])):
        for i in range(len(parsed) - len(chain) + 1):
            if counts[i:i + len(chain)] != chain:
                continue
            rest = counts[i + len(chain):]
            if rest not in ([], [1]):
                continue
            levels = parsed[i:]
            if any(m["a"] is None or m["b"] is None for m in levels[0]):
                continue  # 土台の回戦は両校とも確定していること
            if levels[-1] and len(levels[-1]) == 1 and len(levels) == len(chain) + 1:
                top = levels[-1][0]
                top_level = len(levels) - 1
            else:
                top = None
                top_level = len(levels)  # 決勝はまだ書かれていない

            def _members(m):
                return {x for x in (m["a"], m["b"]) if x}

            ok = [True]

            def _child_for(side, lvl, used):
                cands = [j for j, c in enumerate(levels[lvl]) if j not in used
                         and (side & _members(c) or (c["winner"] and c["winner"] in side))]
                if len(cands) != 1:
                    ok[0] = False
                    return None
                # 確定している側の名前は、前の試合の勝者と一致していなければならない（結果の矛盾検出）
                c = levels[lvl][cands[0]]
                if c["done"] and len(side) == 1 and next(iter(side)) != c["winner"]:
                    ok[0] = False
                    return None
                used.add(cands[0])
                return cands[0]

            def _order(lvl, idx_list):
                """lvl の試合を、山の上から見た並び順で返す"""
                if lvl == 0:
                    return idx_list
                used = set()
                out = []
                for j in idx_list:
                    m = levels[lvl][j]
                    for side in m["sides"]:
                        k = _child_for(side, lvl - 1, used)
                        if k is None:
                            return []
                        out.append(k)
                if len(used) != len(levels[lvl - 1]):
                    ok[0] = False
                return _order(lvl - 1, out)

            if top is not None:
                order = _order(top_level, [0])
            else:
                order = _order(top_level - 1, list(range(len(levels[top_level - 1]))))
            if not ok[0] or len(order) != base_n:
                continue

            base = [levels[0][j] for j in order]
            pair_lines = [f"- {m['a']} vs {m['b']}" for m in base]
            res_lines = [f"- {m['a']} {m['sc']} {m['b']}" for lv in levels for m in lv if m["done"]]
            sections = {"トーナメント表（組み合わせ）": pair_lines, "_結果": res_lines}

            buf = _io.StringIO()
            with _contextlib.redirect_stdout(buf):
                pairs = _bracket.parse_bracket_pairs(pair_lines)
                svg = _bracket.render_bracket_svg(sections, rank_of, _col_dates(rounds, pidx[i], rd), alive=True)
            if buf.getvalue().strip() or len(pairs) != base_n:
                continue
            if svg and "<svg" in svg:
                return svg
    return ""


def _render_ordered_base_bracket(rounds, rank_of=None, rd=None):
    """[2026-10-14] md に公式の山順コメント（`<!-- 山順`）が付いた回戦を土台に、その並びのまま表を組む。
    土台＝bracket_order の付いた最後の回戦（8試合 or 4試合・全行の両校が確定）。
    結果＝その回戦以降の確定試合すべて。警告が出たら ''（＝呼び出し側で従来の描画へ）。
    校名から山を逆算する既存の描画より公式の並びを優先するため（左右の入れ替わり防止）。"""
    idx = [i for i, r in enumerate(rounds) if r.get("bracket_order")]
    if not idx:
        return ""
    i = idx[-1]
    base = [_bracket_parse_line(x) for x in rounds[i].get("matches", [])]
    seeds = rounds[i].get("seeds", [])
    if any(d >= 2 for _, _, d in seeds):
        return _render_staircase_from_rounds(rounds, i, base, seeds, rank_of, rd)
    # [2026-10-16] シードが1回戦遅れて入り、枠が16（試合8＋シード8 など）になる大会（長野が最初）。
    #   従来の部品は8枠・4枠しか組まないので、階段状シード用の部品で描く（ほかの県は従来どおり）。
    #   [2026-10-19] 枠32（試合16＋シード16＝兵庫の決勝ラウンド）も同じ部品で描く。
    if seeds and len(base) + len(seeds) in (16, 32):
        return _render_staircase_from_rounds(rounds, i, base, seeds, rank_of, rd)
    if len(base) + len(seeds) not in (8, 4) or any(m is None or m["a"] is None or m["b"] is None for m in base):
        return ""
    # [2026-10-15] シード校（次の回戦から登場）は「- 校名」の1行として、md に書かれた位置に差し込む（香川が最初）
    pair_lines = []
    for k, m in enumerate(base + [None]):
        pair_lines += [f"- {_bracket_canon(nm)}" for pos, nm, _d in seeds if pos == k]
        if m is not None:
            pair_lines.append(f"- {m['a']} vs {m['b']}")
    res_lines = []
    for r in rounds[i:]:
        if _is_placement_round(r.get("name", "")):
            continue
        for x in r.get("matches", []):
            m = _bracket_parse_match(x)
            if m:
                res_lines.append(f"- {m['a']} " + m.get("sc_line", f"{m['sc']} {m['b']}"))
    sections = {"トーナメント表（組み合わせ）": pair_lines, "_結果": res_lines}
    buf = _io.StringIO()
    with _contextlib.redirect_stdout(buf):
        pairs = _bracket.parse_bracket_pairs(pair_lines)
        svg = _bracket.render_bracket_svg(sections, rank_of, _col_dates(rounds, i, rd), alive=True)
    if buf.getvalue().strip() or len(pairs) != len(base) + len(seeds):
        return ""
    return svg if svg and "<svg" in svg else ""


def _render_staircase_from_rounds(rounds, i, base, seeds, rank_of=None, rd=None):
    """[2026-10-15] シードが2回戦以上遅れて登場する大会（群馬の選手権など）。
    md の書き方：山順の回戦の中に、公式表の上から順に試合行と
    `<!-- シード: 校名 -->`（次の回戦から）／`<!-- シード2: 校名 -->`（2回戦あと）／`<!-- シード3: … -->` を並べる。
    既存の表の部品は使わず staircase_bracket で描く（ほかの県の表は変わらない）。"""
    from staircase_bracket import render_staircase_bracket_svg
    if any(m is None or m["a"] is None or m["b"] is None for m in base):
        return ""
    items = []
    for k, m in enumerate(base + [None]):
        items += [("seed", _bracket_canon(nm), d) for pos, nm, d in seeds if pos == k]
        if m is not None:
            items.append(("match", m["a"], m["b"]))
    names, res_lines = [], []
    for r in rounds[i:]:
        if _is_placement_round(r.get("name", "")):
            continue
        nm = re.split(r"[（(]", r.get("name", ""))[0].strip()
        # [2026-10-19] 兵庫は出典の回戦名が「決勝ラウンドラウンド1回戦」（ラウンドが重なる）なので、重なりも外す
        nm = re.sub(r"^(決勝トーナメント|決勝ラウンド(?:ラウンド)?|中央トーナメント|2次予選|二次予選)\s*", "", nm)
        names.append(nm)
        for x in r.get("matches", []):
            mm = _bracket_parse_match(x)
            if mm:
                res_lines.append(f"- {mm['a']} " + mm.get("sc_line", f"{mm['sc']} {mm['b']}"))
    # [2026-10-16] md にまだ後ろの回戦の見出しが無い（長野＝4回戦まで）ときは、
    #   足りない分を後ろから「準々決勝・準決勝・決勝」で補う（部品は回戦数と名前の数の一致を求めるため）。
    from staircase_bracket import _build as _st_build
    _root = _st_build(items)
    if _root is not None:
        _need = _root["round"] + 1
        _tail = ["準々決勝", "準決勝", "決勝"]
        while len(names) < _need:
            k = _need - len(names)            # 残り何回戦分足りないか（決勝から数えて）
            names.append(_tail[-k] if k <= 3 else f"{len(names) + 1}回戦")
    return render_staircase_bracket_svg(items, res_lines, names, rank_of, _col_dates(rounds, i, rd), alive=True)


def _raw_winner(line):
    """「A 2-1 B」の勝者を、md に書かれた表記のまま返す（スコアなしは None）。"""
    line, ovr = _bracket.split_winner_override(line)   # [2026-10-29] 勝者指定
    m = re.match(r'^(.*?)\s+(\d+)\s*-\s*(\d+)(?:\s*\(\s*PK\s*(\d+)\s*-\s*(\d+)\s*\))?\s+(.*)$', (line or "").strip())
    if not m:
        fw = _bracket.parse_forfeit(line)   # [2026-11-02] 不戦勝
        return fw[0] if fw else None
    if ovr:
        return ovr
    ga, gb = int(m.group(2)), int(m.group(3))
    if ga == gb:
        if not m.group(4):
            return None
        return m.group(1).strip() if int(m.group(4)) > int(m.group(5)) else m.group(6).strip()
    return m.group(1).strip() if ga > gb else m.group(6).strip()


def _render_block_brackets_body(blocks, rounds, rounds_html, pref_name="", rank_of=None, rd=None):
    """[2026-10-14] 代表が複数枠でブロックごとに優勝校が出る大会（東京の選手権）の本文。
    ①案内文 ②ブロックごとの箱（表が組めれば表＋全試合の折りたたみ） ③1次予選の折りたたみ。"""
    def _key(name):
        return re.split(r"[（(]", name or "")[0].strip()

    in_block = {b: [r for r in rounds if r["name"].startswith(b)] for b in blocks}
    prelim = [r for r in rounds if not any(r["name"].startswith(b) for b in blocks)]
    where = f"{pref_name}の" if pref_name else ""
    parts = [
        f'        <p class="tournament-block-lead">{where}代表は<strong>{len(blocks)}校</strong>。'
        f'2次予選は{"・".join(blocks)}に分かれ、それぞれの優勝校が全国大会に出場します。</p>'
    ]
    for b in blocks:
        brs = in_block[b]
        if not brs:
            continue
        rep = ""
        for r in brs:
            if _key(r["name"][len(b):]) == "決勝":
                for m in r["matches"]:
                    w = _raw_winner(m)
                    if w:
                        rep = f' <span class="tournament-block__rep">🏆 代表：{w}</span>'
        svg = _render_ordered_base_bracket(brs, rank_of, rd) or render_tournament_bracket_svg(brs, rank_of, rd)
        list_html = rounds_html(brs, strip=b)
        if svg:
            inner = (
                f'          <div class="tournament-bracket-wrap">\n{svg}\n          </div>\n'
                f'          <details class="tournament-fulllist">\n'
                f'            <summary>{b}の全試合結果</summary>\n'
                f'            <div class="tournament-rounds">\n{list_html}\n            </div>\n'
                f'          </details>'
            )
        else:
            inner = f'          <div class="tournament-rounds">\n{list_html}\n          </div>'
        parts.append(
            f'        <div class="tournament-block">\n'
            f'          <h3 class="tournament-block__title">2次予選 {b}（代表1枠）{rep}</h3>\n'
            f'{inner}\n'
            f'        </div>'
        )
    if prelim:
        span = _key(prelim[0]["name"]) + ("〜" + _key(prelim[-1]["name"]) if len(prelim) > 1 else "")
        parts.append(
            f'        <details class="tournament-fulllist tournament-prelim">\n'
            f'          <summary>1次予選の全試合結果（{span}）</summary>\n'
            f'          <div class="tournament-rounds">\n{rounds_html(prelim)}\n          </div>\n'
            f'        </details>'
        )
    return "\n".join(parts)


def render_tournament_html(pref_id, teams, division2=None, pref_name=""):
    """都道府県のトーナメント情報を data/tournaments/*.md から読み取り、
    試合文字列のチーム名に県内順位バッジを自動付与してHTMLで返す。
    記事がなければ空文字を返す。
    """
    tournament_dir = BASE_DIR / "data" / "tournaments"
    if not tournament_dir.exists():
        return ""

    # 表示用の県内順位をティア順ソートで計算（prefecture pageと同じ並び順）
    sorted_for_rank = sort_teams(teams)
    rank_map = {}
    for i, t in enumerate(sorted_for_rank, 1):
        nm = t.get("name", "")
        if nm:
            rank_map[nm] = i

    # チーム名 → 県内順位＋リーグのマッピング（aliasも含む）
    team_lookup = {}
    for t in teams:
        name = t.get("name", "")
        info = {
            "rank": rank_map.get(name, t.get("prefectureRank")),
            "league": t.get("league", ""),
            "canonical": name,
            "label": "県内",
        }
        if name:
            team_lookup[name] = info
            for alias in (t.get("aliases") or []):
                team_lookup[alias] = info

    # 県リーグ2部(T2)のチームも登録（バッジは「(T2◯位)」）。
    # 1部と名前が衝突する場合は1部を優先（上で登録済みのキーは上書きしない）。
    for t in (division2 or []):
        name = t.get("name", "")
        if not name:
            continue
        info = {
            "rank": t.get("divRank"),
            "league": t.get("league", ""),
            "canonical": name,
            "label": "T2",
        }
        if name not in team_lookup:
            team_lookup[name] = info
        for alias in (t.get("aliases") or []):
            if alias not in team_lookup:
                team_lookup[alias] = info
        # トーナメント表の手入力表記ゆれを吸収する補助別名（県ごと）
        for alias in DIVISION2_TOURNAMENT_ALIASES.get(pref_id, {}).get(name, []):
            if alias not in team_lookup:
                team_lookup[alias] = info

    # team_lookup に「高校」省略形も加えて拡張（一覧のバッジとトーナメント表の順位で共用。2026-10-18 関数の外へ）
    expanded_lookup = {}
    for nm, inf in team_lookup.items():
        expanded_lookup[nm] = inf
        short = nm.replace("高等学校", "").replace("高校", "").strip()
        if short and len(short) >= 2 and short != nm and short not in expanded_lookup:
            expanded_lookup[short] = inf

    def _rank_text(inf):
        """一覧のバッジと同じ文言（括弧なし）。順位なし・99位以上は None。"""
        rank = inf["rank"]
        if not rank or rank >= 99:
            return None
        return f'{"2部" if inf.get("label") == "T2" else inf.get("label", "県内")}{rank}位'

    # [2026-10-18] トーナメント表の校名（md の表記）→「県内2位」等。完全一致（NFKC・空白除去）で引く。
    _rank_by_norm = {}
    for nm, inf in expanded_lookup.items():
        _rank_by_norm.setdefault(_bracket._norm_team(nm), inf)

    #   表の校名は回戦間の表記ゆれ吸収で末尾の「高」「高校」を外してある（_bracket_canon）ので、
    #   完全一致が無いときだけ外した語尾を戻して引く（md の「広島工大高」→表の「広島工大」）。
    def rank_of(name):
        n = _bracket._norm_team(name)
        for suf in ("", "高", "高校", "高等学校", "中等教育学校"):
            inf = _rank_by_norm.get(n + suf)
            if inf:
                return _rank_text(inf)
        return None

    def enrich_match(match_str):
        """試合文字列にチームの県内順位バッジを付加
        （最長一致・1チーム1回・単語境界判定で誤マッチ防止）"""
        known_names = sorted(expanded_lookup.keys(), key=len, reverse=True)
        # [2026-10-29] 勝者指定の印（<!-- 勝者: 校名 -->）はバッジ付けの対象から外し、最後に戻す
        match_str, _ovr_name = _bracket.split_winner_override(match_str)

        def _is_jp_continuation(c):
            """日本語単語の続き文字か（区切り文字でない）"""
            if not c:
                return False
            code = ord(c)
            # 漢字
            if 0x4e00 <= code <= 0x9fff:
                return True
            # ひらがな
            if 0x3041 <= code <= 0x309f:
                return True
            # カタカナ（中点 0x30fb は除外）
            if 0x30a1 <= code <= 0x30fa:
                return True
            if 0x30fc <= code <= 0x30ff:
                return True
            return False

        def _has_clean_boundary(s, name, idx):
            """name が s の idx 位置で日本語の単語境界マッチしているか。
            「勝者」「ブロック」など、特定の文脈マーカーが続く場合は境界扱いにする。"""
            before_idx = idx - 1
            if before_idx >= 0 and _is_jp_continuation(s[before_idx]):
                return False
            after_idx = idx + len(name)
            if after_idx < len(s):
                # 既知の「次に続いても境界とみなせる」マーカー
                winner_markers = ("勝者", "の勝者", "ブロック", "側勝者", "系勝者", "シード")
                for marker in winner_markers:
                    if s[after_idx:after_idx + len(marker)] == marker:
                        return True
                if _is_jp_continuation(s[after_idx]):
                    return False
            return True

        matches = []
        matched_canonicals = set()
        used_ranges = []

        def _overlaps(s, e):
            for us, ue in used_ranges:
                if not (e <= us or s >= ue):
                    return True
            return False

        for nm in known_names:
            inf = expanded_lookup[nm]
            canonical = inf["canonical"]
            if canonical in matched_canonicals:
                continue
            rank = inf["rank"]
            if not rank or rank >= 99:
                continue

            # 単語境界マッチを探す（複数候補がある場合も対応）
            search_start = 0
            found_idx = -1
            while True:
                idx = match_str.find(nm, search_start)
                if idx < 0:
                    break
                if _has_clean_boundary(match_str, nm, idx):
                    found_idx = idx
                    break
                search_start = idx + 1

            if found_idx < 0:
                continue

            end = found_idx + len(nm)
            if _overlaps(found_idx, end):
                continue
            used_ranges.append((found_idx, end))
            matched_canonicals.add(canonical)
            label = inf.get("label", "県内")
            # T2は「2部◯位」と表示（「T23位」のような数字の誤読を防ぐ）
            disp = "2部" if label == "T2" else label
            cls = "tm-rank tm-rank-t2" if label == "T2" else "tm-rank"
            badge = f' <span class="{cls}">({disp}{rank}位)</span>' 
            matches.append((end, badge))

        # 後ろから挿入してインデックスがずれないように
        matches.sort(key=lambda x: x[0], reverse=True)
        result = match_str
        for pos, badge in matches:
            result = result[:pos] + badge + result[pos:]
        if _ovr_name:
            result += f" <!-- 勝者: {_ovr_name} -->"
        # 勝者ハイライト追加
        result = _detect_winner_and_wrap(result)
        return result

    html_parts = []

    def _tournament_sort_key(fp):
        """開催中（status≠終了）の大会を上に、終了済みを下に。
        同じグループの中は新しい大会が上（年度の新しい順、同じ年度は選手権→インターハイ）。"""
        try:
            c = fp.read_text(encoding='utf-8')
            finished = 1
            if c.startswith('---'):
                p = c.split('---', 2)
                if len(p) >= 3:
                    for ln in p[1].strip().split('\n'):
                        if ln.strip().startswith('status:'):
                            finished = 1 if '終了' in ln else 0
                            break
        except Exception:
            finished = 1
        # [2026-10-24] 同じグループ（開催中／終了）の中は「新しい大会が上」。年度の新しい順、
        #   同じ年度なら選手権（秋〜冬）をインターハイ（春〜夏）より上に。Kei指摘＝選手権の県予選が
        #   「終了」になった途端、夏のインターハイの表が上に来ていた（山形・秋田）。
        m = re.search(r"-(\d{4})\.md$", fp.name)
        year = int(m.group(1)) if m else 0
        kind = 0 if "-senshuken-" in fp.name else 1 if "-interhigh-" in fp.name else 2
        return (finished, -year, kind, fp.name)

    # [2026-10-10] 県予選mdは大会ごとのフォルダ（senshuken-2026/ など）にある。直下だけ見ると0件になる。
    from tournament_files import iter_tournament_mds
    for filepath in sorted(iter_tournament_mds(tournament_dir), key=_tournament_sort_key):
        content = filepath.read_text(encoding='utf-8')
        if not content.startswith('---'):
            continue
        parts = content.split('---', 2)
        if len(parts) < 3:
            continue
        _, frontmatter_str, body = parts

        metadata = {}
        for line in frontmatter_str.strip().split('\n'):
            if ':' in line:
                key, value = line.split(':', 1)
                metadata[key.strip()] = value.strip()

        if metadata.get("prefecture") != pref_id:
            continue

        title = metadata.get("title", "大会")
        subtitle = metadata.get("subtitle", "")
        status = metadata.get("status", "")

        # 本文をパース
        rounds = []
        current_round = None
        for line in body.strip().split('\n'):
            line = line.strip()
            if line.startswith('## '):
                current_round = {"name": line[3:].strip(), "matches": []}
                rounds.append(current_round)
            elif line.startswith('- ') and current_round is not None:
                current_round["matches"].append(line[2:].strip())
            elif (line.startswith('<!-- 勝者') and current_round is not None
                  and current_round["matches"]):
                # [2026-10-29] 試合行の直下の「<!-- 勝者: 校名 -->」＝その試合の進出校を手で指定
                #   （主催者判断で進出校が決まった等、スコアでは勝者が決まらない試合用）。
                #   行末に付けて持ち回り、表示・トーナメント表・集計のすべてで勝者として扱う。
                current_round["matches"][-1] += " " + line
            elif (line.startswith('<!-- 山順') and current_round is not None
                  and not current_round["matches"]):
                # [2026-10-14] 見出し直下の山順コメント＝この回戦の行は公式組合せ表の上から順
                current_round["bracket_order"] = True
            elif (line.startswith('<!-- シード') and current_round is not None
                  and current_round.get("bracket_order")):
                # [2026-10-15] 山順の回戦で、この位置にシード校（次の回戦から登場）を置く
                _sm = re.match(r'<!--\s*シード(\d*)\s*[:：]\s*(.+?)\s*-->', line)
                if _sm:
                    current_round.setdefault("seeds", []).append((len(current_round["matches"]), _sm.group(2), int(_sm.group(1) or 1)))

        # ★まだ1試合も入っていない大会は、セクションごと出さない（2026-09-10）
        #   koko が組み合わせを載せる前に md を先行作成しておく運用のため、
        #   これが無いと「見出しだけの空の箱」が県ページに並ぶ。
        #   一部の回戦だけ空（「（試合確定後に追記）」）は従来どおり表示する。
        if not any(r["matches"] for r in rounds):
            continue

        # HTML生成（[2026-10-14] ブロック別表示でも使うため関数化。strip は回戦名の先頭から外す文字列）
        def _rounds_html(rs, strip=""):
            return "\n".join(_round_html(r, strip) for r in rs)

        def _round_html(r, strip=""):
            name = r["name"][len(strip):] if strip and r["name"].startswith(strip) else r["name"]
            n_matches = len(r["matches"])
            if not r["matches"]:
                matches_html = '            <li style="color:#888;">（試合確定後に追記）</li>'
            else:
                matches_html = "\n".join(
                    f'            <li>{enrich_match(m)}</li>'
                    for m in r["matches"]
                )
            matches_ul = (
                f'          <ul class="tournament-matches">\n'
                f'{matches_html}\n'
                f'          </ul>\n'
            )
            if n_matches >= ROUND_COLLAPSE_MIN_MATCHES:
                # 試合数が多い回戦は既定で折りたたむ（1回戦68試合などでページが極端に長くなるため）
                return (
                    f'        <details class="tournament-round tournament-round--fold">\n'
                    f'          <summary><h3>{name}'
                    f'<span class="tournament-round__count">全{n_matches}試合</span></h3></summary>\n'
                    f'{matches_ul}'
                    f'        </details>'
                )
            return (
                f'        <div class="tournament-round">\n'
                f'          <h3>{name}</h3>\n'
                f'{matches_ul}'
                f'        </div>'
            )

        # [2026-10-14] 大会の種類（フォルダ名）で見出しの色とラベルを分ける。
        #   選手権予選＝冬の深紅／インターハイ予選＝夏の青緑。同じページに並んでも一目で区別できるように。
        _folder = filepath.parent.name
        if _folder.startswith("senshuken"):
            t_kind, t_label = "senshuken", "選手権予選"
        elif _folder.startswith("interhigh"):
            t_kind, t_label = "interhigh", "インターハイ予選"
        else:
            t_kind, t_label = "", ""
        # [2026-10-14] md の status は「決勝後に終了」へしか自動で進まない。
        #   開催前のままでも結果が1試合でも入っていれば「開催中」と表示する（md は書き換えない）。
        if status == "開催前" and any(_bracket_parse_match(m) for r in rounds for m in r["matches"]):
            status = "開催中"
        _st_cls = {"開催前": "before", "開催中": "live", "終了": "done"}.get(status, "other")
        status_html = (f' <span class="tournament-status tournament-status--{_st_cls}">{status}</span>'
                       if status else '')
        kind_html = f'        <span class="tournament-kind">{t_label}</span>\n' if t_label else ''
        # サブタイトルがラベルと同じ文言だけなら重複するので出さない
        if t_label and subtitle.strip() == t_label:
            subtitle = ""
        subtitle_html = f'\n        <p class="tournament-subtitle" style="color:#666;font-size:0.9em;margin-top:-8px;">{subtitle}</p>' if subtitle else ''
        # [2026-10-17] 選手権予選の枠から、選手権特設ページ（47都道府県の予選状況・代表校の一覧）へ1行リンク。
        #   URL はフォルダ名から作り（年をコードに書かない）、特設ページが実在する時だけ出す（404を張らない）。
        national_html = ''
        if t_kind == "senshuken" and (BASE_DIR / "tournaments" / _folder / "index.html").exists():
            national_html = (
                f'\n        <p class="tournament-national-link" style="font-size:0.9em;margin:4px 0 12px;">'
                f'<a href="/tournaments/{_folder}/#prefectures" style="color:var(--accent-color,#2563eb);">'
                f'全国大会（選手権）の47都道府県 予選状況・代表校の一覧</a></p>'
            )
        rounds_html_str = _rounds_html(rounds)

        # [2026-10-14] frontmatter `block_brackets: Aブロック, Bブロック` の大会（東京の選手権＝代表2枠）は、
        #   ブロックごとに表＋結果を分けて出す。ブロックに属さない回戦（1次予選）は最後に折りたたむ。
        #   block_brackets が無い大会は下の従来処理。ただし山順コメント（`<!-- 山順`）が付いた回戦があれば、
        #   公式の並びで表を作る（2026-10-15 Kei決定・神奈川の選手権が最初。無ければ従来の自動再構成）。
        blocks = [b.strip() for b in metadata.get("block_brackets", "").split(",") if b.strip()]
        # [2026-10-19] 表の列見出しの下に出す日付（md の見出しの日付が優先・無い列は frontmatter の round_dates）
        _rd = _parse_round_dates(metadata.get("round_dates", ""))
        if blocks:
            body_html = _render_block_brackets_body(blocks, rounds, _rounds_html, pref_name, rank_of, _rd)
        # 終盤(ベスト16/8)をトーナメント表で表示できるなら、表＋全試合は折りたたみに
        elif (bracket_svg := (_render_ordered_base_bracket(rounds, rank_of, _rd) or render_tournament_bracket_svg(rounds, rank_of, _rd))):
            body_html = (
                f'        <div class="tournament-bracket-wrap">\n{bracket_svg}\n        </div>\n'
                f'        <details class="tournament-fulllist">\n'
                f'          <summary>全試合結果を見る（1回戦〜）</summary>\n'
                f'          <div class="tournament-rounds">\n{rounds_html_str}\n          </div>\n'
                f'        </details>'
            )
        else:
            body_html = (
                f'        <div class="tournament-rounds">\n'
                f'{rounds_html_str}\n'
                f'        </div>'
            )

        html_parts.append(
            f'      <section class="lp-section tournament-section'
            f'{" tournament-section--" + t_kind if t_kind else ""}">\n'
            f'{kind_html}'
            f'        <h2>{title}{status_html}</h2>{subtitle_html}{national_html}\n'
            f'{body_html}\n'
            f'      </section>'
        )

    if html_parts:
        html_parts.append(
            '      <section class="lp-section">\n'
            '        <p style="margin:0;"><a href="/tournaments/interhigh-2026/" '
            'style="display:inline-block;padding:10px 18px;background:var(--accent-color,#2563eb);'
            'color:#fff;border-radius:8px;text-decoration:none;font-weight:600;">'
            'インターハイ全国大会（本選）の組み合わせ・結果</a></p>\n'
            '      </section>'
        )
    return "\n".join(html_parts)


# ------------------------------------------------------------
# 「高校サッカー部だけの強豪校」節（2026-09-11 神奈川で1県テスト）
# 背景：神奈川ページの検索語の約半分が「神奈川 サッカー 強い高校」系（43語・1,077表示・
#       CTR0.74%・平均9.3位）。ページはJユースが先頭で、「強い高校」を探す人の意図とずれていた。
#       答えになるデータ（リーグ所属・全国大会成績）は既にあるので、見出し付きの節として出す。
# 効果測定は4週間後の週次レポートで「強豪・強い高校」系の検索語の順位・CTRを見る。
# 当たれば 47県共通の節にする（STRONG_SCHOOLS_PREFS に県を足すだけで出る）。
# ------------------------------------------------------------
STRONG_SCHOOLS_PREFS = {"kanagawa"}

_SECOND_TEAM_SUFFIXES = ("2nd", "3rd", "4th", "セカンド", "サード",
                         "Ⅱ", "Ⅲ", "②", "③", "B", "C")


def _load_national_results_by_pref(pref_id, years=5):
    """tournaments.json から、この県の選手権・インターハイの結果を返す。
    戻り値: [(t_id, t_short, year(int), team_name, result, rank)]（直近 years 年度分）"""
    tournaments_file = BASE_DIR / "data" / "tournaments.json"
    if not tournaments_file.exists():
        return []
    try:
        data = json.loads(tournaments_file.read_text(encoding="utf-8"))
    except Exception:
        return []
    out = []
    for t_id in ("all_japan_highschool", "interhigh"):
        t = data.get("tournaments", {}).get(t_id)
        if not t:
            continue
        t_short = "選手権" if t_id == "all_japan_highschool" else "インターハイ"
        results = t.get("results", {})
        ys = sorted((y for y in results if any(
            x.get("pref") == pref_id for x in results[y].get("teams", []))),
            reverse=True)[:years]
        for y in ys:
            for x in results[y].get("teams", []):
                if x.get("pref") == pref_id:
                    # [2026-11-25 Kei決定] 大会直前に辞退した学校は「代表（辞退）」
                    res = "代表（辞退）" if x.get("withdrew") else x.get("result", "")
                    out.append((t_id, t_short, int(y), x.get("team", ""),
                                res, x.get("rank")))
    return out


def _strong_schools_data(pref_id, teams):
    """高校サッカー部（控えチームを除く）を県内総合順位の順に並べ、全国大会成績をひも付ける。
    戻り値: (rows, others)
      rows   = [{"name", "league", "results": {"選手権": [(year, result, rank)], "インターハイ": [...]}}]
      others = 全国大会には出ているが、当サイトの掲載チーム（県1部以上）にいない高校 [(name, results)]"""
    schools = [t for t in sort_teams(teams)
               if is_high_school(t.get("name", ""))
               and not t.get("name", "").endswith(_SECOND_TEAM_SUFFIXES)]
    # 名前・別名 → 正式名
    key_map = {}
    for t in schools:
        for n in [t.get("name", "")] + list(t.get("aliases") or []):
            if n:
                key_map.setdefault(n, t["name"])
    by_school = {}
    others = {}
    for t_id, t_short, y, name, result, rank in _load_national_results_by_pref(pref_id):
        canon = key_map.get(name)
        bucket = by_school if canon else others
        k = canon or name
        lst = bucket.setdefault(k, {}).setdefault(t_short, [])
        # 同じ大会・同じ年度の重複（表記ゆれで2行ある等）は、成績の良い方だけ残す
        dup = [e for e in lst if e[0] == y]
        if dup:
            old = dup[0]
            if (rank or 999) < (old[2] or 999):
                lst.remove(old)
                lst.append((y, result, rank))
            continue
        lst.append((y, result, rank))
    rows = []
    for t in schools:
        rows.append({"name": t["name"], "league": t.get("league", ""),
                     "results": by_school.get(t["name"], {})})
    return rows, sorted(others.items())


def _fmt_national(results):
    """{'選手権': [(2025,'ベスト8',8), ...]} → 表示文字列（HTML）"""
    parts = []
    for t_short in ("選手権", "インターハイ"):
        lst = sorted(results.get(t_short, []), key=lambda e: -e[0])
        if not lst:
            continue
        items = []
        for y, result, rank in lst:
            label = "出場" if result == "代表" else result
            items.append(f"{y}年度 {html_escape(label)}")
        parts.append(f"<strong>{t_short}</strong> " + "・".join(items))
    return "<br>".join(parts) if parts else "—"


def _best_national(rows):
    """直近5年の最高成績（rank最小）を返す: [(name, t_short, year, result)]。同率は全部。"""
    best = []
    best_rank = 999
    for r in rows:
        for t_short, lst in r["results"].items():
            for y, result, rank in lst:
                if rank is None:
                    continue
                if rank < best_rank:
                    best_rank, best = rank, [(r["name"], t_short, y, result)]
                elif rank == best_rank:
                    best.append((r["name"], t_short, y, result))
    return best


def _short_league_label(league):
    return (league or "—").replace("プレミアリーグ", "プレミア").replace("プリンスリーグ", "プリンス")


def render_strong_schools(pref_id, pref_name, teams):
    """「{県}の高校サッカー強豪校（高校サッカー部）」節。STRONG_SCHOOLS_PREFS の県だけ出す。"""
    if pref_id not in STRONG_SCHOOLS_PREFS:
        return ""
    rows, others = _strong_schools_data(pref_id, teams)
    if not rows:
        return ""
    pn = html_escape(pref_name)
    best = _best_national(rows)
    best_sentence = ""
    if best:
        b = "、".join(f"{html_escape(n)}の{t}{html_escape(res)}（{y}年度）" for n, t, y, res in best)
        best_sentence = f"直近5年の全国大会での最高成績は、<strong>{b}</strong>です。"
    # 表は順位表用の .data-table（最小幅720px・折り返し禁止・左2列固定）を使わない。
    # スマホで「全国大会」列が画面外に出てしまうため、2列・折り返しありの軽い表にする。
    # 色はすべてCSS変数（ダークモード対応。明色の決め打ちをしない＝手順書4-16）。
    td_style = "padding:8px;border-bottom:1px solid var(--border-color);vertical-align:top;"
    trs = []
    for i, r in enumerate(rows, 1):
        trs.append(
            "            <tr>"
            f"<td style=\"{td_style}\">{i}. {render_team_name_with_link(r['name'])}<br>"
            f"<span style=\"font-size:0.85em;color:var(--text-light);\">"
            f"{html_escape(_short_league_label(r['league']))}</span></td>"
            f"<td style=\"{td_style}\">{_fmt_national(r['results'])}</td>"
            "</tr>"
        )
    others_html = ""
    if others:
        items = "".join(
            f"<li>{html_escape(n)}：{_fmt_national(res)}</li>" for n, res in others)
        others_html = (
            '        <p style="margin-top:12px;">このほか、直近5年に全国大会へ出場した高校'
            '（今季は県1部以外に所属）：</p>\n'
            f'        <ul style="padding-left:1.5em;">{items}</ul>\n'
        )
    return (
        '      <section class="lp-section strong-schools">\n'
        f'        <h2>{pn}の高校サッカー強豪校（高校サッカー部）</h2>\n'
        f'        <p class="lp-section-desc">{pn}で「サッカーが強い高校」を探している方向けに、'
        'Jクラブのユースを除いた<strong>高校サッカー部だけ</strong>を並べました。'
        '並び順は今季の県内総合順位（所属リーグの格＋リーグ内順位）で、'
        f'直近5年の全国大会（選手権・インターハイ）の成績を併記しています。{best_sentence}</p>\n'
        '        <div style="overflow-x:auto;-webkit-overflow-scrolling:touch;">\n'
        '        <table class="strong-schools-table" style="width:100%;border-collapse:collapse;'
        'margin-top:12px;font-size:0.92em;">\n'
        '          <thead><tr>'
        '<th style="background:var(--primary-color);color:#fff;padding:8px;text-align:left;width:42%;">'
        '高校（今季の所属リーグ）</th>'
        '<th style="background:var(--primary-color);color:#fff;padding:8px;text-align:left;">'
        '直近5年の全国大会</th></tr></thead>\n'
        '          <tbody>\n'
        + "\n".join(trs) + "\n"
        '          </tbody>\n'
        '        </table>\n'
        '        </div>\n'
        '        <p style="color:var(--text-light);font-size:0.85em;margin-top:8px;">'
        '※年度は大会の開催年度（選手権は冬の大会のため、2025年度＝2025年12月〜2026年1月開催）。'
        '「—」は直近5年の出場記録なし。所属リーグと並び順は毎日の自動更新に合わせて変わります。</p>\n'
        + others_html +
        '      </section>'
    )


def render_tournament_results(pref_id):
    """都道府県の過去の全国大会成績HTMLを返す。
    全国高校選手権・インターハイのみ表示。直近5年。"""
    tournaments_file = BASE_DIR / "data" / "tournaments.json"
    if not tournaments_file.exists():
        return ""

    try:
        data = json.loads(tournaments_file.read_text(encoding='utf-8'))
    except Exception:
        return ""

    tournaments = data.get("tournaments", {})

    # 高校選手権・インターハイのみ
    target_tournaments = ["all_japan_highschool", "interhigh"]

    # この県の結果を集める {tournament_id: {year: [teams]}}
    pref_results = {}
    for t_id in target_tournaments:
        if t_id not in tournaments:
            continue
        t = tournaments[t_id]
        results = t.get("results", {})
        for year, year_data in results.items():
            teams = year_data.get("teams", [])
            for team in teams:
                if team.get("pref") == pref_id:
                    pref_results.setdefault(t_id, {}).setdefault(year, []).append(team)

    if not pref_results:
        return ""

    # 結果の表示順（rankが小さい=好成績を先に）
    def _result_key(team):
        r = team.get("rank")
        if r is None:
            return 999
        return r

    # 結果に応じたCSSクラス
    def _result_class(result):
        if result == "優勝":
            return "result-champion"
        if result == "準優勝":
            return "result-runner-up"
        if result == "ベスト4":
            return "result-best4"
        if result == "ベスト8":
            return "result-best8"
        if result == "ベスト16":
            return "result-best16"
        if result == "代表":
            return "result-representative"
        return ""

    def _result_display(result):
        if result == "代表":
            return "都道府県代表"
        return result

    html_parts = [
        '      <section class="lp-section tournament-results">',
        '        <h2>過去の全国大会成績</h2>',
        '        <p class="tournament-results-intro" style="color:var(--text-light);font-size:0.9em;margin-bottom:12px;">直近5年の全国大会出場・成績</p>',
    ]

    for t_id in target_tournaments:
        if t_id not in pref_results:
            continue
        t = tournaments[t_id]
        t_name = t.get("shortName", t.get("displayName", t_id))

        html_parts.append(f'        <div class="tournament-result-block">')
        html_parts.append(f'          <h3>{html_escape(t_name)}</h3>')
        html_parts.append(f'          <ul class="tournament-result-list">')

        # 年度降順、最新5年
        years = sorted(pref_results[t_id].keys(), reverse=True)[:5]
        for year in years:
            teams = sorted(pref_results[t_id][year], key=_result_key)
            for team in teams:
                team_name = html_escape(team.get("team", ""))
                result = team.get("result", "")
                result_disp = _result_display(result) + ("（辞退）" if team.get("withdrew") else "")
                result_cls = _result_class(result)
                html_parts.append(
                    f'            <li>'
                    f'<span class="result-year">{year}年</span> '
                    f'<span class="result-team">{team_name}</span> '
                    f'<span class="result-place {result_cls}">{result_disp}</span>'
                    f'</li>'
                )

        html_parts.append(f'          </ul>')
        html_parts.append(f'        </div>')

    html_parts.append('      </section>')
    return '\n'.join(html_parts)
# ============================================================
# 設定
# ============================================================
BASE_DIR = Path(__file__).parent.parent
TEAMS_FILE = BASE_DIR / "data" / "teams.json"
OUTPUT_ROOT = BASE_DIR / "prefectures"
SITEMAP_FILE = BASE_DIR / "sitemap.xml"
DOMAIN = "https://u18-soccer.com"
GA_ID = "G-KTPR94SPYS"
ADSENSE_CLIENT = "ca-pub-6953440022497606"


# ============================================================
# ヘルパー
# ============================================================
def html_escape(s):
    if s is None:
        return ""
    return (
        str(s)
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
        .replace("'", "&#39;")
    )


def get_notable_teams_for_title(teams):
    """都道府県の上位チーム（タイトル用）を最大3校返す。
    優先：プレミア > プリンス1部 > プリンス2部 > 県1部
    控えチーム（2nd, 3rd, セカンド等）と長すぎる名前は除外。
    """
    def is_main_team(name):
        """1軍チーム判定（控えチームを除外）"""
        suffixes = ["2nd", "3rd", "4th", "セカンド", "サード",
                    "Ⅱ", "Ⅲ", "②", "③", "B", "C"]
        return not any(name.endswith(s) for s in suffixes)

    def short_name(name):
        """タイトル用の短縮名（「高校」「高等学校」を除去）"""
        return (name
                .replace("高等学校", "")
                .replace("高校", "")
                .replace("日本大学", "日大")
                .replace("関西大学", "関大")     # 関西大学北陽 → 関大北陽
                .replace("専修大学", "専大")     # 専修大学北上 → 専大北上
                .replace("帝京大学", "帝京大")   # 帝京大学可児 → 帝京大可児
                .strip())

    # 並べ替えのルールは pref_order.py が正本（ページの順位表と同じ並び）
    sorted_teams = sorted(teams, key=pref_sort_key)

    notable = []
    for t in sorted_teams:
        name = t.get("name", "")
        if not is_main_team(name):
            continue
        display = short_name(name)
        if not display or len(display) > 12:  # 長すぎる名前は除外
            continue
        if display in notable:
            continue
        notable.append(display)
        if len(notable) >= 3:
            break
    return notable


def get_top_league(teams):
    if not teams:
        return "未登録"
    has_premier = any(league_category(t.get("league")) == "premier" for t in teams)
    has_prince = any(league_category(t.get("league")) == "prince" for t in teams)
    if has_premier:
        return "プレミアリーグ"
    if has_prince:
        return "プリンスリーグ"
    return "都道府県リーグ1部"


def is_club_youth(team_name):
    """クラブのユース・U-18 チームか判定 (FC東京U-18, ○○ユース, ○○U18 など)"""
    n = team_name or ""
    return any(kw in n for kw in ("U-18", "U18", "ユース", "ジュニアユース"))


def is_high_school(team_name):
    """高校サッカー部か判定 (高校 / 高等学校 を含み、かつクラブユースでない)"""
    n = team_name or ""
    if is_club_youth(n):
        return False
    return ("高校" in n) or ("高等学校" in n)


def count_team_types(teams):
    """高校サッカー部数とクラブユース数をカウント"""
    hs = sum(1 for t in teams if is_high_school(t.get("name", "")))
    cy = sum(1 for t in teams if is_club_youth(t.get("name", "")))
    return hs, cy


def sort_teams(teams):
    """県内総合順位の並びにソート（ルールの正本は pref_order.pref_sort_key）"""
    return sorted(teams, key=pref_sort_key)

def format_team_name(name):
    """チーム名: U-18, 2nd, 3rd, ユース, F.C. を <span class="nb"> で改行禁止に"""
    if not name:
        return "—"
    escaped = html_escape(name)
    # 長いトークンから先に置換 (短いものが先だと誤動作する可能性)
    tokens = ["U-18", "U-15", "F.C.", "U18", "U15", "2nd", "3rd", "ユース"]
    for token in sorted(tokens, key=len, reverse=True):
        escaped_token = html_escape(token)
        escaped = escaped.replace(
            escaped_token,
            f'<span class="nb">{escaped_token}</span>'
        )
    return escaped


def format_league_badge(league):
    """リーグバッジ: 「リーグ」を削除し、地域名を改行禁止に
    例: 'プレミアリーグEAST' → 'プレミア<span class="nb">EAST</span>'
    例: 'プリンスリーグ東北'  → 'プリンス<span class="nb">東北</span>'
    """
    if not league:
        return "—"
    # 「リーグ」を削除
    short = (league
             .replace("プレミアリーグ", "プレミア")
             .replace("プリンスリーグ", "プリンス"))
    escaped = html_escape(short)
    # 地域名・部別を改行禁止スパンで保護
    regions = [
        "EAST", "WEST",
        "北海道", "東北",
        "関東1部", "関東2部",
        "北信越1部", "北信越2部",
        "東海",
        "関西1部", "関西2部",
        "中国", "四国",
        "九州1部", "九州2部",
    ]
    for region in sorted(regions, key=len, reverse=True):
        escaped_region = html_escape(region)
        escaped = escaped.replace(
            escaped_region,
            f'<span class="nb">{escaped_region}</span>'
        )
    return escaped
    
def league_badge_href(league, category):
    """県内総合順位表のリーグバッジの行き先（2026-10-04）。決まらないときは None＝リンクにしない。
    プレミア/プリンス → /leagues/<slug>/（LEAGUE_TO_SLUG にあるものだけ）、県1部 → 同じページの戦績表 #cross-table。
    ⚠️ リンク切れを作らない：対応表に無いリーグ名・空のリーグ名はリンクにしない。"""
    if not league or league == "—":
        return None
    if category in ("premier", "prince"):
        hit = LEAGUE_TO_SLUG.get(league)
        return f"/leagues/{hit[0]}/" if hit else None
    if category == "prefecture":
        return "#cross-table"
    return None


def render_team_row(team, pref_rank):
    league = team.get("league", "—")
    badge_class = league_category(league)
    rank_class = f"rank-{pref_rank}" if pref_rank <= 3 else "rank-other"
    league_rank = team.get("leagueRank") if team.get("leagueRank") is not None else team.get("rank")
    league_rank_str = f"{league_rank}位" if league_rank not in (None, "") else "—"
    points = team.get("points", 0) or 0
    played = team.get("played", 0) or 0
    won = team.get("won", 0) or 0
    drawn = team.get("drawn", 0) or 0
    lost = team.get("lost", 0) or 0
    goals_for = team.get("goalsFor", 0) or 0
    goals_against = team.get("goalsAgainst", 0) or 0
    goal_diff = goals_for - goals_against
    diff_str = f"+{goal_diff}" if goal_diff > 0 else str(goal_diff)
    diff_class = (
        "goal-diff-positive" if goal_diff > 0
        else "goal-diff-negative" if goal_diff < 0
        else "goal-diff-zero"
    )
    badge_html = f'<span class="league-badge {badge_class}">{format_league_badge(league)}</span>'
    href = league_badge_href(league, badge_class)
    if href:
        what = "戦績表" if href.startswith("#") else "順位表"
        badge_html = (f'<a class="league-badge-link" href="{href}" '
                      f'title="{html_escape(league)}の{what}へ">{badge_html}</a>')
    return f"""        <tr>
          <td><span class="rank-badge {rank_class}">{pref_rank}</span></td>
          <td><strong>{render_team_name_with_link(team.get('name', '—'))}</strong></td>
          <td>{badge_html}</td>
          <td>{league_rank_str}</td>
          <td><strong>{points}</strong></td>
          <td>{played}</td>
          <td>{won}</td>
          <td>{drawn}</td>
          <td>{lost}</td>
          <td>{goals_for}</td>
          <td>{goals_against}</td>
          <td class="{diff_class}" style="color:{'#28a745' if goal_diff > 0 else ('#dc3545' if goal_diff < 0 else '#666')}">{diff_str}</td>
        </tr>"""


# ============================================================
# 構造化データ
# ============================================================
def render_team_schema(teams, pref_name, pref_id):
    """SportsTeam 構造化データ (上位5チーム)"""
    items = []
    canonical = f"{DOMAIN}/prefectures/{pref_id}/"
    for t in sort_teams(teams)[:5]:
        items.append({
            "@type": "SportsTeam",
            "name": t.get("name", ""),
            "sport": "Football",
            "url": canonical,
            "location": {
                "@type": "Place",
                "name": pref_name,
                "address": {
                    "@type": "PostalAddress",
                    "addressCountry": "JP",
                    "addressRegion": pref_name,
                },
            },
            "memberOf": {
                "@type": "SportsOrganization",
                "name": t.get("league", ""),
            },
        })
    return items


def render_breadcrumb_schema(pref_name, pref_id):
    return {
        "@context": "https://schema.org",
        "@type": "BreadcrumbList",
        "itemListElement": [
            {"@type": "ListItem", "position": 1, "name": "ホーム", "item": f"{DOMAIN}/"},
            {"@type": "ListItem", "position": 2, "name": pref_name,
             "item": f"{DOMAIN}/prefectures/{pref_id}/"},
        ],
    }


# ============================================================
# Phase 9-A ステップ3: 内部リンク用のグローバル集計
# ============================================================
def get_global_top_teams(all_prefs, limit=10):
    """全国から上位 N チームを抽出

    並べ替えの基準（2026-07-13 修正）:
      1. リーグの格 (premier > prince > 県リーグ)
      2. そのリーグ内での順位 leagueRank（EAST/WESTなど別グループでも1位同士は同格）
      3. 勝点の多い順 → 得失点差 → 総得点

    ※ 以前は t["rank"]（＝県内順位）で並べていたため、プレミア勢の大半が
       「県内1位＝rank 1」で横並びになり、都道府県コード順（茨城→千葉…）で
       事実上の順位が決まってしまっていた。
    """
    all_teams = []
    for pref in all_prefs:
        for t in pref.get("teams", []):
            all_teams.append({
                **t,
                "_pref_name": pref["name"],
                "_pref_id": pref["id"],
            })

    def _sort_key(t):
        tier = {"premier": 0, "prince": 1, "prefecture": 2}.get(
            league_category(t.get("league")), 9
        )
        league_rank = t.get("leagueRank")
        if league_rank is None:
            league_rank = t.get("rank")
        if league_rank is None:
            league_rank = 99
        points = t.get("points", 0) or 0
        gf = t.get("goalsFor", 0) or 0
        ga = t.get("goalsAgainst", 0) or 0
        return (tier, league_rank, -points, -(gf - ga), -gf)

    return sorted(all_teams, key=_sort_key)[:limit]


def get_prefectures_with_league(all_prefs, category):
    """指定リーグカテゴリ('premier' / 'prince')のチームを持つ都道府県を取得"""
    result = []
    for pref in all_prefs:
        teams_in_league = [
            t for t in pref.get("teams", [])
            if league_category(t.get("league")) == category
        ]
        if teams_in_league:
            result.append({
                "id": pref["id"],
                "name": pref["name"],
                "team_count": len(teams_in_league),
                "team_names": [t.get("name", "") for t in teams_in_league[:3]],
            })
    return result


# 8地方ブロック分類 (region コードがデータに無い場合のフォールバック用)
REGION_LABEL = {
    "hokkaido": "北海道",
    "tohoku": "東北",
    "kanto": "関東",
    "chubu": "中部",
    "kansai": "関西",
    "chugoku": "中国",
    "shikoku": "四国",
    "kyushu": "九州・沖縄",
}


def group_prefectures_by_region(all_prefs):
    """都道府県を地方ブロックでグループ化"""
    groups = {}
    for pref in all_prefs:
        region = pref.get("region") or "other"
        groups.setdefault(region, []).append(pref)
    # 地方順序を整理
    ordered = []
    for r_id, r_label in REGION_LABEL.items():
        if r_id in groups:
            ordered.append((r_label, groups[r_id]))
    if "other" in groups:
        ordered.append(("その他", groups["other"]))
    return ordered


# ============================================================
# Phase 9-A ステップ3: 内部リンクセクションの HTML 生成
# ============================================================
def render_top10_html(top_teams, current_pref_id):
    """全国強豪校 TOP10 セクションの HTML"""
    if not top_teams:
        return '          <p style="color:#888;">情報を準備中</p>'
    items = []
    for i, t in enumerate(top_teams):
        league = t.get("league", "")
        league_class = league_category(league)
        is_current = (t.get("_pref_id") == current_pref_id)
        rank_class = (
            f"rank-{i+1}" if i < 3 else "rank-other"
        )
        # 自県の場合はリンクではなく強調表示
        team_block = (
            f'<strong>{html_escape(t.get("name", ""))}</strong>'
            f' <span class="lp-top10-pref-current">({html_escape(t["_pref_name"])} ・ このページ)</span>'
            if is_current else
            f'<a href="/prefectures/{t["_pref_id"]}/" class="lp-top10-link">'
            f'<strong>{html_escape(t.get("name", ""))}</strong>'
            f'<span class="lp-top10-pref">{html_escape(t["_pref_name"])}</span>'
            f'</a>'
        )
        items.append(
            f'        <li class="lp-top10-item">'
            f'<span class="lp-top10-rank {rank_class}">{i+1}</span>'
            f'<div class="lp-top10-body">'
            f'<span class="league-badge {league_class}">{html_escape(league)}</span>'
            f'{team_block}'
            f'</div>'
            f'</li>'
        )
    return "\n".join(items)


def render_league_prefs_html(prefs, current_pref_id, league_label):
    """プレミア/プリンスリーグ所属都道府県のリンク群 HTML"""
    if not prefs:
        return f'          <p style="color:#888;">{league_label}所属の都道府県は現在ありません。</p>'
    items = []
    for p in prefs:
        is_current = (p["id"] == current_pref_id)
        team_examples = "、".join(html_escape(n) for n in p["team_names"])
        if is_current:
            items.append(
                f'          <span class="lp-league-pref lp-league-pref--current" '
                f'title="{team_examples}">{html_escape(p["name"])}'
                f'<small>({p["team_count"]}校)</small></span>'
            )
        else:
            items.append(
                f'          <a href="/prefectures/{p["id"]}/" class="lp-league-pref" '
                f'title="{team_examples}">{html_escape(p["name"])}'
                f'<small>({p["team_count"]}校)</small></a>'
            )
    return "\n".join(items)


def render_all_prefs_html(grouped_prefs, current_pref_id):
    """47都道府県を地方別にグループ化した全リンク HTML"""
    blocks = []
    for region_label, prefs in grouped_prefs:
        links = []
        for p in prefs:
            is_current = (p["id"] == current_pref_id)
            cls = "lp-allprefs-link" + (" lp-allprefs-link--current" if is_current else "")
            if is_current:
                links.append(
                    f'            <span class="{cls}">{html_escape(p["name"])}</span>'
                )
            else:
                links.append(
                    f'            <a href="/prefectures/{p["id"]}/" class="{cls}">'
                    f'{html_escape(p["name"])}</a>'
                )
        blocks.append(
            f'        <div class="lp-allprefs-region">\n'
            f'          <h3 class="lp-allprefs-region-title">{html_escape(region_label)}</h3>\n'
            f'          <div class="lp-allprefs-grid">\n'
            + "\n".join(links) + "\n"
            f'          </div>\n'
            f'        </div>'
        )
    return "\n".join(blocks)


# Phase 9-C: 都道府県内のチームが所属するリーグ → リーグ詳細ページへのリンク
LEAGUE_TO_SLUG = {
    "プレミアリーグEAST": ("premier-east", "プレミアリーグ EAST"),
    "プレミアリーグWEST": ("premier-west", "プレミアリーグ WEST"),
    "プリンスリーグ北海道": ("prince-hokkaido", "プリンスリーグ 北海道"),
    "プリンスリーグ東北": ("prince-tohoku", "プリンスリーグ 東北"),
    "プリンスリーグ関東1部": ("prince-kanto-1", "プリンスリーグ 関東 1部"),
    "プリンスリーグ関東2部": ("prince-kanto-2", "プリンスリーグ 関東 2部"),
    # 2026-10-04 修正：実データの名前は「北信越1部／2部」で、/leagues/prince-hokushinetsu/ は存在しない
    #   （1行だけだったため、新潟・富山などの県ページの「所属リーグへのリンク」から北信越プリンスが抜けていた）
    "プリンスリーグ北信越1部": ("prince-hokushinetsu-1", "プリンスリーグ 北信越 1部"),
    "プリンスリーグ北信越2部": ("prince-hokushinetsu-2", "プリンスリーグ 北信越 2部"),
    "プリンスリーグ東海": ("prince-tokai", "プリンスリーグ 東海"),
    "プリンスリーグ関西1部": ("prince-kansai-1", "プリンスリーグ 関西 1部"),
    "プリンスリーグ関西2部": ("prince-kansai-2", "プリンスリーグ 関西 2部"),
    "プリンスリーグ中国": ("prince-chugoku", "プリンスリーグ 中国"),
    "プリンスリーグ四国": ("prince-shikoku", "プリンスリーグ 四国"),
    "プリンスリーグ九州1部": ("prince-kyushu-1", "プリンスリーグ 九州 1部"),
    "プリンスリーグ九州2部": ("prince-kyushu-2", "プリンスリーグ 九州 2部"),
}


def render_league_links_html(teams):
    """都道府県内のチームが所属しているリーグへのリンク群（SEO強化版：アンカーテキストにキーワードを盛り込み）"""
    leagues_in_pref = {}
    for t in teams:
        league_name = t.get("league") or ""
        if league_name in LEAGUE_TO_SLUG:
            slug, label = LEAGUE_TO_SLUG[league_name]
            if slug not in leagues_in_pref:
                leagues_in_pref[slug] = {
                    "label": label,
                    "category": league_category(league_name),
                    "team_count": 0,
                    "team_names": [],
                }
            leagues_in_pref[slug]["team_count"] += 1
            leagues_in_pref[slug]["team_names"].append(t.get("name", ""))

    if not leagues_in_pref:
        return (
            '          <p style="color:#888;">'
            'この都道府県のチームが所属するプレミア/プリンスリーグはありません'
            '（都道府県リーグ1部のみ）</p>'
        )

    items = []
    # premier を先、prince を後
    sorted_leagues = sorted(
        leagues_in_pref.items(),
        key=lambda kv: (0 if kv[1]["category"] == "premier" else 1, kv[0]),
    )
    year_label = date.today().year
    for slug, info in sorted_leagues:
        names = "、".join(html_escape(n) for n in info["team_names"])
        # SEO強化：チーム名を冒頭に短く出して関連性を高める（最大2チームまで）
        team_names_short = "・".join(
            html_escape(n.replace("高等学校", "").replace("高校", ""))
            for n in info["team_names"][:2]
        )
        cls = f"league-link league-link--{info['category']}"
        items.append(
            f'          <a href="/leagues/{slug}/" class="{cls}" '
            f'title="{html_escape(info["label"])} {year_label} 最新順位 - 所属チーム: {names}">'
            f'{html_escape(info["label"])} {year_label} 最新順位'
            f'<small>（{team_names_short}など{info["team_count"]}校所属）</small></a>'
        )
    return "\n".join(items)


def render_itemlist_schema(teams, pref_name, pref_id):
    """順位表を ItemList として表現"""
    canonical = f"{DOMAIN}/prefectures/{pref_id}/"
    sorted_t = sort_teams(teams)[:20]  # 上位20チームまで構造化データ化
    if not sorted_t:
        return None
    item_list = []
    for i, t in enumerate(sorted_t):
        item_list.append({
            "@type": "ListItem",
            "position": i + 1,
            "item": {
                "@type": "SportsTeam",
                "name": t.get("name", ""),
                "sport": "Football",
                "memberOf": t.get("league", ""),
            },
        })
    return {
        "@context": "https://schema.org",
        "@type": "ItemList",
        "name": f"{pref_name} U-18 高校サッカー 順位表",
        "description": f"{pref_name}の高校サッカーチーム順位リスト",
        "url": canonical,
        "numberOfItems": len(item_list),
        "itemListElement": item_list,
    }


def build_faqs(pref_name, teams, pref_id=None):
    """都道府県ごとの FAQ を生成（5問）"""
    sorted_t = sort_teams(teams)
    team_count = len(teams)
    hs_count, cy_count = count_team_types(teams)

    # Q1: 上位チーム（上位3チーム = 高校・クラブユース両方を含む）
    top3 = sorted_t[:3]
    if top3:
        top3_names = "、".join(html_escape(t.get("name", "")) for t in top3)
        a1 = (
            f"現在の最新データでは、{html_escape(pref_name)}の上位3チームは<strong>{top3_names}</strong>です。"
            f"順位はリーグカテゴリ（プレミア＞プリンス＞都道府県1部）と、各リーグ内順位を加味してランキングしています。"
        )
    else:
        a1 = f"{html_escape(pref_name)}のデータはまだ準備中です。"

    # Q2: チーム数（高校サッカー部・クラブユースを区別）
    if hs_count > 0 and cy_count > 0:
        a2 = (
            f"{html_escape(pref_name)}には<strong>高校サッカー部 {hs_count}校</strong>と"
            f"<strong>クラブユース {cy_count}チーム</strong>（J リーグクラブの U-18 / ユースなど）の"
            f"合計 {team_count} チームが U-18 年代の各種リーグ"
            f"（高円宮杯JFA U-18 サッカープレミアリーグ・プリンスリーグ・都道府県リーグ1部）に参加しています。"
            f"なお、本サイトでは都道府県リーグの<strong>1部</strong>に所属するチームのみを掲載しており、2部以下は対象外です。"
        )
    elif hs_count > 0:
        a2 = (
            f"{html_escape(pref_name)}からは<strong>高校サッカー部 {hs_count}校</strong>が"
            f" U-18 年代の各種リーグ（高円宮杯JFA U-18 サッカープレミアリーグ・プリンスリーグ・都道府県リーグ1部）に参加しています。"
            f"なお、本サイトでは都道府県リーグの<strong>1部</strong>に所属するチームのみを掲載しており、2部以下は対象外です。"
        )
    elif cy_count > 0:
        a2 = (
            f"{html_escape(pref_name)}からは<strong>クラブユース {cy_count}チーム</strong>が"
            f" U-18 年代の各種リーグ（高円宮杯JFA U-18 サッカープレミアリーグ・プリンスリーグ・都道府県リーグ1部）に参加しています。"
        )
    else:
        a2 = f"{html_escape(pref_name)}のデータはまだ準備中です。"

    # Q3: プレミア所属チーム
    premier_teams = [t for t in teams if league_category(t.get("league")) == "premier"]
    if premier_teams:
        names = "、".join(html_escape(t.get("name", "")) for t in premier_teams)
        a3 = f"<strong>{names}</strong>がプレミアリーグに所属しています。プレミアリーグは全国2地域（EAST/WEST 各12チーム）の最上位リーグです。"
    else:
        prince_teams = [t for t in teams if league_category(t.get("league")) == "prince"]
        if prince_teams:
            names = "、".join(html_escape(t.get("name", "")) for t in prince_teams)
            a3 = (
                f"現在、{html_escape(pref_name)}からプレミアリーグへの所属はありません。"
                f"プリンスリーグには<strong>{names}</strong>が所属しています。"
            )
        else:
            a3 = (
                f"現在、{html_escape(pref_name)}からプレミアリーグ・プリンスリーグへの所属はありません。"
                f"上位リーグへの昇格を目指す<strong>都道府県リーグ1部</strong>所属チームの順位を本サイトで確認できます。"
            )

    # Q4: 更新頻度
    # [2026-09-05] 実態に合わせて修正。以前は「毎日 9:00 頃」「最短で翌朝」と書いていたが、
    # 実際は 7:00 JST と 22:00 JST の1日2回（update_rankings.yml の cron）。
    # 夜の回が増えたので、出典が更新されていれば当日の夜に反映されることもある。
    # [2026-09-08] 時刻そのものを書くのをやめた。GitHub Actions のスケジュール実行は
    # 数時間遅れることがあり（2026-09-07 22:00 JST の回が実際は翌 02:59 JST に実行）、
    # 分単位で書くと読者に対して嘘になるため。「毎日2回（朝・夜）」までにとどめる。
    a4 = (
        "本サイトの順位データは、<strong>毎日2回（朝・夜）自動で更新しています。</strong>"
        "JFA（日本サッカー協会）公式サイト・各都道府県サッカー協会の最新データを反映しているため、"
        "週末の試合結果は、出典が更新され次第、最短でその日の夜に順位表へ反映されます。"
    )

    # Q5: 大会説明
    a5 = (
        "高円宮杯 JFA U-18 サッカーリーグは、日本サッカー協会主催の U-18（高校生年代）向けリーグ戦です。"
        "<strong>プレミアリーグ</strong>（全国2地域 各12チーム）、<strong>プリンスリーグ</strong>（9地域）、"
        "<strong>都道府県リーグ</strong>（1部・2部・3部など複数のディビジョン）という階層的なピラミッド構造になっており、"
        "各リーグ間で昇降格があります。"
        f"なお本サイトでは、{html_escape(pref_name)}を含む各都道府県の<strong>1部</strong>所属チームのみを掲載対象としています。"
    )

    faqs = [
        (f"{html_escape(pref_name)}で最も強い高校サッカー部・クラブユースはどこですか？", a1),
        (f"{html_escape(pref_name)}の U-18 年代のチーム構成は？（高校サッカー部・クラブユース）", a2),
        (f"{html_escape(pref_name)}のプレミアリーグ・プリンスリーグ所属チームは？", a3),
        ("順位データはいつ更新されますか？", a4),
        ("高円宮杯 JFA U-18 サッカーリーグとは何ですか？", a5),
    ]

    # テスト県（STRONG_SCHOOLS_PREFS）だけ：高校サッカー部に限った「強い高校」の問いを2問目に（2026-09-11）
    if pref_id in STRONG_SCHOOLS_PREFS:
        rows, _others = _strong_schools_data(pref_id, teams)
        if rows:
            top = "、".join(
                f"{html_escape(r['name'])}（{html_escape(_short_league_label(r['league']))}）"
                for r in rows[:3])
            a_hs = f"高校サッカー部に限ると、今季の県内総合順位の上位は<strong>{top}</strong>です。"
            best = _best_national(rows)
            if best:
                b = "、".join(f"{html_escape(n)}の{t}{html_escape(res)}（{y}年度）" for n, t, y, res in best)
                a_hs += f"直近5年の全国大会（選手権・インターハイ）では、{b}が最高成績です。"
            faqs.insert(1, (f"{html_escape(pref_name)}でサッカーが強い高校（高校サッカー部）はどこですか？", a_hs))
    return faqs


def render_faq_schema(faqs):
    """FAQPage 構造化データ"""
    return {
        "@context": "https://schema.org",
        "@type": "FAQPage",
        "mainEntity": [
            {
                "@type": "Question",
                "name": strip_tags(q),
                "acceptedAnswer": {
                    "@type": "Answer",
                    "text": strip_tags(a),
                },
            }
            for q, a in faqs
        ],
    }


def strip_tags(s):
    """構造化データ用に簡易的にタグを除去"""
    return re.sub(r"<[^>]+>", "", s)


def render_faq_html(faqs):
    """可視 FAQ セクションの HTML を生成 (details/summary)"""
    items = []
    for q, a in faqs:
        items.append(
            f'        <details class="lp-faq-item">\n'
            f'          <summary class="lp-faq-q">{q}</summary>\n'
            f'          <div class="lp-faq-a">{a}</div>\n'
            f'        </details>'
        )
    return "\n".join(items)


# ============================================================
# HTML テンプレート
# ============================================================
PAGE_TEMPLATE = """<!DOCTYPE html>
<html lang="ja">
<head>
  <!-- Google Analytics -->
  <script async src="https://www.googletagmanager.com/gtag/js?id=__GA_ID__"></script>
  <script>
    window.dataLayer = window.dataLayer || [];
    function gtag(){dataLayer.push(arguments);}
    gtag('js', new Date());
    gtag('config', '__GA_ID__');
  </script>

  <!-- Google AdSense -->
  <script async src="https://pagead2.googlesyndication.com/pagead/js/adsbygoogle.js?client=__ADSENSE__"
          crossorigin="anonymous"></script>
  <meta name="google-adsense-account" content="__ADSENSE__">

  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">

  <title>__TITLE__</title>
  <meta name="description" content="__DESCRIPTION__">
  <meta name="keywords" content="__KEYWORDS__">
  <meta name="robots" content="index, follow, max-image-preview:large, max-snippet:-1, max-video-preview:-1">
  <meta name="format-detection" content="telephone=no">
  <link rel="canonical" href="__CANONICAL__">

  <!-- OGP -->
  <meta property="og:type" content="website">
  <meta property="og:site_name" content="高校サッカー順位確認システム">
  <meta property="og:title" content="__TITLE__">
  <meta property="og:description" content="__DESCRIPTION__">
  <meta property="og:url" content="__CANONICAL__">
  <meta property="og:image" content="https://u18-soccer.com/og-image.png">
  <meta property="og:image:width" content="1200">
  <meta property="og:image:height" content="630">
  <meta property="og:locale" content="ja_JP">

  <meta name="twitter:card" content="summary_large_image">
  <meta name="twitter:site" content="@DrKazuSoccer">
  <meta name="twitter:creator" content="@DrKazuSoccer">
  <meta name="twitter:title" content="__TITLE__">
  <meta name="twitter:description" content="__DESCRIPTION__">
  <meta name="twitter:image" content="https://u18-soccer.com/og-image.png">

  <!-- ファビコン -->
  <link rel="icon" type="image/png" sizes="32x32" href="/favicon-32x32.png">
  <link rel="icon" type="image/png" sizes="16x16" href="/favicon-16x16.png">
  <link rel="apple-touch-icon" sizes="180x180" href="/apple-touch-icon.png">
  <link rel="manifest" href="/site.webmanifest">
  <meta name="theme-color" content="#1e40af">

  <!-- 構造化データ: BreadcrumbList -->
  <script type="application/ld+json">
__SCHEMA_BREADCRUMB__
  </script>
  <!-- 構造化データ: SportsTeam (上位5チーム) -->
  <script type="application/ld+json">
__SCHEMA_TEAMS__
  </script>
  <!-- 構造化データ: ItemList (順位表) -->
  <script type="application/ld+json">
__SCHEMA_ITEMLIST__
  </script>
  <!-- 構造化データ: FAQPage -->
  <script type="application/ld+json">
__SCHEMA_FAQ__
  </script>

  <!-- フォント・アイコン・スタイル -->
  <link rel="preconnect" href="https://fonts.googleapis.com">
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
  <link href="https://fonts.googleapis.com/css2?family=Noto+Sans+JP:wght@400;500;600;700&display=swap" rel="stylesheet">
  <link rel="stylesheet" href="https://cdn.jsdelivr.net/npm/@fortawesome/fontawesome-free@6.4.0/css/all.min.css">
  <link rel="stylesheet" href="/css/style.css">

  <!-- ダークモード初期化 (FOUC 防止) -->
  <script>
    (function() {
      try {
        var t = localStorage.getItem('theme');
        if (t === 'light' || t === 'dark') {
          document.documentElement.setAttribute('data-theme', t);
        }
      } catch (e) {}
    })();
  </script>
</head>
<body>
  <header class="header">
    <div class="container">
      <div class="header-content">
       <div class="site-title">
  <a href="/" style="color:white;text-decoration:none;display:inline-flex;align-items:center;gap:10px">
    <i class="fas fa-futbol"></i>
    高校サッカー順位確認システム
  </a>
</div>
        <nav class="nav">
          <a href="/" class="nav-link"><i class="fas fa-home"></i> ホーム</a>
          <a href="/#search" class="nav-link"><i class="fas fa-search"></i> 検索</a>
          <a href="/leagues/" class="nav-link"><i class="fas fa-trophy"></i> リーグ一覧</a>
          <a href="/blog/" class="nav-link"><i class="fas fa-newspaper"></i> ブログ</a>
          <a href="/en/" class="nav-link" lang="en" aria-label="English"><i class="fas fa-globe"></i> English</a>
        </nav>
      </div>
    </div>
  </header>

  <main class="main-content">
    <div class="container">
      <!-- パンくずリスト -->
      <nav class="breadcrumb" aria-label="パンくずリスト">
        <a href="/">ホーム</a>
        <span class="breadcrumb__sep">›</span>
        <span aria-current="page">__PREF_NAME__</span>
      </nav>

      <h1 class="lp-title">__PREF_NAME__ U-18 高校サッカー 順位表</h1>
__AI_SUMMARY__
      <p class="lp-intro">
        __PREF_NAME__ U-18 年代の高校サッカー部 __HS_COUNT__校・クラブユース __CY_COUNT__チーム
        （合計 <strong>__TEAM_COUNT__ チーム</strong>）の最新順位・試合結果を毎日自動更新中。
        所属する最高位リーグは<strong>__TOP_LEAGUE__</strong>。
        __NOTABLE_SENTENCE__
     </p>

      <!-- 統計 -->
      <div class="stats-summary">
        <div class="stat-item">
          <div class="stat-label">登録チーム数</div>
          <div class="stat-value">__TEAM_COUNT__</div>
        </div>
        <div class="stat-item">
          <div class="stat-label">最高リーグ</div>
          <div class="stat-value">__TOP_LEAGUE__</div>
        </div>
      </div>
__FEATURED_ARTICLES__
__STRONG_SCHOOLS__
__TOURNAMENT_RESULTS__
__TOURNAMENT_HTML__
      <!-- メイン CTA -->
      <div class="lp-cta">
        <a href="/" class="lp-cta__btn">
          <i class="fas fa-bolt"></i> 全国版・インタラクティブビュー (検索/お気に入り/詳細表示)
        </a>
      </div>

      <!-- チーム一覧 -->
      <h2 class="section-title-lp">__PREF_NAME__ 所属チーム順位表</h2>
      <div id="teamsTableLP" style="overflow-x:auto;-webkit-overflow-scrolling:touch;">
        <table class="data-table">
          <thead>
            <tr>
              <th>県内順位</th>
              <th>チーム名</th>
              <th>リーグ</th>
              <th>順位</th>
              <th>勝点</th>
              <th>試合</th>
              <th>勝</th>
              <th>分</th>
              <th>負</th>
              <th>得点</th>
              <th>失点</th>
              <th>得失差</th>
            </tr>
          </thead>
          <tbody>
__TEAM_ROWS__
          </tbody>
        </table>
      </div>
__RANKING_METHOD__
__AD_SLOT_1__
__PREF_RECENT_RESULTS__
__PREF_CROSS_TABLE__
__PREF_SCORER_RANKING__
__LOWER_DIVISIONS__
__PREFECTURE_INTRO__

      <!-- 説明文 (SEO 用) -->
<section class="lp-section">
  <h2>__PREF_NAME__ U-18 高校サッカーについて</h2>
  <p>
    __PREF_NAME__からは現在<strong>高校サッカー部 __HS_COUNT__校</strong>と
    <strong>クラブユース __CY_COUNT__チーム</strong>（合計 __TEAM_COUNT__ チーム）が
    U-18 年代の各種リーグに参加しています。
    所属する最高位リーグは<strong>__TOP_LEAGUE__</strong>です。
    __NOTABLE_SENTENCE__
    最新の順位・試合結果は毎日自動更新中。
  </p>
  <p>
    高円宮杯 JFA U-18 サッカーリーグは、日本サッカー協会主催の U-18（高校生年代）向けリーグ戦で、
    全国の頂点に立つ<strong>プレミアリーグ</strong>（EAST・WEST 各12チーム）、その下の
    <strong>プリンスリーグ</strong>（全国9地域）、そして各都道府県の<strong>県リーグ</strong>（1部・2部など）という
    ピラミッド型の階層構造になっています。各カテゴリの間には昇格・降格があり、
    県リーグで結果を残したチームが地域のプリンスリーグへ、プリンスリーグの上位がプレミアリーグへと
    駆け上がっていく仕組みです。
  </p>
  <p>
    ただし公式サイトでは、これらのリーグの順位が<strong>カテゴリごとに別々の表でしか確認できません</strong>。
    そのため「__PREF_NAME__のチームは、いま全国のピラミッドのどのあたりにいるのか」を知るには、
    複数のページを見比べる必要がありました。このページでは、リーグの格と各リーグ内の順位を加味して
    __PREF_NAME__のチームを1つの表にまとめ、カテゴリを越えた<strong>県内総合順位</strong>として
    一覧できるようにしています。上の順位表で気になったチームがあれば、チーム名から詳細ページへ進むと、
    創部の歴史・主なOB・近年の全国大会成績まで確認できます。
  </p>
</section>

      <!-- ★ FAQ セクション (Phase 9-A ステップ2 で追加) -->
__AD_SLOT_2__
      <section class="lp-section lp-faq">
        <h2><i class="fas fa-question-circle"></i> よくある質問</h2>
__FAQ_HTML__
      </section>
__MEDICAL_COLUMNS__
      <!-- ★ Phase 9-C: 所属リーグ詳細ページへのリンク -->
      <section class="lp-section">
        <h2><i class="fas fa-trophy"></i> __PREF_NAME__のチームが所属するリーグ詳細</h2>
        <p class="lp-section-desc">
          __PREF_NAME__のチームが所属するプレミア・プリンスリーグの専用ページです。
          リーグ全体の順位や他県の所属チーム、リーグの仕組みを詳しく確認できます。
        </p>
        <div class="lp-related-leagues">
__LEAGUE_LINKS_HTML__
        </div>
      </section>

      <!-- ★ Phase 9-A ステップ3: 全国強豪校 TOP 10 -->
      <section class="lp-section lp-top10">
        <h2><i class="fas fa-trophy"></i> 全国強豪校 TOP 10</h2>
        <p class="lp-section-desc">
          全国47都道府県のチームを、所属リーグ階層と順位を加味してランキングしました。
          各チームをクリックすると所属する都道府県の順位表ページに移動できます。
        </p>
        <ol class="lp-top10-list">
__TOP10_HTML__
        </ol>
      </section>

      <!-- ★ Phase 9-A ステップ3: プレミアリーグ所属都道府県 -->
      <section class="lp-section">
        <h2><i class="fas fa-star"></i> プレミアリーグ所属の都道府県</h2>
        <p class="lp-section-desc">
          高円宮杯JFA U-18 サッカープレミアリーグ（全国2地域・各12チーム）に
          所属するチームがある都道府県の一覧です。
        </p>
        <div class="lp-league-prefs">
__PREMIER_PREFS_HTML__
        </div>
      </section>

      <!-- ★ Phase 9-A ステップ3: プリンスリーグ所属都道府県 -->
      <section class="lp-section">
        <h2><i class="fas fa-medal"></i> プリンスリーグ所属の都道府県</h2>
        <p class="lp-section-desc">
          高円宮杯JFA U-18 サッカープリンスリーグ（9地域）に所属するチームがある都道府県の一覧です。
        </p>
        <div class="lp-league-prefs">
__PRINCE_PREFS_HTML__
        </div>
      </section>

      <!-- 近隣の都道府県 -->
      <section class="lp-section">
        <h2><i class="fas fa-map-marker-alt"></i> 近隣の都道府県</h2>
        <div class="lp-neighbor-grid">
__NEIGHBOR_LINKS__
        </div>
      </section>

      <!-- ★ Phase 9-A ステップ3: 全47都道府県(地方別) -->
      <section class="lp-section lp-allprefs">
        <h2><i class="fas fa-globe"></i> 全47都道府県の順位表を見る</h2>
        <p class="lp-section-desc">
          地方ブロック別に全国の順位表ページへリンクしています。
          気になる都道府県をクリックして高校サッカーの最新情報をチェックしてください。
        </p>
__ALL_PREFS_HTML__
      </section>

      <!-- 関連リンク -->
      <section class="lp-section">
        <h2>関連リンク</h2>
        <ul class="lp-related-links">
          <li><a href="/">全国の高校サッカー順位表トップ</a></li>
          <li><a href="/#search">チーム名で検索</a></li>
          <li><a href="/about.html">運営者情報</a></li>
          <li><a href="/contact.html">お問い合わせ</a></li>
        </ul>
      </section>
    </div>
  </main>

  <footer class="footer">
    <div class="container">
      <p>&copy; 2025-2026 高校サッカー順位確認システム</p>
      <nav class="footer-nav" style="margin-top:12px;">
        <a href="/about.html">運営者情報</a> ・
        <a href="/privacy.html">プライバシーポリシー</a> ・
        <a href="/contact.html">お問い合わせ</a> ・
        <a href="/en/" lang="en">English</a>
      </nav>
      <p class="footer-note" style="margin-top:12px;">
        <i class="fas fa-info-circle"></i>
        データ出典：JFA（日本サッカー協会）、各都道府県サッカー協会、各高校・クラブ公式情報。最新情報は各公式サイトをご確認ください。
      </p>
    </div>
  </footer>
  <script src="/js/main.js" defer></script>
</body>
</html>
"""

def render_past_seasons(rel_dir: str) -> str:
    """[2026-11-13] 年別アーカイブ：{rel_dir}/{4桁の年}/index.html がある年だけ「過去のシーズン」を出す。
    保存ページが1つも無いうちは空文字＝ページは1バイトも変わらない（build_season_archive.py が作る）。"""
    years = sorted((p.parent.name for p in (BASE_DIR / rel_dir).glob("[0-9][0-9][0-9][0-9]/index.html")),
                   reverse=True)
    if not years:
        return ""
    links = "・".join(f'<a href="/{rel_dir}/{y}/">{y}年</a>' for y in years)
    return f'      <p class="past-seasons">過去のシーズン：{links}</p>\n'


def build_ai_summary(pref_name, teams):
    """H1直下のAI引用向け一文要約。毎日の順位データから自動生成。"""
    sorted_t = sort_teams(teams)
    if not sorted_t:
        return ""

    d = date.today()
    date_str = f"{d.year}年{d.month}月{d.day}日"

    medals = ["1位", "2位", "3位"]
    parts = []
    for i, t in enumerate(sorted_t[:3]):
        name = html_escape(t.get("name", ""))
        league = html_escape(t.get("league", ""))
        parts.append(f"{medals[i]}「{name}」（{league}）")
    top_sentence = (
        f"【{date_str}時点】{html_escape(pref_name)}のU-18高校サッカー 県内総合順位は、"
        + "、".join(parts)
        + "。"
    )

    # 県1部リーグ単体の首位（総合トップが県1部勢でない場合のみ併記＝重複回避）
    second = ""
    if league_category(sorted_t[0].get("league")) != "prefecture":
        pref_teams = [t for t in teams if league_category(t.get("league")) == "prefecture"]
        if pref_teams:
            def _rk(t):
                r = t.get("leagueRank")
                if r is None:
                    r = t.get("rank")
                return r if r is not None else 99
            leader = min(pref_teams, key=_rk)
            lname = html_escape(leader.get("name", ""))
            lpts = leader.get("points", 0) or 0
            second = f"{html_escape(pref_name)}1部リーグの首位は「{lname}」（勝点{lpts}）。"

    style = (
        "margin:0 0 18px;padding:12px 16px;background:var(--bg-light,#f1f5fb);"
        "border-left:4px solid var(--primary-color,#1e40af);border-radius:0 8px 8px 0;"
        "font-size:0.95rem;line-height:1.8;"
    )
    return f'      <p class="lp-lead-summary" style="{style}">{top_sentence}{second}順位は毎日自動更新。</p>\n'


# === 下位ディビジョンの表示方針（大規模県）===
# 大阪のように2部以下が多数のグループに細分化（2部A〜C・3部A〜F・4部）する県は、
# 1部の順位表のみ掲載し、2部以下はタイトルで検索を拾いつつ公式リンクへ誘導する。
# 下位ディビジョン対応県
#  - osaka: 1部のみ表示、2部〜4部は公式リンク誘導（2部がA〜Cに分割のため）
#  - tokyo: 1部(T1)＋2部(T2)を順位表で表示、3部(T3)・4部(T4)は公式リンク誘導
PREF_DIVISION_EXPANDED = {"osaka", "tokyo"}

# タイトルに使う「掲載ディビジョン」表記
PREF_DIVISION_TITLE_LABEL = {
    "osaka": "1部〜4部",
    "tokyo": "1部・2部",
}

# 下位ディビジョンの公式リンク誘導セクション（県ごとに見出し・説明・リンクを設定）
PREF_LOWER_DIVISION_SECTION = {
    "osaka": {
        "heading": "3部・4部の順位・結果",
        "desc": ("本ページでは1部の順位表と2部（A〜C）の順位・戦績表を掲載しています。"
                 "3部（A〜F）・4部はさらに多数のグループに分かれるため、"
                 "各グループの最新順位・結果は公式ページでご確認ください。"),
        "links": [
            ("大阪府サッカー協会 第2種（2部〜4部の最新結果）", "https://osaka-fa.or.jp/2shu/game_information/高円宮杯jfa-u-18サッカーリーグ-2021-osaka-2-2-2-2-2/"),
            ("Green Card：大阪 1部・2部 組合せ・結果", "https://www.juniorsoccer-news.com/post-1900098"),
            ("Green Card：大阪 3部・4部 組合せ・結果", "https://www.juniorsoccer-news.com/post-1900099"),
        ],
    },
    "tokyo": {
        "heading": "3部・4部（T3・T4）の順位・結果",
        "desc": ("本ページでは1部（T1）と2部（T2）の順位表を掲載しています。"
                 "3部（T3）・4部（T4）はそれぞれA・Bブロックなどに分かれるため、"
                 "各ブロックの最新順位・結果は公式ページでご確認ください。"),
        "links": [
            ("東京都U-18リーグ 公式（全カテゴリの順位・日程）", "https://www.tleague-u18.com/"),
            ("公式 順位表：東京 T3リーグ", "https://www.tleague-u18.com/rank.php?dy=2026&dt=3"),
            ("公式 順位表：東京 T4リーグ", "https://www.tleague-u18.com/rank.php?dy=2026&dt=4"),
        ],
    },
}


def render_division2_table(pref):
    """県リーグ2部(T2)の独立した順位表（division2 を持つ県のみ）。"""
    div2 = pref.get("division2") or []
    if not div2:
        return ""
    label = pref.get("division2_label", "2部")
    rows = []
    for i, t in enumerate(div2, 1):
        rank = t.get("divRank") or i
        rank_class = f"rank-{rank}" if isinstance(rank, int) and rank <= 3 else "rank-other"
        points = t.get("points", 0) or 0
        played = t.get("played", 0) or 0
        won = t.get("won", 0) or 0
        drawn = t.get("drawn", 0) or 0
        lost = t.get("lost", 0) or 0
        gf = t.get("goalsFor", 0) or 0
        ga = t.get("goalsAgainst", 0) or 0
        gd = t.get("goalDiff")
        if gd is None:
            gd = gf - ga
        diff_str = f"+{gd}" if gd > 0 else str(gd)
        diff_color = "#28a745" if gd > 0 else ("#dc3545" if gd < 0 else "#666")
        rows.append(f"""        <tr>
          <td><span class="rank-badge {rank_class}">{rank}</span></td>
          <td><strong>{render_team_name_with_link(t.get('name', '—'))}</strong></td>
          <td><strong>{points}</strong></td>
          <td>{played}</td>
          <td>{won}</td>
          <td>{drawn}</td>
          <td>{lost}</td>
          <td>{gf}</td>
          <td>{ga}</td>
          <td style="color:{diff_color}">{diff_str}</td>
        </tr>""")
    rows_html = "\n".join(rows)
    return (
        '      <section class="lp-section">\n'
        f'        <h2 class="section-title-lp">{html_escape(label)} 順位表</h2>\n'
        '        <p class="lp-section-desc">2部（T2）はプレミア・プリンス所属の有力校と入れ替わることもある実力上位リーグです。最新の順位を毎日自動更新しています。</p>\n'
        '        <div style="overflow-x:auto;-webkit-overflow-scrolling:touch;">\n'
        '          <table class="data-table">\n'
        '            <thead>\n'
        '              <tr>\n'
        '                <th>順位</th><th>チーム名</th><th>勝点</th><th>試合</th>'
        '<th>勝</th><th>分</th><th>負</th><th>得点</th><th>失点</th><th>得失差</th>\n'
        '              </tr>\n'
        '            </thead>\n'
        '            <tbody>\n'
        f'{rows_html}\n'
        '            </tbody>\n'
        '          </table>\n'
        '        </div>\n'
        '      </section>'
    )


def render_osaka_division2_cross_tables(pref_id):
    """大阪のみ：2部A〜Cの戦績表（自動更新・検算つき）を表示（2026-07-02新設）。
    データJSONは data/league_matches/pref-osaka-2a/2b/2c.json。
    自動更新は update_pref_cross_tables.py の EXTRA_LEAGUES が担当。
    JSONが無い/空のグループは自動で非表示（安全側）。"""
    if pref_id != "osaka":
        return ""
    blocks = []
    for key, label in (("2a", "2部A"), ("2b", "2部B"), ("2c", "2部C")):
        h = render_cross_table_html(
            f"pref-osaka-{key}",
            heading=f"大阪 {label} 順位・戦績表（星取り表）",
            form_heading=f"{label} 各チームの戦績",
        )
        if h:
            blocks.append(f'        <div id="osaka-{key}">\n{h}\n        </div>')
    if not blocks:
        return ""
    return (
        '      <section class="lp-section">\n'
        '        <h2 class="section-title-lp">大阪 2部リーグ（A〜C）の順位・結果</h2>\n'
        '        <p class="lp-section-desc">高円宮杯 JFA U-18 サッカーリーグ 2026 OSAKA 2部は'
        'A〜Cの3グループ制です。各グループの順位・戦績表（星取り表）を自動更新で掲載しています。'
        '個別試合から再計算した順位が出典の掲載順位と一致した場合のみ反映する検算方式です。</p>\n'
        + "\n".join(blocks) + "\n      </section>"
    )


def render_lower_divisions_html(pref_id):
    """下位ディビジョンの公式リンク誘導セクション（対象県のみ）。"""
    conf = PREF_LOWER_DIVISION_SECTION.get(pref_id)
    if not conf or not conf.get("links"):
        return ""
    li = "\n".join(
        f'          <li><a href="{u}" target="_blank" rel="noopener">{html_escape(l)}</a></li>'
        for l, u in conf["links"]
    )
    return (
        '      <section class="lp-section">\n'
        f'        <h2 class="section-title-lp">{html_escape(conf["heading"])}</h2>\n'
        f'        <p class="lp-section-desc">{html_escape(conf["desc"])}</p>\n'
        '        <ul class="lp-related-links">\n' + li + '\n        </ul>\n'
        '      </section>'
    )

def generate_page(pref, all_prefs):
    pref_id = pref["id"]
    pref_name = pref["name"]
    teams = pref["teams"]
    lower_divisions_html = (
        render_division2_table(pref) + "\n"
        + render_osaka_division2_cross_tables(pref_id) + "\n"
        + render_lower_divisions_html(pref_id)
    )
    team_count = len(teams)
    hs_count, cy_count = count_team_types(teams)
    top_league = get_top_league(teams)
    canonical = f"{DOMAIN}/prefectures/{pref_id}/"
    sorted_teams = sort_teams(teams)
    if sorted_teams:
        team_rows = "\n".join(
            render_team_row(t, i + 1) for i, t in enumerate(sorted_teams)
        )
    else:
        team_rows = (
            '        <tr><td colspan="12" '
            'style="text-align:center;padding:30px;color:#888;">'
            f'{html_escape(pref_name)}のデータはまだ登録されていません</td></tr>'
        )
    region = pref.get("region") or ""
    neighbors = [p for p in all_prefs if p.get("region") == region and p["id"] != pref_id]
    if neighbors:
        neighbor_links = "\n".join(
            f'          <a href="/prefectures/{n["id"]}/" class="lp-neighbor-link">{html_escape(n["name"])}</a>'
            for n in neighbors
        )
    else:
        # 北海道のように単独で1地域ブロックを構成する県は「近隣」が存在しない。
        # 「情報を準備中」と出すと未完成のページに見えるため、案内文に置き換える。
        neighbor_links = (
            '          <p style="margin:0;">この都道府県は単独で1つの地域ブロックを'
            '構成しているため、同一ブロック内の他県はありません。'
            '他のエリアの順位は<a href="/">全国47都道府県の一覧</a>、'
            '広域リーグの順位は<a href="/leagues/">リーグ一覧</a>からご覧いただけます。</p>'
        )

   # ★ 強豪校名をタイトル・description に組み込む（GSC実データに基づく全県SEO最適化版）
    notable_teams = get_notable_teams_for_title(teams)
    year_label = date.today().year

    # === 地域 → プリンスリーグ名 のマッピング ===
    REGION_TO_PRINCE_LEAGUE = {
        "北海道":  "プリンスリーグ北海道",
        "東北":    "プリンスリーグ東北",
        "関東":    "プリンスリーグ関東",
        "北信越":  "プリンスリーグ北信越",
        "東海":    "プリンスリーグ東海",
        "関西":    "プリンスリーグ関西",
        "中国":    "プリンスリーグ中国",
        "四国":    "プリンスリーグ四国",
        "九州":    "プリンスリーグ九州",
    }
    prince_league = REGION_TO_PRINCE_LEAGUE.get(region, "プリンスリーグ")

    # タイトル用は強豪校2チーム + ほかN校（網羅感アピール）
    if notable_teams and len(notable_teams) >= 2:
        notable_short = f"{notable_teams[0]}・{notable_teams[1]}ほか{team_count}校"
    elif notable_teams:
        notable_short = f"{notable_teams[0]}ほか{team_count}校"
    else:
        notable_short = f"全{team_count}校"
    # description用は全強豪校（・で連結）
    notable_full = "・".join(notable_teams) if notable_teams else ""

    if notable_teams:
        # notable_short は「○○・○○ほか12校」形式（get_notable_teams_for_title内で生成済）
        # → タイトルでは「ほか○校」を追加しない（重複防止）
        title = (
            f"{pref_name}高校サッカー 1部リーグ 順位【{year_label}最新】"
            f"｜{notable_short}（U-18）"
        )
        description = (
            f"{pref_name}高校サッカー 1部リーグ（U-18年代）の最新順位を毎日自動更新中。"
            f"{notable_full}など{team_count}校の試合結果・得失点差・"
            f"高円宮杯JFA U-18プレミアリーグ／{prince_league}との連動状況をワンクリックで確認。"
        )
    else:
        title = (
            f"{pref_name}高校サッカー 1部リーグ 順位【{year_label}最新】"
            f"｜全{team_count}校（U-18）プレミア・プリンス対応"
        )
        description = (
            f"{pref_name}高校サッカー 1部リーグ（U-18年代）{team_count}校の最新順位を毎日自動更新中。"
            f"試合結果・得失点差・高円宮杯JFA U-18プレミアリーグ／"
            f"{prince_league}との連動状況をワンクリックで確認。"
        )

    if pref_id in PREF_DIVISION_EXPANDED:
        div_label = PREF_DIVISION_TITLE_LABEL.get(pref_id, "1部〜4部")
        title = (
            f"{pref_name}高校サッカーリーグ 順位表【{year_label}最新】"
            f"｜{div_label} {notable_short}（U-18）"
        )
        if pref_id == "tokyo":
            description = (
                f"{pref_name}高校サッカーリーグ（U-18年代）の最新順位。1部（T1）・2部（T2）の"
                f"順位表を毎日自動更新、3部（T3）・4部（T4）の結果は公式リンクから確認できます。"
                f"{notable_full}など。"
            )
        else:
            description = (
                f"{pref_name}高校サッカーリーグ（U-18年代）の最新順位。1部の順位表と"
                f"2部（A〜C）の順位・戦績表を自動更新で掲載、3部（A〜F）・4部の結果は"
                f"公式リンクから確認できます。{notable_full}など。"
            )

    # ------------------------------------------------------------
    # 県別 title/meta チューニング（GSC実クエリ対応・2026-07-02 パイロット：大分・富山）
    # 大分: 県リーグの通称「OFAリーグ」がクエリに頻出（例:「大分県OFAリーグu18」）
    #       だが title/description に無かった → 追加
    # 富山: 最大クエリが「富山県 高校サッカーリーグ2026 結果」(192表示/月)、
    #       県1部の通称「T1」も頻出 → 「結果」「T1」を追加
    # 効果測定は週次レポート（2県のCTR・掲載順位）。横展開は結果を見てから。
    # ------------------------------------------------------------
    if pref_id == "oita":
        title = title.replace("1部リーグ 順位", "OFAリーグ1部 順位・結果")
        description = description.replace(
            "1部リーグ（U-18年代）", "1部リーグ（OFAリーグ・U-18年代）"
        )
    elif pref_id == "toyama":
        title = title.replace("1部リーグ 順位", "1部リーグ（T1） 順位・結果")
        description = description.replace(
            "1部リーグ（U-18年代）", "1部リーグ（T1・U-18年代）"
        )
    # 香川: 最大クエリ「香川県高校サッカーリーグ」(1,026表示/3か月・平均5.46位)がCTR0.68%。
    #       titleは「香川県高校サッカー 1部リーグ」で語順が割れていた → 検索語どおりに。
    #       「強豪・強い高校」系(計300表示・CTR1.33%)向けに description へ「強豪校」を追加。
    #       （2026-09-11 1県テスト。効果測定は4週間後の週次レポートで当該クエリのCTRを見る）
    elif pref_id == "kagawa":
        title = title.replace(
            f"{pref_name}高校サッカー 1部リーグ 順位", f"{pref_name}高校サッカーリーグ1部 順位・結果"
        )
        if notable_full:
            description = (
                f"{pref_name}高校サッカーリーグ1部（U-18年代）の最新順位を毎日自動更新中。"
                f"{notable_full}など強豪校を含む{team_count}校の試合結果・戦績表に加え、"
                f"選手権・インターハイの直近5年の代表校もまとめて確認できます。"
            )

    keywords = (
        f"{pref_name},高校サッカー,クラブユース,U-18,U18,高円宮杯,プレミアリーグ,プリンスリーグ,"
        f"{pref_name}リーグ1部,{pref_name}リーグ,順位,成績,日程,結果"
    )
    if pref_id == "oita":
        keywords += ",OFAリーグ,OFAリーグ1部"
    elif pref_id == "toyama":
        keywords += ",T1,富山T1リーグ"
    elif pref_id == "kagawa":
        keywords += ",香川県高校サッカーリーグ,強豪校"
    # 構造化データ
    breadcrumb = json.dumps(
        render_breadcrumb_schema(pref_name, pref_id),
        ensure_ascii=False, indent=2
    )
    teams_schema = json.dumps(
        {"@context": "https://schema.org", "@graph": render_team_schema(teams, pref_name, pref_id)},
        ensure_ascii=False, indent=2
    )
    itemlist = render_itemlist_schema(teams, pref_name, pref_id)
    if itemlist:
        itemlist_json = json.dumps(itemlist, ensure_ascii=False, indent=2)
    else:
        # データなし都道府県は空の ItemList を出さない
        itemlist_json = json.dumps({"@context": "https://schema.org", "@type": "ItemList", "name": f"{pref_name} 順位表 (準備中)", "itemListElement": []}, ensure_ascii=False, indent=2)
    # FAQ
    faqs = build_faqs(pref_name, teams, pref_id)
    faq_schema = json.dumps(render_faq_schema(faqs), ensure_ascii=False, indent=2)
    faq_html = render_faq_html(faqs)
    # ★ Phase 9-A ステップ3: 内部リンクセクション
    top10 = get_global_top_teams(all_prefs, limit=10)
    top10_html = render_top10_html(top10, pref_id)
    premier_prefs = get_prefectures_with_league(all_prefs, "premier")
    prince_prefs = get_prefectures_with_league(all_prefs, "prince")
    premier_prefs_html = render_league_prefs_html(premier_prefs, pref_id, "プレミアリーグ")
    prince_prefs_html = render_league_prefs_html(prince_prefs, pref_id, "プリンスリーグ")
    grouped_prefs = group_prefectures_by_region(all_prefs)
    all_prefs_html = render_all_prefs_html(grouped_prefs, pref_id)

    # 注目チーム文（チームが見つからない県では空文字に）
    notable_sentence = (
        f"注目チームは<strong>{html_escape(notable_full)}</strong>など。"
        if notable_full
        else ""
    )
    
    # Phase 9-C: 所属リーグへのリンク
    league_links_html = render_league_links_html(teams)
    return (
        PAGE_TEMPLATE
        .replace("__GA_ID__", GA_ID)
        .replace("__ADSENSE__", ADSENSE_CLIENT)
        .replace("__TITLE__", html_escape(title))
        .replace("__DESCRIPTION__", html_escape(description))
        .replace("__KEYWORDS__", html_escape(keywords))
        .replace("__CANONICAL__", canonical)
        .replace("__SCHEMA_BREADCRUMB__", breadcrumb)
        .replace("__SCHEMA_TEAMS__", teams_schema)
        .replace("__SCHEMA_ITEMLIST__", itemlist_json)
        .replace("__SCHEMA_FAQ__", faq_schema)
        .replace("__PREF_NAME__", html_escape(pref_name))
        .replace("__FEATURED_ARTICLES__", render_featured_articles(pref_id))
        .replace("__MEDICAL_COLUMNS__", render_medical_columns(pref_id, pref_name))
        .replace("__STRONG_SCHOOLS__\n", (lambda h: h + "\n" if h else "")(render_strong_schools(pref_id, pref_name, teams)))
        .replace("__TOURNAMENT_RESULTS__", render_tournament_results(pref_id))
        .replace("__TOURNAMENT_HTML__", render_tournament_html(pref_id, teams, pref.get("division2"), pref_name))
        .replace("__TEAM_COUNT__", str(team_count))
        .replace("__HS_COUNT__", str(hs_count))
        .replace("__CY_COUNT__", str(cy_count))
        .replace("__TOP_LEAGUE__", html_escape(top_league))
        .replace("__NOTABLE_SENTENCE__", notable_sentence)
        .replace("__AI_SUMMARY__", build_ai_summary(pref_name, teams) + render_past_seasons(f"prefectures/{pref_id}"))
        .replace("__TEAM_ROWS__", team_rows)
        .replace("__RANKING_METHOD__", render_ranking_method_html(pref_name))
        .replace("__PREF_RECENT_RESULTS__", render_pref_recent_results(pref_id, pref_name))
        .replace("__PREF_CROSS_TABLE__", render_cross_table_html(f"pref-{pref_id}-1"))
        # [2026-09-28] 県ページもリーグページと同じ「3得点以上のうち上位20名」。注記は表示側で先頭に足す
        #   （県のJSONの note は出典の説明だけで、書き手もバラバラなのでJSON側では直さない）
        .replace("__PREF_SCORER_RANKING__", render_scorer_ranking_html(
            f"pref-{pref_id}-1", limit=20, min_goals=3, rule_note=SCORER_RULE_NOTE))
        .replace("__LOWER_DIVISIONS__", lower_divisions_html)
        .replace("__PREFECTURE_INTRO__", render_prefecture_intro_html(pref_id, pref_name))
        .replace("__NEIGHBOR_LINKS__", neighbor_links)
        .replace("__FAQ_HTML__", faq_html)
        .replace("__TOP10_HTML__", top10_html)
        .replace("__PREMIER_PREFS_HTML__", premier_prefs_html)
        .replace("__PRINCE_PREFS_HTML__", prince_prefs_html)
        .replace("__ALL_PREFS_HTML__", all_prefs_html)
        .replace("__LEAGUE_LINKS_HTML__", league_links_html)
        .replace("__AD_SLOT_1__", render_ad_block(indent="      "))
        .replace("__AD_SLOT_2__", render_ad_block(indent="      "))
    )

def update_sitemap(all_prefs):
    today = date.today().isoformat()
    parts = ['<?xml version="1.0" encoding="UTF-8"?>',
             '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">',
             '  <url>',
             f'    <loc>{DOMAIN}/</loc>',
             f'    <lastmod>{today}</lastmod>',
             '    <changefreq>daily</changefreq>',
             '    <priority>1.0</priority>',
             '  </url>']
    for p in all_prefs:
        parts.extend([
            '  <url>',
            f'    <loc>{DOMAIN}/prefectures/{p["id"]}/</loc>',
            f'    <lastmod>{today}</lastmod>',
            '    <changefreq>daily</changefreq>',
            '    <priority>0.8</priority>',
            '  </url>',
        ])
    # 静的ページも登録
    for static_url in ("/about.html", "/privacy.html", "/contact.html"):
        parts.extend([
            '  <url>',
            f'    <loc>{DOMAIN}{static_url}</loc>',
            f'    <lastmod>{today}</lastmod>',
            '    <changefreq>monthly</changefreq>',
            '    <priority>0.4</priority>',
            '  </url>',
        ])
    parts.append('</urlset>')
    SITEMAP_FILE.write_text("\n".join(parts) + "\n", encoding="utf-8")
    print(f"sitemap.xml 更新: {len(all_prefs) + 1 + 3} URL を登録")

def build_home_summary_html(all_prefs):
    """トップページ「今日のハイライト」HTMLを順位データから生成"""
    d = date.today()
    date_str = f"{d.year}年{d.month}月{d.day}日"

    def _league_rank(t):
        r = t.get("leagueRank")
        if r is None:
            r = t.get("rank")
        return r if r is not None else 99

    def _premier_leader(keyword):
        cand = []
        for pref in all_prefs:
            for t in pref.get("teams", []):
                lg = t.get("league") or ""
                if league_category(lg) == "premier" and keyword in lg:
                    cand.append((t, pref["name"]))
        if not cand:
            return ""
        t, pref_name = min(cand, key=lambda x: _league_rank(x[0]))
        name = html_escape(t.get("name", ""))
        pts = t.get("points", 0) or 0
        return f"{name}（{html_escape(pref_name)}・勝点{pts}）"

    lines = []
    east = _premier_leader("EAST")
    west = _premier_leader("WEST")
    if east:
        lines.append(f"プレミアリーグEAST 首位：<strong>{east}</strong>")
    if west:
        lines.append(f"プレミアリーグWEST 首位：<strong>{west}</strong>")

    top3 = get_global_top_teams(all_prefs, limit=3)
    if top3:
        ranked = "、".join(
            f"{i + 1}位 {html_escape(t.get('name', ''))}（{html_escape(t.get('_pref_name', ''))}）"
            for i, t in enumerate(top3)
        )
        lines.append(f"全国強豪ランキング：{ranked}")

    items = "".join(f"<li>{s}</li>" for s in lines)
    return (
        # 2026-10-22「箱を減らす」：色付きの箱をやめ、見出しの下線だけでほかの節とそろえる
        '<section class="home-summary" style="margin:34px 0 16px;">\n'
        f'  <h2 style="font-size:1.3rem;margin:0 0 12px;padding-bottom:8px;color:var(--primary-color,#1e3a8a);'
        f'border-bottom:3px solid var(--pitch-green,#2e8b57);">今日のハイライト（{date_str}時点）</h2>\n'
        f'  <ul style="margin:0 0 10px;padding-left:1.2em;line-height:1.9;">{items}</ul>\n'
        '  <p style="margin:0;font-size:0.92rem;line-height:1.8;">本サイトは、高円宮杯 JFA U-18サッカーリーグ'
        "（プレミアリーグ・プリンスリーグ・47都道府県リーグ）の順位表を毎日自動更新でお届けする無料の総合情報サイトです。"
        "インターハイ・選手権などの大会結果、全国600チーム以上のデータ、チーム詳細ページに加え、"
        "救急科専門医による医学コラム（熱中症・貧血・睡眠など）も掲載しています。</p>\n"
        "</section>"
    )


def update_home_summary(all_prefs):
    """index.html のマーカー間を最新ハイライトに書き換える"""
    index_file = BASE_DIR / "index.html"
    if not index_file.exists():
        print("[WARN] index.html が見つからないためハイライト更新をスキップ")
        return
    html = index_file.read_text(encoding="utf-8")
    start_mark = "<!-- HOME_SUMMARY_START -->"
    end_mark = "<!-- HOME_SUMMARY_END -->"
    s = html.find(start_mark)
    e = html.find(end_mark)
    if s == -1 or e == -1 or e < s:
        print("[WARN] index.html にマーカーが無いためハイライト更新をスキップ")
        return
    new_html = (
        html[: s + len(start_mark)]
        + "\n"
        + build_home_summary_html(all_prefs)
        + "\n"
        + html[e:]
    )
    index_file.write_text(new_html, encoding="utf-8")
    print("トップページ「今日のハイライト」を更新しました")

def update_home_update_banner(meta):
    """index.html の最終更新バナー（UPDATE_BANNER マーカー間）を静的に書き換える。

    以前はJSが表示するまで「データ読み込み中...」がHTMLに残っており、
    JSを実行しないクローラー（AdSense審査・検索エンジン）には未完成に見えた。
    毎朝この関数が teams.json の _meta（lastUpdated / updatedCount）を
    直接HTMLへ書き込むことで、JS無しでも実際の更新日時が見える。
    JSは読み込み後に同内容で上書きするだけ（見た目は変わらない）。
    """
    index_file = BASE_DIR / "index.html"
    if not index_file.exists():
        print("[WARN] index.html が見つからないためバナー更新をスキップ")
        return
    html = index_file.read_text(encoding="utf-8")
    start_mark = "<!-- UPDATE_BANNER_START -->"
    end_mark = "<!-- UPDATE_BANNER_END -->"
    s = html.find(start_mark)
    e = html.find(end_mark)
    if s == -1 or e == -1 or e < s:
        print("[WARN] index.html にUPDATE_BANNERマーカーが無いためバナー更新をスキップ")
        return
    meta = meta or {}
    last = str(meta.get("lastUpdated") or "").strip()
    count = meta.get("updatedCount")
    if last:
        label = f"最終自動更新: {last}"
        if count:
            label += f"（{count}チーム更新）"
    else:
        # メタ情報が無い場合でも「読み込み中」には戻さない
        label = f"順位表は毎朝自動更新（{date.today().strftime('%Y-%m-%d')}時点）"
    block = (
        "\n"
        '            <div id="updateBanner" class="update-banner">\n'
        '                <i class="fas fa-sync-alt"></i>\n'
        f'                <span id="updateBannerText">{label}</span>\n'
        "            </div>\n"
        "            "
    )
    new_html = html[: s + len(start_mark)] + block + html[e:]
    index_file.write_text(new_html, encoding="utf-8")
    print(f"トップページ最終更新バナーを更新しました（{label}）")

def main():
    if not TEAMS_FILE.exists():
        print(f"[ERROR] {TEAMS_FILE} が見つかりません。先にスクレイパーを実行してください。")
        return 1

    teams_data = json.loads(TEAMS_FILE.read_text(encoding="utf-8"))
    all_prefs = [
        {"id": pid, **p}
        for pid, p in teams_data.items()
        if isinstance(p, dict) and "teams" in p
    ]

    OUTPUT_ROOT.mkdir(parents=True, exist_ok=True)

    for pref in all_prefs:
        pref_dir = OUTPUT_ROOT / pref["id"]
        pref_dir.mkdir(parents=True, exist_ok=True)
        html = generate_page(pref, all_prefs)
        (pref_dir / "index.html").write_text(html, encoding="utf-8")

    update_sitemap(all_prefs)
    update_home_summary(all_prefs)
    update_home_update_banner(teams_data.get("_meta"))
    print(f"完了: {len(all_prefs)} 都道府県の SEO ランディングページを生成しました")
    print(f"   出力先: {OUTPUT_ROOT}/")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
