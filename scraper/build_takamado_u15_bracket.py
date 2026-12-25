#!/usr/bin/env python3
"""高円宮杯U-15選手権2026ページのトーナメント表(SVG)と対戦・結果表を作り直す。

データ：data/u15/takamado-u15-2026-bracket.md（組み合わせ・地域の代表順・各回戦の結果と得点者）
書き換え先：tournaments/takamado-u15-2026/index.html の次の3か所だけ。
    <!-- TAKAMADO_BRACKET:START --> 〜 <!-- TAKAMADO_BRACKET:END -->  トーナメント表（SVG）
    <!-- TAKAMADO_RESULTS:START --> 〜 <!-- TAKAMADO_RESULTS:END -->  各回戦の対戦・結果・得点者表
    <!-- TAKAMADO_SCORERS:START --> 〜 <!-- TAKAMADO_SCORERS:END -->  得点ランキング（2得点以上を自動集計）
描画はインターハイ版の render_bracket_svg をそのまま使う（勝ち上がり赤線・勝ち残り赤枠つき）。
sitemap など他のファイルには一切触らない。

使い方：python3 scraper/build_takamado_u15_bracket.py [--check]
  --check … ページを書き換えず、組み合わせとデータの検算だけ行う
"""
from collections import Counter
from html import escape
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scraper"))
import generate_interhigh_page as ih  # noqa: E402

DATA = os.path.join(ROOT, "data", "u15", "takamado-u15-2026-bracket.md")
PAGE = os.path.join(ROOT, "tournaments", "takamado-u15-2026", "index.html")
RESULT_URL = "https://www.jfa.jp/match/takamado_jfa_u15_2026/schedule_result/"

ROUNDS = [
    ("1回戦", "1回戦（12/12・土）", list(range(1, 17))),
    ("2回戦", "2回戦（12/13・日）", list(range(17, 25))),
    ("準々決勝", "準々決勝（12/20・日）", list(range(25, 29))),
    ("準決勝", "準決勝（12/25・金）", [29, 30]),
    ("決勝", "決勝（12/27・日）", [31]),
]

# 各試合の開始時刻と会場（JFA公式日程・組み合わせ表と照合済み）
SCHEDULE = {
    1: ("11:00", "維新みらいふスタジアム（山口）"),
    2: ("11:00", "維新百年記念公園ラグビー・サッカー場（山口）"),
    3: ("11:00", "ひたちなか市総合運動公園陸上競技場（茨城）"),
    4: ("11:00", "ひたちなか市総合運動公園スポーツ広場（茨城）"),
    5: ("11:00", "J-GREEN堺 S2（大阪）"),
    6: ("11:00", "J-GREEN堺 S3（大阪）"),
    7: ("13:30", "維新みらいふスタジアム（山口）"),
    8: ("13:30", "維新百年記念公園ラグビー・サッカー場（山口）"),
    9: ("11:00", "ニンジニアスタジアム（愛媛）"),
    10: ("11:00", "北条スポーツセンター（愛媛）"),
    11: ("14:00", "J-GREEN堺 S2（大阪）"),
    12: ("14:00", "J-GREEN堺 S3（大阪）"),
    13: ("13:30", "ニンジニアスタジアム（愛媛）"),
    14: ("13:30", "北条スポーツセンター（愛媛）"),
    15: ("13:30", "ひたちなか市総合運動公園陸上競技場（茨城）"),
    16: ("13:30", "ひたちなか市総合運動公園スポーツ広場（茨城）"),
    17: ("11:00", "維新みらいふスタジアム"),
    18: ("11:00", "ひたちなか市総合運動公園陸上競技場"),
    19: ("11:00", "J-GREEN堺 S2"),
    20: ("13:30", "維新みらいふスタジアム"),
    21: ("11:00", "ニンジニアスタジアム"),
    22: ("14:00", "J-GREEN堺 S2"),
    23: ("13:30", "ニンジニアスタジアム"),
    24: ("13:30", "ひたちなか市総合運動公園陸上競技場"),
    25: ("11:00", "J-GREEN堺 S2"),
    26: ("11:00", "J-GREEN堺 S1"),
    27: ("14:00", "J-GREEN堺 S1"),
    28: ("14:00", "J-GREEN堺 S2"),
    29: ("11:00", "味の素フィールド西が丘"),
    30: ("13:30", "味の素フィールド西が丘"),
    31: ("14:00", "味の素フィールド西が丘"),
}

SHORT_NAME = {
    "ソレッソ熊本": "ソレッソ熊本",
    "カターレ富山U-15": "富山",
    "FCラヴィーダ": "ラヴィーダ",
    "フットボールクラブフレスカ神戸": "フレスカ神戸",
    "JFAアカデミー福島U-15": "JFA福島",
    "アルビレックス新潟U-15": "新潟",
    "柏レイソルU-15": "柏",
    "太陽スポーツクラブU-15": "太陽SC",
    "静岡学園中学校": "静岡学園",
    "リップエース": "リップエース",
    "横河武蔵野FC U-15": "横河武蔵野",
    "サガン鳥栖U-15唐津": "鳥栖唐津",
    "サンフレッチェ広島F.Cジュニアユース": "広島",
    "鹿島アントラーズジュニアユース": "鹿島",
    "ツエーゲン金沢U-15": "金沢",
    "ヴィッセル神戸U-15": "神戸",
    "徳島ヴォルティス ジュニアユース": "徳島",
    "横浜F・マリノスジュニアユース": "横浜FM",
    "神村学園中等部": "神村学園",
    "北海道コンサドーレ札幌U-15": "札幌",
    "京都サンガF.C.U-15": "京都",
    "クラブ与野": "クラブ与野",
    "サンフレッチェくにびきFC U-15": "くにびき",
    "サガン鳥栖U-15": "鳥栖",
    "松本山雅FC U-15": "松本",
    "札幌ジュニアFC": "札幌Jr",
    "FC東京U-15深川": "FC東京深川",
    "FCリヴェント": "リヴェント",
    "川崎フロンターレU-15生田": "川崎生田",
    "ファジアーノ岡山 U-15": "岡山",
    "青森山田中学校": "青森山田",
    "名古屋FC・EAST": "名古屋EAST",
}

SCORERS_CSS = (
    '<style class="cy-scorers-css">'
    '.tk-results .ih-history-table tr:not(.cy-scorers-row) td{background:transparent}'
    '.tk-results .ih-history-table tr.cy-scorers-row td{background:var(--table-zebra,var(--bg-light,#f8fafc));'
    'font-size:0.82rem;line-height:1.55;color:var(--text-light,#4b5563);padding:4px 12px 6px;'
    'border-top:1px dashed var(--border-color,#e5e7eb)}'
    '.cy-score{white-space:nowrap;font-weight:700;text-align:center !important}'
    '.cy-sc-label{font-weight:600;margin-right:4px}'
    '.cy-sc-team{display:inline-block;font-size:0.78rem;font-weight:600;padding:0 5px;border-radius:3px;'
    'background:rgba(37,99,235,0.1);color:var(--primary-color,#1e40af);margin-right:3px}'
    '[data-theme="dark"] .cy-sc-team{background:rgba(124,176,255,0.16);color:#93c5fd}'
    '@media (prefers-color-scheme:dark){:root:not([data-theme="light"]) .cy-sc-team{'
    'background:rgba(124,176,255,0.16);color:#93c5fd}}'
    '</style>'
)

SCORER_RANKING_CSS = (
    '<style class="cy-ranking-css">'
    '#scorer-ranking .cy-rk-meta{font-size:0.9rem;color:var(--text-light,#6b7280);margin:0 0 4px}'
    '#scorer-ranking .cy-rk-note{font-size:0.85rem;color:var(--text-light,#6b7280);margin:0 0 12px;line-height:1.6}'
    '#scorer-ranking .cy-rk-wrap{overflow-x:auto;-webkit-overflow-scrolling:touch;max-width:600px}'
    '#scorer-ranking .cy-rk-table{width:100%;border-collapse:collapse;font-size:0.95rem}'
    '#scorer-ranking .cy-rk-table th,#scorer-ranking .cy-rk-table td{border:1px solid var(--border-color,#e5e7eb);padding:8px 12px;text-align:left}'
    '#scorer-ranking .cy-rk-table thead th{background:var(--primary-color,#1e40af);color:#fff;font-weight:600}'
    '#scorer-ranking .cy-rk-table tbody tr:nth-child(even) td{background:var(--table-zebra,var(--bg-light,#f8fafc))}'
    '#scorer-ranking .cy-rk-pos{width:52px;text-align:center;font-weight:700}'
    '#scorer-ranking .cy-rk-goals{width:68px;text-align:center;font-weight:700}'
    '#scorer-ranking .cy-rk-name{font-weight:600}'
    '#scorer-ranking .cy-rk-team{font-size:0.9rem}'
    '#scorer-ranking .cy-rk-gold{background:#fef3c7 !important;color:#92400e}'
    '#scorer-ranking .cy-rk-silver{background:#e2e8f0 !important;color:#334155}'
    '#scorer-ranking .cy-rk-bronze{background:#ffedd5 !important;color:#9a3412}'
    '[data-theme="dark"] #scorer-ranking .cy-rk-gold{background:rgba(251,191,36,0.22) !important;color:#fde68a}'
    '[data-theme="dark"] #scorer-ranking .cy-rk-silver{background:rgba(148,163,184,0.22) !important;color:#e2e8f0}'
    '[data-theme="dark"] #scorer-ranking .cy-rk-bronze{background:rgba(251,146,60,0.22) !important;color:#fdba74}'
    '@media (prefers-color-scheme:dark){'
    ':root:not([data-theme="light"]) #scorer-ranking .cy-rk-gold{background:rgba(251,191,36,0.22) !important;color:#fde68a}'
    ':root:not([data-theme="light"]) #scorer-ranking .cy-rk-silver{background:rgba(148,163,184,0.22) !important;color:#e2e8f0}'
    ':root:not([data-theme="light"]) #scorer-ranking .cy-rk-bronze{background:rgba(251,146,60,0.22) !important;color:#fdba74}}'
    '@media (max-width:600px){#scorer-ranking .cy-rk-table{font-size:0.86rem}#scorer-ranking .cy-rk-table th,#scorer-ranking .cy-rk-table td{padding:6px 8px}}'
    '</style>'
)

norm = ih._norm_team


def read_sections(path):
    sections, cur = {}, None
    with open(path, encoding="utf-8") as f:
        for ln in f:
            ln = ln.rstrip("\n")
            m = re.match(r"^##\s+(.+?)\s*$", ln)
            if m:
                cur = m.group(1)
                sections[cur] = []
            elif cur:
                sections[cur].append(ln)
    return sections


def parse_scorer_line(text):
    """'千田和輝、野口壱斗 ／ 江添結翔' を (左の得点者文字列, 右の得点者文字列) に分ける。"""
    parts = re.split(r"\s*[／/]\s*", text, maxsplit=1)
    if len(parts) != 2:
        return None
    return tuple("" if p.strip() in ("", "-", "－", "—", "なし") else p.strip() for p in parts)


def iter_scorer_items(side):
    """'古川來空×2、田村颯芽×2' を (選手名, 得点数) の列に分解する。"""
    if not side:
        return
    for item in re.split(r"[、,]", side):
        item = item.strip()
        if not item:
            continue
        mm = re.search(r"[×x](\d+)$", item)
        if mm:
            yield item[:mm.start()].strip(), int(mm.group(1))
        else:
            yield item, 1


def count_goals(side):
    """'古川來空×2、田村颯芽×2' のような得点者文字列の合計得点数を数える。"""
    return sum(g for _, g in iter_scorer_items(side))


def short_name(team):
    return SHORT_NAME.get(team, re.sub(r"(?:\s*U-15|\s*ジュニアユース)$", "", team))


def viewed(sections):
    m = re.search(r"\d{4}年\d{1,2}月\d{1,2}日", "\n".join(sections.get("結果の閲覧日", [])))
    return m.group(0) if m else ""


def load(sections):
    """データを検算し、各回戦の試合一覧（勝者伝播・得点者つき）と代表順辞書・エラー一覧を返す。"""
    pairs = ih.parse_bracket_pairs(sections["トーナメント表"])
    teams = [t for p in pairs for t in p if t]
    reps = ih.parse_pref_map(sections["地域の代表順"])
    errs = []
    if len(pairs) != 16 or len(teams) != 32 or len(set(teams)) != 32:
        errs.append(f"組み合わせが16試合・32チームになっていません（{len(pairs)}試合・{len(set(teams))}チーム）")
        return [], reps, errs
    for t in teams:
        if norm(t) not in reps:
            errs.append(f"地域の代表順に無いチーム：{t}")
    if len(reps) != 32:
        errs.append(f"地域の代表順が32チームではありません（{len(reps)}）")

    names = {norm(t) for t in teams}
    matches, cards = [], pairs
    prev_nos = None
    for ri, (rnd, _title, nos) in enumerate(ROUNDS):
        results, scorers, last_key = {}, {}, None
        for ln in sections.get(rnd, []):
            if not ln.strip():
                continue
            sm = re.match(r"^\s*得点(?:者)?[：:]\s*(.*)$", ln)
            if sm:
                if last_key is None:
                    errs.append(f"{rnd}：試合の行より前に得点者の行があります：{ln.strip()}")
                elif last_key in scorers:
                    errs.append(f"{rnd}：同じ試合に得点者の行が2回あります：{ln.strip()}")
                else:
                    scorers[last_key] = sm.group(1).strip()
                continue
            one = ih.collect_results({rnd: [ln]})
            if not one:
                errs.append(f"{rnd}：読めない行があります：{ln.strip()}")
                continue
            (key, res), = one.items()
            ra, _ga, _gb, _pk, rb = res
            for t in (ra, rb):
                if norm(t) not in names:
                    errs.append(f"{rnd}の結果に組み合わせに無いチーム名：{t}（書き方を組み合わせと揃えてください）")
            if key in results:
                errs.append(f"{rnd}：同じ試合が2回書かれています：{ln.strip()}")
            results[key] = res
            last_key = key

        winners = []
        for idx, (no, (a, b)) in enumerate(zip(nos, cards)):
            src_a = prev_nos[2 * idx] if prev_nos else None
            src_b = prev_nos[2 * idx + 1] if prev_nos else None
            key = frozenset((norm(a), norm(b))) if a and b else None
            res = results.pop(key, None) if key else None
            raw_sc = scorers.pop(key, None) if key else None
            m = {
                "round": ri, "no": no, "a": a, "b": b,
                "src_a": src_a, "src_b": src_b,
                "score": None, "goals": None, "winner": None, "scorers": None,
            }
            if res:
                ra, ga, gb, pk, _rb = res
                swapped = norm(ra) != norm(a)
                if swapped:
                    ga, gb, pk = gb, ga, pk and (pk[1], pk[0])
                if (ga == gb) != bool(pk) or (pk and pk[0] == pk[1]):
                    errs.append(f"{rnd}：{a} {ga}-{gb} {b} のPK戦の書き方が合っていません（同点のときだけ、勝敗のつくPKを書く）")
                else:
                    m["score"] = f"{ga}-{gb}" + (f"（PK {pk[0]}-{pk[1]}）" if pk else "")
                    m["goals"] = (ga, gb)
                    m["winner"] = a if (pk or (ga, gb))[0] > (pk or (ga, gb))[1] else b
                if raw_sc is not None:
                    parsed = parse_scorer_line(raw_sc)
                    if parsed is None:
                        errs.append(f"{rnd}：{a} vs {b} の得点者の書き方が合っていません（左右を「／」で区切る）")
                    else:
                        sa, sb = (parsed[1], parsed[0]) if swapped else parsed
                        if count_goals(sa) != ga or count_goals(sb) != gb:
                            errs.append(
                                f"{rnd}：{a} {ga}-{gb} {b} の得点者数"
                                f"（{count_goals(sa)}-{count_goals(sb)}）がスコアと合いません"
                            )
                        else:
                            m["scorers"] = (sa, sb)
            matches.append(m)
            winners.append(m["winner"])

        for ra, _ga, _gb, _pk, rb in results.values():
            errs.append(f"{rnd}：{ra} と {rb} はこの回戦で対戦しません（チーム名の書き方か、前の回戦の結果を確かめてください）")
        prev_nos = nos
        cards = list(zip(winners[::2], winners[1::2]))
    return matches, reps, errs


def build_bracket(sections):
    loc = {
        "label": lambda n: n,
        "pref": lambda p: p,
        "pref_wrap": ("［", "］"),
        "link": lambda n: "",
        "round_names": lambda k: ["1回戦", "2回戦", "準々決勝", "準決勝", "決勝"][-k:],
        "champion": lambda l: f"🏆 優勝 {l}",
        "aria": "高円宮杯U-15選手権2026 トーナメント表",
        "caption": (
            '<p style="margin:0 0 8px;color:var(--text-light,#666);font-size:0.88em;">'
            '📱 スマホでは表を左右にスクロールできます ／ ［ ］内は地域の代表順 ／ '
            '<span style="color:var(--danger-color,#dc2626);font-weight:700;">赤線</span>＝勝ち上がり ／ '
            '<span style="border:1.5px solid var(--danger-color,#dc2626);border-radius:3px;padding:0 5px;">赤枠</span>＝勝ち残り</p>'),
    }
    # 地域の代表順を「各県代表」と同じ形で渡すと［九州1］のように校名の横に出る
    return ih.render_bracket_svg(sections, sections["地域の代表順"], loc=loc)


def team_cell(team, src_no, reps):
    if not team:
        return f"[{src_no}]の勝者"
    rep = reps.get(norm(team), "")
    rep_html = f'<span class="ih-note">（{escape(rep)}）</span>' if rep else ""
    return f"{escape(team)}{rep_html}"


def render_scorer_row(m, colspan):
    sc = m.get("scorers")
    if not sc or not (sc[0] or sc[1]):
        return ""
    parts = []
    if sc[0]:
        parts.append(f'<span class="cy-sc-team">{escape(short_name(m["a"]))}</span>{escape(sc[0])}')
    if sc[1]:
        parts.append(f'<span class="cy-sc-team">{escape(short_name(m["b"]))}</span>{escape(sc[1])}')
    return (f'<tr class="cy-scorers-row"><td colspan="{colspan}">'
            f'<span class="cy-sc-label">得点：</span>{" ／ ".join(parts)}</td></tr>')


def build_results(sections, matches, reps):
    out = [SCORERS_CSS, '<div class="tk-results">']
    for ri, (_rnd, heading, _nos) in enumerate(ROUNDS):
        games = [m for m in matches if m["round"] == ri]
        out.append(f'<h3 style="font-size:1.05rem;margin:18px 0 8px;">{escape(heading)}</h3>')
        out.append('<div class="cy-scroll">')
        out.append('<table class="ih-history-table">')
        out.append('  <thead><tr><th>No.</th><th>開始</th><th>チーム</th><th>スコア</th><th>チーム</th><th>会場</th></tr></thead>')
        out.append('  <tbody>')
        for m in games:
            ko, venue = SCHEDULE[m["no"]]
            cell_a = team_cell(m["a"], m["src_a"], reps)
            cell_b = team_cell(m["b"], m["src_b"], reps)
            score_html = escape(m["score"]) if m["score"] else "－"
            out.append(
                f'    <tr><td>[{m["no"]}]</td><td>{escape(ko)}</td><td>{cell_a}</td>'
                f'<td class="cy-score">{score_html}</td><td>{cell_b}</td><td>{escape(venue)}</td></tr>'
            )
            sc = render_scorer_row(m, 6)
            if sc:
                out.append(f'    {sc}')
        out.append('  </tbody>')
        out.append('</table>')
        out.append('</div>')
    out.append('</div>')
    if any(m["score"] for m in matches):
        v = viewed(sections)
        v_str = f"・{v}閲覧" if v else ""
        out.append(
            f'<p class="ih-note" style="margin-top:8px;">結果・得点者の出典：JFA公式「'
            f'<a href="{RESULT_URL}" target="_blank" rel="noopener">高円宮杯 JFA 第38回全日本U-15サッカー選手権大会 '
            f'日程・結果</a>」（各試合の公式記録{v_str}）。</p>'
        )
    return "\n".join("        " + ln for ln in out)


def build_scorer_ranking(sections, matches, min_goals=2):
    """data の得点者行から2得点以上の得点ランキングセクションを自動集計して返す。"""
    team_order = {}
    for m in matches:
        if m["round"] == 0:
            for t in (m["a"], m["b"]):
                if t and t not in team_order:
                    team_order[t] = len(team_order)

    counts = Counter()
    missing = 0
    for m in matches:
        if not m["score"]:
            continue
        ga, gb = m["goals"] or (0, 0)
        sc = m.get("scorers")
        if sc:
            for team, side in ((m["a"], sc[0]), (m["b"], sc[1])):
                for name, g in iter_scorer_items(side):
                    if name == "オウンゴール":
                        continue
                    counts[(name, team)] += g
        elif ga + gb > 0:
            missing += 1

    ranked = sorted(
        ((name, team, g) for (name, team), g in counts.items() if g >= min_goals),
        key=lambda x: (-x[2], team_order.get(x[1], 999), x[0]),
    )
    if not ranked:
        return ""

    done = [m for m in matches if m["score"]]
    if matches[-1]["winner"]:
        status = "大会終了・最終結果"
    else:
        ri = done[-1]["round"]
        rgames = [m for m in matches if m["round"] == ri]
        rdone = sum(1 for m in rgames if m["score"])
        rnd_label = ROUNDS[ri][0]
        status = f"{rnd_label}終了時点" if rdone == len(rgames) else f"{rnd_label}途中・{len(done)}試合集計"

    rows = []
    prev_g, rank = None, 0
    for i, (name, team, g) in enumerate(ranked, 1):
        if g != prev_g:
            rank, prev_g = i, g
        cls = " cy-rk-gold" if rank == 1 else (" cy-rk-silver" if rank == 2 else (" cy-rk-bronze" if rank == 3 else ""))
        rows.append(
            f'              <tr><td class="cy-rk-pos{cls}">{rank}</td>'
            f'<td class="cy-rk-name">{escape(name)}</td>'
            f'<td class="cy-rk-team">{escape(team)}</td>'
            f'<td class="cy-rk-goals">{g}</td></tr>'
        )

    v = viewed(sections)
    updated_str = f"最終更新 {escape(v)}（{status}）　" if v else f"（{status}）　"
    miss_note = f"※得点者未入力の試合が{missing}試合あります。" if missing else ""
    nl = "\n"
    return (
        '      <section class="lp-section" id="scorer-ranking">\n'
        f'        {SCORER_RANKING_CSS}\n'
        '        <h2><i class="fas fa-futbol"></i> 得点ランキング</h2>\n'
        f'        <p class="cy-rk-meta">{updated_str}出典：JFA公式「'
        f'<a href="{RESULT_URL}" target="_blank" rel="noopener">高円宮杯 JFA 第38回全日本U-15サッカー選手権大会 日程・結果</a>」</p>\n'
        f'        <p class="cy-rk-note">{min_goals}得点以上の選手を掲載。得点はJFA公式の各試合記録の集計です（オウンゴール・PK戦のキックは含みません）。{miss_note}</p>\n'
        '        <div class="cy-rk-wrap">\n'
        '          <table class="cy-rk-table">\n'
        '            <thead><tr><th class="cy-rk-pos">順</th><th>選手</th><th>チーム</th><th class="cy-rk-goals">得点</th></tr></thead>\n'
        '            <tbody>\n'
        f'{nl.join(rows)}\n'
        '            </tbody>\n'
        '          </table>\n'
        '        </div>\n'
        '      </section>'
    )


def replace_block(page, name, content):
    start, end = f"<!-- TAKAMADO_{name}:START -->", f"<!-- TAKAMADO_{name}:END -->"
    if page.count(start) != 1 or page.count(end) != 1:
        raise SystemExit(f"❌ ページに目印（TAKAMADO_{name}:START/END）がちょうど1組ありません")
    indent = "      " if name == "SCORERS" else ""
    return re.sub(
        re.escape(start) + r".*?" + re.escape(end),
        lambda _m: start + "\n" + content + "\n" + indent + end,
        page, count=1, flags=re.S,
    )


def main():
    sections = read_sections(DATA)
    matches, reps, errs = load(sections)
    if errs:
        print("❌ 検算NG：ページは書き換えていません")
        for e in errs:
            print("  -", e)
        return 1
    n_score = sum(1 for m in matches if m["score"])
    n_sc = sum(1 for m in matches if m["scorers"])
    print(f"✅ 検算OK：16試合・32チーム、全チームに地域の代表順あり、結果あり {n_score}/31試合（得点者あり {n_sc}試合）")
    if "--check" in sys.argv:
        return 0
    bracket_html = build_bracket(sections)
    if not bracket_html:
        print("❌ トーナメント表を描けませんでした")
        return 1
    results_html = build_results(sections, matches, reps)
    scorers_html = build_scorer_ranking(sections, matches)
    with open(PAGE, encoding="utf-8") as f:
        page = f.read()
    new = replace_block(page, "BRACKET", bracket_html)
    new = replace_block(new, "RESULTS", results_html)
    new = replace_block(new, "SCORERS", scorers_html)
    if new == page:
        print("— 変更なし")
        return 0
    with open(PAGE, "w", encoding="utf-8") as f:
        f.write(new)
    print("✅ トーナメント表・対戦結果表・得点ランキングを更新しました：", os.path.relpath(PAGE, ROOT))
    return 0


if __name__ == "__main__":
    sys.exit(main())
