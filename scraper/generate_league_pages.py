#!/usr/bin/env python3
"""
高円宮杯 U-18 各リーグ専用ページを自動生成 (Phase 9-B)
機能:
    1. data/teams.json を読み込み、ユニークなリーグごとにページ生成
       → leagues/<slug>/index.html (例: /leagues/premier-east/index.html)
    2. リーグ一覧ハブページ生成
       → leagues/index.html
    3. sitemap.xml を完全版で更新（トップ + 47都道府県 + 静的 + 全リーグ）
    4. 各ページに OGP / 構造化データ / canonical / 内部リンクを完備
    5. data/league_history.yml から過去5年優勝校履歴を表示
使い方:
    cd <repo-root>
    python scraper/generate_league_pages.py
依存ライブラリ: 標準ライブラリ + PyYAML (pip install pyyaml)
注意:
    このスクリプトは generate_prefecture_pages.py の **後** に実行してください。
    sitemap.xml をこのスクリプトが最終的に書き換えます。
"""
import json
import re
import unicodedata
import yaml
from pathlib import Path
from datetime import date, datetime as _dt, timedelta as _td, timezone as _tz
from cross_table import render_cross_table_html
from recent_results import render_recent_results_html
from home_pickup import update_home_pickup
from scorer_table import render_scorer_ranking_html
from league_zones import resolve_zones, zone_row_attrs, render_zone_legend_html
from pref_order import league_category  # プレミア/プリンス/県リーグの分類（正本）
from ad_unit import render_ad_block
from league_contents import (
    TACTICAL_PREMIER_EAST, WATCHING_PREMIER_EAST,
    TACTICAL_PREMIER_WEST, WATCHING_PREMIER_WEST,
    TACTICAL_PRINCE_HOKKAIDO, WATCHING_PRINCE_HOKKAIDO,
    TACTICAL_PRINCE_TOHOKU, WATCHING_PRINCE_TOHOKU,
    TACTICAL_PRINCE_KANTO_1, WATCHING_PRINCE_KANTO_1,
    TACTICAL_PRINCE_KANTO_2, WATCHING_PRINCE_KANTO_2,
    TACTICAL_PRINCE_HOKUSHINETSU_1, WATCHING_PRINCE_HOKUSHINETSU_1,
    TACTICAL_PRINCE_HOKUSHINETSU_2, WATCHING_PRINCE_HOKUSHINETSU_2,
    TACTICAL_PRINCE_TOKAI, WATCHING_PRINCE_TOKAI,
    TACTICAL_PRINCE_KANSAI_1, WATCHING_PRINCE_KANSAI_1,
    TACTICAL_PRINCE_KANSAI_2, WATCHING_PRINCE_KANSAI_2,
    TACTICAL_PRINCE_CHUGOKU, WATCHING_PRINCE_CHUGOKU,
    TACTICAL_PRINCE_SHIKOKU, WATCHING_PRINCE_SHIKOKU,
    TACTICAL_PRINCE_KYUSHU_1, WATCHING_PRINCE_KYUSHU_1,
    TACTICAL_PRINCE_KYUSHU_2, WATCHING_PRINCE_KYUSHU_2,
)


class _JSTDate:
    """GitHubのサーバーは世界標準時のため、日本時間の「今日」を返す（jst.py と同じ理由）"""
    @staticmethod
    def today():
        return _dt.now(_tz(_td(hours=9))).date()

date = _JSTDate

# === リーグ履歴データの読み込み ===
LEAGUE_HISTORY_PATH = Path(__file__).parent.parent / "data" / "league_history.yml"

def load_league_history():
    """過去優勝校データを読み込み"""
    if not LEAGUE_HISTORY_PATH.exists():
        print(f"⚠️ {LEAGUE_HISTORY_PATH} が存在しません")
        return {}
    try:
        with open(LEAGUE_HISTORY_PATH, encoding="utf-8") as f:
            return yaml.safe_load(f) or {}
    except Exception as e:
        print(f"⚠️ league_history.yml 読み込みエラー: {e}")
        return {}

LEAGUE_HISTORY = load_league_history()

# === リーグ全史（歴代順位・名称/方式の変遷・プレミア昇格の歴史）の読み込み ===
LEAGUE_HISTORY_FULL_PATH = Path(__file__).parent.parent / "data" / "league_history_full.yml"


def load_league_history_full():
    """data/league_history_full.yml を読み、slug → 全史データ の辞書にして返す。

    1つのリーグ系統（例: 北信越）のデータを、1部・2部の両方のページから
    参照できるように slugs: を展開しておく。
    """
    if not LEAGUE_HISTORY_FULL_PATH.exists():
        return {}
    try:
        with open(LEAGUE_HISTORY_FULL_PATH, encoding="utf-8") as f:
            raw = yaml.safe_load(f) or {}
    except Exception as e:
        print(f"⚠️ league_history_full.yml 読み込みエラー: {e}")
        return {}

    by_slug = {}
    for family_id, data in raw.items():
        if not isinstance(data, dict):
            continue
        data = dict(data)
        data["_family_id"] = family_id
        for slug in data.get("slugs", []):
            by_slug[slug] = data
    return by_slug


LEAGUE_HISTORY_FULL = load_league_history_full()

# 全史テーブルのマーカー配色。
#
# 半透明の重ね塗りだと、ダークモードで全部くすんで見分けがつかなくなった（2026-08-26 Kei指摘）。
# → ライトとダークで**別々のベタ色**を定義し、さらにセル左端に色の縦バーを入れて、
#    色の濃さだけに頼らずに区別できるようにしてある。
# 近い意味の2つ（プレミア昇格／参入戦、2部降格／県リーグ降格）は
# **明るさではなく色相を変えて**取り違えを防ぐ（緑↔青緑、ローズ↔赤）。
#
# style.css と同じく「ライト／[data-theme=dark]／prefers-color-scheme」の3ブロックを必ず揃えること。
CHRONICLE_MARKS = ["premier", "playoff", "up", "down", "pref_down",
                   "zenkoku", "final", "stay", "stay_po"]

_CH_LIGHT = {
    "premier":   ("#86efac", "#15803d"),  # 緑
    "playoff":   ("#99f6e4", "#0f766e"),  # 青緑（緑と色相を変える）
    "up":        ("#fde047", "#a16207"),  # 黄
    "down":      ("#fbcfe8", "#db2777"),  # ピンク（赤と色相を変える）
    "pref_down": ("#f87171", "#991b1b"),  # 赤
    "zenkoku":   ("#93c5fd", "#1d4ed8"),  # 青
    "final":     ("#ddd6fe", "#7c3aed"),  # 紫（青と色相を変える）
    "stay":      ("#fb923c", "#c2410c"),  # 濃いオレンジ
    "stay_po":   ("#fed7aa", "#fb923c"),  # 薄いオレンジ
}
_CH_DARK = {
    "premier":   ("#15803d", "#4ade80"),
    "playoff":   ("#0f766e", "#5eead4"),
    "up":        ("#a16207", "#fde047"),
    "down":      ("#9d174d", "#f9a8d4"),
    "pref_down": ("#b91c1c", "#fca5a5"),
    "zenkoku":   ("#1d4ed8", "#93c5fd"),
    "final":     ("#5b21b6", "#c4b5fd"),
    "stay":      ("#c2410c", "#fdba74"),
    "stay_po":   ("#7c2d12", "#fb923c"),
}


def _chronicle_rules(palette, prefix=""):
    out = ""
    for mark in CHRONICLE_MARKS:
        bg, bar = palette[mark]
        out += (
            f"{prefix}.lp-chronicle .ch-{mark}"
            f"{{background:{bg};box-shadow:inset 4px 0 0 {bar};}}\n"
        )
    return out


CHRONICLE_STYLE_BLOCK = (
    "<style>\n"
    ".lp-chronicle .ch-cell{font-weight:600;}\n"
    ".lp-chronicle .ch-swatch{display:inline-block;width:18px;height:18px;"
    "border-radius:3px;vertical-align:middle;}\n"
    + _chronicle_rules(_CH_LIGHT)
    + _chronicle_rules(_CH_DARK, '[data-theme="dark"] ')
    + "@media (prefers-color-scheme: dark){\n"
    + _chronicle_rules(_CH_DARK, ':root:not([data-theme="light"]) ')
    + "}\n</style>"
)

# === プレミアファイナル歴代データの読み込み ===
PREMIER_FINAL_HISTORY_PATH = Path(__file__).parent.parent / "data" / "premier_final_history.yml"

def load_premier_final_history():
    """プレミアファイナル歴代データを読み込み"""
    if not PREMIER_FINAL_HISTORY_PATH.exists():
        print(f"⚠️ {PREMIER_FINAL_HISTORY_PATH} が存在しません")
        return {}
    try:
        with open(PREMIER_FINAL_HISTORY_PATH, encoding="utf-8") as f:
            return yaml.safe_load(f) or {}
    except Exception as e:
        print(f"⚠️ premier_final_history.yml 読み込みエラー: {e}")
        return {}

PREMIER_FINAL_HISTORY = load_premier_final_history()


# ============================================================
# 設定
# ============================================================
BASE_DIR = Path(__file__).parent.parent
TEAMS_FILE = BASE_DIR / "data" / "teams.json"
OUTPUT_ROOT = BASE_DIR / "leagues"
SITEMAP_FILE = BASE_DIR / "sitemap.xml"
DOMAIN = "https://u18-soccer.com"
GA_ID = "G-KTPR94SPYS"
ADSENSE_CLIENT = "ca-pub-6953440022497606"


# ============================================================
# リーグ → URL slug & メタ情報
# ============================================================
# キー: data 内のリーグ名（完全一致）
# 値: (URL slug, 表示名, カテゴリ, 説明)
# title をプレミアと同じ型（「プリンスリーグ関東2部 順位表【2026最新】｜…」＝検索語を先頭・空白なし）にするプリンスの slug。
# 2026-10-10 1リーグテスト・測定は公開4週間後（GSC「プリンスリーグ関東2部」の CTR・平均掲載順位）。効果が出たら slug を足して横展開。
PRINCE_COMPACT_TITLE_SLUGS = {"prince-kanto-2"}

LEAGUE_DEFS = {
    "プレミアリーグEAST": (
        "premier-east",
        "プレミアリーグ EAST",
        "premier",
        "高円宮杯 JFA U-18 サッカープレミアリーグ EAST。全国2地域に分かれる最上位リーグの東日本側で、東日本の強豪12チームが参加。",
        "2026年のプレミアリーグEASTには、鹿島アントラーズユース・流通経済大柏・FC東京U-18・青森山田など、東日本の12チームが参加しています。2025年は鹿島アントラーズユースがEASTで優勝し、プレミアファイナルも制しました。",
        TACTICAL_PREMIER_EAST,
        WATCHING_PREMIER_EAST,
    ),
    "プレミアリーグWEST": (
        "premier-west",
        "プレミアリーグ WEST",
        "premier",
        "高円宮杯 JFA U-18 サッカープレミアリーグ WEST。全国2地域に分かれる最上位リーグの西日本側で、西日本の強豪12チームが参加。",
        "2026年のプレミアリーグWESTには、2025年にWESTで優勝したヴィッセル神戸U-18のほか、サンフレッチェ広島F.Cユース・ガンバ大阪ユース・神村学園高等部・大津高校・アビスパ福岡U-18など、西日本の12チームが参加しています。2024年は大津高校が全国制覇を果たしました。",
        TACTICAL_PREMIER_WEST,
        WATCHING_PREMIER_WEST,
    ),
    "プリンスリーグ北海道": (
        "prince-hokkaido",
        "プリンスリーグ 北海道",
        "prince",
        "高円宮杯 JFA U-18 サッカープリンスリーグ 北海道。北海道のチームが参加する、プレミアリーグの次のカテゴリーのリーグ。",
        "2026年のプリンスリーグ北海道には、北海道コンサドーレ札幌U-18・札幌大谷高校・北海高校など8チームが参加しました。全14節を終え、北海道コンサドーレ札幌U-18が無敗で優勝しました。",
        TACTICAL_PRINCE_HOKKAIDO,
        WATCHING_PRINCE_HOKKAIDO,
    ),
    "プリンスリーグ東北": (
        "prince-tohoku",
        "プリンスリーグ 東北",
        "prince",
        "高円宮杯 JFA U-18 サッカープリンスリーグ 東北。青森・岩手・宮城・秋田・山形・福島の強豪チームが参加。",
        "2026年のプリンスリーグ東北には、尚志高校（福島）・青森山田高校セカンド（青森）など、東北6県の10チームが参加しています。上位のチームは、プレミアリーグ参入プレーオフへの出場をかけて戦います。",
        TACTICAL_PRINCE_TOHOKU,
        WATCHING_PRINCE_TOHOKU,
    ),
    "プリンスリーグ関東1部": (
        "prince-kanto-1",
        "プリンスリーグ 関東 1部",
        "prince",
        "高円宮杯 JFA U-18 サッカープリンスリーグ 関東 1部。関東地方（茨城・栃木・群馬・埼玉・千葉・東京・神奈川・山梨）の上位チームが参加。",
        "2026年のプリンスリーグ関東1部には、市立船橋・浦和レッズユース・RB大宮アルディージャU18など、関東1都7県の10チームが参加しています。上位のチームはプレミアリーグ参入プレーオフへの出場、下位のチームは関東2部への降格がかかります。",
        TACTICAL_PRINCE_KANTO_1,
        WATCHING_PRINCE_KANTO_1,
    ),
    "プリンスリーグ関東2部": (
        "prince-kanto-2",
        "プリンスリーグ 関東 2部",
        "prince",
        "高円宮杯 JFA U-18 サッカープリンスリーグ 関東 2部。関東地方の準上位チームが参加。",
        "2026年のプリンスリーグ関東2部には、横浜F・マリノスユース・桐光学園・西武台など、関東の10チームが参加しています。横浜F・マリノスユースには、クラブ史上最年少でプロ契約した三井寺眞選手が所属しています。上位のチームは、関東1部への昇格をかけて戦います。",
        TACTICAL_PRINCE_KANTO_2,
        WATCHING_PRINCE_KANTO_2,
    ),
   "プリンスリーグ北信越1部": (
        "prince-hokushinetsu-1",
        "プリンスリーグ 北信越 1部",
        "prince",
        "高円宮杯 JFA U-18 サッカープリンスリーグ 北信越 1部。北信越地方（新潟・富山・石川・福井・長野）の上位チームが参加。",
        "2026年のプリンスリーグ北信越1部には、アルビレックス新潟U-18・富山第一・松本国際・日本文理など、北信越の10チームが参加しています。上位のチームはプレミアリーグ参入プレーオフへの出場、下位のチームは北信越2部への降格がかかります。",
        TACTICAL_PRINCE_HOKUSHINETSU_1,
        WATCHING_PRINCE_HOKUSHINETSU_1,
    ),
    "プリンスリーグ北信越2部": (
        "prince-hokushinetsu-2",
        "プリンスリーグ 北信越 2部",
        "prince",
        "高円宮杯 JFA U-18 サッカープリンスリーグ 北信越 2部。北信越地方の準上位チームが参加。",
        "2026年のプリンスリーグ北信越2部には、新潟明訓・金沢学院大附・丸岡・ツエーゲン金沢U-18など8チームが参加しました。全14節を終え、新潟明訓が無敗で1位になりました。",
        TACTICAL_PRINCE_HOKUSHINETSU_2,
        WATCHING_PRINCE_HOKUSHINETSU_2,
    ),
    "プリンスリーグ東海": (
        "prince-tokai",
        "プリンスリーグ 東海",
        "prince",
        "高円宮杯 JFA U-18 サッカープリンスリーグ 東海。静岡・愛知・岐阜・三重の強豪チームが参加。",
        "2026年のプリンスリーグ東海には、静岡学園・清水エスパルスユース・藤枝東・浜松開誠館など、東海4県の10チームが参加しています。10チームのうち7チームが静岡県のチームです。",
        TACTICAL_PRINCE_TOKAI,
        WATCHING_PRINCE_TOKAI,
    ),
    "プリンスリーグ関西1部": (
        "prince-kansai-1",
        "プリンスリーグ 関西 1部",
        "prince",
        "高円宮杯 JFA U-18 サッカープリンスリーグ 関西 1部。関西地方（滋賀・京都・大阪・兵庫・奈良・和歌山）の上位チームが参加。",
        "2026年のプリンスリーグ関西1部には、京都サンガF.C.U-18・京都橘・履正社高校・興國高校など、関西2府4県の10チームが参加しています。上位のチームはプレミアリーグ参入プレーオフへの出場、下位のチームは関西2部への降格がかかります。",
        TACTICAL_PRINCE_KANSAI_1,
        WATCHING_PRINCE_KANSAI_1,
    ),
    "プリンスリーグ関西2部": (
        "prince-kansai-2",
        "プリンスリーグ 関西 2部",
        "prince",
        "高円宮杯 JFA U-18 サッカープリンスリーグ 関西 2部。関西地方の準上位チームが参加。",
        "2026年のプリンスリーグ関西2部には、滝川第二・大阪桐蔭・東海大仰星など、関西の10チームが参加しています。京都橘・近江・ヴィッセル神戸U-18のセカンドチームも加わり、高校とJクラブのアカデミーが同じリーグで戦います。",
        TACTICAL_PRINCE_KANSAI_2,
        WATCHING_PRINCE_KANSAI_2,
    ),
    "プリンスリーグ中国": (
        "prince-chugoku",
        "プリンスリーグ 中国",
        "prince",
        "高円宮杯 JFA U-18 サッカープリンスリーグ 中国。鳥取・島根・岡山・広島・山口の強豪チームが参加。",
        "2026年のプリンスリーグ中国には、瀬戸内・岡山学芸館・立正大淞南・作陽学園など、中国地方の10チームが参加しています。上位のチームは、プレミアリーグ参入プレーオフへの出場をかけて戦います。",
        TACTICAL_PRINCE_CHUGOKU,
        WATCHING_PRINCE_CHUGOKU,
    ),
    "プリンスリーグ四国": (
        "prince-shikoku",
        "プリンスリーグ 四国",
        "prince",
        "高円宮杯 JFA U-18 サッカープリンスリーグ 四国。徳島・香川・愛媛・高知の強豪チームが参加。",
        "2026年のプリンスリーグ四国には、愛媛FC U-18・徳島ヴォルティスユース・高知高校など、四国4県の10チームが参加しています。Jクラブのアカデミーと高校のチームが同じリーグで戦います。",
        TACTICAL_PRINCE_SHIKOKU,
        WATCHING_PRINCE_SHIKOKU,
    ),
    "プリンスリーグ九州1部": (
        "prince-kyushu-1",
        "プリンスリーグ 九州 1部",
        "prince",
        "高円宮杯 JFA U-18 サッカープリンスリーグ 九州 1部。九州・沖縄地方の上位チームが参加。",
        "2026年のプリンスリーグ九州1部には、鹿児島城西高校・V・ファーレン長崎U-18・東福岡など、九州・沖縄の10チームが参加しています。上位のチームはプレミアリーグ参入プレーオフへの出場、下位のチームは九州2部への降格がかかります。",
        TACTICAL_PRINCE_KYUSHU_1,
        WATCHING_PRINCE_KYUSHU_1,
    ),
    "プリンスリーグ九州2部": (
        "prince-kyushu-2",
        "プリンスリーグ 九州 2部",
        "prince",
        "高円宮杯 JFA U-18 サッカープリンスリーグ 九州 2部。九州・沖縄地方の準上位チームが参加。",
        "2026年のプリンスリーグ九州2部には、佐賀東高校・鵬翔高校（2012年度の選手権で優勝）・長崎総合科学大学附属高校など、九州の10チームが参加しています。上位のチームは、九州1部への昇格をかけて戦います。",
        TACTICAL_PRINCE_KYUSHU_2,
        WATCHING_PRINCE_KYUSHU_2,
    ),
}
# =========================================================================
# Phase D: チーム個別ページへのリンク用 (data/team-profiles/*.md からマップ構築)
# =========================================================================

_TEAM_PROFILE_MAP_CACHE = None
_TEAM_PROFILE_NORM_CACHE = {}   # 正規化キー -> team_id（_load_team_profile_map が構築）


_SECOND_TEAM_RE = re.compile(r"(2nd|3rd|セカンド|サード|\(B\)|（B）|B$|Ｂ$)", re.I)


def _split_aliases(value):
    """frontmatter の aliases を必ずリストにして返す。

    ⚠️ 2026-08-30に発覚：aliases は YAMLリストで書かれたファイル(50件)と、
    「A／B／C」のスラッシュ区切り文字列で書かれたファイル(24件)が混在していた。
    旧コードは文字列をそのまま for で回していたため、**1文字ずつがキーとして
    登録され、スラッシュ区切りの別名は一度も効いていなかった**
    （例：ジェフユナイテッド千葉U-18 がリンクされない原因）。
    """
    if not value:
        return []
    if isinstance(value, str):
        return [p.strip() for p in re.split(r"[／/、,]", value) if p.strip()]
    if isinstance(value, (list, tuple)):
        return [str(p).strip() for p in value if str(p).strip()]
    return []


def _norm_team_key(s: str) -> str:
    """チーム名の表記ゆれを吸収するための正規化キー。

    全角/半角・空白・中黒・ピリオドを落とし、末尾の「高等学校/高校/学校」を外す。
    ⚠️ 2nd・3rd・(B)・セカンド は**絶対に落とさない**（別チームなので）。
    """
    s = unicodedata.normalize("NFKC", str(s))
    s = re.sub(r"[\s・．\.]", "", s)
    s = re.sub(r"(高等学校|高校|学校)$", "", s)
    return s


def _load_team_profile_map() -> dict:
    """data/team-profiles/*.md から {チーム名: id} のマップを構築。

    さらに ①正規化キー ②data/teams.json の aliases 経由の橋渡し を足して、
    koko-soccer / JFA 表記（「盛岡商」「流通経済大柏」など）からも引けるようにする。
    """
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
                for alias in _split_aliases(meta.get("aliases")):
                    team_map[alias] = team_id
        except Exception as e:
            print(f"  [WARN] team-profile {md_file.name} の読み込みエラー: {e}")

    # --- ① 正規化キーを足す（同じ正規化キーが別チームを指したら両方捨てる） ---
    norm_map = {}
    for k, v in team_map.items():
        nk = _norm_team_key(k)
        if nk in norm_map and norm_map[nk] != v:
            norm_map[nk] = None       # 曖昧なので使わない
        else:
            norm_map.setdefault(nk, v)

    # --- ② teams.json の aliases 経由で、出典表記（koko/JFA）からも引けるようにする ---
    try:
        teams_data = json.loads(TEAMS_FILE.read_text(encoding="utf-8"))
    except Exception:
        teams_data = {}
    for pref_data in teams_data.values():
        if not isinstance(pref_data, dict):
            continue
        for t in pref_data.get("teams", []) or []:
            if not isinstance(t, dict):
                continue
            keys = [t.get("name")] + list(t.get("aliases") or [])
            keys = [k for k in keys if k]
            if not keys or any(_SECOND_TEAM_RE.search(k) for k in keys):
                continue          # セカンドチームは1軍ページに繋がないよう除外
            ids = {team_map.get(k) or norm_map.get(_norm_team_key(k)) for k in keys}
            ids = {i for i in ids if i}
            if len(ids) != 1:
                continue          # 0件＝ページなし / 2件以上＝曖昧、どちらも触らない
            team_id = ids.pop()
            for k in keys:
                nk = _norm_team_key(k)
                if nk not in norm_map:
                    norm_map[nk] = team_id

    global _TEAM_PROFILE_NORM_CACHE
    _TEAM_PROFILE_NORM_CACHE = {k: v for k, v in norm_map.items() if v}
    return team_map


def get_team_profile_map() -> dict:
    """初回呼び出し時にマップを構築（遅延読み込み）"""
    global _TEAM_PROFILE_MAP_CACHE
    if _TEAM_PROFILE_MAP_CACHE is None:
        _TEAM_PROFILE_MAP_CACHE = _load_team_profile_map()
        if _TEAM_PROFILE_MAP_CACHE:
            print(f"[Phase D・リーグ] チームプロフィール: {len(_TEAM_PROFILE_MAP_CACHE)} 件のリンクマップを構築")
    return _TEAM_PROFILE_MAP_CACHE


def render_team_name_with_link(team_name: str) -> str:
    """プロフィールページがあるチームは <a> でラップ、なければ format のみ"""
    formatted = format_team_name(team_name)
    team_map = get_team_profile_map()
    # ①そのままの表記 → ②正規化キー（「盛岡商」→盛岡商業高校 等）の順に引く
    team_id = team_map.get(team_name) or _TEAM_PROFILE_NORM_CACHE.get(_norm_team_key(team_name))
    if team_id:
        return (
            f'<a href="/teams/{team_id}/" class="team-profile-link">'
            f'{formatted}</a>'
        )
    return formatted

def render_featured_teams_html(sorted_teams, label):
    """詳細ページがあるチームを「深掘りカード」として表示（SEO内部リンク強化）"""
    team_map = get_team_profile_map()
    cards = []
    for i, team in enumerate(sorted_teams):
        name = team.get("name", "")
        team_id = team_map.get(name)
        if not team_id:
            continue  # 詳細ページがないチームはスキップ
        rank = i + 1
        pref = team.get("_pref_name", "")
        if rank == 1:
            badge = "🥇"
        elif rank == 2:
            badge = "🥈"
        elif rank == 3:
            badge = "🥉"
        else:
            badge = f"{rank}位"
        cards.append(
            f'<a href="/teams/{team_id}/" '
            f'style="display:flex;align-items:center;gap:10px;padding:14px 16px;'
            f'background:#fff;border:1px solid #e2e8f0;border-radius:10px;'
            f'text-decoration:none;color:#1e293b;transition:all .2s;box-shadow:0 1px 3px rgba(0,0,0,.06);">'
            f'<span style="font-size:1.2em;font-weight:700;min-width:42px;text-align:center;">{badge}</span>'
            f'<span style="font-weight:600;flex:1;">{format_team_name(name)}</span>'
            f'<span style="font-size:.85em;color:#64748b;">{html_escape(pref)} ›</span>'
            f'</a>'
        )
    if not cards:
        return ""
    cards_html = "\n".join(cards)
    return f"""      <section class="lp-section">
        <h2><i class="fas fa-star"></i> {label} 注目チームを深掘り</h2>
        <p class="lp-section-desc">
          各チームの<strong>歴史・育成哲学・輩出したプロ選手（OB）・2026年の注目選手</strong>を詳しく紹介しています。
          気になるチーム名をクリックして、深掘りページをご覧ください。
        </p>
        <div style="display:grid;grid-template-columns:repeat(auto-fill,minmax(280px,1fr));gap:12px;margin-top:16px;">
{cards_html}
        </div>
      </section>
"""

def render_league_stats_html(sorted_teams, label):
    """順位表データから算出できるリーグ統計サマリー（試合データ不要）"""
    teams_with_data = [t for t in sorted_teams if (t.get("played", 0) or 0) > 0]
    if not teams_with_data:
        return ""
    total_goals = sum((t.get("goalsFor", 0) or 0) for t in teams_with_data)
    top_scorer = max(teams_with_data, key=lambda t: t.get("goalsFor", 0) or 0)
    best_defense = min(teams_with_data, key=lambda t: t.get("goalsAgainst", 0) or 0)
    most_wins = max(teams_with_data, key=lambda t: t.get("won", 0) or 0)

    def stat_card(icon, title, team_name, value_label):
        return (
            f'<div style="background:#fff;border:1px solid #e2e8f0;border-radius:10px;'
            f'padding:18px;text-align:center;box-shadow:0 1px 3px rgba(0,0,0,.06);">'
            f'<div style="font-size:1.6em;">{icon}</div>'
            f'<div style="font-size:.85em;color:#64748b;margin:6px 0;">{title}</div>'
            f'<div style="font-weight:700;font-size:1.05em;color:#1e293b;">{format_team_name(team_name)}</div>'
            f'<div style="font-size:.9em;color:#2563eb;font-weight:600;margin-top:4px;">{value_label}</div>'
            f'</div>'
        )

    cards = "\n".join([
        stat_card("⚽", "最多得点（攻撃力No.1）", top_scorer.get("name", ""), f'{top_scorer.get("goalsFor", 0) or 0}得点'),
        stat_card("🛡️", "最少失点（守備力No.1）", best_defense.get("name", ""), f'{best_defense.get("goalsAgainst", 0) or 0}失点'),
        stat_card("🔥", "最多勝利", most_wins.get("name", ""), f'{most_wins.get("won", 0) or 0}勝'),
    ])
    return f"""      <section class="lp-section">
        <h2><i class="fas fa-chart-bar"></i> {label} 数字で見るリーグの特徴</h2>
        <p class="lp-section-desc">
          現在の順位表データから算出した{label}の注目スタッツです。リーグ全体の総得点数は<strong>{total_goals}得点</strong>に達しています。
        </p>
        <div style="display:grid;grid-template-columns:repeat(auto-fill,minmax(200px,1fr));gap:12px;margin-top:16px;">
{cards}
        </div>
      </section>
"""
# ============================================================
# ヘルパー
# ============================================================
def html_escape(s):
    if s is None:
        return ""
    return (
        str(s).replace("&", "&amp;")
        .replace("<", "&lt;").replace(">", "&gt;")
        .replace('"', "&quot;").replace("'", "&#39;")
    )


ALL_TEAMS = []  # teams.json の全チーム（昇降格圏のセカンドチーム判定に使う）


def collect_teams_by_league(teams_data):
    """リーグ名 → そのリーグ所属チームのリスト
    各チームには所属都道府県情報も付与
    """
    global ALL_TEAMS
    ALL_TEAMS = []
    result = {}
    for pref_id, pref_data in teams_data.items():
        if not isinstance(pref_data, dict) or "teams" not in pref_data:
            continue
        for t in pref_data["teams"]:
            league = t.get("league", "")
            if league not in result:
                result[league] = []
            result[league].append({
                **t,
                "_pref_id": pref_id,
                "_pref_name": pref_data.get("name", pref_id),
            })
            ALL_TEAMS.append(t)
    return result

def format_team_name(name):
    """チーム名: U-18, 2nd, 3rd, ユース, F.C. を <span class="nb"> で改行禁止に"""
    if not name:
        return "—"
    escaped = html_escape(name)
    tokens = ["U-18", "U-15", "F.C.", "U18", "U15", "2nd", "3rd", "ユース"]
    for token in sorted(tokens, key=len, reverse=True):
        escaped_token = html_escape(token)
        escaped = escaped.replace(
            escaped_token,
            f'<span class="nb">{escaped_token}</span>'
        )
    return escaped

def render_team_row_for_league(team, rank, zone=None):
    """リーグページの順位表用 1行 HTML（zone＝昇格圏/降格圏の色分け情報。無ければ従来通り）"""
    pref_id = team.get("_pref_id", "")
    pref_name = team.get("_pref_name", "—")
    points = team.get("points", 0) or 0
    played = team.get("played", 0) or 0
    won = team.get("won", 0) or 0
    drawn = team.get("drawn", 0) or 0
    lost = team.get("lost", 0) or 0
    goals_for = team.get("goalsFor", 0) or 0
    goals_against = team.get("goalsAgainst", 0) or 0
    goal_diff = goals_for - goals_against
    diff_str = f"+{goal_diff}" if goal_diff > 0 else str(goal_diff)
    diff_color = "#28a745" if goal_diff > 0 else ("#dc3545" if goal_diff < 0 else "#666")
    rank_class = f"rank-{rank}" if rank <= 3 else "rank-other"
    return f"""        <tr{zone_row_attrs(zone)}>
          <td><span class="rank-badge {rank_class}">{rank}</span></td>
          <td><strong>{render_team_name_with_link(team.get("name", "—"))}</strong></td>
          <td><a href="/prefectures/{pref_id}/" class="league-pref-link">{html_escape(pref_name)}</a></td>
          <td><strong>{points}</strong></td>
          <td>{played}</td>
          <td>{won}</td>
          <td>{drawn}</td>
          <td>{lost}</td>
          <td>{goals_for}</td>
          <td>{goals_against}</td>
          <td style="color:{diff_color};font-weight:600;">{diff_str}</td>
        </tr>"""


def render_breadcrumb_schema(label, slug):
    return {
        "@context": "https://schema.org",
        "@type": "BreadcrumbList",
        "itemListElement": [
            {"@type": "ListItem", "position": 1, "name": "ホーム",
             "item": f"{DOMAIN}/"},
            {"@type": "ListItem", "position": 2, "name": "リーグ一覧",
             "item": f"{DOMAIN}/leagues/"},
            {"@type": "ListItem", "position": 3, "name": label,
             "item": f"{DOMAIN}/leagues/{slug}/"},
        ],
    }


def render_league_schema(label, slug, description, teams):
    """SportsOrganization としてリーグを表現"""
    return {
        "@context": "https://schema.org",
        "@type": "SportsOrganization",
        "name": label,
        "url": f"{DOMAIN}/leagues/{slug}/",
        "sport": "Football",
        "description": description,
        "memberOf": {
            "@type": "SportsOrganization",
            "name": "高円宮杯 JFA U-18 サッカーリーグ",
            "url": "https://www.jfa.jp/match/takamado_jfa_u18/",
        },
        "numberOfEmployees": len(teams),
        "areaServed": {"@type": "Country", "name": "日本"},
    }


def render_itemlist_schema(teams, label, slug):
    """順位表 ItemList"""
    canonical = f"{DOMAIN}/leagues/{slug}/"
    if not teams:
        return None
    items = []
    for i, t in enumerate(teams[:30]):
        items.append({
            "@type": "ListItem",
            "position": i + 1,
            "item": {
                "@type": "SportsTeam",
                "name": t.get("name", ""),
                "sport": "Football",
                "memberOf": label,
                "location": {
                    "@type": "Place",
                    "name": t.get("_pref_name", ""),
                    "address": {
                        "@type": "PostalAddress",
                        "addressCountry": "JP",
                        "addressRegion": t.get("_pref_name", ""),
                    },
                },
            },
        })
    return {
        "@context": "https://schema.org",
        "@type": "ItemList",
        "name": f"{label} 順位表",
        "description": f"{label}の最新順位（U-18 高校サッカー）",
        "url": canonical,
        "numberOfItems": len(items),
        "itemListElement": items,
    }


def build_faqs(label, teams, slug, category):
    """リーグごとの FAQ"""
    team_count = len(teams)
    sorted_t = sorted(teams, key=lambda t: t.get("leagueRank") or t.get("rank") or 99)
    top3 = sorted_t[:3]

    if top3:
        top3_names = "、".join(html_escape(t.get("name", "")) for t in top3)
        a1 = (
            f"現在の最新データでは、{html_escape(label)}の上位3チームは"
            f"<strong>{top3_names}</strong>です。各チームの所属都道府県の順位表ページから詳細を確認できます。"
        )
    else:
        a1 = f"{html_escape(label)}のデータはまだ準備中です。"

    a2 = (
        f"{html_escape(label)}には現在<strong>{team_count}チーム</strong>が所属しています。"
        f"各チームとホーム・アウェーで1試合ずつ対戦し、年間を通じて順位を競います。"
    )

    if category == "premier":
        a3 = (
            "プレミアリーグは高円宮杯 JFA U-18 サッカーリーグの<strong>最上位</strong>です。"
            "全国を EAST と WEST の2地域に分けて、それぞれ12チームで構成されています。"
            "上位2チームには昇降格プレーオフへの進出権が、下位2チームにはプリンスリーグ降格の可能性があります。"
            "また、シーズン終盤の「プレミアリーグファイナル」で東西1位同士が対戦し、年間王者を決定します。"
        )
    else:
        a3 = (
            "プリンスリーグはプレミアリーグの一段下にあたる<strong>2部相当</strong>のリーグで、"
            "全国9地域（北海道・東北・関東・北信越・東海・関西・中国・四国・九州）に分かれています。"
            "上位チームはプリンスリーグへの昇格、下位チームは都道府県リーグへの降格があり、"
            "毎年熱い昇降格争いが繰り広げられます。"
        )

    # [2026-09-05] 実態に合わせて修正。以前は「毎日 9:00 頃」と書いていたが、
    # 実際は 7:00 JST と 22:00 JST の1日2回（update_rankings.yml の cron）。
    # [2026-09-08] 時刻そのものを書くのをやめた。GitHub Actions のスケジュール実行は
    # 数時間遅れることがあり（2026-09-07 22:00 JST の回が実際は翌 02:59 JST に実行）、
    # 分単位で書くと読者に対して嘘になるため。「毎日2回（朝・夜）」までにとどめる。
    a4 = (
        "本サイトの順位データは、<strong>毎日2回（朝・夜）自動で更新しています。</strong>"
        "JFA（日本サッカー協会）公式サイト・各地域サッカー協会の最新データを反映しています。"
        "プレミアリーグはJFA公式の試合結果を直接取得しているため、"
        "夕方に終わった試合もその日の夜には順位表に反映されます。"
    )

    a5 = (
        "本ページではリーグ全体の順位表を一覧できますが、各チーム名の右側にある"
        "<strong>都道府県名のリンク</strong>をクリックすると、そのチームが所属する都道府県の"
        "全チーム順位表（プレミア・プリンス・都道府県リーグ1部）も確認できます。"
        "多角的に強豪校のデータをご覧いただけます。"
    )

    return [
        (f"{html_escape(label)}で現在強いチームはどこですか？", a1),
        (f"{html_escape(label)}には何チームが所属していますか？", a2),
        ("プレミアリーグとプリンスリーグの違いは何ですか？", a3),
        ("順位データはいつ更新されますか？", a4),
        ("本サイトでチームの所属都道府県の他チームも見られますか？", a5),
    ]


def render_faq_schema(faqs):
    return {
        "@context": "https://schema.org",
        "@type": "FAQPage",
        "mainEntity": [
            {
                "@type": "Question",
                "name": strip_tags(q),
                "acceptedAnswer": {"@type": "Answer", "text": strip_tags(a)},
            }
            for q, a in faqs
        ],
    }


def strip_tags(s):
    return re.sub(r"<[^>]+>", "", s)


def render_faq_html(faqs):
    items = []
    for q, a in faqs:
        items.append(
            f'        <details class="lp-faq-item">\n'
            f'          <summary class="lp-faq-q">{q}</summary>\n'
            f'          <div class="lp-faq-a">{a}</div>\n'
            f'        </details>'
        )
    return "\n".join(items)


def render_past_champions_html(slug):
    """過去5年の優勝校履歴セクションのHTMLを生成"""
    league_data = LEAGUE_HISTORY.get(slug, {})
    champions = league_data.get("champions", [])
    if not champions:
        return ""

    # 年降順でソートし、最新5年分
    sorted_champs = sorted(
        champions, key=lambda x: -int(x.get("year", 0))
    )[:5]

    rows_html = ""
    for i, c in enumerate(sorted_champs):
        year = c.get("year", "")
        team = c.get("team", "")
        pref = c.get("pref", "")
        # 最新年度のみ🏆、それ以外は🥇
        medal = "🏆" if i == 0 else "🥇"
        if pref:
            team_html = (
                f'<a href="/prefectures/{pref}/" '
                f'style="color:var(--accent-color, #2563eb); '
                f'text-decoration:none; font-weight:600;">'
                f'{html_escape(team)}</a>'
            )
        else:
            team_html = html_escape(team)
        rows_html += f"""
        <li style="display:flex; align-items:center; padding:12px 0; border-bottom:1px solid var(--border-color, #e5e7eb);">
          <span style="display:inline-block; width:70px; font-weight:600; color:var(--text-light, #6b7280);">{year}年</span>
          <span style="margin-right:8px; font-size:1.2em;">{medal}</span>
          <span style="flex:1;">{team_html}</span>
        </li>"""

    return f"""
      <ul style="list-style:none; padding:0; margin:0;">
        {rows_html}
      </ul>
      <p style="font-size:0.85em; color:var(--text-light, #6b7280); margin:16px 0 0 0;">
        ※ 高円宮杯JFA U-18 サッカープレミアリーグ／プリンスリーグ 公式記録に基づく
      </p>
    </section>
    """


def _chronicle_team_cell(team):
    """全史テーブルの1セル分のHTMLを返す"""
    name = html_escape(str(team.get("name", "")))
    if not name or name == "---":
        return '<td style="text-align:center; color:var(--text-light,#6b7280);">—</td>'

    slug = team.get("link")
    if slug:
        inner = (
            f'<a href="/teams/{html_escape(str(slug))}/" '
            f'style="color:inherit; text-decoration:underline; '
            f'text-decoration-color:rgba(127,127,127,.5); text-underline-offset:2px;">{name}</a>'
        )
    else:
        inner = name

    sub = team.get("sub")
    if sub:
        inner += (
            f'<span style="font-size:.85em; color:var(--text-light,#6b7280);">'
            f'（{html_escape(str(sub))}）</span>'
        )

    mark = team.get("mark", "")
    cls = f' class="ch-cell ch-{mark}"' if mark in CHRONICLE_MARKS else ""
    return f'<td{cls} style="padding:6px 10px; white-space:nowrap;">{inner}</td>'


def _chronicle_block(cfg, table_html, n_rows, muted, border):
    """全史セクションの任意ブロック（在籍年数・得点王）を、見出し＋注記＋表にまとめる。

    cfg に `fold: true` があれば <details> で折りたたむ。
    """
    title = html_escape(str(cfg.get("title", "")))
    note = (
        f'<p style="font-size:.9em; color:{muted}; margin:0 0 10px 0;">'
        f'{html_escape(str(cfg["note"]).strip())}</p>'
        if cfg.get("note") else ""
    )
    if cfg.get("fold"):
        summary = html_escape(str(cfg.get("summary") or f"{title}を表示（{n_rows}件）"))
        return (
            f'<details style="margin:28px 0 0 0; border:1px solid {border}; '
            f'border-radius:8px; padding:0 14px;">'
            f'<summary style="cursor:pointer; padding:14px 0; font-weight:600;">{summary}</summary>'
            f'<div style="padding-bottom:14px;">{note}{table_html}</div></details>'
        )
    return f'<h3 style="margin:32px 0 10px 0;">{title}</h3>{note}{table_html}'


def render_league_chronicle_html(slug, label):
    """リーグの全史（名称・方式の変遷／プレミア昇格の歴史／歴代順位表）のHTMLを生成。

    データは data/league_history_full.yml。該当データが無いリーグでは空文字を返すので、
    北信越以外のリーグページは今まで通り何も表示されない。
    """
    data = LEAGUE_HISTORY_FULL.get(slug)
    if not data:
        return ""

    muted = "var(--text-light,#6b7280)"
    border = "var(--border-color,#e5e7eb)"
    parts = [CHRONICLE_STYLE_BLOCK]

    # --- 導入文（共通 ＋ そのページ固有の一文） ---
    intro = data.get("intro")
    if intro:
        parts.append(
            f'<p style="line-height:1.9; margin:0 0 12px 0;">{html_escape(str(intro).strip())}</p>'
        )
    intro_slug = (data.get("intro_by_slug") or {}).get(slug)
    if intro_slug:
        parts.append(
            f'<p style="line-height:1.9; margin:0 0 20px 0;">{html_escape(str(intro_slug).strip())}</p>'
        )

    # 関連ページへの導線（任意）
    related = data.get("related") or []
    if related:
        links = "・".join(
            f'<a href="{html_escape(str(r.get("url","")))}" '
            f'style="color:var(--accent-color,#2563eb);">{html_escape(str(r.get("label","")))}</a>'
            for r in related
        )
        parts.append(f'<p style="margin:0 0 20px 0; font-size:.95em;">{links}</p>')

    # --- 大会名称の変遷 ---
    name_history = data.get("name_history") or []
    if name_history:
        rows = "".join(
            f'<li style="padding:8px 0; border-bottom:1px solid {border};">'
            f'<span style="display:inline-block; min-width:9.5em; font-weight:600; color:{muted};">'
            f'{html_escape(str(n.get("period","")))}</span>'
            f'<span>{html_escape(str(n.get("name","")))}</span></li>'
            for n in name_history
        )
        parts.append(
            f'<h3 style="margin:28px 0 10px 0;">大会名称の変遷</h3>'
            f'<ul style="list-style:none; padding:0; margin:0;">{rows}</ul>'
        )

    # 「大会方式の変遷」と「プレミアリーグへ昇格したチーム」は
    # 2026-08-25にKeiの判断でページから外した（データは yml に残してある）。
    # 復活させたくなったら、ここで format_history / premier_promotions を描画する。

    # --- 歴代順位表 ---
    eras = data.get("eras") or []
    if eras:
        parts.append('<h3 style="margin:32px 0 10px 0;">歴代順位</h3>')
        parts.append(
            f'<p style="font-size:.9em; color:{muted}; margin:0 0 16px 0;">'
            f'表は横にスクロールできます。チーム名をクリックすると、そのチームの詳細ページに移動します。</p>'
        )

    # fold_from_era 番目以降の表は <details> で折りたたむ（既定は折りたたまない）
    fold_from = data.get("fold_from_era")
    fold_from = int(fold_from) if fold_from is not None else len(eras)

    # プレミアリーグは公式に「第◯回」を使わないので、回の列を出さない
    show_kai = data.get("show_kai", True)

    for era_index, era in enumerate(eras):
        legend = era.get("legend") or {}
        cols = era.get("cols") or []
        has_div = any(r.get("div") for s in era.get("seasons", []) for r in s.get("rows", []))

        # 折りたたみの開始位置に来たら <details> を開く
        if era_index == fold_from and fold_from < len(eras):
            years = []
            for e2 in eras[fold_from:]:
                for s2 in e2.get("seasons", []):
                    years.append(int(s2.get("year", 0)))
            span = f"{min(years)}年〜{max(years)}年" if years else ""
            parts.append(
                f'<details style="margin:26px 0 0 0; border:1px solid {border}; '
                f'border-radius:8px; padding:0 14px;">'
                f'<summary style="cursor:pointer; padding:14px 0; font-weight:600;">'
                f'{html_escape(span)}の順位を表示（{len(years)}シーズン）</summary>'
                f'<div style="padding-bottom:14px;">'
            )

        parts.append(f'<h4 style="margin:26px 0 8px 0;">{html_escape(str(era.get("title","")))}</h4>')

        if era.get("note"):
            parts.append(
                f'<p style="font-size:.9em; color:{muted}; margin:0 0 10px 0;">'
                f'{html_escape(str(era["note"]))}</p>'
            )

        if legend:
            chips = "".join(
                f'<span style="display:inline-flex; align-items:center; gap:6px; '
                f'margin:0 14px 8px 0; font-size:.85em;">'
                f'<span class="ch-swatch ch-{html_escape(str(k))}"></span>'
                f'{html_escape(str(v))}</span>'
                for k, v in legend.items()
            )
            parts.append(f'<div style="margin:0 0 10px 0;">{chips}</div>')

        head = ('<th style="padding:6px 10px; white-space:nowrap;">回</th>' if show_kai else "") + \
               '<th style="padding:6px 10px; white-space:nowrap;">年度</th>'
        if has_div:
            head += '<th style="padding:6px 10px; white-space:nowrap;">区分</th>'
        head += "".join(
            f'<th style="padding:6px 10px; white-space:nowrap;">{html_escape(str(c))}</th>'
            for c in cols
        )

        body = ""
        for season in era.get("seasons", []):
            season_rows = season.get("rows", [])
            span = len(season_rows)
            for i, row in enumerate(season_rows):
                body += '<tr>'
                if i == 0:
                    rs = f' rowspan="{span}"' if span > 1 else ""
                    if show_kai:
                        body += (
                            f'<td{rs} style="padding:6px 10px; text-align:center; font-weight:600; '
                            f'vertical-align:middle;">{html_escape(str(season.get("kai","")))}</td>'
                        )
                    body += (
                        f'<td{rs} style="padding:6px 10px; white-space:nowrap; font-weight:600; '
                        f'vertical-align:middle;">{html_escape(str(season.get("year","")))}年</td>'
                    )
                if has_div:
                    body += (
                        f'<td style="padding:6px 10px; white-space:nowrap; color:{muted};">'
                        f'{html_escape(str(row.get("div","") or "—"))}</td>'
                    )
                for team in row.get("teams", []):
                    body += _chronicle_team_cell(team)
                # 列が足りない年は空欄で埋める
                for _ in range(len(cols) - len(row.get("teams", []))):
                    body += f'<td style="text-align:center; color:{muted};">—</td>'
                body += '</tr>'

            if season.get("note"):
                ncols = len(cols) + (1 if has_div else 0) + (2 if show_kai else 1)
                body += (
                    f'<tr><td colspan="{ncols}" style="padding:4px 10px 10px 10px; '
                    f'font-size:.85em; color:{muted};">※ {html_escape(str(season["note"]))}</td></tr>'
                )

        parts.append(
            '<div style="overflow-x:auto; -webkit-overflow-scrolling:touch; margin:0 0 6px 0;">'
            '<table style="border-collapse:collapse; font-size:.9em; min-width:100%;">'
            f'<thead><tr style="background:rgba(127,127,127,.12);">{head}</tr></thead>'
            f'<tbody>{body}</tbody></table></div>'
        )

    # 折りたたみを閉じる
    if fold_from < len(eras):
        parts.append('</div></details>')

    # --- チーム別の在籍年数（プレミア用。任意ブロック） ---
    tenure = data.get("tenure")
    if tenure and tenure.get("rows"):
        head = (
            f'<th style="padding:6px 10px; text-align:left;">チーム</th>'
            f'<th style="padding:6px 10px; white-space:nowrap;">在籍年数</th>'
            f'<th style="padding:6px 10px; text-align:left;">在籍した年度</th>'
        )
        body = ""
        for r in tenure["rows"]:
            name = html_escape(str(r.get("name", "")))
            if r.get("link"):
                name = (
                    f'<a href="/teams/{html_escape(str(r["link"]))}/" '
                    f'style="color:inherit; text-decoration:underline; '
                    f'text-decoration-color:rgba(127,127,127,.5); text-underline-offset:2px;">{name}</a>'
                )
            body += (
                f'<tr><td style="padding:6px 10px; white-space:nowrap;">{name}</td>'
                f'<td style="padding:6px 10px; text-align:center; font-weight:600;">'
                f'{html_escape(str(r.get("years","")))}</td>'
                f'<td style="padding:6px 10px; font-size:.92em; color:{muted};">'
                f'{html_escape(str(r.get("seasons","")))}</td></tr>'
            )
        table = (
            '<div style="overflow-x:auto; -webkit-overflow-scrolling:touch;">'
            '<table style="border-collapse:collapse; font-size:.9em; min-width:100%;">'
            f'<thead><tr style="background:rgba(127,127,127,.12);">{head}</tr></thead>'
            f'<tbody>{body}</tbody></table></div>'
        )
        parts.append(_chronicle_block(tenure, table, len(tenure["rows"]), muted, border))

    # --- 歴代得点王（プレミア用。任意ブロック） ---
    scorers = data.get("top_scorers")
    if scorers and scorers.get("rows"):
        head = (
            f'<th style="padding:6px 10px; white-space:nowrap;">年度</th>'
            f'<th style="padding:6px 10px; text-align:left;">選手</th>'
            f'<th style="padding:6px 10px; text-align:left;">所属チーム</th>'
            f'<th style="padding:6px 10px; white-space:nowrap;">得点</th>'
        )
        body = ""
        for r in scorers["rows"]:
            team = html_escape(str(r.get("team", "")))
            if r.get("link"):
                team = (
                    f'<a href="/teams/{html_escape(str(r["link"]))}/" '
                    f'style="color:inherit; text-decoration:underline; '
                    f'text-decoration-color:rgba(127,127,127,.5); text-underline-offset:2px;">{team}</a>'
                )
            body += (
                f'<tr><td style="padding:6px 10px; white-space:nowrap; font-weight:600;">'
                f'{html_escape(str(r.get("year","")))}年</td>'
                f'<td style="padding:6px 10px; white-space:nowrap;">'
                f'{html_escape(str(r.get("player","")))}</td>'
                f'<td style="padding:6px 10px; white-space:nowrap;">{team}</td>'
                f'<td style="padding:6px 10px; text-align:center;">'
                f'{html_escape(str(r.get("goals","")))}</td></tr>'
            )
        table = (
            '<div style="overflow-x:auto; -webkit-overflow-scrolling:touch;">'
            '<table style="border-collapse:collapse; font-size:.9em; min-width:100%;">'
            f'<thead><tr style="background:rgba(127,127,127,.12);">{head}</tr></thead>'
            f'<tbody>{body}</tbody></table></div>'
        )
        parts.append(_chronicle_block(scorers, table, len(scorers["rows"]), muted, border))

    # --- 出典 ---
    sources = data.get("sources") or []
    if sources:
        def _source_li(s):
            # 文字列だけで書かれている出典も受け付ける（リンクにはしない）
            if not isinstance(s, dict):
                return f'<li style="margin-bottom:4px;">{html_escape(str(s).strip())}</li>'
            url = str(s.get("url", "")).strip()
            label = html_escape(str(s.get("label", "")) or url)
            link = (
                f'<a href="{html_escape(url)}" rel="nofollow noopener" '
                f'target="_blank" style="color:var(--accent-color,#2563eb);">{label}</a>'
                if url else label
            )
            note = f'（{html_escape(str(s["note"]))}）' if s.get("note") else ""
            return f'<li style="margin-bottom:4px;">{link}{note}</li>'

        items = "".join(_source_li(s) for s in sources)
        parts.append(
            f'<p style="font-size:.85em; color:{muted}; margin:20px 0 6px 0;">出典</p>'
            f'<ul style="font-size:.85em; color:{muted}; padding-left:1.2em; margin:0;">{items}</ul>'
        )

    current_kai = data.get("current_kai")
    if current_kai:
        kai_txt = (
            f'第{html_escape(str(current_kai))}回（{date.today().year}年）'
            if show_kai else f'{date.today().year}年シーズン'
        )
        parts.append(
            f'<p style="font-size:.9em; color:{muted}; margin:14px 0 0 0;">'
            f'※ {kai_txt}は開催中。'
            f'最新の順位はこのページ上部の順位表をご覧ください。</p>'
        )

    return "\n".join(parts)


def render_pref_distribution_html(teams, current_slug):
    """所属都道府県の分布を地方別グリッドで表示（SEO強化版：アンカーテキストにチーム名・キーワードを盛り込み）"""
    pref_counts = {}
    for t in teams:
        pid = t.get("_pref_id", "")
        pname = t.get("_pref_name", pid)
        if pid not in pref_counts:
            pref_counts[pid] = {"name": pname, "count": 0, "team_names": []}
        pref_counts[pid]["count"] += 1
        pref_counts[pid]["team_names"].append(t.get("name", ""))

    if not pref_counts:
        return '          <p style="color:#888;">所属チームの都道府県情報がありません</p>'

    items = []
    year_label = date.today().year
    for pid in sorted(pref_counts.keys()):
        p = pref_counts[pid]
        # SEO強化：アンカーテキストにチーム名（最大2校）を含めて関連性を高める
        team_names_short = "・".join(
            html_escape(n.replace("高等学校", "").replace("高校", ""))
            for n in p["team_names"][:2]
        )
        title_attr = f'{html_escape(p["name"])} 高校サッカー {year_label} 最新順位 - {team_names_short}など{p["count"]}校が所属'
        items.append(
            f'          <a href="/prefectures/{pid}/" class="lp-league-pref" '
            f'title="{title_attr}">'
            f'{html_escape(p["name"])} 最新順位'
            f'<small>（{team_names_short}など{p["count"]}校）</small></a>'
        )
    return "\n".join(items)


def render_related_leagues_html(current_slug, current_category):
    """関連リーグへのリンク (現在のリーグ以外を全部)"""
    items = []
    for league_name, (slug, label, category, _desc, _overview, _tactical, _watching) in LEAGUE_DEFS.items():
        if slug == current_slug:
            continue
        cls = f"league-link league-link--{category}"
        items.append(
            f'          <a href="/leagues/{slug}/" class="{cls}">'
            f'{html_escape(label)}</a>'
        )
    return "\n".join(items)


# ============================================================
# HTML テンプレート（リーグ個別ページ）
# ============================================================
LEAGUE_PAGE_TEMPLATE = """<!DOCTYPE html>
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

  <!-- 構造化データ -->
  <script type="application/ld+json">
__SCHEMA_BREADCRUMB__
  </script>
  <script type="application/ld+json">
__SCHEMA_LEAGUE__
  </script>
  <script type="application/ld+json">
__SCHEMA_ITEMLIST__
  </script>
  <script type="application/ld+json">
__SCHEMA_FAQ__
  </script>

  <link rel="preconnect" href="https://fonts.googleapis.com">
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
  <link href="https://fonts.googleapis.com/css2?family=Noto+Sans+JP:wght@400;500;600;700&display=swap" rel="stylesheet">
  <link rel="stylesheet" href="https://cdn.jsdelivr.net/npm/@fortawesome/fontawesome-free@6.4.0/css/all.min.css">
  <link rel="stylesheet" href="/css/style.css">

  <!-- ダークモード初期化 -->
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
          <a href="/leagues/" class="nav-link"><i class="fas fa-trophy"></i> リーグ一覧</a>
          <a href="/blog/" class="nav-link"><i class="fas fa-newspaper"></i> ブログ</a>
          <a href="/en/" class="nav-link" lang="en" aria-label="English"><i class="fas fa-globe"></i> English</a>
        </nav>
      </div>
    </div>
  </header>

  <main class="main-content">
    <div class="container">
      <nav class="breadcrumb" aria-label="パンくずリスト">
        <a href="/">ホーム</a>
        <span class="breadcrumb__sep">›</span>
        <a href="/leagues/">リーグ一覧</a>
        <span class="breadcrumb__sep">›</span>
        <span aria-current="page">__LEAGUE_LABEL__</span>
      </nav>

      <h1 class="lp-title">__LEAGUE_LABEL__ 順位表 | U-18 高校サッカー</h1>
__AI_SUMMARY__
      <p class="lp-intro">
        __DESCRIPTION_LONG__
      </p>
      <p class="prh-entry" style="margin:4px 0 16px;"><a href="/leagues/promotion-relegation/" style="display:block;padding:9px 14px;border:1.5px solid var(--accent-color,#2563eb);border-radius:10px;background:var(--bg-white,#fff);color:var(--accent-color,#2563eb);text-decoration:none;font-weight:600;font-size:.92em;line-height:1.55;"><i class="fas fa-right-left"></i> 昇格・降格まとめ ― このリーグの入れ替わりを年ごとに見る（2021年〜）</a></p>
__EN_LINK_TOP__
      <div class="stats-summary">
        <div class="stat-item">
          <div class="stat-label">所属チーム数</div>
          <div class="stat-value">__TEAM_COUNT__</div>
        </div>
        <div class="stat-item">
          <div class="stat-label">カテゴリ</div>
          <div class="stat-value">__CATEGORY_LABEL__</div>
        </div>
      </div>

      <div class="lp-cta">
        <a href="/" class="lp-cta__btn">
          <i class="fas fa-bolt"></i> 全国版・インタラクティブビューに戻る
        </a>
      </div>

__RECENT_RESULTS__
      <h2 class="section-title-lp">__LEAGUE_LABEL__ 順位表</h2>
      __PROFILE_NOTICE__
      <div style="overflow-x:auto;-webkit-overflow-scrolling:touch;">
        <table class="data-table">
          <thead>
            <tr>
              <th>順位</th>
              <th>チーム名</th>
              <th>所属県</th>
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
__ZONE_LEGEND__
__AD_SLOT_1__
      __CROSS_TABLE__
      __SCORER_RANKING__
      __LEAGUE_STATS__
      __FEATURED_TEAMS__
      <section class="lp-section">
        <h2><i class="fas fa-map-marker-alt"></i> 所属チームの都道府県分布</h2>
        <p class="lp-section-desc">
          __LEAGUE_LABEL__に参加しているチームの所属都道府県一覧です。
          各都道府県をクリックすると、その県の全チーム（プレミア・プリンス・県リーグ1部）の順位表ページに移動できます。
        </p>
        <div class="lp-league-prefs">
__PREF_DISTRIBUTION__
        </div>
      </section>

      <section class="lp-section lp-overview">
        <h2><i class="fas fa-newspaper"></i> 2026シーズン展望</h2>
        <p style="line-height:1.8;">__SEASON_OVERVIEW__</p>
      </section>

      <!-- ★ 新規追加：戦術的な見どころ -->
      <section class="lp-section lp-tactical">
        <h2><i class="fas fa-chess"></i> 戦術的な見どころ</h2>
__TACTICAL_POINTS__
      </section>

      <!-- ★ 新規追加：観戦のポイント -->
      <section class="lp-section lp-watching">
        <h2><i class="fas fa-binoculars"></i> 観戦のポイント</h2>
__WATCHING_POINTS__
      </section>

__FINAL_PATH_SECTION__

__PAST_CHAMPIONS_SECTION__

__LEAGUE_CHRONICLE_SECTION__

__AD_SLOT_2__
      <section class="lp-section lp-faq">
        <h2><i class="fas fa-question-circle"></i> よくある質問</h2>
__FAQ_HTML__
      </section>

      <section class="lp-section">
        <h2><i class="fas fa-trophy"></i> 関連リーグ</h2>
        <p class="lp-section-desc">
          高円宮杯 U-18 サッカーリーグの他のカテゴリ・地域のリーグ順位表もご覧いただけます。
        </p>
        <div class="lp-related-leagues">
__RELATED_LEAGUES__
        </div>
      </section>

      <section class="lp-section">
        <h2>関連リンク</h2>
        <ul class="lp-related-links">
          <li><a href="/">全国の高校サッカー順位表トップ</a></li>
          <li><a href="/leagues/">リーグ一覧トップ</a></li>
          <li><a href="/blog/posts/premier-league-guide-2026/">プレミアリーグとは？仕組み・昇格降格・ファイナルを解説</a></li>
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
        データ出典：JFA（日本サッカー協会）、各都道府県・地域サッカー協会、各高校・クラブ公式情報。最新情報は各公式サイトをご確認ください。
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


def build_league_ai_summary(label, sorted_teams):
    """リーグページH1直下のAI引用向け一文要約。毎日の順位データから自動生成。"""
    played_teams = [t for t in sorted_teams if (t.get("played", 0) or 0) > 0]
    if not played_teams:
        return ""

    d = date.today()
    date_str = f"{d.year}年{d.month}月{d.day}日"

    leaders = played_teams[:3]
    medals = ["首位", "2位", "3位"]
    parts = []
    for i, t in enumerate(leaders):
        name = html_escape(t.get("name", ""))
        pts = t.get("points", 0) or 0
        parts.append(f"{medals[i]}「{name}」（勝点{pts}）")
    body = (
        f"【{date_str}時点】{html_escape(label)}（U-18 高校サッカー）の順位は、"
        + "、".join(parts)
        + f"。全{len(sorted_teams)}チーム、順位は毎日自動更新。"
    )

    style = (
        "margin:0 0 18px;padding:12px 16px;background:var(--bg-light,#f1f5fb);"
        "border-left:4px solid var(--primary-color,#1e40af);border-radius:0 8px 8px 0;"
        "font-size:0.95rem;line-height:1.8;"
    )
    return f'      <p class="lp-lead-summary" style="{style}">{body}</p>\n'

def generate_league_page(league_name, slug, label, category, description, season_overview, teams, tactical_points, watching_points):
    """個別リーグページの HTML を生成"""
    canonical = f"{DOMAIN}/leagues/{slug}/"
    sorted_teams = sorted(teams, key=lambda t: t.get("leagueRank") or t.get("rank") or 99)
    team_count = len(sorted_teams)
    category_label = "全国最上位（プレミア）" if category == "premier" else "地域上位（プリンス）"

    # 昇格圏・降格圏（data/league_zones.yml に定義があるリーグだけ色が付く）
    zone_map = resolve_zones(slug, sorted_teams, ALL_TEAMS) if sorted_teams else {}
    zone_legend_html = render_zone_legend_html(slug, zone_map)

    if sorted_teams:
        team_rows = "\n".join(
            render_team_row_for_league(t, i + 1, zone_map.get(i + 1))
            for i, t in enumerate(sorted_teams)
        )
    else:
        team_rows = (
            '        <tr><td colspan="11" style="text-align:center;padding:30px;color:#888;">'
            'このリーグのデータはまだ登録されていません</td></tr>'
        )

    # === SEO最適化：GSC実検索キーワードに対応 ===
    year_label = date.today().year

    # 上位2チームをタイトル用の強豪校として抽出（「高校」「高等学校」は省略）
    top_team_names = []
    for t in sorted_teams[:2]:
        nm = (t.get("name") or "").strip()
        if not nm:
            continue
        nm_short = nm.replace("高等学校", "").replace("高校", "")
        top_team_names.append(nm_short)
    top_teams_str = "・".join(top_team_names)

    # カテゴリ別のSEOプレフィックス
    if category == "premier":
        seo_prefix = "高円宮杯U-18"
        league_role = "U-18高校サッカー全国最高峰リーグ"
    else:
        seo_prefix = "高円宮杯U-18"
        league_role = "プレミアリーグ参入を懸けた地域最上位リーグ"

    # title 生成
    # ★ プレミアはGSC高頻度クエリ「プレミアリーグwest 順位」(スペースなし)と完全一致させる
    if category == "premier":
        # label「プレミアリーグ WEST/EAST」の空白を除去
        label_compact = label.replace(" ", "")
        if top_teams_str and team_count > 0:
            title = (
                f"{label_compact} 順位表【{year_label}最新】"
                f"｜{top_teams_str}ほか全{team_count}チーム（高円宮杯JFA U-18）"
            )
        else:
            title = (
                f"{label_compact} 順位表【{year_label}最新】"
                f"｜高円宮杯JFA U-18 高校サッカー"
            )
    elif slug in PRINCE_COMPACT_TITLE_SLUGS:
        # プレミアと同じ型（label「プリンスリーグ 関東 2部」の空白を除去＝検索語「プリンスリーグ関東2部」と一致）
        label_compact = label.replace(" ", "")
        if top_teams_str and team_count > 0:
            title = (
                f"{label_compact} 順位表【{year_label}最新】"
                f"｜{top_teams_str}ほか全{team_count}チーム（高円宮杯JFA U-18）"
            )
        else:
            title = (
                f"{label_compact} 順位表【{year_label}最新】"
                f"｜高円宮杯JFA U-18 高校サッカー"
            )
    else:
        # プリンスはこれまで通り（label にスペースを含むが、地域名なので問題なし）
        if top_teams_str and team_count > 0:
            title = (
                f"【{year_label}最新】{seo_prefix}{label} 順位表"
                f" | {top_teams_str}など全{team_count}チーム"
            )
        else:
            title = f"【{year_label}最新】{seo_prefix}{label} 順位表 | U-18高校サッカー"

    # description_short（meta description）
    notable_phrase = f"{top_teams_str}など" if top_teams_str else ""
    if category == "premier":
        label_compact = label.replace(" ", "")
        description_short = (
            f"{label_compact}（U-18 高校サッカー全国最高峰）{year_label}年の最新順位を毎日自動更新中。"
            f"{notable_phrase}全{team_count}チームの勝点・得失点差・全試合結果と、"
            f"プレミアファイナル進出争いをワンクリックで確認。"
        )
    else:
        description_short = (
            f"{label}の最新順位・試合結果を毎日自動更新しています。"
            f"{notable_phrase}全{team_count}チームのU-18高校サッカーの勝点・得失点差・全日程を一覧で確認。"
            f"{league_role}の昇格・降格争いの最新動向まで、ワンクリックでチェックできます。"
        )

    description_long = description + f"現在 <strong>{team_count}チーム</strong> が所属しています。"
    # プレミアEAST/WESTの場合はファイナルページへの導線を追加
    if slug in ("premier-east", "premier-west"):
        description_long += (
            ' <a href="/leagues/premier-final/" '
            'style="color:var(--accent-color,#2563eb); font-weight:600; text-decoration:underline;">'
            '🏆 歴代ファイナル結果はこちら</a>'
        )
    keywords = (
        f"{label},{label}順位,{label}順位表,{label}{year_label},"
        f"高円宮杯,高円宮杯JFA,U-18,U18,高校サッカー,クラブユース,"
        f"順位,成績,試合結果,日程,得点ランキング,"
        f"プレミアリーグ,プリンスリーグ,プレミアリーグ高校,プリンスリーグ高校"
    )

    breadcrumb = json.dumps(render_breadcrumb_schema(label, slug), ensure_ascii=False, indent=2)
    league_schema = json.dumps(render_league_schema(label, slug, description, sorted_teams), ensure_ascii=False, indent=2)
    itemlist = render_itemlist_schema(sorted_teams, label, slug)
    if itemlist:
        itemlist_json = json.dumps(itemlist, ensure_ascii=False, indent=2)
    else:
        itemlist_json = json.dumps({
            "@context": "https://schema.org", "@type": "ItemList",
            "name": f"{label} 順位表 (準備中)", "itemListElement": []
        }, ensure_ascii=False, indent=2)

    faqs = build_faqs(label, sorted_teams, slug, category)
    faq_schema = json.dumps(render_faq_schema(faqs), ensure_ascii=False, indent=2)
    faq_html = render_faq_html(faqs)

    pref_distribution = render_pref_distribution_html(sorted_teams, slug)
    related_leagues = render_related_leagues_html(slug, category)
    past_champions_html = render_past_champions_html(slug)

    # リーグ全史（data/league_history_full.yml があるリーグだけ出力される）
    chronicle_html = render_league_chronicle_html(slug, label)

    # 全史セクションを出すリーグでは「過去5年の優勝校」は重複するので出さない
    # （全史の無いリーグでは今まで通り表示する）
    if chronicle_html or not past_champions_html:
        past_champions_section = ""
    else:
        past_champions_section = (
            '      <section class="lp-section lp-past-champions">\n'
            '        <h2><i class="fas fa-trophy"></i> 過去5年の優勝校</h2>\n'
            f'{past_champions_html}\n'
            '      </section>'
        )
    if chronicle_html:
        # 見出しは「1部」「2部」ではなくリーグ系統の名前（例: プリンスリーグ北信越）を使う。
        # 全史は1部・2部で共通の内容だから。
        family = LEAGUE_HISTORY_FULL.get(slug, {})
        chronicle_label = family.get("label") or label
        chronicle_section = (
            '      <section class="lp-section lp-chronicle" id="chronicle">\n'
            f'        <h2><i class="fas fa-landmark"></i> {html_escape(chronicle_label)}の歴史</h2>\n'
            f'{chronicle_html}\n'
            '      </section>'
        )
    else:
        chronicle_section = ""
    featured_teams_html = render_featured_teams_html(sorted_teams, label)
    league_stats_html = render_league_stats_html(sorted_teams, label)
    cross_table_html = render_cross_table_html(slug)
    # 順位表の直上に「直近の試合結果（第N節）＋次節の日程」を出す。
    # データは戦績表と同じ data/league_matches/<slug>.json を再利用（2026-08-29新設）。
    recent_results_html = render_recent_results_html(
        slug, link_fn=render_team_name_with_link
    )
    # [2026-09-28 Kei決定] リーグページは「3得点以上のうち上位20名」を載せる。
    # 2得点以上を全員（limit=60）だと人数が多くなりすぎるため。JSON側は2得点以上のまま作る
    # （home_pickup.py など他の読み手があるので、データの基準は動かさない＝表示のルールだけここで決める）。
    # 20位の同点の途中で切れることは了承済み。その代わり注記（JSONの note の先頭1文）で明示する
    # （プレミアは fetch_jfa.py の write_scorers、プリンスは data/scorers/prince-*.json の note）。
    # 県ページは長大なJSONを持つので既定のまま。
    scorer_ranking_html = render_scorer_ranking_html(slug, limit=20, min_goals=3)
    
    # [2026-09-20] プレミアEAST/WESTだけ、英語の順位表ページへの案内を1行。
    #   ⚠️ hreflang は付けない。英語ページは2リーグを1ページにまとめ、日程・得点者を
    #      持たないので、日本語ページと1対1の翻訳ではない（同じページの別言語版ではない）。
    en_link = ""
    if slug in ("premier-east", "premier-west"):
        en_link = ('\n      <p lang="en" style="font-size:0.9rem;margin:12px 0;">🌐 English: '
                   '<a href="/en/premier-league/">Japan U-18 Premier League standings in English</a></p>\n')

    # [2026-10-06] プリンス13リーグは、リード文の直後に英語のプリンス順位表（同じ slug のアンカー）への1行。
    #   プレミアの en_link は従来どおり「ファイナルへの道」の前（位置は動かさない）。旧 prince-kansai は対象外。
    en_link_top = ""
    if slug.startswith("prince-") and slug != "prince-kansai":
        en_link_top = ('      <p lang="en" style="font-size:0.9rem;margin:12px 0;">🌐 English: '
                       f'<a href="/en/prince-leagues/#{slug}">Prince League standings in English</a></p>\n')

    # プレミアEAST/WESTのみ「プレミアファイナルへの道」セクション
    if slug == "premier-east":
        final_path_section = en_link + """
      <section class="lp-section lp-final-path" style="background:linear-gradient(135deg, #fef3c7, #fbbf24); border-radius:12px; padding:24px; margin:24px 0; border:2px solid #f59e0b;">
        <h2 style="color:#92400e; margin-top:0;"><i class="fas fa-trophy"></i> プレミアファイナルへの道</h2>
        <p style="color:#78350f; line-height:1.8;">
          プレミアリーグEASTの1位は、毎年12月開催の<strong>プレミアファイナル</strong>で
          プレミアリーグWEST 1位と対戦し、<strong>全国王者</strong>を決定します。
        </p>
        <p style="color:#78350f; line-height:1.8;">
          直近のEAST代表：<br>
          <strong>2025: 鹿島アントラーズユース</strong>（→PK勝ちで全国優勝🏆）<br>
          2024: 横浜FCユース / 2023: 青森山田 / 2022: 川崎フロンターレU-18 / 2021: 青森山田
        </p>
        <p style="margin-top:16px; text-align:center;">
          <a href="/leagues/premier-final/" style="background:#92400e; color:white; padding:12px 28px; border-radius:8px; text-decoration:none; font-weight:600; display:inline-block;">
            🏆 歴代ファイナル結果を見る
          </a>
        </p>
      </section>
"""
    elif slug == "premier-west":
        final_path_section = en_link + """
      <section class="lp-section lp-final-path" style="background:linear-gradient(135deg, #fef3c7, #fbbf24); border-radius:12px; padding:24px; margin:24px 0; border:2px solid #f59e0b;">
        <h2 style="color:#92400e; margin-top:0;"><i class="fas fa-trophy"></i> プレミアファイナルへの道</h2>
        <p style="color:#78350f; line-height:1.8;">
          プレミアリーグWESTの1位は、毎年12月開催の<strong>プレミアファイナル</strong>で
          プレミアリーグEAST 1位と対戦し、<strong>全国王者</strong>を決定します。
        </p>
        <p style="color:#78350f; line-height:1.8;">
          直近のWEST代表：<br>
          <strong>2025: ヴィッセル神戸U-18</strong><br>
          2024: 大津高校（→全国優勝🏆）/ 2023: サンフレッチェ広島F.C.ユース / 2022: サガン鳥栖U-18 / 2021: サンフレッチェ広島F.C.ユース
        </p>
        <p style="margin-top:16px; text-align:center;">
          <a href="/leagues/premier-final/" style="background:#92400e; color:white; padding:12px 28px; border-radius:8px; text-decoration:none; font-weight:600; display:inline-block;">
            🏆 歴代ファイナル結果を見る
          </a>
        </p>
      </section>
"""
    else:
        final_path_section = ""

    # ★ Phase D-3: プレミアリーグの場合のみチームリンク案内を表示
    if category == "premier":
        profile_notice = (
            '<div class="profile-notice">\n'
            '  <i class="fas fa-info-circle"></i>\n'
            '  <span>青色のチーム名（例：<strong>青森山田高校 ›</strong>）は'
            '<strong>クリックでチーム詳細ページ</strong>に移動できます。'
            '歴史・OB選手・育成哲学などをまとめています。</span>\n'
            '</div>'
        )
    else:
        profile_notice = ""
    
    return (
        LEAGUE_PAGE_TEMPLATE
        .replace("__GA_ID__", GA_ID)
        .replace("__ADSENSE__", ADSENSE_CLIENT)
        .replace("__TITLE__", html_escape(title))
        .replace("__DESCRIPTION__", html_escape(description_short))
        .replace("__KEYWORDS__", html_escape(keywords))
        .replace("__CANONICAL__", canonical)
        .replace("__SCHEMA_BREADCRUMB__", breadcrumb)
        .replace("__SCHEMA_LEAGUE__", league_schema)
        .replace("__SCHEMA_ITEMLIST__", itemlist_json)
        .replace("__SCHEMA_FAQ__", faq_schema)
        .replace("__LEAGUE_LABEL__", html_escape(label))
        .replace("__AI_SUMMARY__", build_league_ai_summary(label, sorted_teams) + render_past_seasons(f"leagues/{slug}"))
        .replace("__DESCRIPTION_LONG__", description_long)
        .replace("__TEAM_COUNT__", str(team_count))
        .replace("__CATEGORY_LABEL__", html_escape(category_label))
        .replace("__TEAM_ROWS__", team_rows)
        .replace("__ZONE_LEGEND__", zone_legend_html)
        .replace("__RECENT_RESULTS__", recent_results_html)
        .replace("__CROSS_TABLE__", cross_table_html)
        .replace("__SCORER_RANKING__", scorer_ranking_html)
        .replace("__FEATURED_TEAMS__", featured_teams_html)
        .replace("__LEAGUE_STATS__", league_stats_html)
        .replace("__PREF_DISTRIBUTION__", pref_distribution)
        .replace("__FAQ_HTML__", faq_html)
        .replace("__RELATED_LEAGUES__", related_leagues)
        .replace("__PAST_CHAMPIONS_SECTION__", past_champions_section)
        .replace("__LEAGUE_CHRONICLE_SECTION__", chronicle_section)
        .replace("__FINAL_PATH_SECTION__", final_path_section)
        .replace("__EN_LINK_TOP__", en_link_top)
        .replace("__SEASON_OVERVIEW__", html_escape(season_overview))
        .replace("__PROFILE_NOTICE__", profile_notice)
        .replace("__TACTICAL_POINTS__", tactical_points) 
        .replace("__WATCHING_POINTS__", watching_points)
        .replace("__AD_SLOT_1__", render_ad_block(indent="      "))
        .replace("__AD_SLOT_2__", render_ad_block(indent="      "))
    )

def render_premier_final_card(final):
    """1年分のファイナル結果カードHTMLを生成"""
    year = final.get("year", "")
    date_str = final.get("date", "")
    venue = final.get("venue", "")
    east = final.get("east_winner", {})
    west = final.get("west_winner", {})
    score = final.get("score", "")
    pk = final.get("pk", "")
    champion = final.get("champion", {})
    note = final.get("note", "")
    cancelled = final.get("cancelled", False)

    def team_link(t):
        if t.get("pref"):
            return f'<a href="/prefectures/{t["pref"]}/" style="color:var(--accent-color, #2563eb); text-decoration:none; font-weight:600;">{html_escape(t.get("team", ""))}</a>'
        return html_escape(t.get("team", ""))

    east_html = team_link(east)
    west_html = team_link(west)

    if cancelled:
        match_section = f"""
        <div style="text-align:center; padding:24px 0;">
          <div style="font-size:1.2em;">{east_html} <span style="color:#888; margin:0 12px;">vs</span> {west_html}</div>
          <div style="margin-top:16px; padding:8px 16px; background:#fee2e2; color:#991b1b; display:inline-block; border-radius:6px; font-weight:600;">⚠️ ファイナル中止</div>
        </div>
        """
        champion_html = ""
    else:
        pk_html = f' <span style="font-size:0.65em; color:#666;">(PK {pk})</span>' if pk else ""
        match_section = f"""
        <div style="display:flex; align-items:center; justify-content:center; gap:16px; padding:24px 0; flex-wrap:wrap;">
          <div style="flex:1; text-align:right; min-width:140px; font-size:1.1em;">{east_html}</div>
          <div style="font-size:1.8em; font-weight:700; color:var(--accent-color, #2563eb); padding:0 12px;">{score}{pk_html}</div>
          <div style="flex:1; text-align:left; min-width:140px; font-size:1.1em;">{west_html}</div>
        </div>
        """
        champ_team = champion.get("team", "")
        champ_pref = champion.get("pref", "")
        if champ_team and champ_pref:
            champion_html = f"""
            <div style="text-align:center; padding:14px; background:linear-gradient(135deg, #fde68a, #fbbf24); border-radius:8px; font-weight:700; color:#7c2d12;">
              🏆 全国優勝：<a href="/prefectures/{champ_pref}/" style="color:#7c2d12; text-decoration:none; border-bottom:1px dotted #7c2d12;">{html_escape(champ_team)}</a>
            </div>
            """
        else:
            champion_html = ""

    note_html = f'<p style="margin-top:12px; font-size:0.95em; color:var(--text-light, #6b7280);">{html_escape(note)}</p>' if note else ""

    return f"""
    <article class="premier-final-card" style="background:var(--bg-card, #ffffff); border-radius:12px; padding:24px; margin-bottom:24px; box-shadow:0 1px 4px rgba(0,0,0,0.08);">
      <header style="display:flex; align-items:baseline; justify-content:space-between; margin-bottom:8px; flex-wrap:wrap; gap:8px; border-bottom:2px solid var(--accent-color, #2563eb); padding-bottom:12px;">
        <h2 style="margin:0; font-size:1.5em; color:var(--accent-color, #2563eb);">{year}年大会</h2>
        <span style="font-size:0.9em; color:var(--text-light, #6b7280);">📅 {html_escape(date_str)}　📍 {html_escape(venue)}</span>
      </header>
      {match_section}
      {champion_html}
      {note_html}
    </article>
    """


def generate_premier_final_page():
    """プレミアファイナル歴代結果ページを生成"""
    data = PREMIER_FINAL_HISTORY
    finals = sorted(data.get("finals", []), key=lambda x: -int(x.get("year", 0)))
    if not finals:
        print("⚠️ プレミアファイナルデータが空。ページ生成スキップ")
        return

    year_label = date.today().year
    title = f"【{year_label}最新】高円宮杯U-18プレミアリーグ ファイナル 歴代結果 | 全国優勝校"
    description = (
        "高円宮杯JFA U-18 サッカープレミアリーグ ファイナル（決勝戦）の歴代結果を網羅。"
        "EAST/WEST 各リーグ1位の対戦記録、全国優勝校、試合スコアを過去5年分掲載。"
    )
    canonical = f"{DOMAIN}/leagues/premier-final/"
    keywords = (
        f"プレミアリーグファイナル,プレミアリーグ決勝,高円宮杯ファイナル,"
        f"U-18,U18,高校サッカー,全国優勝,歴代優勝校,プレミア東西決勝,{year_label}"
    )

    # 構造化データ（BreadcrumbList + WebPage）※他リーグページと同様にJSON-LDを完備
    schema_breadcrumb = json.dumps({
        "@context": "https://schema.org",
        "@type": "BreadcrumbList",
        "itemListElement": [
            {"@type": "ListItem", "position": 1, "name": "ホーム", "item": f"{DOMAIN}/"},
            {"@type": "ListItem", "position": 2, "name": "リーグ一覧", "item": f"{DOMAIN}/leagues/"},
            {"@type": "ListItem", "position": 3, "name": "プレミアリーグ ファイナル", "item": canonical},
        ],
    }, ensure_ascii=False, indent=2)
    schema_webpage = json.dumps({
        "@context": "https://schema.org",
        "@type": "WebPage",
        "name": title,
        "description": description,
        "url": canonical,
        "inLanguage": "ja",
        "isPartOf": {
            "@type": "WebSite",
            "name": "高校サッカー順位確認システム",
            "url": f"{DOMAIN}/",
        },
    }, ensure_ascii=False, indent=2)

    # カード群を構築
    cards_html = "\n".join(render_premier_final_card(f) for f in finals)

    # 最多優勝校カウント
    champion_counter = {}
    for f in finals:
        if f.get("cancelled"):
            continue
        c = f.get("champion", {})
        team_name = c.get("team", "")
        if team_name:
            champion_counter[team_name] = champion_counter.get(team_name, 0) + 1

    if champion_counter:
        top_champions = sorted(champion_counter.items(), key=lambda x: -x[1])
        ranking_items = "\n".join(
            f'<li style="padding:8px 0; border-bottom:1px solid var(--border-color, #e5e7eb);"><strong>{html_escape(t)}</strong>：{n}回優勝</li>'
            for t, n in top_champions
        )
        ranking_html = f"""
        <section class="lp-section">
          <h2><i class="fas fa-medal"></i> 過去15年 最多優勝校</h2>
          <ul style="list-style:none; padding:0;">{ranking_items}</ul>
        </section>
        """
    else:
        ranking_html = ""

    page_html = f"""<!DOCTYPE html>
<html lang="ja">
<head>
  <script async src="https://www.googletagmanager.com/gtag/js?id={GA_ID}"></script>
  <script>
    window.dataLayer = window.dataLayer || [];
    function gtag(){{dataLayer.push(arguments);}}
    gtag('js', new Date());
    gtag('config', '{GA_ID}');
  </script>
  <script async src="https://pagead2.googlesyndication.com/pagead/js/adsbygoogle.js?client={ADSENSE_CLIENT}" crossorigin="anonymous"></script>
  <meta name="google-adsense-account" content="{ADSENSE_CLIENT}">
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>{html_escape(title)}</title>
  <meta name="description" content="{html_escape(description)}">
  <meta name="keywords" content="{html_escape(keywords)}">
  <meta name="robots" content="index, follow, max-image-preview:large, max-snippet:-1, max-video-preview:-1">
  <link rel="canonical" href="{canonical}">
  <meta property="og:type" content="website">
  <meta property="og:site_name" content="高校サッカー順位確認システム">
  <meta property="og:title" content="{html_escape(title)}">
  <meta property="og:description" content="{html_escape(description)}">
  <meta property="og:url" content="{canonical}">
  <meta property="og:image" content="https://u18-soccer.com/og-image.png">
  <meta property="og:image:width" content="1200">
  <meta property="og:image:height" content="630">
  <meta property="og:locale" content="ja_JP">
  <meta name="twitter:card" content="summary_large_image">
  <meta name="twitter:site" content="@DrKazuSoccer">
  <meta name="twitter:creator" content="@DrKazuSoccer">
  <meta name="twitter:title" content="{html_escape(title)}">
  <meta name="twitter:description" content="{html_escape(description)}">
  <meta name="twitter:image" content="https://u18-soccer.com/og-image.png">
  <link rel="icon" type="image/png" sizes="32x32" href="/favicon-32x32.png">
  <link rel="icon" type="image/png" sizes="16x16" href="/favicon-16x16.png">
  <link rel="apple-touch-icon" sizes="180x180" href="/apple-touch-icon.png">
  <meta name="theme-color" content="#1e40af">
  <script type="application/ld+json">
{schema_breadcrumb}
  </script>
  <script type="application/ld+json">
{schema_webpage}
  </script>
  <link rel="preconnect" href="https://fonts.googleapis.com">
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
  <link href="https://fonts.googleapis.com/css2?family=Noto+Sans+JP:wght@400;500;600;700&display=swap" rel="stylesheet">
  <link rel="stylesheet" href="https://cdn.jsdelivr.net/npm/@fortawesome/fontawesome-free@6.4.0/css/all.min.css">
  <link rel="stylesheet" href="/css/style.css">
  <script>
    (function() {{
      try {{
        var t = localStorage.getItem('theme');
        if (t === 'light' || t === 'dark') {{
          document.documentElement.setAttribute('data-theme', t);
        }}
      }} catch (e) {{}}
    }})();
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
          <a href="/leagues/" class="nav-link"><i class="fas fa-trophy"></i> リーグ一覧</a>
          <a href="/blog/" class="nav-link"><i class="fas fa-newspaper"></i> ブログ</a>
          <a href="/en/" class="nav-link" lang="en" aria-label="English"><i class="fas fa-globe"></i> English</a>
        </nav>
      </div>
    </div>
  </header>
  <main class="main-content">
    <div class="container">
      <nav class="breadcrumb" aria-label="パンくずリスト">
        <a href="/">ホーム</a>
        <span class="breadcrumb__sep">›</span>
        <a href="/leagues/">リーグ一覧</a>
        <span class="breadcrumb__sep">›</span>
        <span aria-current="page">プレミアファイナル</span>
      </nav>
      <h1 class="lp-title">高円宮杯U-18 プレミアリーグ ファイナル 歴代結果</h1>
      <p class="lp-intro">
        高円宮杯JFA U-18 サッカープレミアリーグの<strong>ファイナル（決勝戦）</strong>の歴代結果をまとめています。
        EAST/WEST 各リーグ1位の対戦記録、全国優勝校、試合スコア、PK決着まで過去5年分を網羅。
        EASTとWESTの優勝チームが全国一を決める試合の記録です。
      </p>
      <div class="premier-finals-list" style="margin:32px 0;">
        {cards_html}
      </div>
      {ranking_html}
      <section class="lp-section">
        <h2><i class="fas fa-circle-question"></i> プレミアファイナルとは——「もうひとつの日本一」</h2>
        <p style="line-height:1.9;">
          高校年代の「日本一」と聞くと、多くの人は冬の全国高校サッカー選手権を思い浮かべます。しかしもうひとつ、
          <strong>1年間のリーグ戦を勝ち抜いた者どうしが激突する日本一決定戦</strong>があります。それがプレミアリーグ ファイナルです。
          全国を東西に分けたプレミアリーグEAST・WESTの<strong>各1位チームが、リーグ最終節の後（例年12月中旬）に一発勝負</strong>で対戦し、
          その年の高校年代リーグ王者を決めます。
        </p>
        <p style="line-height:1.9;">
          選手権が「負けたら終わり」のトーナメントで勝ち上がった代表校の頂点を決めるのに対し、ファイナルは
          <strong>4月から12月まで約20試合を戦い抜いた末の1位どうしの対戦</strong>。Jクラブユースと高体連（高校の部活）の強豪が
          同じ土俵で戦うプレミアリーグの性格上、「ユース最強 vs 高校最強」の構図になる年も多く、
          スカウトや育成関係者が最も注目する一戦とも言われます。出場権を争う下部リーグとの入れ替えは
          <a href="/tournaments/promotion-playoff-2026/">プレミアリーグ参入戦</a>で行われます。
        </p>
        <details style="margin:10px 0;"><summary style="cursor:pointer;font-weight:600;">Q. プレミアファイナルに出場するにはどうすればよいですか？</summary>
        <p style="margin:10px 0 4px;line-height:1.8;">プレミアリーグEASTまたはWEST（各12チーム）で年間1位になることが唯一の条件です。EAST・WESTの現在の順位は下の関連リーグからご覧いただけます。</p></details>
        <details style="margin:10px 0;"><summary style="cursor:pointer;font-weight:600;">Q. 選手権やインターハイとは何が違うのですか？</summary>
        <p style="margin:10px 0 4px;line-height:1.8;">選手権・インターハイは高体連（高校の部活）だけが出場するトーナメントですが、プレミアリーグにはJクラブのユースチームも参加します。ファイナルは、その混成リーグを勝ち抜いた東西王者による「リーグ戦の日本一決定戦」です。</p></details>
        <details style="margin:10px 0;"><summary style="cursor:pointer;font-weight:600;">Q. 直近のファイナルの結果は？</summary>
        <p style="margin:10px 0 4px;line-height:1.8;">上の歴代結果一覧をご覧ください。2026年大会はEAST王者・流通経済大柏 × WEST王者・ヴィッセル神戸U-18（12月20日・埼玉スタジアム２００２）に決定しました。詳細は<a href="/tournaments/premier-final-2026/">プレミアファイナル2026特設ページ</a>をご覧ください。</p></details>
      </section>
      <section class="lp-section">
        <h2><i class="fas fa-trophy"></i> 関連リーグ</h2>
        <p class="lp-section-desc">プレミアリーグEAST/WESTの現在の順位はこちら：</p>
        <div class="lp-related-leagues">
          <a href="/leagues/premier-east/" class="lp-related-league-btn">プレミアリーグ EAST</a>
          <a href="/leagues/premier-west/" class="lp-related-league-btn">プレミアリーグ WEST</a>
        </div>
      </section>
      <section class="lp-section">
        <h2>関連リンク</h2>
        <ul class="lp-related-links">
          <li><a href="/">全国の高校サッカー順位表トップ</a></li>
          <li><a href="/leagues/">リーグ一覧トップ</a></li>
          <li><a href="/about.html">運営者情報</a></li>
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
        データ出典：JFA（日本サッカー協会）公式記録、Wikipedia等。最新情報は公式サイトをご確認ください。
      </p>
    </div>
  </footer>
  <script src="/js/main.js" defer></script>
</body>
</html>"""

    # ファイル書き出し
    output_path = Path(__file__).parent.parent / "leagues" / "premier-final" / "index.html"
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(page_html, encoding="utf-8")
    print(f"✅ プレミアファイナルページ生成: {output_path}")

# ============================================================
# リーグ一覧ハブページ
# ============================================================
LEAGUE_INDEX_TEMPLATE = """<!DOCTYPE html>
<html lang="ja">
<head>
  <script async src="https://www.googletagmanager.com/gtag/js?id=__GA_ID__"></script>
  <script>
    window.dataLayer = window.dataLayer || [];
    function gtag(){dataLayer.push(arguments);}
    gtag('js', new Date());
    gtag('config', '__GA_ID__');
  </script>
  <script async src="https://pagead2.googlesyndication.com/pagead/js/adsbygoogle.js?client=__ADSENSE__"
          crossorigin="anonymous"></script>
  <meta name="google-adsense-account" content="__ADSENSE__">

  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">

  <title>リーグ一覧 | 高円宮杯 JFA U-18 サッカープレミア・プリンスリーグ全国順位表</title>
  <meta name="description" content="高円宮杯 JFA U-18 サッカーリーグ全カテゴリの順位表を一括確認できます。全国最高峰のプレミアリーグEAST/WEST、地域のプリンスリーグ9地域、各都道府県の1部リーグまで、所属チーム・勝点・得失点差・最新順位を毎日自動更新。気になるチームの全国でのレベルを横断的にチェックできます。">
  <meta name="keywords" content="高円宮杯,U-18,プレミアリーグ,プリンスリーグ,高校サッカー,順位,リーグ一覧">
  <meta name="robots" content="index, follow, max-image-preview:large, max-snippet:-1, max-video-preview:-1">
  <link rel="canonical" href="https://u18-soccer.com/leagues/">

  <meta property="og:type" content="website">
  <meta property="og:site_name" content="高校サッカー順位確認システム">
  <meta property="og:title" content="リーグ一覧 | U-18 高校サッカー全リーグ順位表">
  <meta property="og:description" content="プレミア・プリンスリーグ全カテゴリの順位を一覧表示">
  <meta property="og:url" content="https://u18-soccer.com/leagues/">
  <meta property="og:image" content="https://u18-soccer.com/og-image.png">
  <meta property="og:locale" content="ja_JP">

  <link rel="icon" type="image/png" sizes="32x32" href="/favicon-32x32.png">
  <link rel="apple-touch-icon" sizes="180x180" href="/apple-touch-icon.png">
  <link rel="manifest" href="/site.webmanifest">
  <meta name="theme-color" content="#1e40af">

  <script type="application/ld+json">
__SCHEMA_BREADCRUMB__
  </script>

  <link rel="preconnect" href="https://fonts.googleapis.com">
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
  <link href="https://fonts.googleapis.com/css2?family=Noto+Sans+JP:wght@400;500;600;700&display=swap" rel="stylesheet">
  <link rel="stylesheet" href="https://cdn.jsdelivr.net/npm/@fortawesome/fontawesome-free@6.4.0/css/all.min.css">
  <link rel="stylesheet" href="/css/style.css">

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
          <a href="/blog/" class="nav-link"><i class="fas fa-newspaper"></i> ブログ</a>
          <a href="/en/" class="nav-link" lang="en" aria-label="English"><i class="fas fa-globe"></i> English</a>
        </nav>
      </div>
    </div>
  </header>

  <main class="main-content">
    <div class="container">
      <nav class="breadcrumb" aria-label="パンくずリスト">
        <a href="/">ホーム</a>
        <span class="breadcrumb__sep">›</span>
        <span aria-current="page">リーグ一覧</span>
      </nav>

      <h1 class="lp-title">高円宮杯 JFA U-18 サッカーリーグ 一覧</h1>

      <p class="lp-intro">
        高円宮杯 JFA U-18 サッカーリーグは、日本サッカー協会主催の U-18（高校生年代）向けリーグ戦です。
        全国規模の<strong>プレミアリーグ</strong>、9地域の<strong>プリンスリーグ</strong>、各都道府県の<strong>都道府県リーグ</strong>という
        ピラミッド構造になっています。本ページではプレミア・プリンス各リーグの最新順位表ページへリンクしています。
      </p>
      <p class="prh-entry" style="margin:4px 0 16px;"><a href="/leagues/promotion-relegation/" style="display:block;padding:9px 14px;border:1.5px solid var(--accent-color,#2563eb);border-radius:10px;background:var(--bg-white,#fff);color:var(--accent-color,#2563eb);text-decoration:none;font-weight:600;font-size:.92em;line-height:1.55;"><i class="fas fa-right-left"></i> 昇格・降格まとめ ― プレミア・プリンスの入れ替わりを年ごとに見る（2021年〜）</a></p>

      <section class="lp-section">
        <h2><i class="fas fa-star"></i> プレミアリーグ（全国最上位）</h2>
        <p class="lp-section-desc">
          全国を東日本・西日本の2地域に分け、各12チームで構成される最上位リーグです。
        </p>
        <div class="lp-league-cards">
__PREMIER_CARDS__
        </div>
      </section>

      <section class="lp-section">
        <h2><i class="fas fa-medal"></i> プリンスリーグ（9地域）</h2>
        <p class="lp-section-desc">
          全国9地域それぞれで開催される、プレミアリーグの次のカテゴリーのリーグ。上位のチームは、プレミアリーグ参入プレーオフへの出場をかけて戦います。
        </p>
        <div class="lp-league-cards">
__PRINCE_CARDS__
        </div>
      </section>

      <section class="lp-section">
        <h2>関連リンク</h2>
        <ul class="lp-related-links">
          <li><a href="/leagues/promotion-relegation/">昇格・降格まとめ（プレミア・プリンスの入れ替わりとプレーオフ結果）</a></li>
          <li><a href="/">全国の高校サッカー順位表トップ</a></li>
          <li><a href="/#search">チーム名で検索</a></li>
          <li><a href="/about.html">運営者情報</a></li>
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
    </div>
  </footer>
  <script src="/js/main.js" defer></script>
</body>
</html>
"""


def render_league_card(slug, label, team_count, description):
    """リーグカード HTML"""
    return (
        f'          <a href="/leagues/{slug}/" class="lp-league-card">\n'
        f'            <div class="lp-league-card__title">{html_escape(label)}</div>\n'
        f'            <div class="lp-league-card__count">所属 {team_count}チーム</div>\n'
        f'            <div class="lp-league-card__desc">{html_escape(description[:80])}...</div>\n'
        f'          </a>'
    )


def generate_index_page(teams_by_league):
    """リーグ一覧ハブページ"""
    premier_cards = []
    prince_cards = []
    for league_name, (slug, label, category, description, season_overview, tactical_points, watching_points) in LEAGUE_DEFS.items():
        teams = teams_by_league.get(league_name, [])
        card = render_league_card(slug, label, len(teams), description)
        if category == "premier":
            premier_cards.append(card)
        else:
            prince_cards.append(card)

    breadcrumb = json.dumps({
        "@context": "https://schema.org",
        "@type": "BreadcrumbList",
        "itemListElement": [
            {"@type": "ListItem", "position": 1, "name": "ホーム", "item": f"{DOMAIN}/"},
            {"@type": "ListItem", "position": 2, "name": "リーグ一覧",
             "item": f"{DOMAIN}/leagues/"},
        ],
    }, ensure_ascii=False, indent=2)

    return (
        LEAGUE_INDEX_TEMPLATE
        .replace("__GA_ID__", GA_ID)
        .replace("__ADSENSE__", ADSENSE_CLIENT)
        .replace("__SCHEMA_BREADCRUMB__", breadcrumb)
        .replace("__PREMIER_CARDS__", "\n".join(premier_cards))
        .replace("__PRINCE_CARDS__", "\n".join(prince_cards))
    )


# ============================================================
# Sitemap 完全版（トップ + 47都道府県 + 静的 + リーグ）
# ============================================================
def update_sitemap_complete(teams_data, generated_league_slugs):
    today = date.today().isoformat()
    parts = ['<?xml version="1.0" encoding="UTF-8"?>',
             '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">',
             '  <url>',
             f'    <loc>{DOMAIN}/</loc>',
             f'    <lastmod>{today}</lastmod>',
             '    <changefreq>daily</changefreq>',
             '    <priority>1.0</priority>',
             '  </url>']

    # 47都道府県
    for pref_id, pref_data in teams_data.items():
        if not isinstance(pref_data, dict) or "teams" not in pref_data:
            continue
        parts.extend([
            '  <url>',
            f'    <loc>{DOMAIN}/prefectures/{pref_id}/</loc>',
            f'    <lastmod>{today}</lastmod>',
            '    <changefreq>daily</changefreq>',
            '    <priority>0.8</priority>',
            '  </url>',
        ])

    # 静的ページ
    for static_url in ("/about.html", "/privacy.html", "/contact.html"):
        parts.extend([
            '  <url>',
            f'    <loc>{DOMAIN}{static_url}</loc>',
            f'    <lastmod>{today}</lastmod>',
            '    <changefreq>monthly</changefreq>',
            '    <priority>0.4</priority>',
            '  </url>',
        ])

    # リーグ一覧トップ
    parts.extend([
        '  <url>',
        f'    <loc>{DOMAIN}/leagues/</loc>',
        f'    <lastmod>{today}</lastmod>',
        '    <changefreq>daily</changefreq>',
        '    <priority>0.7</priority>',
        '  </url>',
    ])

    # 各リーグページ
    for slug in generated_league_slugs:
        parts.extend([
            '  <url>',
            f'    <loc>{DOMAIN}/leagues/{slug}/</loc>',
            f'    <lastmod>{today}</lastmod>',
            '    <changefreq>daily</changefreq>',
            '    <priority>0.7</priority>',
            '  </url>',
        ])

    parts.append('</urlset>')
    SITEMAP_FILE.write_text("\n".join(parts) + "\n", encoding="utf-8")
    pref_count = sum(1 for v in teams_data.values() if isinstance(v, dict) and "teams" in v)
    total = 1 + pref_count + 3 + 1 + len(generated_league_slugs)
    print(f"sitemap.xml 完全版で更新: {total} URL "
          f"(トップ + {pref_count}都道府県 + 3静的 + リーグindex + {len(generated_league_slugs)}リーグ)")


# ============================================================
# Main
# ============================================================
def main():
    if not TEAMS_FILE.exists():
        print(f"[ERROR] {TEAMS_FILE} が見つかりません。先にスクレイパーを実行してください。")
        return 1

    teams_data = json.loads(TEAMS_FILE.read_text(encoding="utf-8"))
    teams_by_league = collect_teams_by_league(teams_data)

    OUTPUT_ROOT.mkdir(parents=True, exist_ok=True)

    # 各リーグページ生成
    generated_slugs = []
    for league_name, (slug, label, category, description, season_overview, tactical_points, watching_points) in LEAGUE_DEFS.items():
        teams = teams_by_league.get(league_name, [])
        # 0チームのリーグはスキップ（データが無いリーグ）
        if not teams:
            print(f"[SKIP] {league_name}: チーム0 (データなし)")
            continue

        league_dir = OUTPUT_ROOT / slug
        league_dir.mkdir(parents=True, exist_ok=True)
        html = generate_league_page(league_name, slug, label, category, description, season_overview, teams, tactical_points, watching_points)
        (league_dir / "index.html").write_text(html, encoding="utf-8")
        print(f"[OK] {league_name} -> /leagues/{slug}/ ({len(teams)} チーム)")
        generated_slugs.append(slug)

    # リーグ一覧ハブ
    index_html = generate_index_page(teams_by_league)
    (OUTPUT_ROOT / "index.html").write_text(index_html, encoding="utf-8")
    print(f"[OK] リーグ一覧 -> /leagues/")
    
    # プレミアファイナル専用ページ生成 ← 追加
    generate_premier_final_page()
    generated_slugs.append("premier-final")
    
    # トップページの「PICK UP GAME」を書き換え（2026-08-29新設）
    # index.html の HOME_PICKUP_START/END マーカー間。マーカーが無ければスキップする。
    try:
        update_home_pickup()
    except Exception as e:
        print(f"[PICK UP] 更新に失敗（ページ生成は続行）: {e}")

    # sitemap 完全版で更新
    update_sitemap_complete(teams_data, generated_slugs)

    print(f"完了: {len(generated_slugs)} リーグページ + 1 一覧ページを生成")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())