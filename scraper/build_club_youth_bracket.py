#!/usr/bin/env python3
"""クラブユース選手権U-18 2026ページの結果・トーナメント表を作り直す（2026-12-23 新設）。

データ：data/club-youth/club-youth-u18-2026.md（組み合わせと各回戦の結果）
書き換え先：tournaments/club-youth-2026/index.html の次の3か所だけ。sitemap など他のファイルには触らない。
    <!-- CY_LEDE:START/END -->     冒頭の「どこまで進んだか」の文
    <!-- CY_RESULTS:START/END -->  1回戦の表のスコア欄と、2回戦以降の表・結果の出典
    <!-- CY_BRACKET:START/END -->  トーナメント表（SVG。Jユースカップ・県ページと同じ描画関数）
1回戦の表の試合番号・時刻・会場・リンクはページに書いてあるものをそのまま使い、スコア欄だけを入れ替える。

使い方：python3 scraper/build_club_youth_bracket.py [--check]
  --check … ページを書き換えず、組み合わせとデータの検算だけ行う
"""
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
ROW = re.compile(r'(<tr><td>(\d+)</td><td>[^<]*</td><td>[^<]*</td>)(<td>.*?</td>)'
                 r'(?:<td class="cy-score">.*?</td>)?(<td>.*?</td>)(<td>第\d+試合へ</td></tr>)')
norm = jy._norm_team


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
        results = {}
        for ln in sections.get(rnd, []):
            if not ln.strip():
                continue
            one = jy.collect_results({rnd: [ln]})
            if not one:
                errs.append(f"{rnd}：読めない行があります：{ln.strip()}")
                continue
            (key, res), = one.items()
            if key in results:
                errs.append(f"{rnd}：同じ試合が2回書かれています：{ln.strip()}")
            results[key] = res
        winners = []
        for no, (a, b) in zip(NUMBERS[ri], cards):
            res = results.pop(frozenset((norm(a), norm(b))), None) if a and b else None
            m = {"round": ri, "no": no, "a": a, "b": b, "score": None, "winner": None}
            if res:
                ra, ga, gb, pk, _rb = res
                if norm(ra) != norm(a):
                    ga, gb, pk = gb, ga, pk and (pk[1], pk[0])
                if (ga == gb) != bool(pk) or (pk and pk[0] == pk[1]):
                    errs.append(f"{rnd}：{a} {ga}-{gb} {b} のPK戦の書き方が合っていません（同点のときだけ、勝敗のつくPKを書く）")
                else:
                    m["score"] = f"{ga}-{gb}" + (f"（PK {pk[0]}-{pk[1]}）" if pk else "")
                    m["winner"] = a if (pk or (ga, gb))[0] > (pk or (ga, gb))[1] else b
                    m["win_score"] = m["score"] if m["winner"] == a else (
                        f"{gb}-{ga}" + (f"（PK {pk[1]}-{pk[0]}）" if pk else ""))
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
    """1回戦の表はスコア欄だけ入れ替え、2回戦以降は対戦が決まった試合から表にする。"""
    by_no = {m["no"]: m for m in matches}
    table = old[old.index('<div class="cy-scroll">'):old.index("</div>") + len("</div>")]
    table = table.replace("<th>チーム</th><th>チーム</th>", "<th>チーム</th><th>スコア</th><th>チーム</th>")
    table = ROW.sub(lambda r: (r.group(1) + r.group(3) +
                               f'<td class="cy-score">{by_no[int(r.group(2))]["score"] or "－"}</td>' +
                               r.group(4) + r.group(5)), table)
    out = [table]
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
        out.append("          </tbody>\n        </table>\n        </div>")
    if any(m["score"] for m in matches):
        out.append('<p class="ih-note" style="margin-top:8px;">日程・結果の出典：JFA公式「'
                   f'<a href="{RESULT_URL}" target="_blank" rel="noopener">第50回 日本クラブユースサッカー選手権（U-18）大会 '
                   f'日程・結果</a>」（{viewed(sections)}閲覧）。</p>')
    return "        " + "\n        ".join(out)


def render_bracket(sections):
    svg = jy.render_bracket_svg(sections, round_dates=lambda _names: DATES, alive=True)
    return "        " + svg.replace("勝ち残っている学校", "勝ち残っているチーム")


def replace_block(page, name, make):
    start, end = f"<!-- CY_{name}:START -->", f"<!-- CY_{name}:END -->"
    if page.count(start) != 1 or page.count(end) != 1:
        raise SystemExit(f"❌ ページに目印（CY_{name}:START/END）がちょうど1組ありません")
    head, rest = page.split(start)
    old, tail = rest.split(end)
    return f"{head}{start}\n{make(old)}\n        {end}{tail}"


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
    if new == page:
        print("— 変更なし")
        return 0
    PAGE.write_text(new, encoding="utf-8")
    print("✅ 更新しました：", PAGE.relative_to(ROOT))
    return 0


if __name__ == "__main__":
    sys.exit(main())
