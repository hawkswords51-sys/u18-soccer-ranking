#!/usr/bin/env python3
"""
インターハイ本選（全国大会）専用ページ生成スクリプト
====================================================
data/tournaments/interhigh-final-2026.md を読み込み、
独立ページ /tournaments/interhigh-2026/ を生成する。

- 「各県代表」セクション：県名: 学校名 を一覧化(学校はチーム詳細へ自動リンク)
- 「トーナメント表(組み合わせ)」セクション：紙の組み合わせ表風のSVGトーナメント表を自動描画
  (スコアは各ラウンドの結果行から自動照合し、勝ち上がり線を赤で描く)
- 「トーナメント」セクション：予選と同じ書式の試合行を描画し、スコアから勝者を自動ハイライト
- まだ組み合わせ未定でも「準備中」表示で正しく出力される

依存：標準ライブラリ + PyYAML
"""
import re
import json
import unicodedata
import yaml
from pathlib import Path
from datetime import datetime as _dt, timedelta as _td, timezone as _tz
from scorer_table import render_scorer_ranking_html
from ad_unit import render_ad_block


class _JSTDate:
    """GitHubのサーバーは世界標準時のため、日本時間の「今日」を返す"""
    @staticmethod
    def today():
        return _dt.now(_tz(_td(hours=9))).date()


date = _JSTDate

BASE_DIR = Path(__file__).parent.parent
DOMAIN = "https://u18-soccer.com"
GA_ID = "G-KTPR94SPYS"
ADSENSE_CLIENT = "ca-pub-6953440022497606"

SOURCE = BASE_DIR / "data" / "tournaments" / "interhigh-final-2026.md"
OUT_DIR = BASE_DIR / "tournaments" / "interhigh-2026"
CANONICAL = f"{DOMAIN}/tournaments/interhigh-2026/"

# ============================================================
# インターハイページの観戦コラム(複数記事を一括表示)
# 上から順に表示される。新しい記事は配列の先頭に追加してください。
# ============================================================
INTERHIGH_FEATURED_ARTICLES = [
    {
        "title": '【2026インターハイ優勝候補・注目校】プレミア7校が本命｜リーグ階層で読む全国大会の構図',
        "url": "/blog/posts/interhigh-2026-preview/",
        "date": "2026-06-18",
    },
    {
        "title": '【2026インハイ予選総括】47都道府県の代表校一覧｜W杯OB母校7校・伝統校復活・新興校台頭',
        "url": "/blog/posts/interhigh-2026-summary/",
        "date": "2026-06-19",
    },
    {
        "title": '【2026W杯開幕】日本代表26人は"どこから"来たのか｜全員の出身高校・ユース一覧',
        "url": "/blog/posts/worldcup-2026-japan-roots/",
        "date": "2026-06-10",
    },
    {
        "title": "【医学コラム】真夏のインターハイ暑熱対策ガイド｜選手・保護者・指導者向け",
        "url": "/blog/posts/interhigh-2026-heat-safety/",
        "date": "2026-05-15",
    },
]


def render_featured_articles_section():
    """インターハイページの観戦コラムセクションHTMLを返す。記事がなければ空文字を返す。"""
    if not INTERHIGH_FEATURED_ARTICLES:
        return ""
    items = "\n".join([
        f'          <li><a href="{a["url"]}">{a["title"]}</a> '
        f'<span style="color:#999;font-size:0.9em;">（{a["date"]}）</span></li>'
        for a in INTERHIGH_FEATURED_ARTICLES
    ])
    return f"""
      <section class="lp-section">
        <h2><i class="fas fa-book-open"></i> 観戦コラム</h2>
        <p style="color:var(--text-light,#666);margin-bottom:12px;">本大会をより楽しむための特集記事をまとめています。</p>
        <ul class="lp-related-links">
{items}
        </ul>
      </section>
"""


# ---- チーム詳細リンク用マップ ----
def load_team_profile_map() -> dict:
    profiles_dir = BASE_DIR / "data" / "team-profiles"
    team_map = {}
    if not profiles_dir.exists():
        return team_map
    for md in profiles_dir.glob("*.md"):
        try:
            c = md.read_text(encoding="utf-8")
            if not c.startswith("---"):
                continue
            parts = c.split("---", 2)
            if len(parts) < 3:
                continue
            meta = yaml.safe_load(parts[1]) or {}
            tid, tname = meta.get("id"), meta.get("name")
            if tid and tname:
                team_map[tname] = tid
                sn = meta.get("short_name")
                if sn and sn != tname:
                    team_map[sn] = tid
                # frontmatter の aliases（別表記）も登録する。
                # 県ページ・リーグページ（手順書4-14）と同じ名寄せをトーナメント表・
                # 散文リンクにも効かせるため。既存キーは上書きしない（先勝ち）。
                # ⚠ aliases がリストでなく「A／B／C」の文字列で書かれたmdが多数あるため、
                #    文字列は区切り文字で分割する（そのまま回すと1文字ずつ登録されて
                #    散文リンクが「大」「高」等の1文字に反応してしまう）。
                raw_aliases = meta.get("aliases") or []
                if isinstance(raw_aliases, str):
                    raw_aliases = re.split(r"[／/、,]", raw_aliases)
                for al in raw_aliases:
                    al = str(al).strip()
                    if len(al) >= 2:      # 1文字の別名は誤リンクの元なので採用しない
                        team_map.setdefault(al, tid)
        except Exception:
            pass
    return team_map

TEAM_MAP = load_team_profile_map()

def html_escape(s):
    if s is None:
        return ""
    return (str(s).replace("&", "&amp;").replace("<", "&lt;")
            .replace(">", "&gt;").replace('"', "&quot;"))

def format_team_name(name):
    if not name:
        return "—"
    esc = html_escape(name)
    for token in sorted(["U-18","U-15","F.C.","U18","U15","2nd","3rd","ユース"], key=len, reverse=True):
        et = html_escape(token)
        esc = esc.replace(et, f'<span class="nb">{et}</span>')
    return esc

def team_link(name):
    """チーム詳細ページがあればリンク。無ければ整形のみ。"""
    name = name.strip()
    tid = TEAM_MAP.get(name)
    formatted = format_team_name(name)
    if tid:
        return f'<a href="/teams/{tid}/" class="team-profile-link">{formatted}</a>'
    return formatted

def detect_winner_and_wrap(s):
    """ "A 3-1 B" / "A 0-1 B" / "A 2-2(PK4-2) B" の勝者を <span class="match-winner"> で強調。
        "A vs B"(試合前)はそのまま。"""
    pk = re.search(r'(\d+)\s*-\s*(\d+)\s*\(\s*PK\s*(\d+)\s*-\s*(\d+)\s*\)', s)
    if pk:
        ss, se = pk.start(), pk.end()
        l, r = int(pk.group(3)), int(pk.group(4))
    else:
        m = re.search(r'(\d+)\s*-\s*(\d+)', s)
        if not m:
            return None  # スコアなし＝未実施
        ss, se = m.start(), m.end()
        l, r = int(m.group(1)), int(m.group(2))
    if l == r:
        return s
    left, center, right = s[:ss], s[ss:se], s[se:]
    if l > r:
        st = left.rstrip(); tw = left[len(st):]
        return f'<span class="match-winner">{st}</span>{tw}{center}{right}'
    else:
        st = right.lstrip(); lw = right[:len(right)-len(st)]
        return f'{left}{center}{lw}<span class="match-winner">{st}</span>'

def linkify_match(match_str):
    """試合行のチーム名をリンク化しつつ勝者強調。
       'A 3-1 B' 形式を分解してチーム名だけリンク化する。"""
    m = re.match(r'^(.*?)(\s*\d+\s*-\s*\d+(?:\s*\(\s*PK\s*\d+\s*-\s*\d+\s*\))?\s*|\s+vs\s+)(.*)$', match_str)
    if not m:
        return html_escape(match_str)
    a, mid, b = m.group(1).strip(), m.group(2), m.group(3).strip()
    a_html, b_html = team_link(a), team_link(b)
    # 校名の直後に付ける所属リーグ（県・リーグ短縮）。勝者強調の枠の外側に置く。
    sa, sb = league_suffix(a), league_suffix(b)
    if "vs" in mid:
        return f'{a_html}{sa} <span style="color:#888;">vs</span> {b_html}{sb}'
    score = mid.strip()
    rebuilt = f'{a_html} <strong style="color:var(--accent-color,#2563eb);">{html_escape(score)}</strong> {b_html}'
    # 勝者強調：プレーンテキストで勝敗判定し、勝った側のhtmlをラップ
    pk = re.search(r'\(\s*PK\s*(\d+)\s*-\s*(\d+)\s*\)', score)
    if pk:
        lwin = int(pk.group(1)) > int(pk.group(2))
        rwin = int(pk.group(2)) > int(pk.group(1))
    else:
        sm = re.search(r'(\d+)\s*-\s*(\d+)', score)
        lwin = int(sm.group(1)) > int(sm.group(2))
        rwin = int(sm.group(2)) > int(sm.group(1))
    if lwin:
        a_html = f'<span class="match-winner">{a_html}</span>'
    elif rwin:
        b_html = f'<span class="match-winner">{b_html}</span>'
    return f'{a_html}{sa} <strong style="color:var(--accent-color,#2563eb);">{html_escape(score)}</strong> {b_html}{sb}'

def parse_source():
    text = SOURCE.read_text(encoding="utf-8")
    parts = text.split("---", 2)
    meta = yaml.safe_load(parts[1]) or {}
    body = parts[2]
    # コメント除去
    body_nocomment = re.sub(r'<!--.*?-->', '', body, flags=re.S)
    # セクション分割(## 見出し)
    sections = {}
    cur = None
    for line in body_nocomment.splitlines():
        h = re.match(r'^##\s+(.*)$', line)
        if h:
            cur = h.group(1).strip()
            sections[cur] = []
        elif cur is not None:
            sections[cur].append(line)
    return meta, sections

PREF_SLUG = {
    "北海道": "hokkaido", "青森": "aomori", "岩手": "iwate", "宮城": "miyagi",
    "秋田": "akita", "山形": "yamagata", "福島": "fukushima", "茨城": "ibaraki",
    "栃木": "tochigi", "群馬": "gunma", "埼玉": "saitama", "千葉": "chiba",
    "東京": "tokyo", "神奈川": "kanagawa", "新潟": "niigata", "富山": "toyama",
    "石川": "ishikawa", "福井": "fukui", "山梨": "yamanashi", "長野": "nagano",
    "岐阜": "gifu", "静岡": "shizuoka", "愛知": "aichi", "三重": "mie",
    "滋賀": "shiga", "京都": "kyoto", "大阪": "osaka", "兵庫": "hyogo",
    "奈良": "nara", "和歌山": "wakayama", "鳥取": "tottori", "島根": "shimane",
    "岡山": "okayama", "広島": "hiroshima", "山口": "yamaguchi", "徳島": "tokushima",
    "香川": "kagawa", "愛媛": "ehime", "高知": "kochi", "福岡": "fukuoka",
    "佐賀": "saga", "長崎": "nagasaki", "熊本": "kumamoto", "大分": "oita",
    "宮崎": "miyazaki", "鹿児島": "kagoshima", "沖縄": "okinawa",
}


def pref_slug(pref_name):
    """県名（「岩手」「東京都」等）から都道府県ページのスラッグを返す。不明ならNone。"""
    key = (pref_name or "").strip()
    if key in PREF_SLUG:
        return PREF_SLUG[key]
    if key and key[-1] in "都府県" and key[:-1] in PREF_SLUG:
        return PREF_SLUG[key[:-1]]
    return None


def pref_heading(pref):
    """各県代表セクションの県名見出し。県ページが分かればリンクにする（内部リンク分配）。"""
    disp = html_escape(pref)
    slug = pref_slug(pref)
    if slug:
        return (f'<a href="/prefectures/{slug}/" '
                f'style="color:var(--accent-color,#2563eb);text-decoration:none;font-weight:600;">'
                f'{disp}の予選結果・順位 ›</a>')
    return disp

def render_reps(lines):
    items = []
    school_count = 0
    for ln in lines:
        m = re.match(r'^\s*-\s*([^:：]+)[:：]\s*(.+)$', ln)
        if not m:
            continue
        pref = m.group(1).strip()
        schools_raw = m.group(2).strip()
        rendered = []
        for token in re.split(r'[、,]', schools_raw):
            token = token.strip()
            if not token:
                continue
            # 末尾の（記録）または(記録)を分離
            rm = re.search(r'[（(]([^）)]*)[）)]\s*$', token)
            if rm:
                name = token[:rm.start()].strip()
                record = rm.group(1).strip()
            else:
                name, record = token, ""
            if not name:
                continue
            badge = (f'<span style="font-size:0.82em;color:var(--text-light,#666);white-space:nowrap;">({html_escape(record)})</span>' if record else "")
            # 学校名は途中で折り返さない(nowrap)。記録バッジは別要素で必要時のみ改行。
            # 校名の直後に所属リーグ（県・リーグ短縮）を表示。pref は見出しの県名を優先。
            rendered.append(f'<span style="white-space:nowrap;font-weight:600;">{team_link(name)}</span>{league_suffix(name, pref)}{badge}')
            school_count += 1
        if not rendered:
            continue
        items.append(
            '<div style="padding:10px 4px;border-bottom:1px solid var(--border-color,#e5e7eb);">'
            f'<div style="color:var(--text-light,#666);font-size:0.82em;margin-bottom:2px;">{pref_heading(pref)}</div>'
            f'<div style="line-height:1.6;">{"、".join(rendered)}</div>'
            '</div>'
        )
    if not items:
        return '<p style="color:var(--text-light,#666);">各県予選の終了後、代表校を順次掲載します。</p>'
    # 画面幅に応じて自動で1〜2カラム(モバイル=1列、PC=2列)。multi-columnの途中改行を回避。
    return ('<div style="display:grid;grid-template-columns:repeat(auto-fill,minmax(260px,1fr));gap:0 28px;">'
            + "\n".join(items) + '</div>'
            + f'<p style="margin-top:10px;color:var(--text-light,#666);font-size:0.9em;">出場校 {school_count} 校</p>')

# 「## ○回戦」として扱わないセクション名（散文セクションはここに足す）
# ★ここに足し忘れると、その見出しが「○回戦」扱いされて試合結果として描画されます。
#   参照箇所: render_rounds() / collect_results() / _is_result_round()（いずれも startswith 判定）
NON_ROUND_SECTIONS = ("各県代表", "トーナメント", "いまの見どころ", "出場選手の出身チーム", "日程と会場")


def linkify_prose(text):
    """散文中の校名をチーム詳細ページへリンクする（長い名前から順に1回だけ置換）。"""
    esc = html_escape(text)
    slots, linked_ids = [], set()
    for name in sorted(TEAM_MAP, key=len, reverse=True):
        tid = TEAM_MAP[name]
        if tid in linked_ids:      # 同じ学校は1行につき1回だけリンク（正式名と略称の二重リンクを防ぐ）
            continue
        en = html_escape(name)
        if en and en in esc:
            ph = f"\x00{len(slots)}\x00"
            esc = esc.replace(en, ph, 1)
            slots.append(f'<a href="/teams/{tid}/" class="team-profile-link">{format_team_name(name)}</a>')
            linked_ids.add(tid)
    for i, html in enumerate(slots):
        esc = esc.replace(f"\x00{i}\x00", html)
    # **強調** を太字に
    return re.sub(r'\*\*(.+?)\*\*', r'<strong>\1</strong>', esc)


def render_prose_body(lines, keep_order=False):
    """md駆動の散文セクションの本文HTMLを組み立てる（見どころ・出身チームデータで共用）。
       ふつうの行 → <p> ／ 「- 」行 → <li>。
       中身が空なら空文字を返す＝呼び出し側でセクションごと消せる。

       keep_order=False（既定・「いまの見どころ」の従来動作）:
           段落を先にまとめて出し、箇条書きは全部まとめて末尾に1つの<ul>で出す。
       keep_order=True:
           mdに書いた順のまま出す（連続する「- 」行ごとに<ul>を閉じる）。
           段落→箇条書き→段落 のように書ける。"""
    # 色枠ボックス内のインラインulは padding-left を明示しないと「•」が枠外に出る
    UL_STYLE = 'line-height:2;margin:0 0 10px;padding-left:1.5em;'
    P_STYLE = 'margin:0 0 10px;line-height:1.9;'

    if keep_order:
        out, bullets = [], []

        def flush():
            if bullets:
                out.append(f'<ul style="{UL_STYLE}">{"".join(bullets)}</ul>')
                bullets.clear()

        for ln in (lines or []):
            s = ln.strip()
            if not s:
                continue
            if s.startswith("- "):
                bullets.append(f'<li>{linkify_prose(s[2:].strip())}</li>')
            else:
                flush()
                out.append(f'<p style="{P_STYLE}">{linkify_prose(s)}</p>')
        flush()
        return "".join(out)

    paras, bullets = [], []
    for ln in (lines or []):
        s = ln.strip()
        if not s:
            continue
        if s.startswith("- "):
            bullets.append(f'<li>{linkify_prose(s[2:].strip())}</li>')
        else:
            paras.append(f'<p style="{P_STYLE}">{linkify_prose(s)}</p>')
    if not paras and not bullets:
        return ""
    ul = (f'<ul style="line-height:2;margin:0;padding-left:1.5em;">{"".join(bullets)}</ul>'
          if bullets else "")
    return f'{"".join(paras)}{ul}'


def render_highlights(sections):
    """data md の「## いまの見どころ」を大会概要の直後に出す。
       箇条書き(- )は ul、それ以外の行は段落。空なら何も出さない（=セクションごと消える）。
       準決勝プレビューのように段落と箇条書きが交互に並ぶ構成があるため、
       md記述順を維持する keep_order=True で描画する。"""
    body = render_prose_body(sections.get("いまの見どころ", []), keep_order=True)
    if not body:
        return ""
    return f"""
      <section class="lp-section" id="highlights">
        <h2><i class="fas fa-circle-info"></i> いまの見どころ</h2>
        {body}
      </section>
"""


def render_player_origins(sections):
    """data md の「## 出場選手の出身チームデータ」を得点ランキングとFAQの間に出す。
       見どころと同じmd駆動の散文セクション。空なら何も出さない（=セクションごと消える）。
       ※見出し名は NON_ROUND_SECTIONS の「出場選手の出身チーム」で前方一致させている。"""
    lines = None
    for name, ls in sections.items():
        if name.startswith("出場選手の出身チーム"):
            lines = ls
            break
    body = render_prose_body(lines, keep_order=True)   # 段落→箇条書き→まとめ の順で読ませる
    if not body:
        return ""
    return f"""
      <section class="lp-section" id="player-origins" style="border-left:5px solid #0e7490;">
        <h2><i class="fas fa-people-arrows" style="color:#0e7490;"></i> 出場選手の出身チーム（前所属）データ</h2>
        {body}
      </section>
"""


def render_rounds(sections):
    blocks = []
    for name, lines in sections.items():
        if name.startswith(NON_ROUND_SECTIONS):
            continue
        # ラウンド見出し(## 1回戦(8/1) 等)のみ対象
        matches = [ln for ln in lines if re.match(r'^\s*-\s+', ln)]
        rows = []
        for ln in matches:
            content = re.sub(r'^\s*-\s+', '', ln).strip()
            rows.append(f'<li style="padding:10px 12px;border-bottom:1px solid var(--border-color,#e5e7eb);font-size:1.05em;">{linkify_match(content)}</li>')
        if rows:
            blocks.append(f'<h3 style="margin-top:24px;color:var(--accent-color,#2563eb);">{html_escape(name)}</h3>'
                          f'<ul style="list-style:none;padding:0;">' + "\n".join(rows) + '</ul>')
    if not blocks:
        return '<p style="color:var(--text-light,#666);">組み合わせ抽選後、トーナメント表と試合結果をここに掲載します(決勝まで随時更新)。</p>'
    return "\n".join(blocks)


# =========================================================================
# トーナメント表(組み合わせ表風SVG)自動描画
# data md の「## トーナメント表(組み合わせ)」セクションを読み、
# 紙の組み合わせ表のようなSVGを生成する。
# スコアは各ラウンドの結果行(- A 2-1 B)からチーム名で自動照合し、
# 勝者を次のラウンドへ自動で進め、勝ち上がり線を赤で描く。
# =========================================================================

def _norm_team(n):
    """チーム名照合用の正規化(全角半角ゆれ・空白を吸収)"""
    n = unicodedata.normalize("NFKC", n or "")
    return n.replace(" ", "").replace("　", "")


def _short_label(name):
    """表示用の短縮名(紙の組み合わせ表と同じく「高校」等を省く)"""
    n = re.sub(r'(高等学校|高等部|高校)$', '', name or "")
    return n or (name or "")


# =========================================================================
# 所属リーグ表示(データ：data/teams.json の各チーム "league")
#  ・各県代表リスト／試合結果欄に「（県・リーグ短縮）」を付ける。
#  ・短縮ルール：
#     プレミアリーグWEST       → プレミアWEST     (「リーグ」を省く)
#     プリンスリーグ九州2部     → プリンス九州2部   (「リーグ」を省く)
#     山口県1部 / 沖縄県波布リーグ2部 / T2リーグ(東京都2部)
#                              → 県1部 / 県2部 …  (末尾の「N部」の数字を拾う)
# =========================================================================

# スラッグ(英字)→ 県名(日本語・短縮形)の逆引き表
SLUG_TO_PREF = {v: k for k, v in PREF_SLUG.items()}


# 県の下の地区リーグ（県1部とは別のリーグ）。名前にこれが入っていたら「県N部」と書かない。
# 2026-11-14 時点で teams.json・team-profiles にある地区リーグはこの1つだけ（AIE国際）。
DISTRICT_LEAGUES = ("東播・淡路",)


def _district_league(s):
    """地区リーグなら「東播・淡路1部」のような短縮名、そうでなければ空文字。"""
    for name in DISTRICT_LEAGUES:
        if name in s:
            m = re.search(r'(\d+)\s*部', s)
            return f"{name}{m.group(1)}部" if m else name
    return ""


def _short_league(league):
    """正式リーグ名を表示用の短い名前に変換する。"""
    if not league:
        return ""
    s = unicodedata.normalize("NFKC", str(league)).strip()
    if "プレミア" in s:
        # 「プレミア」以降だけを残し、「リーグ」の語を省く
        return s[s.index("プレミア"):].replace("リーグ", "")
    if "プリンス" in s:
        return s[s.index("プリンス"):].replace("リーグ", "")
    # [2026-11-14] 県リーグではない地区リーグは「県N部」にしない（例：東播・淡路リーグ1部（兵庫）→ 東播・淡路1部）
    d = _district_league(s)
    if d:
        return d
    # 県リーグ系：末尾付近の「N部」の数字を拾って「県N部」に
    m = re.search(r'(\d+)\s*部', s)
    if m:
        return f"県{m.group(1)}部"
    return "県1部"


# プリンスリーグの地域 → ページのスラッグ。値は (スラッグ, 1部2部が別ページか)。
# 例: /leagues/prince-kanto-1/ ・ /leagues/prince-tohoku/（東北は1ページ）
PRINCE_REGIONS = {
    "北海道": ("hokkaido", False),
    "東北": ("tohoku", False),
    "関東": ("kanto", True),
    "北信越": ("hokushinetsu", True),
    "東海": ("tokai", False),
    "関西": ("kansai", True),
    "中国": ("chugoku", False),
    "四国": ("shikoku", False),
    "九州": ("kyushu", True),
}


def league_url(raw_league, pref_jp=None):
    """正式リーグ名から、対応するリーグページのURLを返す。
       ・プレミア/プリンス → /leagues/... のリーグページ
       ・県リーグ（県N部）→ 対応ページが無いので、その県の順位ページ /prefectures/{slug}/
       ・不明なら空文字（リンクなし）。"""
    if not raw_league:
        return ""
    s = unicodedata.normalize("NFKC", str(raw_league))
    su = s.upper()
    if "プレミア" in s:
        if "EAST" in su:
            return "/leagues/premier-east/"
        if "WEST" in su:
            return "/leagues/premier-west/"
        return "/leagues/"
    if "プリンス" in s:
        for region, (slug, has_div) in PRINCE_REGIONS.items():
            if region in s:
                if has_div:
                    div = "2" if "2部" in s else "1"
                    return f"/leagues/prince-{slug}-{div}/"
                return f"/leagues/prince-{slug}/"
        return "/leagues/"
    # 地区リーグは県ページに順位表が無いので、リンクを付けない
    if _district_league(s):
        return ""
    # 県リーグ → その県の順位ページ
    slug = pref_slug(pref_jp) if pref_jp else None
    return f"/prefectures/{slug}/" if slug else ""


def load_school_league_map() -> dict:
    """{正規化校名: (県名, 短縮リーグ名)} を作る。
       ① teams.json の teams[] と division2[](東京T2等の2部)を補完として読む。
       ② team-profiles/*.md の frontmatter(league/prefecture)を最優先で上書きする。
          チーム詳細ページがある校(=ページ上で名前がリンクになる校)は必ず正しく出る。"""
    school_map = {}

    # ① teams.json（補完）: 通常の teams[] と東京T2等の division2[] の両方
    p = BASE_DIR / "data" / "teams.json"
    if p.exists():
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            data = {}
        for slug, pref in (data or {}).items():
            if not isinstance(pref, dict):
                continue
            pref_jp = SLUG_TO_PREF.get(slug, "")
            for key in ("teams", "division2"):
                for t in (pref.get(key) or []):
                    if not isinstance(t, dict):
                        continue
                    raw_lg = t.get("league")
                    short_lg = _short_league(raw_lg)
                    if not short_lg:
                        continue
                    url = league_url(raw_lg, pref_jp)
                    for nm in [t.get("name")] + list(t.get("aliases") or []):
                        if nm:
                            school_map.setdefault(_norm_team(nm), (pref_jp, short_lg, url))

    # ② team-profiles（最優先・上書き）: frontmatter に league/prefecture を持つ
    profiles_dir = BASE_DIR / "data" / "team-profiles"
    if profiles_dir.exists():
        for md in profiles_dir.glob("*.md"):
            try:
                c = md.read_text(encoding="utf-8")
                if not c.startswith("---"):
                    continue
                parts = c.split("---", 2)
                if len(parts) < 3:
                    continue
                meta = yaml.safe_load(parts[1]) or {}
            except Exception:
                continue
            raw_lg = meta.get("league")
            short_lg = _short_league(raw_lg)
            if not short_lg:
                continue
            pref_jp = SLUG_TO_PREF.get(meta.get("prefecture"), "")
            if not pref_jp:
                pn = str(meta.get("prefecture_name") or "").strip()
                pref_jp = pn[:-1] if (pn[-1:] in "都府県" and pn[:-1] in PREF_SLUG) else pn
            url = league_url(raw_lg, pref_jp)
            for nm in [meta.get("name"), meta.get("short_name")]:
                if nm:
                    school_map[_norm_team(nm)] = (pref_jp, short_lg, url)  # 上書き優先

    return school_map


SCHOOL_LEAGUE_MAP = load_school_league_map()


def league_suffix(name, pref=None):
    """校名の後ろに付ける「（県・リーグ短縮）」のHTMLを返す。
       リーグ短縮名はクリックで対応リーグページ（県リーグは県ページ）へ飛べるリンクにする。
       見つからない校は空文字(従来表示のまま)。"""
    meta = SCHOOL_LEAGUE_MAP.get(_norm_team(name or ""))
    if not meta:
        return ""
    map_pref, short_lg = meta[0], meta[1]
    url = meta[2] if len(meta) > 2 else ""
    p = (pref or map_pref or "").strip()
    if p and p[-1] in "都府県" and p[:-1] in PREF_SLUG:
        p = p[:-1]  # 「東京都」→「東京」等
    # リーグ短縮名をリンク化（プレミア/プリンス→リーグページ、県N部→県の順位ページ）
    if url:
        lg_html = (f'<a href="{html_escape(url)}" '
                   f'style="color:var(--accent-color,#2563eb);text-decoration:none;">'
                   f'{html_escape(short_lg)}</a>')
    else:
        lg_html = html_escape(short_lg)
    inner = f'{html_escape(p)}・{lg_html}' if p else lg_html
    # <wbr>：校名（折り返し禁止）と（県・リーグ）の間で必ず改行できるように。無いと
    #   スマホで「（福岡・プリンス九州2部）」が画面の外へはみ出していた（2026-10-07）
    return (f'<wbr><span style="font-size:0.82em;color:var(--text-light,#666);'
            f'white-space:nowrap;">（{inner}）</span>')


def parse_bracket_pairs(lines):
    """セクションの行を [(校名A, 校名B or None), ...] に変換。
       「- A vs B」= 1回戦の対戦カード ／ 「- A」= シード(2回戦から登場)"""
    pairs = []
    for ln in lines:
        m = re.match(r'^\s*-\s+(.*)$', ln)
        if not m:
            continue
        content = m.group(1).strip()
        if not content:
            continue
        content = re.sub(r'[（(]\s*(シード|２回戦から|2回戦から)\s*[）)]\s*$', '', content).strip()
        sides = re.split(r'\s+vs\s+', content)
        if len(sides) == 2:
            pairs.append((sides[0].strip(), sides[1].strip()))
        else:
            pairs.append((content, None))
    return pairs


def collect_results(sections):
    """各ラウンドのセクションからスコア行を集める。
       戻り値: {frozenset(正規化名2つ): (名A, 点A, 点B, (PK_A,PK_B) or None, 名B)}"""
    res = {}
    for name, lines in sections.items():
        if name.startswith(NON_ROUND_SECTIONS):
            continue
        for ln in lines:
            m = re.match(r'^\s*-\s+(.*)$', ln)
            if not m:
                continue
            s = m.group(1).strip()
            mm = re.match(
                r'^(.*?)\s+(\d+)\s*-\s*(\d+)'
                r'(?:\s*\(\s*PK\s*(\d+)\s*-\s*(\d+)\s*\))?\s+(.*)$', s)
            if not mm:
                continue
            a = mm.group(1).strip()
            b = mm.group(6).strip()
            ga, gb = int(mm.group(2)), int(mm.group(3))
            pk = (int(mm.group(4)), int(mm.group(5))) if mm.group(4) else None
            key = frozenset((_norm_team(a), _norm_team(b)))
            if len(key) == 2:
                res[key] = (a, ga, gb, pk, b)
    return res


def parse_pref_map(reps_lines):
    """各県代表セクションから {正規化校名: 県名} を作る(表示用)"""
    pref_map = {}
    for ln in reps_lines:
        m = re.match(r'^\s*-\s*([^:：]+)[:：]\s*(.+)$', ln)
        if not m:
            continue
        pref = m.group(1).strip()
        for token in re.split(r'[、,]', m.group(2).strip()):
            token = token.strip()
            if not token:
                continue
            rm = re.search(r'[（(]([^）)]*)[）)]\s*$', token)
            name = token[:rm.start()].strip() if rm else token
            if name:
                pref_map[_norm_team(name)] = pref
    return pref_map


def build_bracket_tree(pairs, results):
    """シード込みのトーナメント木を組み、結果を当てはめて勝者を伝播させる。"""
    n = 1
    while n < len(pairs):
        n *= 2
    if n != len(pairs):
        print(f"⚠ トーナメント表の行数が {len(pairs)} です(16/32などが正常)。空き枠で埋めて描画します。")
        pairs = pairs + [("", None)] * (n - len(pairs))

    base = []
    for a, b in pairs:
        node = {"a": a, "b": b, "bye": b is None, "winner": None, "score": None}
        if b is None and a:
            node["winner"] = a
        base.append(node)

    levels = [base]
    cur = base
    while len(cur) > 1:
        nxt = [{"a": None, "b": None, "bye": False, "winner": None, "score": None}
               for _ in range(len(cur) // 2)]
        levels.append(nxt)
        cur = nxt

    used_keys = set()

    def lookup(a, b):
        if not a or not b:
            return None
        key = frozenset((_norm_team(a), _norm_team(b)))
        r = results.get(key)
        if r is None:
            return None
        used_keys.add(key)
        ra, ga, gb, pk, rb = r
        if _norm_team(ra) == _norm_team(a):
            return ga, gb, pk
        return gb, ga, ((pk[1], pk[0]) if pk else None)

    for li, lvl in enumerate(levels):
        for ni, node in enumerate(lvl):
            if li > 0:
                node["a"] = levels[li - 1][2 * ni].get("winner")
                node["b"] = levels[li - 1][2 * ni + 1].get("winner")
            if node["bye"]:
                continue
            sc = lookup(node["a"], node["b"])
            if sc:
                ga, gb, pk = sc
                node["score"] = f"{ga}-{gb}" + (f"(PK{pk[0]}-{pk[1]})" if pk else "")
                if ga > gb:
                    node["winner"] = node["a"]
                elif gb > ga:
                    node["winner"] = node["b"]
                elif pk:
                    node["winner"] = node["a"] if pk[0] > pk[1] else node["b"]

    for key, r in results.items():
        if key not in used_keys:
            print(f"⚠ 結果行がトーナメント表のどの対戦とも一致しません: {r[0]} vs {r[4]}"
                  f"(校名の表記ゆれ、または前のラウンドの結果が未入力の可能性)")

    return levels


def _round_names(num_levels):
    """レベル数からラウンド名を決める(後ろから 決勝・準決勝・準々決勝)"""
    tail = ["準々決勝", "準決勝", "決勝"]
    if num_levels <= 3:
        return tail[-num_levels:]
    head = [f"{i+1}回戦" for i in range(num_levels - 3)]
    return head + tail


def render_bracket_svg(sections, reps_lines, loc=None, scale=1.15):
    """「## トーナメント表(組み合わせ)」があればSVGトーナメント表のHTMLを返す。無ければ空文字。
    [2026-11-16] loc＝英語版などで「表示だけ」差し替える口（勝敗・名寄せは日本語の校名のまま）。None なら従来どおり。
      label(校名)->表示名 / pref(県名)->表示県名 / link(校名)->URLか'' / round_names(段数)->見出しのリスト /
      champion(表示名)->優勝の文字 / aria / caption(HTML) / pref_wrap=("［","］")"""
    lines = None
    for name, ls in sections.items():
        if name.startswith("トーナメント表"):
            lines = ls
            break
    if lines is None:
        return ""
    pairs = parse_bracket_pairs(lines)
    if len(pairs) < 2:
        return ""

    results = collect_results(sections)
    levels = build_bracket_tree(pairs, results)
    pref_map = parse_pref_map(reps_lines)
    num_levels = len(levels)

    # シード校(不戦=bye)は自分のスコアを持たないため、そのままだと初戦に勝っても
    # 「校名→1列目」の横線と「1列目→2列目」の前進線が灰色のまま残り、
    # 勝ち上がりの赤線が途中から浮いて見える(横線が繋がらない)。
    # 親ノード(シード校の初戦)の勝者がそのシード校なら seed_won を立て、赤で描く。
    for _li in range(1, num_levels):
        for _ni, _nd in enumerate(levels[_li]):
            if not (_nd.get("score") and _nd.get("winner")):
                continue
            for _c in (levels[_li - 1][2 * _ni], levels[_li - 1][2 * _ni + 1]):
                if _c.get("bye") and _c.get("winner") == _nd["winner"]:
                    _c["seed_won"] = True

    # ---- 勝ち残っているチーム(JFA公式表と同じく校名を枠で囲む) ----
    # 「まだ1度も負けていない」＝勝ち残り。結果の入った全ノードから敗者を集め、
    # 1回戦の出場校のうち敗者に含まれないものを alive_teams とする。
    # 1試合も結果が無い開催前は全校が枠だらけになるので描かない。
    _eliminated = set()
    _decided = 0
    for _lvl in levels:
        for _nd in _lvl:
            if _nd.get("score") and _nd.get("winner"):
                _decided += 1
                _loser = _nd["b"] if _nd["winner"] == _nd["a"] else _nd["a"]
                if _loser:
                    _eliminated.add(_norm_team(_loser))
    alive_teams = set()
    if _decided:
        for _nd in levels[0]:
            for _t in (_nd.get("a"), _nd.get("b")):
                if _t and _norm_team(_t) not in _eliminated:
                    alive_teams.add(_norm_team(_t))

    wing_levels = num_levels - 1
    names = loc["round_names"](num_levels) if loc else _round_names(num_levels)
    _label = loc["label"] if loc else _short_label
    _pref_disp = loc["pref"] if loc else (lambda p_: p_)
    _po, _pc = loc.get("pref_wrap", ("［", "］")) if loc else ("［", "］")

    def _link(name):
        if loc:
            return loc["link"](name)
        tid = TEAM_MAP.get(name)
        return f"/teams/{tid}/" if tid else ""

    # ---- レイアウト定数 ----
    LABEL_W = 168
    LVL_W = 58
    ROW_H = 21
    TOP = 56
    CENTER_GAP = 150
    width = 2 * (LABEL_W + wing_levels * LVL_W) + CENTER_GAP
    cx = width / 2

    base = levels[0]
    half = len(base) // 2
    wings = {"L": base[:half], "R": base[half:]}

    def assign_base_y(nodes):
        y = TOP
        for nd in nodes:
            if nd["bye"]:
                nd["ya"] = y + ROW_H / 2
                nd["yj"] = nd["ya"]
                y += ROW_H
            else:
                nd["ya"] = y + ROW_H / 2
                nd["yb"] = y + ROW_H * 1.5
                nd["yj"] = (nd["ya"] + nd["yb"]) / 2
                y += 2 * ROW_H
        return y

    bottom = max(assign_base_y(wings["L"]), assign_base_y(wings["R"]))
    height = bottom + 28

    for li in range(1, num_levels):
        for ni, nd in enumerate(levels[li]):
            c1, c2 = levels[li - 1][2 * ni], levels[li - 1][2 * ni + 1]
            nd["yj"] = (c1["yj"] + c2["yj"]) / 2

    # 左右の翼で校数が違うと2つの準決勝ノードの高さがずれ、決勝中央の
    # 接続線が歪む。左右の翼を反対方向へ半分ずつ寄せ、準決勝の高さを揃える。
    if num_levels >= 2:
        _dy = (levels[-2][1]["yj"] - levels[-2][0]["yj"]) / 2
        if abs(_dy) > 0.01:
            for _li in range(num_levels - 1):
                _lvl = levels[_li]
                _cnt = len(_lvl) // 2
                for _i, _nd in enumerate(_lvl):
                    _s = _dy if _i < _cnt else -_dy
                    if "ya" in _nd:
                        _nd["ya"] += _s
                    if "yb" in _nd:
                        _nd["yb"] += _s
                    _nd["yj"] += _s

    xsL = [LABEL_W + (k + 1) * LVL_W for k in range(wing_levels)]
    xsR = [width - x for x in xsL]

    GRAY = "var(--border-color,#9ca3af)"
    RED = "var(--danger-color,#dc2626)"  # ダークでは #f87171（柔らかい赤）に自動切替
    TXT = "var(--text-dark,#1a1a1a)"
    SUB = "var(--text-light,#666)"
    ACC = "var(--accent-color,#2563eb)"

    S = []

    def line(x1, y1, x2, y2, color, w=1.6):
        S.append(f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" '
                 f'stroke="{color}" stroke-width="{w}" stroke-linecap="round"/>')

    def text(x, y, s, anchor, size=10.5, color=TXT, weight=""):
        w = f' font-weight="{weight}"' if weight else ""
        S.append(f'<text x="{x:.1f}" y="{y:.1f}" text-anchor="{anchor}" '
                 f'font-size="{size}" fill="{color}"{w}>{html_escape(s)}</text>')

    def team_text(x, y, name, anchor, won=False):
        if not name:
            return
        label = _label(name)
        pref = _pref_disp(pref_map.get(_norm_team(name), ""))
        href = _link(name)
        color = RED if won else (ACC if href else TXT)
        weight = ' font-weight="700"' if won else (' font-weight="600"' if href else "")
        body = (f'<text x="{x:.1f}" y="{y:.1f}" text-anchor="{anchor}" font-size="10.5" '
                f'fill="{color}"{weight}>{html_escape(label)}'
                + (f'<tspan font-size="8.5" fill="{SUB}" font-weight="400">{_po}{html_escape(pref)}{_pc}</tspan>' if pref else "")
                + '</text>')
        if href:
            body = f'<a href="{html_escape(href)}">{body}</a>'
        S.append(body)

    _lat = 0.62 if loc else 0.55   # 英語の校名（太字・大文字まじり）は55%だと短く見積もり、枠が校名の途中で切れた

    def _text_w(s_, size):
        """文字列のおよその表示幅(全角=フォントサイズ、半角=その55%)"""
        return sum(size if ord(c) >= 0x1100 else size * _lat for c in s_)

    if loc:
        # 英語の校名は日本語より長い。いちばん長い「校名［県］」に合わせて枠の幅を広げる（日本語は168のまま）
        _ws = [_text_w(_label(t), 10.5) + _text_w(f"{_po}{_pref_disp(pref_map.get(_norm_team(t), ''))}{_pc}", 8.5)
               for nd in levels[0] for t in (nd.get("a"), nd.get("b")) if t]
        LABEL_W = max(LABEL_W, int(max(_ws or [0]) + 16))
        # 中央の「Winners: …」が決勝の線に重ならないよう、中央の幅も優勝校の文字に合わせて広げる
        _champ = levels[-1][0].get("winner")
        if _champ:
            CENTER_GAP = max(CENTER_GAP, int(_text_w(loc["champion"](_label(_champ)), 13) + 40))
        width = 2 * (LABEL_W + wing_levels * LVL_W) + CENTER_GAP
        cx = width / 2
        xsL = [LABEL_W + (k + 1) * LVL_W for k in range(wing_levels)]
        xsR = [width - x for x in xsL]

    def alive_box(side, y, name):
        """勝ち残っているチームの校名を赤い枠で囲む(校名テキストより先に描く)。
        枠幅は校名＋［県名］の実際の長さに合わせ、余白が空きすぎないようにする。"""
        if not name or _norm_team(name) not in alive_teams:
            return
        label = _label(name)
        pref = _pref_disp(pref_map.get(_norm_team(name), ""))
        tw = _text_w(label, 10.5) + (_text_w(f"{_po}{pref}{_pc}", 8.5) if pref else 0.0)
        PAD = 4.0
        bw = min(tw + PAD * 2, LABEL_W - 6.0)
        if side == "L":
            bx = LABEL_W - 5.0 + PAD - bw          # 右端(校名の終わり)に合わせる
            bx = max(bx, 2.0)
        else:
            bx = width - LABEL_W + 5.0 - PAD       # 左端(校名の始まり)に合わせる
            bx = min(bx, width - 2.0 - bw)
        S.append(f'<rect x="{bx:.1f}" y="{y - ROW_H / 2 + 2.5:.1f}" '
                 f'width="{bw:.1f}" height="{ROW_H - 5:.1f}" rx="3" '
                 f'fill="none" stroke="{RED}" stroke-width="1.3"/>')

    # ---- ラウンド見出し ----
    for k in range(wing_levels):
        x_prev = LABEL_W if k == 0 else xsL[k - 1]
        text((x_prev + xsL[k]) / 2 + LVL_W / 2 - 8, 34, names[k], "middle", 10, SUB, "600")
        x_prevR = width - LABEL_W if k == 0 else xsR[k - 1]
        text((x_prevR + xsR[k]) / 2 - LVL_W / 2 + 8, 34, names[k], "middle", 10, SUB, "600")
    text(cx, 34, names[-1], "middle", 11, SUB, "700")

    # ---- 翼の描画 ----
    def draw_wing(side):
        sign = 1 if side == "L" else -1
        x_edge = LABEL_W if side == "L" else width - LABEL_W
        xs = xsL if side == "L" else xsR
        anchor = "end" if side == "L" else "start"
        tx = x_edge - 5 * sign
        score_anchor = "start" if side == "L" else "end"

        nodes = wings[side]
        for nd in nodes:
            won_a = bool(nd["score"]) and nd.get("winner") == nd["a"]
            won_b = bool(nd["score"]) and nd.get("winner") == nd["b"]
            if nd["bye"]:
                seed_won = bool(nd.get("seed_won"))
                alive_box(side, nd["ya"], nd["a"])
                team_text(tx, nd["ya"] + 3.5, nd["a"], anchor, won=seed_won)
                line(x_edge, nd["ya"], xs[0], nd["ya"],
                     RED if seed_won else GRAY, 2.2 if seed_won else 1.6)
            else:
                alive_box(side, nd["ya"], nd["a"])
                alive_box(side, nd["yb"], nd["b"])
                team_text(tx, nd["ya"] + 3.5, nd["a"], anchor, won=won_a)
                team_text(tx, nd["yb"] + 3.5, nd["b"], anchor, won=won_b)
                line(x_edge, nd["ya"], xs[0], nd["ya"], RED if won_a else GRAY, 2.2 if won_a else 1.6)
                line(x_edge, nd["yb"], xs[0], nd["yb"], RED if won_b else GRAY, 2.2 if won_b else 1.6)
                # 縦の連結線（兄弟をつなぐ）。勝者側だけ赤で上書きして勝ち上がりを連続表示
                line(xs[0], nd["ya"], xs[0], nd["yb"], GRAY)
                if nd["score"] and nd.get("winner"):
                    wy = nd["ya"] if won_a else nd["yb"]
                    line(xs[0], wy, xs[0], nd["yj"], RED, 2.2)
                if nd["score"]:
                    text(xs[0] + 3 * sign, nd["yj"] - 3.5, nd["score"], score_anchor, 8.5, ACC, "700")

        # 前進線(各レベルのノードの yj に沿って次の列へ)＋ 上位レベルのスコア
        final_champ = levels[-1][0].get("winner")
        for li in range(0, wing_levels):
            lvl_nodes = levels[li]
            cnt = len(lvl_nodes) // 2
            wing_nodes = lvl_nodes[:cnt] if side == "L" else lvl_nodes[cnt:]
            for nd in wing_nodes:
                x_from = xs[li]
                if li + 1 < wing_levels:
                    x_to = xs[li + 1]
                    # シード校は score が無いので seed_won も赤の条件に含める
                    seg_red = bool(nd.get("winner")) and (
                        bool(nd["score"]) or bool(nd.get("seed_won")))
                else:
                    # 準決勝→決勝：両者とも中央まで引く。赤は優勝校だけ（敗者は灰で連結）
                    x_to = cx - sign * 10
                    seg_red = bool(final_champ) and nd.get("winner") == final_champ
                line(x_from, nd["yj"], x_to, nd["yj"],
                     RED if seg_red else GRAY, 2.2 if seg_red else 1.6)
                if li >= 1 and nd["score"]:
                    text(x_from + 3 * sign, nd["yj"] - 3.5, nd["score"], score_anchor, 8.5, ACC, "700")

        # 縦の接続線(レベル1以上：子2つの yj を結ぶ)
        for li in range(1, wing_levels):
            lvl_nodes = levels[li]
            cnt = len(lvl_nodes) // 2
            wing_nodes = lvl_nodes[:cnt] if side == "L" else lvl_nodes[cnt:]
            child_lvl = levels[li - 1]
            ccnt = len(child_lvl) // 2
            child_wing = child_lvl[:ccnt] if side == "L" else child_lvl[ccnt:]
            for ni, nd in enumerate(wing_nodes):
                c1, c2 = child_wing[2 * ni], child_wing[2 * ni + 1]
                line(xs[li], c1["yj"], xs[li], c2["yj"], GRAY)
                # 勝者が出た上位ノードは、勝った子の縦線を赤で上書き
                if nd["score"] and nd.get("winner"):
                    win_child = c1 if nd["winner"] == nd["a"] else c2
                    line(xs[li], win_child["yj"], xs[li], nd["yj"], RED, 2.2)

    draw_wing("L")
    draw_wing("R")

    # ---- 決勝(中央) ----
    final = levels[-1][0]
    semiL = levels[-2][0]
    semiR = levels[-2][1]
    ymid = (semiL["yj"] + semiR["yj"]) / 2
    champ = final.get("winner")
    # 両決勝進出チームを中央へ連結。優勝校側は赤、敗者側は灰。
    left_red = bool(champ) and champ == final.get("a")
    right_red = bool(champ) and champ == final.get("b")
    line(cx - 10, semiL["yj"], cx - 10, ymid, RED if left_red else GRAY, 2.4 if left_red else 1.6)
    line(cx - 10, ymid, cx, ymid, RED if left_red else GRAY, 2.4 if left_red else 1.6)
    line(cx + 10, semiR["yj"], cx + 10, ymid, RED if right_red else GRAY, 2.4 if right_red else 1.6)
    line(cx, ymid, cx + 10, ymid, RED if right_red else GRAY, 2.4 if right_red else 1.6)
    if final["score"]:
        text(cx, ymid + 16, final["score"], "middle", 11, ACC, "700")
    # 優勝校は中央の連結点から上へ1本線を伸ばし、その先に表示
    if champ:
        stem_top = ymid - 28
        line(cx, ymid, cx, stem_top, RED, 2.4)
        text(cx, stem_top - 7, loc["champion"](_label(champ)) if loc else f"優勝 {_short_label(champ)}", "middle", 13, RED, "700")

    # 表示倍率：viewBox(内部座標)はそのままに、表示サイズだけ拡大する。
    # ベクターなので文字・線も含めて一律にきれいに大きくなる（中央線などのレイアウトは不変）。
    # 大きすぎる/小さいと感じたら下の数字(1.3)を変えるだけでOK。
    bscale = scale
    svg = (f'<svg viewBox="0 0 {width:.0f} {height:.0f}" width="{width*bscale:.0f}" height="{height*bscale:.0f}" '
           f'xmlns="http://www.w3.org/2000/svg" role="img" '
           f'aria-label="{html_escape(loc["aria"]) if loc else "トーナメント表"}" style="display:block;font-family:inherit;max-width:none;">'
           + "".join(S) + '</svg>')

    if loc:
        return (loc["caption"] + '<div style="overflow-x:auto;-webkit-overflow-scrolling:touch;'
                'border:1px solid var(--border-color,#e5e7eb);border-radius:10px;'
                'background:var(--bg-white,#fff);padding:8px 4px;">' + svg + '</div>')
    return (
        '<p style="margin:0 0 8px;color:var(--text-light,#666);font-size:0.88em;">'
        'スマホでは表を左右にスクロールできます ／ '
        '<span style="color:var(--danger-color,#dc2626);font-weight:700;">赤線</span>＝勝ち上がり ／ '
        '<span style="border:1.5px solid var(--danger-color,#dc2626);border-radius:3px;padding:0 5px;">赤枠</span>＝勝ち残り(結果の入力に合わせて自動で更新されます)</p>'
        '<div style="overflow-x:auto;-webkit-overflow-scrolling:touch;'
        'border:1px solid var(--border-color,#e5e7eb);border-radius:10px;'
        'background:var(--bg-white,#fff);padding:8px 4px;">'
        + svg + '</div>'
    )


# =========================================================================
# AI引用向け一文要約(H1直下)。毎日の大会状況から自動生成。
#   - プレミア/県別/Jユースページの「lp-lead-summary」と同じ見た目。
#   - 優勝決定後／開催中(勝ち上がり)／開催前(代表校・会期) を自動で切替。
# =========================================================================
def _summary_p(body):
    style = (
        "margin:0 0 18px;padding:2px 0 2px 14px;"
        "border-left:2px solid var(--border-color,#cbd5e1);"
        "font-size:0.95rem;line-height:1.8;"
    )
    return f'      <p class="lp-lead-summary" style="{style}">{body}</p>\n'


def _is_result_round(name):
    return not (name.startswith(NON_ROUND_SECTIONS) or name.startswith("歴代優勝"))


def _round_winners(lines):
    """ラウンドのスコア行から勝者名のリストを返す(PK含む)。"""
    winners = []
    for ln in lines:
        mm = re.match(r'^\s*-\s+(.*?)\s+(\d+)\s*-\s*(\d+)'
                      r'(?:\s*\(\s*PK\s*(\d+)\s*-\s*(\d+)\s*\))?\s+(.*)$', ln.strip())
        if not mm:
            continue
        a, ga, gb, b = mm.group(1).strip(), int(mm.group(2)), int(mm.group(3)), mm.group(6).strip()
        if ga > gb:
            winners.append(a)
        elif gb > ga:
            winners.append(b)
        elif mm.group(4):
            winners.append(a if int(mm.group(4)) > int(mm.group(5)) else b)
    return winners


def champion_name(meta):
    """meta の champion(文字列 or dict)から優勝校名を返す。未記入なら空文字。"""
    champion = meta.get("champion") or ""
    if isinstance(champion, dict):
        return (champion.get("team") or "").strip()
    if isinstance(champion, str):
        return champion.strip()
    return ""


def parse_final_score(sections):
    """「## 決勝(8/1)」セクションのスコア行を読む。
       戻り値: (名A, 点A, 点B, (PK_A,PK_B) or None, 名B, 日付表記) / スコア行が無ければ None。
       ※「準決勝」は startswith("決勝") に一致しないので誤検出しない。"""
    for name, lines in sections.items():
        if not name.startswith("決勝"):
            continue
        dm = re.search(r'(\d{1,2})\s*/\s*(\d{1,2})', name)   # 見出しの「(8/1)」→「8月1日」
        day = f"{int(dm.group(1))}月{int(dm.group(2))}日" if dm else ""
        for ln in lines:
            mm = re.match(r'^\s*-\s+(.*?)\s+(\d+)\s*-\s*(\d+)'
                          r'(?:\s*[（(]\s*PK\s*(\d+)\s*-\s*(\d+)\s*[）)])?\s+(.*)$', ln.strip())
            if not mm:
                continue
            pk = (int(mm.group(4)), int(mm.group(5))) if mm.group(4) else None
            return (mm.group(1).strip(), int(mm.group(2)), int(mm.group(3)),
                    pk, mm.group(6).strip(), day)
    return None


def champion_final_result(champ_name, sections):
    """優勝校の視点に揃えた決勝結果を返す: (相手校, "2-1", PK("4-2" or ""), 日付表記)。
       決勝スコアが無い / 優勝校名が決勝の2校と照合できない場合は None。"""
    fs = parse_final_score(sections)
    if not fs or not champ_name:
        return None
    a, ga, gb, pk, b, day = fs
    nc = _norm_team(champ_name)
    if nc == _norm_team(a):
        opp, gc, go = b, ga, gb
        pk_txt = f"{pk[0]}-{pk[1]}" if pk else ""
    elif nc == _norm_team(b):
        opp, gc, go = a, gb, ga
        pk_txt = f"{pk[1]}-{pk[0]}" if pk else ""
    else:
        return None
    return opp, f"{gc}-{go}", pk_txt, day


def champion_faq_answer(champ_name, sections):
    """FAQ「優勝校は？」の回答文(プレーンテキスト)。決勝スコアが取れなければ校名のみで成立する文。"""
    r = champion_final_result(champ_name, sections)
    if not r:
        return f"{champ_name}です。決勝の結果はこのページの試合結果セクションに掲載しています。"
    opp, score, pk_txt, day = r
    label = f"{day}の決勝" if day else "決勝"
    if pk_txt:
        return (f"{champ_name}です。{label}は{opp}と{score}で引き分け、"
                f"PK戦{pk_txt}で制して優勝しました。")
    return f"{champ_name}です。{label}で{opp}を{score}で破り、優勝しました。"


def champion_seo_phrase(champ_name, sections):
    """title/meta description 用の短い優勝フレーズ。例「大津高校が静岡学園高校を2-1で破り優勝」"""
    r = champion_final_result(champ_name, sections)
    if not r:
        return f"{champ_name}が優勝"
    opp, score, pk_txt, _day = r
    if pk_txt:
        return f"{champ_name}が{opp}をPK戦{pk_txt}で破り優勝"
    return f"{champ_name}が{opp}を{score}で破り優勝"


def build_ai_summary(meta, sections):
    title_main = meta.get("title", "全国高校総体 サッカー競技大会(男子)")
    period = meta.get("period", "")
    venue = meta.get("venue", "")
    host = meta.get("host", "")
    slots = meta.get("slots", "")
    d = date.today()
    date_str = f"{d.year}年{d.month}月{d.day}日"

    # ① 優勝が確定していれば優勝校を主役に
    champ_name = champion_name(meta)
    if champ_name:
        body = (f"{html_escape(title_main)}は{html_escape(champ_name)}が優勝。"
                f"組み合わせ・トーナメント表・全試合結果をまとめています。")
        return _summary_p(body)

    # ② 開催中：まだ vs(未実施)が残る最初のラウンド＝勝ち上がった顔ぶれ
    next_name, next_teams = None, []
    for name, lines in sections.items():
        if not _is_result_round(name):
            continue
        teams = []
        for ln in lines:
            mm = re.match(r'^\s*-\s+(.*?)\s+vs\s+(.*)$', ln.strip())
            if mm:
                teams += [mm.group(1).strip(), mm.group(2).strip()]
        if teams:
            next_name, next_teams = name, teams
            break
    if next_name:
        round_word = re.split(r'[（(]', next_name)[0].strip()
        n = len(next_teams)
        stage = {16: "ベスト16", 8: "ベスト8", 4: "ベスト4", 2: "決勝"}.get(n, f"{n}校")
        if n <= 12:
            teams_str = "・".join(html_escape(t) for t in next_teams)
            mid = f"勝ち上がった{n}校は{teams_str}。"
        else:
            mid = f"{n}校が勝ち上がっています。"
        body = (f"{date_str}現在、{html_escape(title_main)}は{round_word}({stage})の組み合わせが決定。{mid}"
                f"各都道府県の予選を勝ち抜いた代表校が日本一を争うノックアウト方式の"
                f"組み合わせ・トーナメント表・結果を毎日更新。")
        return _summary_p(body)

    # ②' ラウンド間(直近ラウンドは終了・次節未掲載)：直近ラウンドの勝ち残りを要約
    latest_name, latest_lines = None, None
    for name, lines in sections.items():
        if not _is_result_round(name):
            continue
        if any(re.search(r'\d+\s*-\s*\d+', l) for l in lines):
            latest_name, latest_lines = name, lines
    if latest_name:
        winners = _round_winners(latest_lines)
        n = len(winners)
        round_word = re.split(r'[（(]', latest_name)[0].strip()
        stage = {8: "ベスト8", 4: "ベスト4", 2: "決勝進出の2校", 1: "優勝"}.get(n, f"{n}校")
        if winners and n <= 8:
            teams_str = "・".join(html_escape(t) for t in winners)
            body = (f"{date_str}現在、{html_escape(title_main)}は{round_word}が終了し、{stage}が決定。"
                    f"勝ち残りは{teams_str}。組み合わせ・トーナメント表・結果を毎日更新。")
        else:
            body = (f"{date_str}現在、{html_escape(title_main)}は{round_word}まで終了。"
                    f"組み合わせ・トーナメント表・結果を毎日更新。")
        return _summary_p(body)

    # ③ 開催前：判明している各県代表・会期・会場・出場枠から要約
    reps_lines = sections.get("各県代表", [])
    rep_names = []
    for ln in reps_lines:
        m = re.match(r'^\s*-\s*([^:：]+)[:：]\s*(.+)$', ln)
        if not m:
            continue
        for token in re.split(r'[、,]', m.group(2).strip()):
            token = token.strip()
            if not token:
                continue
            rm = re.search(r'[（(][^）)]*[）)]\s*$', token)
            nm = token[:rm.start()].strip() if rm else token
            if nm:
                rep_names.append(nm)

    loc = re.sub(r'[（(].*$', '', host).strip() if host else re.split(r'[／/（(]', venue)[0].strip()
    if venue and "Jヴィレッジ" in venue and loc and "Jヴィレッジ" not in loc:
        loc = f"{loc}・Jヴィレッジ"
    # 「(計51チーム)」を優先。無ければ「○チーム」表記の最大値を採用("1チーム"等の誤取得を防ぐ)
    cnt_m = re.search(r'計\s*(\d+)', slots)
    if cnt_m:
        teams_count = cnt_m.group(1)
    else:
        nums = re.findall(r'(\d+)\s*チーム', slots)
        teams_count = max(nums, key=int) if nums else ""

    parts = [f"{date_str}現在、{html_escape(title_main)}は"]
    if period:
        parts.append(f"{html_escape(period)}に")
    if loc:
        parts.append(f"{html_escape(loc)}で開催。")
    else:
        parts.append("開催予定。")
    if teams_count:
        parts.append(f"各都道府県代表の計{teams_count}チームがノックアウト方式で全国一を争います。")
    else:
        parts.append("各都道府県の代表校がノックアウト方式で全国一を争います。")
    if rep_names:
        sample = "・".join(html_escape(x) for x in rep_names[:6])
        parts.append(f"現在までに{sample}など{len(rep_names)}校の出場が決定。")
    parts.append("組み合わせ・トーナメント表・結果を毎日更新。")
    return _summary_p("".join(parts))


def main():
    meta, sections = parse_source()
    title_main = meta.get("title", "全国高校総体 サッカー競技")
    year = meta.get("year", date.today().year)
    venue = meta.get("venue", "")
    host = meta.get("host", "")
    period = meta.get("period", "")
    status = meta.get("status", "")
    champion = meta.get("champion") or ""
    champ_name = champion_name(meta)
    slots = meta.get("slots", "")
    fmt = meta.get("format", "")
    schedule = meta.get("schedule") or []
    slots_li = f'<li><strong>出場枠</strong>:{html_escape(slots)}</li>' if slots else ""
    format_li = f'<li><strong>大会方式</strong>:{html_escape(fmt)}</li>' if fmt else ""
    if schedule:
        _items = "\n".join(f'<li style="padding:6px 12px;border-bottom:1px solid var(--border-color,#e5e7eb);">{html_escape(x)}</li>' for x in schedule)
        schedule_html = f'<h3 style="margin-top:16px;">日程</h3><ul style="list-style:none;padding:0;">{_items}</ul>'
    else:
        schedule_html = ""

    # 優勝校が記入されたら title / description を「優勝校が決まった大会」の文面に自動切替
    if champ_name:
        champ_phrase = champion_seo_phrase(champ_name, sections)
        seo_title = f"インターハイ サッカー{year} {champ_name}が優勝｜結果・トーナメント表・全試合結果｜全国高校総体(男子)"
        description = (f"令和{year - 2018}年度 全国高等学校総合体育大会(高校総体・インターハイ){year} サッカー競技 男子は{champ_phrase}。"
                      f"全国大会(本選)の決勝スコア・全試合結果・トーナメント表・各県代表校をまとめて掲載。"
                      f"各都道府県代表の計51校が福島・Jヴィレッジで全国一を争った{html_escape(period)}の大会記録。")
    else:
        seo_title = f"インターハイ サッカー{year} 結果・組み合わせ・トーナメント表【最新】｜全国高校総体(男子)速報"
        description = (f"令和{year - 2018}年度 全国高等学校総合体育大会(高校総体・インターハイ){year} サッカー競技 男子。"
                      f"全国大会(本選)の組み合わせ・試合結果・トーナメント表・各県代表校を毎日自動更新。"
                      f"各都道府県代表の計51校が福島・Jヴィレッジで全国一を争う。{html_escape(period)}開催。決勝まで速報。")
    keywords = (f"インターハイ サッカー{year},インターハイ {year},高校総体{year},全国高校総体 サッカー,"
                f"全国高等学校総合体育大会 サッカー,高校総体 サッカー 結果,"
                f"インターハイ サッカー トーナメント表,インターハイ サッカー 組み合わせ,"
                f"インターハイ サッカー 速報,インターハイ サッカー 代表校,高校サッカー,U-18,{year}")

    # AI引用向け一文要約(H1直下・毎日自動更新)
    ai_summary_html = build_ai_summary(meta, sections)

    # 観戦コラムセクション(大会概要の直後に表示)
    featured_articles_section = render_featured_articles_section()
    highlights_section = render_highlights(sections)
    # 出場選手の出身チーム（前所属）データ。得点ランキングとFAQの間に独立セクションで出す。
    player_origins_section = render_player_origins(sections)

    # 代表校・ラウンド
    reps_lines = sections.get("各県代表", [])
    # トーナメント見出し名のゆれ吸収
    reps_html = render_reps(reps_lines)
    rounds_html = render_rounds(sections)

    # 得点ランキング（2得点以上を表示。data/scorers/interhigh-2026.json が無ければ非表示）
    try:
        scorer_html = render_scorer_ranking_html("interhigh-2026", limit=300, min_goals=2)
    except Exception:
        scorer_html = ""

    # トーナメント表(組み合わせ表風SVG)。「## トーナメント表(組み合わせ)」が無ければ空。
    bracket_html = render_bracket_svg(sections, reps_lines)
    if bracket_html:
        bracket_section = f'''
      <section class="lp-section">
        <h2><i class="fas fa-network-wired"></i> 組み合わせトーナメント表</h2>
        {bracket_html}
      </section>
'''
    else:
        bracket_section = ""

    champion_html = ""
    if champion and isinstance(champion, dict) and champion.get("team"):
        champion_html = (f'<p style="margin:16px 0;padding:10px 0;border-top:2px solid #1e3a8a;'
                         f'border-bottom:1px solid var(--border-color,#cbd5e1);'
                         f'font-weight:700;font-size:1.1em;">全国優勝：{team_link(champion["team"])}</p>')
    elif isinstance(champion, str) and champion.strip():
        champion_html = (f'<p style="margin:16px 0;padding:10px 0;border-top:2px solid #1e3a8a;'
                         f'border-bottom:1px solid var(--border-color,#cbd5e1);'
                         f'font-weight:700;font-size:1.1em;">全国優勝：{team_link(champion.strip())}</p>')

    # 2026-10-24 丸いバッジをやめ、見出しの下のふつうの1行にした（KeiがAIっぽいと判断）
    status_badge = (f'\n        <p style="margin:0 0 6px;">{html_escape(status)}</p>'
                    if status else "")

    breadcrumb_schema = (
        '{"@context":"https://schema.org","@type":"BreadcrumbList","itemListElement":['
        '{"@type":"ListItem","position":1,"name":"ホーム","item":"' + DOMAIN + '/"},'
        '{"@type":"ListItem","position":2,"name":"インターハイ' + str(year) + '","item":"' + CANONICAL + '"}]}'
    )

    # --- FAQ と大会構造化データ(SportsEvent / FAQPage) ---
    import json as _json
    faq_items = []
    # champion 記入時のみ先頭に「優勝校は？」を追加(faq_schema / faq_html は faq_items から自動生成)
    if champ_name:
        faq_items.append((f"インターハイ{year}サッカーの優勝校は？",
                          champion_faq_answer(champ_name, sections)))
    faq_items += [
        (f"インターハイ{year}のサッカー競技はいつ開催されますか？",
         f"{period} に開催されます。" if period else "日程は確定後に掲載します。"),
        ("開催地・会場はどこですか？",
         (f"{venue}({host})で開催されます。" if host else f"{venue}で開催されます。") if venue else "確定後に掲載します。"),
        ("出場枠・出場校数は？", slots or "各都道府県の予選を勝ち抜いた代表校が出場します。"),
        ("試合方式・試合時間は？", fmt or "ノックアウト方式で行われます。"),
        ("試合結果・組み合わせはどこで確認できますか？",
         "このページで組み合わせ・試合結果を随時更新しています。各都道府県予選の結果は当サイトの都道府県別ページで確認できます。"),
    ]
    faq_schema = _json.dumps({
        "@context": "https://schema.org",
        "@type": "FAQPage",
        "mainEntity": [
            {"@type": "Question", "name": q,
             "acceptedAnswer": {"@type": "Answer", "text": a}}
            for q, a in faq_items
        ],
    }, ensure_ascii=False)
    _event = {
        "@context": "https://schema.org",
        "@type": "SportsEvent",
        "name": title_main,
        "description": description,
        "url": CANONICAL,
        "sport": "サッカー",
        "eventStatus": "https://schema.org/EventScheduled",
        "organizer": {"@type": "Organization", "name": "公益財団法人全国高等学校体育連盟", "url": "https://www.zen-koutairen.com/"},
        "image": [f"{DOMAIN}/og-image.png"],
    }
    if meta.get("start_date"):
        _event["startDate"] = str(meta["start_date"])
    if meta.get("end_date"):
        _event["endDate"] = str(meta["end_date"])
    if venue:
        _event["location"] = {"@type": "Place", "name": venue, "address": host or venue}
    event_schema = _json.dumps(_event, ensure_ascii=False)
    faq_html = "".join(
        '<details style="margin:8px 0;padding:10px 14px;background:var(--bg-white,#fff);'
        'border:1px solid var(--border-color,#e5e7eb);border-radius:8px;">'
        f'<summary style="font-weight:600;cursor:pointer;">{html_escape(q)}</summary>'
        f'<p style="margin:10px 0 4px;line-height:1.8;">{html_escape(a)}</p></details>'
        for q, a in faq_items
    )

    # 脳振盪コラムはコンテンツカレンダー上「2026-07-25 公開予定」。
    # 記事フォルダ(blog/posts/concussion-return-to-play-2026)ができたら
    # 自動で通常リンクに戻る（手動で戻す必要なし）。未公開の間は404を避け「公開予定」表示にする。
    _concussion_slug = "concussion-return-to-play-2026"
    _concussion_title = "【医学コラム】脳振盪の見極め方と競技復帰プロトコル（頭を打ったら）"
    if (BASE_DIR / "blog" / "posts" / _concussion_slug).exists():
        concussion_li = f'<li><a href="/blog/posts/{_concussion_slug}/">{_concussion_title}</a></li>'
    else:
        concussion_li = (
            f'<li style="color:var(--text-light,#666);">{_concussion_title}'
            f'<span style="margin-left:6px;font-size:0.85em;">（2026-07-25 公開予定）</span></li>'
        )

    # 心臓振盪コラム（2026-07-12 追加）：脳振盪と同じ自動切替方式。
    # 記事フォルダ(blog/posts/commotio-cordis-aed-2026)ができたら自動でリンク表示。
    _commotio_slug = "commotio-cordis-aed-2026"
    _commotio_title = "【医学コラム】胸にボールが当たって倒れたら｜心臓振盪とAED（救急医が解説）"
    if (BASE_DIR / "blog" / "posts" / _commotio_slug).exists():
        commotio_li = f'<li><a href="/blog/posts/{_commotio_slug}/">{_commotio_title}</a></li>'
    else:
        commotio_li = ""

    # 大会安全ボックス（2026-07-02 追加）：試合結果セクション直前に表示する
    # 暑熱・脳振盪の要点＋医学コラム導線。脳振盪リンクは上と同じ自動切替。
    if (BASE_DIR / "blog" / "posts" / _concussion_slug).exists():
        _safety_concussion = (
            f'<a href="/blog/posts/{_concussion_slug}/" '
            f'style="font-weight:600;">頭を打った時の対応（脳振盪）›</a>'
        )
    else:
        _safety_concussion = (
            '<span style="color:var(--text-light,#666);">'
            '脳振盪コラム（7/25公開予定）</span>'
        )
    safety_box = f"""
      <section class="lp-section" id="heat-safety">
        <h2><i class="fas fa-triangle-exclamation"></i> 真夏の連戦で気をつけること</h2>
        <p style="margin:0 0 10px;line-height:1.9;">
          本大会は救急搬送が1年で最も多い時期の8日間連戦です。救急科専門医として、最低限これだけお願いします。
        </p>
        <ul style="line-height:2;margin:0 0 12px;padding-left:1.5em;">
          <li><strong>選手</strong>：毎朝の体重と尿の色で脱水チェック。前日比2%以上の体重減・濃い尿は必ず申告</li>
          <li><strong>観戦する方</strong>：帽子・水分＋塩分・日陰。スタンドからの熱中症搬送は毎年起きています</li>
          <li><strong>全員</strong>：「意識がおかしい」選手を見たら迷わず119番＋その場で全身冷却（Cool First）</li>
        </ul>
        <p style="margin:0;display:flex;flex-wrap:wrap;gap:8px 18px;">
          <a href="/blog/posts/interhigh-2026-heat-safety/" style="font-weight:600;">本大会仕様の暑熱対策ガイド（救急医が解説）›</a>
          {_safety_concussion}
        </p>
      </section>
"""

    page = f"""<!DOCTYPE html>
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
  <title>{html_escape(seo_title)}</title>
  <meta name="description" content="{html_escape(description)}">
  <meta name="keywords" content="{html_escape(keywords)}">
  <meta name="robots" content="index, follow, max-image-preview:large, max-snippet:-1, max-video-preview:-1">
  <link rel="canonical" href="{CANONICAL}">
  <meta property="og:type" content="website">
  <meta property="og:site_name" content="高校サッカー順位確認システム">
  <meta property="og:title" content="{html_escape(seo_title)}">
  <meta property="og:description" content="{html_escape(description)}">
  <meta property="og:url" content="{CANONICAL}">
  <meta property="og:image" content="https://u18-soccer.com/og-image.png">
  <meta property="og:locale" content="ja_JP">
  <meta name="twitter:card" content="summary_large_image">
  <meta name="twitter:site" content="@DrKazuSoccer">
  <meta name="twitter:title" content="{html_escape(seo_title)}">
  <meta name="twitter:description" content="{html_escape(description)}">
  <meta name="twitter:image" content="https://u18-soccer.com/og-image.png">
  <link rel="icon" type="image/png" sizes="32x32" href="/favicon-32x32.png">
  <link rel="icon" type="image/png" sizes="16x16" href="/favicon-16x16.png">
  <link rel="apple-touch-icon" sizes="180x180" href="/apple-touch-icon.png">
  <meta name="theme-color" content="#1e40af">
  <link rel="preconnect" href="https://fonts.googleapis.com">
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
  <link href="https://fonts.googleapis.com/css2?family=Noto+Sans+JP:wght@400;500;600;700&display=swap" rel="stylesheet">
  <link rel="stylesheet" href="https://cdn.jsdelivr.net/npm/@fortawesome/fontawesome-free@6.4.0/css/all.min.css">
  <link rel="stylesheet" href="/css/style.css">
  <script type="application/ld+json">{breadcrumb_schema}</script>
  <script type="application/ld+json">{event_schema}</script>
  <script type="application/ld+json">{faq_schema}</script>
  <script>
    (function() {{
      try {{
        var t = localStorage.getItem('theme');
        if (t === 'light' || t === 'dark') {{ document.documentElement.setAttribute('data-theme', t); }}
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
            <i class="fas fa-futbol"></i> 高校サッカー順位確認システム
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
        <span aria-current="page">インターハイ{year}</span>
      </nav>
      <h1 class="lp-title">{html_escape(title_main)}</h1>
{ai_summary_html}      <p lang="en" style="font-size:0.9rem;margin:12px 0;">English: <a href="/en/inter-high/">Inter-High 2026 in English</a></p>
      <p class="lp-intro">
        高校総体(インターハイ)サッカー競技 男子 {year} の全国大会(本選)の
        組み合わせ・試合結果・各県代表校をまとめています。各県予選の結果は
        <a href="/">都道府県別ページ</a>からご確認いただけます。
      </p>

      <p style="margin:4px 0 16px;line-height:1.9;">
        <a href="/tournaments/interhigh-history/">歴代優勝校一覧（2008〜2026）</a> ／ <a href="/blog/posts/interhigh-2026-heat-safety/">救急医の暑熱対策ガイド</a> ／ <a href="/tournaments/senshuken-2026/">選手権2026 特設ページ</a> ／ <a href="/tournaments/wakura-youth-2026/">和倉ユース2026</a>
      </p>

      <section class="lp-section">
        <h2><i class="fas fa-circle-info"></i> 大会概要</h2>{status_badge}
        <ul style="list-style:none;padding:0;line-height:2;">
          <li><strong>大会名</strong>:{html_escape(title_main)}</li>
          <li><strong>会期</strong>:{html_escape(period) or '日程確定後に掲載'}</li>
          <li><strong>開催地</strong>:{html_escape(venue) or '確定後に掲載'}{(' / ' + html_escape(host)) if host else ''}</li>
          {slots_li}
          {format_li}
        </ul>
        {schedule_html}
        {champion_html}
      </section>
{highlights_section}{featured_articles_section}
      <section class="lp-section">
        <h2><i class="fas fa-flag"></i> 各県代表</h2>
        {reps_html}
      </section>
{bracket_section}
{safety_box}
      <section class="lp-section">
        <h2><i class="fas fa-sitemap"></i> トーナメント・試合結果</h2>
        {rounds_html}
      </section>
{scorer_html}{player_origins_section}
{render_ad_block(indent="      ")}      <section class="lp-section">
        <h2><i class="fas fa-circle-question"></i> よくある質問</h2>
        {faq_html}
      </section>

      <section class="lp-section">
        <h2>関連リンク</h2>
        <ul class="lp-related-links">
          <li><a href="/">全国47都道府県の高校サッカー順位・予選結果</a></li>
          <li><a href="/leagues/">リーグ一覧(プレミア・プリンス)</a></li>
          <li><a href="/blog/">ブログ・医学コラム</a></li>
          <li><a href="/blog/posts/interhigh-2026-heat-safety/">【医学コラム】真夏のインターハイ暑熱対策ガイド(選手・保護者・指導者向け)</a></li>
          <li><a href="/blog/posts/2026-05-08-may-heatstroke-prevention/">【医学コラム】熱中症の危険サインと応急処置・予防法（救急医が解説）</a></li>
          {concussion_li}
          {commotio_li}
          <li><a href="/blog/posts/2026-05-22-pre-match-sleep-strategy/">【医学コラム】試合前日に眠れない時の対処法・睡眠戦略</a></li>
          <li><a href="/blog/posts/2026-06-08-iron-deficiency-anemia/">【医学コラム】スポーツ貧血（鉄欠乏性貧血）の見抜き方と対策</a></li>
          <li><a href="/tournaments/interhigh-history/">インターハイ サッカー男子 歴代優勝校一覧</a></li>
          <li><a href="/tournaments/wakura-youth-2026/">和倉ユースサッカー大会2026（8/6〜10・強豪48チーム）組み合わせ・日程・結果</a></li>
          <li><a href="/tournaments/senshuken-2026/">全国高校サッカー選手権2026（第105回）特設ページ</a></li>
          <li><a href="/tournaments/senshuken-history/">選手権 歴代優勝校一覧（第87回〜第104回）</a></li>
          <li><a href="/tournaments/club-youth-u15-2026/">日本クラブユースサッカー選手権（U-15）2026 結果速報</a></li>
          <li><a href="/tournaments/zenchu-2026/">全国中学校サッカー大会2026（全中）結果速報</a></li>
          <li><a href="/tournaments/takamado-u15-2026/">高円宮杯U-15選手権2026（第38回）地域予選・出場枠</a></li>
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
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    (OUT_DIR / "index.html").write_text(page, encoding="utf-8")
    print(f"✅ 生成: {OUT_DIR / 'index.html'}")

    # --- sitemap に登録(idempotent) ---
    sm = BASE_DIR / "sitemap.xml"
    if sm.exists():
        s = sm.read_text(encoding="utf-8")
        if CANONICAL not in s:
            entry = f"  <url>\n    <loc>{CANONICAL}</loc>\n    <lastmod>{date.today().isoformat()}</lastmod>\n    <changefreq>daily</changefreq>\n    <priority>0.8</priority>\n  </url>\n"
            s = s.replace("</urlset>", entry + "</urlset>")
            sm.write_text(s, encoding="utf-8")
            print("✅ sitemap.xml に登録")
        else:
            print("ℹ️ sitemap.xml は登録済み")

            # --- 静的ページ（歴代優勝校・選手権）も sitemap に登録(idempotent) ---
        static_pages = [
            (f"{DOMAIN}/tournaments/interhigh-history/", "monthly", "0.6"),
            # 選手権（2026-07-02 先行公開。冬に向けた早期インデックス狙い）
            (f"{DOMAIN}/tournaments/senshuken-2026/", "weekly", "0.7"),
            (f"{DOMAIN}/tournaments/senshuken-history/", "monthly", "0.6"),
            # 日本クラブユース選手権（2026-07-02 先行公開。12月本戦）
            (f"{DOMAIN}/tournaments/club-youth-2026/", "weekly", "0.6"),
            (f"{DOMAIN}/tournaments/club-youth-history/", "monthly", "0.6"),
            # プレミアファイナル・参入戦（2026-07-02 先行公開。12月開催）
            (f"{DOMAIN}/tournaments/premier-final-2026/", "weekly", "0.6"),
            (f"{DOMAIN}/tournaments/promotion-playoff-2026/", "weekly", "0.6"),
            # 新人戦まとめ（2026-07-02 先行公開。1〜3月開催）
            (f"{DOMAIN}/tournaments/shinjinsen-2026-27/", "weekly", "0.6"),
            # 和倉ユースサッカー大会2026（2026-08-05 追加。8/6〜10開催中は毎日更新）
            (f"{DOMAIN}/tournaments/wakura-youth-2026/", "daily", "0.7"),
            # 日本クラブユース選手権U-15 2026（2026-08-21 追加。U-15コンテンツ第1号）
            (f"{DOMAIN}/tournaments/club-youth-u15-2026/", "daily", "0.7"),
            # 全国中学校サッカー大会2026（2026-08-21 追加。U-15コンテンツ第2号）
            (f"{DOMAIN}/tournaments/zenchu-2026/", "daily", "0.7"),
            # 高円宮杯U-15選手権2026（2026-11-07 追加。U-15コンテンツ第3号）＋歴代優勝
            (f"{DOMAIN}/tournaments/takamado-u15-2026/", "daily", "0.7"),
            (f"{DOMAIN}/tournaments/takamado-u15-history/", "monthly", "0.6"),
            # 大学サッカー（2026-08-28 追加。ハブ＋総理大臣杯＋インカレ）
            (f"{DOMAIN}/university/", "weekly", "0.7"),
            (f"{DOMAIN}/tournaments/prime-minister-cup-2026/", "daily", "0.7"),
            (f"{DOMAIN}/tournaments/incolle-2026/", "weekly", "0.6"),
            # 大学からのJ内定選手（2026-08-28 追加。経歴つき一覧）
            (f"{DOMAIN}/university/pro-signings-2027/", "weekly", "0.7"),
            (f"{DOMAIN}/university/pro-signings-2028/", "weekly", "0.6"),   # 2028年加入（2026-11-14 追加）
            (f"{DOMAIN}/university/pro-signings-2029/", "weekly", "0.6"),   # 2029年加入（2026-11-19 追加）
            # U-16ルーキーリーグの全国大会（2026-09-21 追加。12月開催）
            (f"{DOMAIN}/tournaments/rookie-league-championship-2026/", "weekly", "0.7"),
            # 英語ページ（2026-09-20 追加。海外向けの実験。測定は12月20日前後）
            (f"{DOMAIN}/en/", "monthly", "0.6"),
            (f"{DOMAIN}/en/premier-league/", "daily", "0.6"),
            (f"{DOMAIN}/en/japan-youth-football-system/", "monthly", "0.7"),
            (f"{DOMAIN}/en/medical/concussion-return-to-play/", "monthly", "0.6"),
            (f"{DOMAIN}/en/prince-leagues/", "daily", "0.6"),
            (f"{DOMAIN}/en/national-team/", "weekly", "0.7"),
            (f"{DOMAIN}/en/pro-signings/", "weekly", "0.7"),
            (f"{DOMAIN}/en/inter-high/", "monthly", "0.6"),
            (f"{DOMAIN}/en/all-japan-high-school-tournament/", "daily", "0.6"),
            (f"{DOMAIN}/en/university/", "weekly", "0.6"),
            (f"{DOMAIN}/en/university/pro-signings-2027/", "weekly", "0.5"),
            (f"{DOMAIN}/en/university/pro-signings-2028/", "weekly", "0.5"),
            (f"{DOMAIN}/en/university/pro-signings-2029/", "weekly", "0.5"),
            (f"{DOMAIN}/en/teams/ryukei-kashiwa/", "monthly", "0.6"),
            (f"{DOMAIN}/en/teams/kashima-youth/", "monthly", "0.6"),
            (f"{DOMAIN}/en/teams/aomori-yamada/", "monthly", "0.6"),
            (f"{DOMAIN}/en/teams/maebashi-ikuei/", "monthly", "0.6"),
            (f"{DOMAIN}/en/teams/kamimura-gakuen/", "monthly", "0.6"),
            (f"{DOMAIN}/en/teams/ohtsu/", "monthly", "0.6"),
            (f"{DOMAIN}/en/teams/shohei/", "monthly", "0.6"),
            (f"{DOMAIN}/en/teams/teikyo-nagaoka/", "monthly", "0.6"),
            (f"{DOMAIN}/en/teams/yonago-kita/", "monthly", "0.6"),
            (f"{DOMAIN}/en/teams/higashiyama/", "monthly", "0.6"),
            (f"{DOMAIN}/en/teams/kashiwa-reysol-u18/", "monthly", "0.6"),
            (f"{DOMAIN}/en/teams/fc-tokyo-u18/", "monthly", "0.6"),
            (f"{DOMAIN}/en/teams/vissel-kobe-u18/", "monthly", "0.6"),
            (f"{DOMAIN}/en/teams/tokyo-verdy-youth/", "monthly", "0.6"),
            (f"{DOMAIN}/en/teams/kawasaki-frontale-u18/", "monthly", "0.6"),
            (f"{DOMAIN}/en/teams/sanfrecce-hiroshima-youth/", "monthly", "0.6"),
            (f"{DOMAIN}/en/teams/vegalta-sendai-youth/", "monthly", "0.6"),
            (f"{DOMAIN}/en/teams/yokohama-fc-youth/", "monthly", "0.6"),
            (f"{DOMAIN}/en/teams/nagoya-grampus-u18/", "monthly", "0.6"),
            (f"{DOMAIN}/en/teams/sagan-tosu-u18/", "monthly", "0.6"),
            (f"{DOMAIN}/en/teams/avispa-fukuoka-u18/", "monthly", "0.6"),
            (f"{DOMAIN}/en/teams/gamba-osaka-youth/", "monthly", "0.6"),
            (f"{DOMAIN}/en/teams/jubilo-iwata-u18/", "monthly", "0.6"),
            (f"{DOMAIN}/en/teams/fagiano-okayama-u18/", "monthly", "0.6"),
        ]
        # 2026-09-29 英語チームページは枚数が多いので、出力済みの en/teams/*/ をまとめて登録（手書き・短いページとも）
        for p in sorted((BASE_DIR / "en" / "teams").glob("*/index.html")):
            u = f"{DOMAIN}/en/teams/{p.parent.name}/"
            if all(u != x[0] for x in static_pages):
                static_pages.append((u, "weekly", "0.5"))
        # [2026-11-13] 年別アーカイブ（build_season_archive.py が作る prefectures/*/2026/ ・ leagues/*/2026/）。
        #   sitemap は毎朝作り直されるので、ここに入れないと消える。保存ページが無いうちは何も増えない。
        for top in ("prefectures", "leagues"):
            for p in sorted((BASE_DIR / top).glob("*/[0-9][0-9][0-9][0-9]/index.html")):
                u = f"{DOMAIN}/{top}/{p.parent.parent.name}/{p.parent.name}/"
                if all(u != x[0] for x in static_pages):
                    static_pages.append((u, "yearly", "0.5"))
        s = sm.read_text(encoding="utf-8")
        changed = False
        for url, freq, prio in static_pages:
            if url not in s:
                entry = f"  <url>\n    <loc>{url}</loc>\n    <lastmod>{date.today().isoformat()}</lastmod>\n    <changefreq>{freq}</changefreq>\n    <priority>{prio}</priority>\n  </url>\n"
                s = s.replace("</urlset>", entry + "</urlset>")
                changed = True
                print(f"✅ sitemap.xml に登録: {url}")
        if changed:
            sm.write_text(s, encoding="utf-8")

if __name__ == "__main__":
    main()
