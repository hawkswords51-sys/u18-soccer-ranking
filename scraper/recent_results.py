# -*- coding: utf-8 -*-
"""
リーグページ「直近の試合結果 / 次節の日程」セクション生成モジュール
------------------------------------------------------------------
generate_league_pages.py から呼ばれ、各リーグの順位表の直上に
「直近の試合結果（第N節）」＋「次節の日程」を差し込むためのもの。

設計のポイント（cross_table.py と同じ思想）:
  - データは data/league_matches/<slug>.json（戦績表と同じファイル）を再利用する。
    → 新しいデータ入力は不要。毎朝の自動更新にそのまま乗る。
  - そのファイルが無い／中身が空のリーグでは空文字 "" を返す → 既存ページに一切影響しない。
  - 「直近節」＝結果が入っている試合のうち最大の md（節）。
    次の節の結果が入るまで、その節の結果が出続ける（＝Keiの要望どおり）。
  - 「次節」＝直近節より後で、まだ結果が入っていない最小の md。
    全日程が終わっていれば次節ブロックは出さない。
  - 配色は CSS 変数（var(--bg-white) 等）を使うのでダークモードでも崩れない。
  - [2026-09-05] 会場・キックオフ時刻を各試合の下に小さく出す。これらは
    プレミア（JFA公式JSON由来）にしか入っていないフィールドなので、
    無いリーグでは自動的に出ない（存在チェック済み・既存ページに影響なし）。
"""
import json
from datetime import date
from pathlib import Path

_MATCH_DIR = Path(__file__).resolve().parent.parent / "data" / "league_matches"

_WD = ("月", "火", "水", "木", "金", "土", "日")


def _html_escape(s) -> str:
    return (str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"))


def _fmt_date(iso: str, style: str = "slash", with_year: bool = False) -> str:
    """'2026-08-29' -> '8/29(土)'（slash）/ '8月29日(土)'（kanji）。
    with_year=True なら先頭に '2026年' を付ける。パースできなければ元の文字列を返す。"""
    if not iso:
        return ""
    try:
        y, m, d = (int(x) for x in str(iso).split("-")[:3])
        wd = _WD[date(y, m, d).weekday()]
    except Exception:
        return _html_escape(iso)
    head = f"{y}年" if with_year else ""
    body = f"{m}月{d}日" if style == "kanji" else f"{m}/{d}"
    return f"{head}{body}({wd})"


def _is_played(m: dict) -> bool:
    return (
        m.get("status") == "played"
        and m.get("hs") is not None
        and m.get("as") is not None
    )


def _md_of(m: dict):
    """節番号。読めなければ None。

    ⚠️ **`md` は 0 が「節が分からない」の意味で入っている県が大半**（出典が節を公開していない）。
    ここは `int()` するだけなので **0 はそのまま 0 が返る**。呼ぶ側が `if md:` のような
    真偽で判定すると、0 の県が丸ごと落ちたり、逆に「第0節」として並んだりする。
    いまこのモジュールを使っているリーグページ15枚は全部 `md` を持っているので実害は無いが、
    **県リーグに広げるときは「0＝未設定」を先に除くこと。**
    （2026-09-17 追記。同じ理由で、未消化枠の割り当て済み判定に `md` を使ってはいけない
      ── `fetch_pref_official.py` の `upcoming` ブロックは専用の印で見ている）
    """
    try:
        return int(m.get("md"))
    except Exception:
        return None


def _match_row(m: dict, link_fn, played: bool, show_sub: bool = True, note: str = "") -> str:
    home = m.get("home", "")
    away = m.get("away", "")
    hn = link_fn(home) if link_fn else _html_escape(home)
    an = link_fn(away) if link_fn else _html_escape(away)
    dt = _fmt_date(m.get("date", ""))
    # [2026-09-06] 日付が無い＝出典が「未定」と言っている試合（延期などで日程が白紙）。
    # 空欄のままだと「日付を取り損ねた」のか「未定」なのか読者に伝わらないので明示する。
    # このモジュールはリーグページ15枚でしか使われていないので、日付を持たない
    # 県リーグの表示には影響しない。
    if not dt and not played:
        dt = '<span class="rr-tbd">日程未定</span>'

    if played:
        hs, a_s = m.get("hs"), m.get("as")
        h_cls = " rr-win" if hs > a_s else ""
        a_cls = " rr-win" if a_s > hs else ""
        center = f'<span class="rr-score">{hs}<span class="rr-dash">-</span>{a_s}</span>'
    else:
        h_cls = a_cls = ""
        center = '<span class="rr-vs">vs</span>'

    # 会場・キックオフ時刻は data/league_matches/<slug>.json に入っているリーグだけ出す
    # （プレミアはJFA公式JSON由来なので有り／プリンス・県リーグは無い）。
    # 無いリーグでも壊れないよう、必ず存在チェックしてから描く。
    # [2026-09-17] 県リーグは `show_sub=False` で呼ぶ（→ render_recent_results_by_date_html）。
    # 県の公式から会場を取り込み始めたので、そのままだと県ページの見た目が勝手に変わる。
    # データには入れるが**出すかどうかは別の判断**なので、いまは出さない。
    sub_bits = [_html_escape(note)] if note else []
    kickoff = str(m.get("kickoff") or "").strip() if show_sub else ""
    venue = str(m.get("venue") or "").strip() if show_sub else ""
    if kickoff:
        sub_bits.append(f"{_html_escape(kickoff)} キックオフ")
    if venue:
        sub_bits.append(_html_escape(venue))
    sub = f'<span class="rr-sub">{"　".join(sub_bits)}</span>' if sub_bits else ""

    return (
        '<li class="rr-row">'
        f'<span class="rr-date">{dt}</span>'
        f'<span class="rr-team rr-home{h_cls}">{hn}</span>'
        f"{center}"
        f'<span class="rr-team rr-away{a_cls}">{an}</span>'
        f"{sub}"
        "</li>"
    )


_STYLE = """<style>
.rr-section{margin:28px 0;}
.rr-section h2.section-title-lp{margin:0 0 8px;}
.rr-meta{font-size:.9rem;color:var(--text-light);margin:0 0 12px;}
.rr-list{list-style:none;margin:0 0 4px;padding:0;border:1px solid var(--border-color);
  border-radius:10px;overflow:hidden;background:var(--bg-white);}
.rr-row{display:grid;grid-template-columns:76px 1fr auto 1fr;align-items:center;gap:8px;
  padding:11px 14px;border-bottom:1px solid var(--border-color);}
.rr-list .rr-row:last-child{border-bottom:none;}
.rr-date{font-size:.85rem;color:var(--text-light);white-space:nowrap;}
.rr-date .rr-tbd{opacity:.85;}
.rr-team{font-size:1rem;color:var(--text-dark);line-height:1.35;}
.rr-home{text-align:right;}
.rr-away{text-align:left;}
.rr-team a{color:var(--text-dark);text-decoration:none;border-bottom:1px dotted var(--border-color);}
.rr-team a:hover{color:var(--accent-color);}
.rr-win{font-weight:700;}
.rr-score{font-weight:700;font-size:1.12rem;color:var(--accent-color);white-space:nowrap;
  min-width:62px;text-align:center;}
.rr-score .rr-dash{margin:0 5px;opacity:.6;font-weight:400;}
.rr-vs{font-size:.85rem;color:var(--text-light);min-width:62px;text-align:center;}
.rr-sub{grid-column:1 / -1;font-size:.78rem;color:var(--text-light);text-align:center;
  margin-top:3px;line-height:1.4;}
.rr-next-h{margin:20px 0 6px;font-size:1.05rem;font-weight:700;color:var(--text-dark);
  display:flex;align-items:center;gap:8px;}
.rr-next-h .rr-badge{font-size:.72rem;font-weight:700;letter-spacing:.04em;padding:3px 9px;
  border-radius:999px;background:var(--primary-hover-bg);color:var(--accent-color);}
.rr-done{font-size:.92rem;color:var(--text-light);margin-top:14px;}
.rr-src{font-size:.82rem;color:var(--text-light);margin:8px 0 0;}
.rr-src a{color:var(--text-light);}
@media (max-width:600px){
  .rr-row{grid-template-columns:1fr auto 1fr;gap:6px;padding:10px 10px 9px;
    row-gap:2px;}
  .rr-date{grid-column:1 / -1;order:-1;font-size:.78rem;}
  .rr-team{font-size:.92rem;}
  .rr-score{font-size:1.02rem;min-width:52px;}
  .rr-vs{min-width:52px;}
}
</style>"""


def pick_rounds(slug: str):
    """リーグ slug の「直近節」と「次節」を選ぶ（日本語リーグページと英語ページの共通部品）。

    [2026-09-27] 英語ページ（generate_en_pages.py）でも同じ試合を出すため、
    render_recent_results_html の中にあった「節の選び方」をそのまま切り出した。
    日本語ページの出力は切り出し前と1文字も変わらないことを15リーグで確認済み。

    戻り値: dict（data, last_md, last_matches, last_played, pending, next_md, next_matches）
            データが無い／1試合も消化していないときは None。
    """
    path = _MATCH_DIR / f"{slug}.json"
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None

    matches = [m for m in data.get("matches", []) if _md_of(m) is not None]
    if not matches:
        return None

    played = [m for m in matches if _is_played(m)]
    if not played:
        return None

    # --- 直近節の決め方（ここが肝） ---
    # ① 節番号(md)の大きさでは決められない。プリンス東北のように「延期分を第18節として
    #    4月に消化する」等、mdが日付順に並ばないリーグが実在する（2026-08-29確認）。
    # ② 「いちばん新しい試合日」でも決められない。プレミアWESTや北信越2部のように、
    #    古い節の延期分が1試合だけ後日に組まれることがあり、その1試合に引きずられる。
    # → 各節の「代表日＝消化済み試合の日付の中央値」で比較する。延期分は少数派なので
    #    中央値には影響せず、節が本来行われた日で正しく比較できる。
    md_dates = {}
    for m in played:
        md_dates.setdefault(_md_of(m), []).append(str(m.get("date") or ""))

    def _rep(md):
        ds = sorted(md_dates[md])
        return ds[len(ds) // 2]

    last_md = max(md_dates, key=lambda md: (_rep(md), len(md_dates[md]), md))
    last_rep_date = _rep(last_md)
    last_matches = sorted(
        [m for m in matches if _md_of(m) == last_md],
        key=lambda m: (str(m.get("date") or ""), str(m.get("home") or "")),
    )
    last_played = [m for m in last_matches if _is_played(m)]
    if not last_played:
        return None
    pending = [m for m in last_matches if not _is_played(m)]

    # --- 次節 = 直近節より後に予定されていて、まだ結果が入っていない最も早い節 ---
    # [2026-09-27 修正] 節の代表日は「その節の全試合（消化済み＋未消化）の日付の中央値」で比べる。
    #   以前は「未消化試合だけの中央値」だったため、延期分だけが残った古い節（例：プリンス関東2部の
    #   第10節＝本来9/5〜6、延期分が9/30と10/18）の代表日が未来の日付になり、「次節 第10節」と
    #   表示されていた。全試合で見れば第10節の代表日は9/6＝直近節より前なので候補から外れる。
    #   日付の無い試合（日程未定）は代表日の計算に入れない。
    #   実例：第10節の日付は 9/5・9/6・9/30・10/18（＋未定1）→ 代表日 9/6。未消化が1試合も無い節は候補にしない。
    all_dates, has_unplayed = {}, set()
    for m in matches:
        md = _md_of(m)
        if md == last_md:
            continue
        if not _is_played(m):
            has_unplayed.add(md)
        if m.get("date"):
            all_dates.setdefault(md, []).append(str(m.get("date")))

    def _nrep(md):
        # 試合数が偶数のときは「真ん中2つのうち早いほう」を代表日にする（延期分に引っぱられにくくする）
        ds = sorted(all_dates[md])
        return ds[(len(ds) - 1) // 2]

    cands = [md for md in has_unplayed if md in all_dates and _nrep(md) > last_rep_date]
    next_md = min(cands, key=lambda md: (_nrep(md), md)) if cands else None
    next_matches = []
    makeups = []
    if next_md is not None:
        next_matches = sorted(
            [m for m in matches if _md_of(m) == next_md],
            key=lambda m: (str(m.get("date") or ""), str(m.get("home") or "")),
        )
        # [2026-09-27 追加] 延期分の試合＝直近節・次節以外の節の未消化試合のうち、
        #   直近節より後・次節の最初の試合日より前に日付が入っているもの（次節より先に行われる再試合）。
        nd = sorted(str(m.get("date")) for m in next_matches if m.get("date") and not _is_played(m))
        if nd:
            makeups = sorted(
                [m for m in matches
                 if not _is_played(m) and _md_of(m) not in (last_md, next_md)
                 and m.get("date") and last_rep_date < str(m.get("date")) < nd[0]],
                key=lambda m: (str(m.get("date")), str(m.get("home") or "")),
            )
    return {
        "data": data,
        "last_md": last_md,
        "last_matches": last_matches,
        "last_played": last_played,
        "pending": pending,
        "next_md": next_md,
        "next_matches": next_matches,
        "makeups": makeups,
    }


def render_recent_results_html(slug: str, label: str = "", link_fn=None) -> str:
    """リーグ slug の「直近の試合結果＋次節」セクションHTMLを返す。
    データが無い / 1試合も消化していない場合は ''（空文字）。

    link_fn: チーム名 -> 表示用HTML（チーム詳細ページへのリンク付き）に変換する関数。
             省略時はエスケープしたテキストのみ。
    """
    r = pick_rounds(slug)
    if r is None:
        return ""
    data = r["data"]
    last_md = r["last_md"]
    last_played = r["last_played"]
    pending = r["pending"]
    next_md = r["next_md"]
    next_matches = r["next_matches"]

    dates = sorted({str(m.get("date")) for m in last_played if m.get("date")})
    if len(dates) == 1:
        date_label = _fmt_date(dates[0], "kanji", with_year=True)
    elif dates:
        date_label = f'{_fmt_date(dates[0], "kanji", with_year=True)}〜{_fmt_date(dates[-1], "kanji")}'
    else:
        date_label = ""

    rows = [_match_row(m, link_fn, True) for m in last_played]
    for m in pending:
        rows.append(_match_row(m, link_fn, False))

    label_txt = _html_escape(label).strip()
    meta_bits = []
    if date_label:
        meta_bits.append(date_label)
    meta_bits.append(f"{len(last_played)}試合")
    if pending:
        meta_bits.append(f"未実施{len(pending)}試合")
    meta = "　".join(meta_bits)

    nl = "\n"
    html = [
        '      <section class="lp-section rr-section" id="recent-results">',
        _STYLE,
        f'        <h2 class="section-title-lp"><i class="fas fa-bolt"></i> '
        f"{label_txt}直近の試合結果（第{last_md}節）</h2>",
        f'        <p class="rr-meta">{meta}</p>',
        '        <ul class="rr-list">',
        nl.join("          " + r for r in rows),
        "        </ul>",
    ]

    if next_md is not None:
        ndates = sorted({str(m.get("date")) for m in next_matches if m.get("date")})
        if len(ndates) == 1:
            nlabel = _fmt_date(ndates[0], "kanji", with_year=True)
        elif ndates:
            nlabel = f'{_fmt_date(ndates[0], "kanji", with_year=True)}〜{_fmt_date(ndates[-1], "kanji")}'
        else:
            nlabel = "日程未定"
        nrows = [_match_row(m, link_fn, _is_played(m)) for m in next_matches]
        html += [
            f'        <h3 class="rr-next-h"><span class="rr-badge">NEXT</span>'
            f"次節 第{next_md}節　{nlabel}</h3>",
            '        <ul class="rr-list">',
            nl.join("          " + r for r in nrows),
            "        </ul>",
        ]
        makeups = r.get("makeups") or []
        if makeups:
            mrows = [_match_row(m, link_fn, False, note=f"第{_md_of(m)}節の延期分") for m in makeups]
            html += [
                '        <h3 class="rr-next-h rr-makeup-h">延期分の試合（次節より前に開催）</h3>',
                '        <ul class="rr-list">',
                nl.join("          " + r for r in mrows),
                "        </ul>",
            ]
    else:
        # [2026-12-10] 「次節が無い」だけでは全日程終了と言えない。最終節そのものが延期になると
        #   その節が「直近節」になり次節が無くなる（プリンス九州2部 第18節 12/6 の4試合が悪天候で延期）。
        #   リーグ全体に未実施の試合が残っていれば「全日程終了」は出さない。
        #   日付が今日以降の未実施試合があれば「残り」、無ければ（過去日付・日付なし）振替日未定とみなす。
        left = [m for m in data.get("matches", []) if not _is_played(m)]
        if left:
            from jst import today as _jst_today
            t = _jst_today().isoformat()
            has_future = any(str(m.get("date") or "") >= t for m in left)
            if has_future:
                msg = f"未実施の試合が残っています（あと{len(left)}試合）。順位は全試合の終了後に確定します。"
            else:
                msg = (f"延期などで未実施の試合が{len(left)}試合残っています（日程未定）。"
                       "順位は残りの試合の終了後に確定します。")
            html.append(f'        <p class="rr-done">{msg}</p>')
        else:
            html.append(
                '        <p class="rr-done">全日程が終了しました。最終順位は下の順位表をご覧ください。</p>'
            )

    src = data.get("source", "")
    last_updated = data.get("lastUpdated", "")
    src_bits = []
    if last_updated:
        src_bits.append(f"最終更新 {_html_escape(last_updated)}")
    if src:
        # 出典サイト名はURLのドメインから機械的に出す。
        # リーグによって koko-soccer.com と jfa.jp が混在しているため決め打ちにしない。
        host = str(src).split("//")[-1].split("/")[0]
        if host.startswith("www."):
            host = host[4:]
        src_bits.append(
            f'出典 <a href="{_html_escape(src)}" target="_blank" '
            f'rel="nofollow noopener">{_html_escape(host)}</a>'
        )
    if src_bits:
        html.append('        <p class="rr-src">' + "　".join(src_bits) + "</p>")

    html.append("      </section>")
    return nl.join(html) + nl


# ============================================================
# 県ページ用（2026-09-06追加）: 日付ベースの「直近の試合結果」
# ------------------------------------------------------------
# 県1部の data/league_matches/pref-*.json は **節番号(md)を持たない**
# （全試合 md=0 ／出典の junior-soccer.jp 等が節を公開していないため）。
# そのためリーグページ版の「第N節」方式はそのままでは使えない。
# 代わりに「最新の開催日 ± window_days 日」＝直近の週末で束ねて出す。
# 未消化試合は日付そのものが入らない仕様なので「次節」ブロックは出さない。
# データが無い／1試合も消化していない県では '' を返す＝既存ページに影響なし。
# ============================================================
def render_recent_results_by_date_html(
    slug: str,
    heading: str = "直近の試合結果",
    link_fn=None,
    window_days: int = 2,
    note: str = "",
) -> str:
    """節を持たないリーグ（県1部）向け。最新の開催日から window_days 日以内の
    消化試合をまとめて出す。データが無ければ ''（空文字）。"""
    path = _MATCH_DIR / f"{slug}.json"
    if not path.exists():
        return ""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return ""

    played = [m for m in data.get("matches", []) if _is_played(m) and m.get("date")]
    if not played:
        return ""

    def _d(m):
        try:
            y, mo, dd = (int(x) for x in str(m.get("date")).split("-")[:3])
            return date(y, mo, dd)
        except Exception:
            return None

    dated = [(d, m) for d, m in ((_d(m), m) for m in played) if d is not None]
    if not dated:
        return ""

    latest = max(d for d, _ in dated)
    # 最新の開催日を含む「かたまり」＝土日開催の1節に相当する範囲。
    # 例）9/6(日)が最新なら 9/4〜9/6 の試合をまとめて出す。
    rows_src = sorted(
        [(d, m) for d, m in dated if (latest - d).days <= window_days],
        key=lambda t: (t[0], str(t[1].get("home") or "")),
    )

    dates = sorted({d for d, _ in rows_src})
    if len(dates) == 1:
        date_label = _fmt_date(dates[0].isoformat(), "kanji", with_year=True)
    else:
        date_label = (
            f'{_fmt_date(dates[0].isoformat(), "kanji", with_year=True)}'
            f'〜{_fmt_date(dates[-1].isoformat(), "kanji")}'
        )

    # ⚠️ show_sub=False：県ページでは会場・キックオフ時刻を出さない（→ _match_row のコメント）
    rows = [_match_row(m, link_fn, True, show_sub=False) for _, m in rows_src]

    nl = "\n"
    html = [
        '      <section class="lp-section rr-section" id="recent-results">',
        _STYLE,
        f'        <h2 class="section-title-lp"><i class="fas fa-bolt"></i> '
        f"{_html_escape(heading)}</h2>",
        f'        <p class="rr-meta">{date_label}　{len(rows)}試合</p>',
        '        <ul class="rr-list">',
        nl.join("          " + r for r in rows),
        "        </ul>",
    ]
    if note:
        html.append(f'        <p class="rr-src">{_html_escape(note)}</p>')

    src = data.get("source", "")
    src_name = data.get("sourceName", "")
    last_updated = data.get("lastUpdated", "")
    src_bits = []
    if last_updated:
        src_bits.append(f"最終更新 {_html_escape(last_updated)}")
    if src:
        if not src_name:
            src_name = str(src).split("//")[-1].split("/")[0]
            if src_name.startswith("www."):
                src_name = src_name[4:]
        src_bits.append(
            f'出典 <a href="{_html_escape(src)}" target="_blank" '
            f'rel="nofollow noopener">{_html_escape(src_name)}</a>'
        )
    if src_bits:
        html.append('        <p class="rr-src">' + "　".join(src_bits) + "</p>")

    html.append("      </section>")
    return nl.join(html) + nl


# 単体テスト用: python recent_results.py prince-hokkaido
if __name__ == "__main__":
    import sys
    s = sys.argv[1] if len(sys.argv) > 1 else "premier-east"
    # 県1部（pref-*）は節を持たないので日付ベース版を呼ぶ
    if s.startswith("pref-"):
        out = render_recent_results_by_date_html(s)
    else:
        out = render_recent_results_html(s, label="")
    print(out if out else f"(データなし: {s}.json)")
