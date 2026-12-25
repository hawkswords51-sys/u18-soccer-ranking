#!/usr/bin/env python3
"""クラブユース選手権U-18 2026ページの結果・トーナメント表を作り直す（2026-12-23 新設）。

データ：data/club-youth/club-youth-u18-2026.md（組み合わせと各回戦の結果）
書き換え先：tournaments/club-youth-2026/index.html の次の4か所だけ。sitemap など他のファイルには触らない。
    <!-- CY_LEDE:START/END -->     冒頭の「どこまで進んだか」の文
    <!-- CY_RESULTS:START/END -->  1回戦の表のスコア欄・得点者行と、2回戦以降の表・結果の出典
    <!-- CY_BRACKET:START/END -->  トーナメント表（SVG。Jユースカップ・県ページと同じ描画関数）
    <!-- CY_SCORERS:START/END -->  得点ランキング（得点者行から2得点以上を自動集計）
1回戦の表の試合番号・時刻・会場・リンクはページに書いてあるものをそのまま使い、スコア欄だけを入れ替える。

使い方：python3 scraper/build_club_youth_bracket.py [--check]
  --check … ページを書き換えず、組み合わせとデータの検算だけ行う
"""
from collections import Counter
from html import escape
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scraper"))
import generate_jyouth_page as jy  # noqa: E402

DATA = ROOT / "data" / "club-youth" / "club-youth-u18-2026.md"
PAGE = ROOT / "tournaments" / "club-youth-2026" / "index.html"
RESULT_URL = "https://www.jfa.jp/match/club_youth_u18_2026/schedule_result/"
CHAMPION_2025 = "鹿島アントラーズユース"
ROUNDS = ["1回戦", "2回戦", "準々決勝", "準決勝", "決勝"]
DATES = ["12/23", "12/24", "12/26", "12/27", "12/29"]
# トーナメント表の上からの順に並べた試合番号（準決勝が第25・27試合、第26・28試合の勝者どうしのため）
NUMBERS = [[1, 2, 3, 4, 9, 10, 11, 12, 5, 6, 7, 8, 13, 14, 15, 16],
           [17, 18, 21, 22, 19, 20, 23, 24], [25, 27, 26, 28], [29, 30], [31]]
# 2回戦以降のキックオフ時刻（当サイトの試合番号＝連盟マッチスケジュール順。JFA公式と照合済み）
KICKOFF = {
    17: "11:00", 18: "11:00", 19: "11:00", 20: "11:00",
    21: "14:00", 22: "14:00", 23: "14:00", 24: "14:00",
    25: "11:00", 26: "11:00", 27: "14:00", 28: "14:00",
    29: "13:00", 30: "13:00",
    31: "13:00",
}
SHORT_NAME = {
    "鹿島アントラーズユース": "鹿島",
    "アルビレックス新潟U-18": "新潟",
    "愛媛FC U-18": "愛媛",
    "ロアッソ熊本U-18": "熊本",
    "ブラウブリッツ秋田U-18": "秋田",
    "サンフレッチェ広島F.C.ユース": "広島",
    "FC岐阜U-18": "岐阜",
    "ヴィッセル神戸U-18": "神戸",
    "横浜FCユース": "横浜FC",
    "セレッソ大阪U-18": "C大阪",
    "北海道コンサドーレ札幌U-18": "札幌",
    "川崎フロンターレU-18": "川崎F",
    "鹿児島ユナイテッドFC U-18": "鹿児島",
    "ジェフユナイテッド市原・千葉U-18": "千葉",
    "柏レイソルU-18": "柏",
    "名古屋グランパスU-18": "名古屋",
    "FC東京U-18": "FC東京",
    "大分トリニータU-18": "大分",
    "横浜F・マリノスユース": "横浜FM",
    "ジュビロ磐田U-18": "磐田",
    "水戸ホーリーホックユース": "水戸",
    "サガン鳥栖U-18": "鳥栖",
    "ガイナーレ鳥取U-18": "鳥取",
    "東京ヴェルディユース": "東京V",
    "京都サンガF.C. U-18": "京都",
    "アビスパ福岡U-18": "福岡",
    "ガンバ大阪ユース": "G大阪",
    "モンテディオ山形ユース": "山形",
    "カターレ富山U-18": "富山",
    "湘南ベルマーレU-18": "湘南",
    "町田ゼルビアユース": "町田",
    "ベガルタ仙台ユース": "仙台",
}
SCORERS_CSS = (
    '<style class="cy-scorers-css">'
    '#draw .ih-history-table tr:not(.cy-scorers-row) td{background:transparent}'
    '#draw .ih-history-table tr.cy-scorers-row td{background:var(--table-zebra,var(--bg-light,#f8fafc));'
    'font-size:0.82rem;line-height:1.55;color:var(--text-light,#4b5563);padding:4px 12px 6px;'
    'border-top:1px dashed var(--border-color,#e5e7eb)}'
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
ROW = re.compile(r'(<tr><td>(\d+)</td><td>[^<]*</td><td>[^<]*</td>)(<td>.*?</td>)'
                 r'(?:<td class="cy-score">.*?</td>)?(<td>.*?</td>)(<td>第\d+試合へ</td></tr>)')
norm = jy._norm_team


def parse_scorer_line(text):
    """'林勘太、石渡智也 ／ —' を (左の得点者文字列, 右の得点者文字列) に分ける。"""
    parts = re.split(r"\s*[／/]\s*", text, maxsplit=1)
    if len(parts) != 2:
        return None
    return tuple("" if p.strip() in ("", "-", "－", "—", "なし") else p.strip() for p in parts)


def iter_scorer_items(side):
    """'椎葉匠海×3、成田響輝' を (選手名, 得点数) の列に分解する。"""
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
    """'椎葉匠海×3、成田響輝' のような得点者文字列の合計得点数を数える。"""
    return sum(g for _, g in iter_scorer_items(side))


def short_name(team):
    return SHORT_NAME.get(team, re.sub(r"(?:\s*U-18|ユース)$", "", team))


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


def read_sections(path):
    sections, cur = {}, None
    for ln in path.read_text(encoding="utf-8").splitlines():
        m = re.match(r"^##\s+(.+?)\s*$", ln)
        if m:
            cur = m.group(1)
            sections[cur] = []
        elif cur:
            sections[cur].append(ln)
    return sections


def cell_name(cell):
    """表のセルからチーム名だけを取り出す（リンクと（関東1）を外す）。"""
    return re.sub(r"<[^>]+>", "", re.sub(r'<span class="ih-note">.*?</span>', "", cell)).strip()


def load(page):
    """データを読み、試合の一覧（回戦ごと・試合番号つき）と誤りの一覧を返す。"""
    sections = read_sections(DATA)
    errs = []
    pairs = jy.parse_bracket_pairs(sections["トーナメント表"])
    names = {norm(t): t for p in pairs for t in p if t}
    if len(pairs) != 16 or len(names) != 32:
        errs.append(f"組み合わせが16試合・32チームになっていません（{len(pairs)}試合・{len(names)}チーム）")
        return sections, [], {}, errs

    rows = {int(m.group(2)): m for m in ROW.finditer(page)}
    cells = {}
    for no, (a, b) in zip(NUMBERS[0], pairs):
        m = rows.get(no)
        if not m or [cell_name(m.group(3)), cell_name(m.group(4))] != [a, b]:
            errs.append(f"第{no}試合がページの1回戦の表と違います：{a} vs {b}")
            continue
        cells[norm(a)], cells[norm(b)] = m.group(3), m.group(4)

    # 結果を1行ずつ、その回戦の本当の対戦カードと突き合わせながら勝ち上がりを作る
    matches, cards = [], pairs
    for ri, rnd in enumerate(ROUNDS):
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
            one = jy.collect_results({rnd: [ln]})
            if not one:
                errs.append(f"{rnd}：読めない行があります：{ln.strip()}")
                continue
            (key, res), = one.items()
            if key in results:
                errs.append(f"{rnd}：同じ試合が2回書かれています：{ln.strip()}")
            results[key] = res
            last_key = key
        winners = []
        for no, (a, b) in zip(NUMBERS[ri], cards):
            key = frozenset((norm(a), norm(b))) if a and b else None
            res = results.pop(key, None) if key else None
            raw_sc = scorers.pop(key, None) if key else None
            m = {"round": ri, "no": no, "a": a, "b": b, "score": None, "goals": None, "winner": None, "scorers": None}
            if res:
                ra, ga, gb, pk, _rb = res
                swapped = norm(ra) != norm(a)
                if swapped:
                    ga, gb, pk = gb, ga, pk and (pk[1], pk[0])
                m["goals"] = (ga, gb)
                if (ga == gb) != bool(pk) or (pk and pk[0] == pk[1]):
                    errs.append(f"{rnd}：{a} {ga}-{gb} {b} のPK戦の書き方が合っていません（同点のときだけ、勝敗のつくPKを書く）")
                else:
                    m["score"] = f"{ga}-{gb}" + (f"（PK {pk[0]}-{pk[1]}）" if pk else "")
                    m["winner"] = a if (pk or (ga, gb))[0] > (pk or (ga, gb))[1] else b
                    m["win_score"] = m["score"] if m["winner"] == a else (
                        f"{gb}-{ga}" + (f"（PK {pk[1]}-{pk[0]}）" if pk else ""))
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
        cards = list(zip(winners[::2], winners[1::2]))
    if any(m["score"] for m in matches) and not viewed(sections):
        errs.append("「## 結果の閲覧日」に「- 2026年12月23日」の形で日付を書いてください")
    return sections, matches, cells, errs


def viewed(sections):
    m = re.search(r"\d{4}年\d{1,2}月\d{1,2}日", "\n".join(sections.get("結果の閲覧日", [])))
    return m.group(0) if m else ""


def render_lede(matches):
    done = [m for m in matches if m["score"]]
    if not done:
        return ("地域予選は11月15日までに終わり、出場32チームと1回戦の組み合わせが決まりました（11月18日発表）。"
                f"前回王者の{CHAMPION_2025}は、12月23日の1回戦でアルビレックス新潟U-18と対戦します。")
    final = matches[-1]
    if final["winner"]:
        loser = final["b"] if final["winner"] == final["a"] else final["a"]
        return f"12月29日の決勝は{final['winner']}が{loser}に{final['win_score']}で勝ち、優勝しました。"
    ri = done[-1]["round"]
    games = [m for m in matches if m["round"] == ri]
    n = sum(1 for m in games if m["score"])
    if n < len(games):
        text = f"{ROUNDS[ri]}（{DATES[ri]}）は{len(games)}試合のうち{n}試合の結果を掲載しています。"
    else:
        rest = "決勝に進む2チーム" if len(games) == 2 else f"ベスト{len(games)}"
        text = f"{ROUNDS[ri]}（{DATES[ri]}）の全{len(games)}試合が終わり、{rest}が決まりました。"
    last = [m for m in done if CHAMPION_2025 in (m["a"], m["b"])]
    if last:
        m = last[-1]
        won = m["winner"] == CHAMPION_2025
        other = m["b"] if m["a"] == CHAMPION_2025 else m["a"]
        text += (f"前回王者の{CHAMPION_2025}は{ROUNDS[m['round']]}で{other}に{m['win_score']}で勝ちました。" if won else
                 f"前回王者の{CHAMPION_2025}は{ROUNDS[m['round']]}で{other}に敗れました。")
    return text


def render_results(old, sections, matches, cells):
    """1回戦の表はスコア欄と得点者行を入れ替え、2回戦以降は対戦が決まった試合から表にする。"""
    by_no = {m["no"]: m for m in matches}
    table = old[old.index('<div class="cy-scroll">'):old.index("</div>") + len("</div>")]
    table = re.sub(r'\n?\s*<tr class="cy-scorers-row">.*?</tr>', "", table, flags=re.S)
    table = table.replace("<th>チーム</th><th>チーム</th>", "<th>チーム</th><th>スコア</th><th>チーム</th>")

    def r1_row(r):
        m = by_no[int(r.group(2))]
        row = (r.group(1) + r.group(3) +
               f'<td class="cy-score">{m["score"] or "－"}</td>' +
               r.group(4) + r.group(5))
        sc = render_scorer_row(m, 7)
        return row + (f"\n            {sc}" if sc else "")

    table = ROW.sub(r1_row, table)
    out = [SCORERS_CSS, table] if any(m.get("scorers") for m in matches) else [table]
    for ri in range(1, len(ROUNDS)):
        games = sorted((m for m in matches if m["round"] == ri and m["a"] and m["b"]), key=lambda m: m["no"])
        if not games:
            continue
        out.append(f'<h3 style="margin:18px 0 8px;">{ROUNDS[ri]}（{DATES[ri]}）</h3>')
        out.append('<div class="cy-scroll">\n        <table class="ih-history-table">\n'
                   '          <thead><tr><th>試合</th><th>キックオフ</th><th>チーム</th><th>スコア</th><th>チーム</th></tr></thead>\n'
                   '          <tbody>')
        for m in games:
            out.append(f'            <tr><td>{m["no"]}</td><td>{KICKOFF.get(m["no"], "")}</td>{cells[norm(m["a"])]}'
                       f'<td class="cy-score">{m["score"] or "－"}</td>{cells[norm(m["b"])]}</tr>')
            sc = render_scorer_row(m, 5)
            if sc:
                out.append(f"            {sc}")
        out.append("          </tbody>\n        </table>\n        </div>")
    if any(m["score"] for m in matches):
        out.append('<p class="ih-note" style="margin-top:8px;">日程・結果の出典：JFA公式「'
                   f'<a href="{RESULT_URL}" target="_blank" rel="noopener">第50回 日本クラブユースサッカー選手権（U-18）大会 '
                   f'日程・結果</a>」（{viewed(sections)}閲覧）。</p>')
    return "        " + "\n        ".join(out)


def render_bracket(sections):
    svg = jy.render_bracket_svg(sections, round_dates=lambda _names: DATES, alive=True)
    return "        " + svg.replace("勝ち残っている学校", "勝ち残っているチーム")


def team_cell_link(cell, team):
    """1回戦の表セルから地域注記を外し、チームリンク（無ければチーム名のみ）を返す。"""
    if not cell:
        return escape(team)
    inner = re.sub(r"^<td>|</td>$", "", cell)
    inner = re.sub(r'<span class="ih-note">.*?</span>', "", inner).strip()
    return inner or escape(team)


def render_scorer_ranking(sections, matches, cells, min_goals=2):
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
        status = f"{ROUNDS[ri]}終了時点" if rdone == len(rgames) else f"{ROUNDS[ri]}途中（{len(done)}試合集計）"

    rows = []
    prev_g, rank = None, 0
    for i, (name, team, g) in enumerate(ranked, 1):
        if g != prev_g:
            rank, prev_g = i, g
        cls = " cy-rk-gold" if rank == 1 else (" cy-rk-silver" if rank == 2 else (" cy-rk-bronze" if rank == 3 else ""))
        tm_html = team_cell_link(cells.get(norm(team), ""), team)
        rows.append(
            f'              <tr><td class="cy-rk-pos{cls}">{rank}</td>'
            f'<td class="cy-rk-name">{escape(name)}</td>'
            f'<td class="cy-rk-team">{tm_html}</td>'
            f'<td class="cy-rk-goals">{g}</td></tr>'
        )

    miss_note = f"※得点者未入力の試合が{missing}試合あります。" if missing else ""
    nl = "\n"
    return (
        '      <section class="lp-section" id="scorer-ranking">\n'
        f'        {SCORER_RANKING_CSS}\n'
        '        <h2><i class="fas fa-futbol"></i> 得点ランキング</h2>\n'
        f'        <p class="cy-rk-meta">最終更新 {escape(viewed(sections))}（{status}）　出典：JFA公式「'
        f'<a href="{RESULT_URL}" target="_blank" rel="noopener">第50回 日本クラブユースサッカー選手権（U-18）大会 日程・結果</a>」</p>\n'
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


def upsert_scorers_block(page, content):
    start, end = "<!-- CY_SCORERS:START -->", "<!-- CY_SCORERS:END -->"
    if start in page and end in page:
        return replace_block(page, "SCORERS", lambda _o: content)
    anchor = "<!-- CY_BRACKET:END -->\n      </section>"
    if page.count(anchor) != 1:
        raise SystemExit("❌ ページに目印（CY_BRACKET:END の直後の </section>）が見つかりません")
    block = f"\n\n      {start}\n{content}\n      {end}" if content else ""
    return page.replace(anchor, anchor + block, 1)


def replace_block(page, name, make):
    start, end = f"<!-- CY_{name}:START -->", f"<!-- CY_{name}:END -->"
    if page.count(start) != 1 or page.count(end) != 1:
        raise SystemExit(f"❌ ページに目印（CY_{name}:START/END）がちょうど1組ありません")
    head, rest = page.split(start)
    old, tail = rest.split(end)
    indent = "      " if name == "SCORERS" else "        "
    return f"{head}{start}\n{make(old)}\n{indent}{end}{tail}"


def main():
    page = PAGE.read_text(encoding="utf-8")
    sections, matches, cells, errs = load(page)
    if errs:
        print("❌ 検算NG：ページは書き換えていません")
        for e in errs:
            print("  -", e)
        return 1
    print(f"✅ 検算OK：32チーム、結果あり {sum(1 for m in matches if m['score'])}/31試合")
    if "--check" in sys.argv:
        return 0
    new = replace_block(page, "LEDE", lambda _o: "        " + render_lede(matches))
    new = replace_block(new, "RESULTS", lambda o: render_results(o, sections, matches, cells))
    new = replace_block(new, "BRACKET", lambda _o: render_bracket(sections))
    new = upsert_scorers_block(new, render_scorer_ranking(sections, matches, cells))
    if new == page:
        print("— 変更なし")
        return 0
    PAGE.write_text(new, encoding="utf-8")
    print("✅ 更新しました：", PAGE.relative_to(ROOT))
    return 0


if __name__ == "__main__":
    sys.exit(main())
