#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
県1部の「更新が止まったこと」を見張る
====================================
2026-09-07 新設。データは一切さわらない（読むだけ＋記録を残すだけ）。

なぜ作ったか
------------
2026-07-15に県1部の自動更新が全県で死んだのに、**7週間気づけなかった**。
ワークフローは毎朝動いて緑のままだったからで、「止まったこと」を知らせる仕組みが
無いのが原因だった。しかも2026-09-07に群馬・宮崎・山口という県協会の小さなサイトを
新しい出典として3つ増やしたので、黙って死にうる経路はむしろ増えている。

設計の芯：「データが古いこと」と「取得が壊れたこと」を分ける
-----------------------------------------------------------
      何が起きているか                 打つ手  → 扱い
  X   URL変更・サイト移転・403・パース失敗  ある  → 🔴 赤（3日連続で）
  Y   出典が結果を載せていない・リーグが休み  無い  → 🟡 黄（週次のチャット報告で拾う）

**打つ手があるものだけを赤にする。** Yを赤にすると、直せないものが毎日赤く出続けて、
赤そのものが無視されるようになる。7週間の見逃しより悪い状態になる。

⚠️ 「未消化試合の予定日が過ぎたら赤」という判定は**使えない**。当サイトのJSONは
   未消化試合に日付を持っていない（2026-09-07時点で全46県1,241件すべて `date:""`）。
   未消化の行は総当たり表の空枠で、出典のパーサが未消化行を落としているため。
   出典から予定日を取り込めば使えるようになる（公式14県のみ可能・次段の課題）。

判定
----
  🔴 赤①  公式出典の県で、取得そのものが3日以上続けて失敗している
           （fetch_pref_official.py が自分で書いた result を読む）
  🔴 赤②  全国どこの県でも試合結果が入らなくなった（＝7/15型の全県同時停止）
  🔴 赤③  teams.json を書く導出ジョブ（sync_teams_from_*）が3日以上失敗している
  🟡 黄   個別の県で消化試合数が14日以上増えていない（赤にはしない）
  ⚪️ 情報  構造がおかしい／見張りが黙る状態になっている県

使い方
------
  python scraper/audit_pref_freshness.py            # 判定する（赤にしうる）
  python scraper/audit_pref_freshness.py --report   # 報告だけ。常に終了コード0
終了コード 0=問題なし / 1=赤にすべき問題あり
"""
import argparse
import collections
import json
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import fetch_status                                   # noqa: E402
from jst import today as jst_today                    # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
MATCH_DIR = ROOT / "data" / "league_matches"
# 期限つき例外の台帳（2026-09-25 から実際に読む）。いまは known_source_errors だけ使う。
WATCH_EXCEPTIONS = ROOT / "data" / "fetch_watch_exceptions.json"

# ---------------------------------------------------------------------------
# しきい値
# ---------------------------------------------------------------------------
# 赤②の日数。**推測ではなく実測で決めた**（2026-09-07）。
# 2026年3〜12月の全消化試合の日付を集め、「どの県でも試合が無かった最長の空白」を
# 測ると 25日（2026-07-25〜08-18のインターハイ・お盆の中断）だった。それ＋7日。
# ⚠️ 実測に使ったデータ自身が7/15以降の取り込み停止の影響を受けているため、
#    本当の空白はこれより短い可能性がある（＝この32日は安全側に長めの見積り）。
#    出典の取り込みが正常化した年で測り直すこと。
NATIONAL_STALE_DAYS = 32

# 黄。個別の県の消化数がこれだけ増えていなければ停滞とみなす。
PREF_STALE_DAYS = 14

# 🟡A。手動取り込み（junior-soccer 出典の県）が何日走っていなければ鳴らすか。
# ⚠️ **週1運用を前提にした値**（2026-09-18）。14日だと2週続けて忘れて初めて鳴るので遅い。
#    10日＝1週飛ばして3日で鳴る。
# ⚠️ 🟡C（PREF_STALE_DAYS＝14）とは**別の指標**なので共用しないこと。
#    🟡A＝こちらが取り込めば直る／🟡C＝出典に結果が出ていないか取得の不具合。
MANUAL_IMPORT_STALE_DAYS = 10

# 赤①。取得失敗が何日続いたら赤にするか。
# ⚠️ 「回数」ではなく「日数」で見る。ワークフローは1日2回（7:00/22:00）走るので、
#    回数で3にすると1日半で赤になってしまう。
FETCH_FAIL_DAYS = 3

# オフシーズン。この月は赤を出さない（情報としては出す）。
OFFSEASON_MONTHS = (12, 1, 2)

# ★しきい値は「一時的な失敗がありうるか」で決める（2026-09-08）
#   FETCH_FAIL_DAYS（3日）は「待てば直る一時的な失敗」を吸収するためのもの。
#   出典サイトの一時的な不調やネットワークの失敗はこれで消える。
#   **外部通信をしないジョブは、失敗すれば人が直すまで必ず同じように失敗する。**
#   吸収するものが無いところに待ち時間を置くと、発見が遅れるだけなので初回から赤にする。
#   時間をかけて直したい事情ができたときは、しきい値ではなく
#   data/fetch_watch_exceptions.json（期限つき例外）で扱うこと。理由が記録に残る。
NO_RETRY_JOBS = ("build_tournaments", "u15_hub_page", "u15_pref_pages")


def current_season(today: date) -> str:
    """シーズン年。2月開幕なので1月は前年シーズン扱い（既存の年補完ルールに合わせる）。"""
    return str(today.year if today.month >= 2 else today.year - 1)


def manual_excluded() -> dict:
    """非公式県のうち、**見張りの対象からも外す**県 → 理由（update_pref_cross_tables.py が正本）。

    ⚠️ 2026-09-18：`MANUAL_IMPORT_EXCLUDED` は「**あのスクリプトが取りに行かない**」県の表であって、
       「見張らない」県の表ではない。`watch: True` が付いていれば
       **取り込みはしないが見張りは見る**（埼玉がそれ。人が手で取り込むので止まったら鳴らす）。
       ここで返すのは `watch` が偽のものだけ。
    見張りの対象から外した県は、**毎回の要約に1行出して黙らせない**（⚪️情報に埋めると人に届かない・4-2c）。"""
    try:
        import update_pref_cross_tables as U
        out = {}
        for pref, v in U.MANUAL_IMPORT_EXCLUDED.items():
            if isinstance(v, dict):
                if not v.get("watch"):
                    out[pref] = v.get("reason", "")
            else:
                out[pref] = v          # 旧形式（理由が文字列だけ）も読めるようにしておく
        return out
    except Exception as e:
        print(f"  ※ update_pref_cross_tables を読めませんでした（{e}）。対象外の県は無しとして続けます。")
        return {}


def official_prefs() -> dict:
    """fetch_pref_official.py が担当している県 → 表示名。

    担当外（junior-soccer・Mac実行）の県は赤①の対象にしない。Actionsでは走らないので
    書き込む人がおらず、対象にすると全県が「記録なし＝赤」になってしまう。
    ⚠️ 2026-09-30：platform が "goalnote_saved"（GoalNote 8県・週1の手動取り込み）の県は**ここに入れない**。
       2026-11-13：熊本（"kumamoto_saved"）も同じ（SAVED_PLATFORMS）。
       Actionsでは取りに行かない（robots.txt で拒否）ので、入れると「取得記録なし」になる。
       手動取り込みの県として lastUpdated の古さで🟡Aにする（saved_html_prefs 参照）。
    """
    try:
        import fetch_pref_official as F
        saved = getattr(F, "SAVED_PLATFORMS", ("goalnote_saved",))
        return {p: c.get("label", "") for p, c in F.PREF_OFFICIAL.items()
                if c.get("platform") not in saved}
    except Exception as e:
        print(f"  ※ fetch_pref_official を読めませんでした（{e}）。赤①は判定しません。")
        return {}


def saved_html_prefs() -> set:
    """週1の手動取り込み（Kei が保存したHTMLを読む）の県。GoalNote（2026-09-30）＋熊本（2026-11-13）。"""
    try:
        import fetch_pref_official as F
        saved = getattr(F, "SAVED_PLATFORMS", ("goalnote_saved",))
        return {p for p, c in F.PREF_OFFICIAL.items() if c.get("platform") in saved}
    except Exception:
        return set()


def load_known_source_errors() -> dict:
    """台帳 data/fetch_watch_exceptions.json の known_source_errors を返す（無ければ {}）。

    「原因が分かっている**出典側の**誤り」で検算が通らないリーグを書く台帳（2026-09-25 新設）。
    書いたリーグの verify_failed は、不一致が**台帳のチームだけ**で**期限内**なら🔴ではなく🟡にする。
    ⚠️ 見張りの色を変えるだけ。データの受け入れ（検算ゲート）は変わらず、据え置きのまま。
    ⚠️ 期限・理由・外す条件は必須。どれかが無い行は使わない（黙らせる理由が残らないため）。"""
    try:
        d = json.loads(WATCH_EXCEPTIONS.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except Exception as e:
        print(f"  ※ {WATCH_EXCEPTIONS.name} を読めませんでした（{e}）。台帳は無しとして続けます。")
        return {}
    out = {}
    for pref, v in (d.get("known_source_errors") or {}).items():
        if (isinstance(v, dict) and v.get("expires") and v.get("reason")
                and v.get("remove_when") and v.get("teams")):
            out[pref] = v
        else:
            print(f"  ※ 台帳の {pref} は teams・expires・reason・remove_when のどれかが無いので使いません")
    return out


def load_known_source_outages() -> dict:
    """台帳 data/fetch_watch_exceptions.json の known_source_outages を返す（無ければ {}）。

    [2026-10-25 新設] 「出典サイトそのものが落ちている／ページが消えている」ことを
    人が確かめた県を書く台帳。書いた県の fetch_error は、**期限内なら**🔴ではなく🟡にする。
    きっかけ＝熊本：協会サイトのトップは開くのに /league/ 以下が丸ごと404（10/22〜）。
    こちらで直せるものが無いのに毎日🔴が出続けると、本当の🔴が埋もれる。
    ⚠️ 見張りの色を変えるだけ。データは前回取得分のまま据え置き（取得の試みも毎回続ける）。
    ⚠️ fetch_error だけを下げる。verify_failed など別の失敗は下げない。
    ⚠️ 期限・理由・外す条件は必須。どれかが無い行は使わない。"""
    try:
        d = json.loads(WATCH_EXCEPTIONS.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except Exception as e:
        print(f"  ※ {WATCH_EXCEPTIONS.name} を読めませんでした（{e}）。台帳は無しとして続けます。")
        return {}
    out = {}
    for pref, v in (d.get("known_source_outages") or {}).items():
        if (isinstance(v, dict) and v.get("expires") and v.get("reason")
                and v.get("remove_when")):
            out[pref] = v
        else:
            print(f"  ※ 台帳(outages)の {pref} は expires・reason・remove_when のどれかが無いので使いません")
    return out


def outage_verdict(entry: dict, today: date) -> tuple[bool, str]:
    """fetch_error の県を出典停止の台帳で🟡に下げてよいか → (下げてよいか, 理由の文)。"""
    exp = entry.get("expires", "")
    try:
        if date.fromisoformat(exp) < today:
            return False, f"出典停止の台帳の期限（{exp}）切れ：出典の様子を見直す"
    except ValueError:
        return False, f"出典停止の台帳の期限（{exp}）が日付として読めない"
    return True, ""


def known_error_verdict(r: dict, entry: dict, today: date) -> tuple[bool, str]:
    """verify_failed のリーグを台帳で🟡に下げてよいか → (下げてよいか, 理由の文)。
    下げないとき（🔴のまま）の理由も返す。"""
    exp = entry.get("expires", "")
    try:
        if date.fromisoformat(exp) < today:
            return False, f"台帳の期限（{exp}）切れ：問い合わせるか方式を見直す"
    except ValueError:
        return False, f"台帳の期限（{exp}）が日付として読めない"
    items = r.get("verify_items")
    if not items:
        return False, "検算不一致の全件リストが無いため台帳と照合できない（安全側で赤）"
    allowed = set(entry.get("teams") or [])
    others = [x.get("item", "") for x in items if x.get("team") not in allowed]
    if others:
        return False, "台帳にないチームの不一致: " + " ／ ".join(others)
    return True, ""


def collect_temp_exceptions() -> dict:
    """いま有効な一時的な例外を集める。

    ⚠️ **「除外ルールを作ったら、除外した県を可視化する」**（4-2c）と同じ考え方。
       例外は書いた本人しか覚えていないので、見えるようにしておかないと居座る。
    出どころ:
      - fetch_pref_official.TEMP_EXCEPTIONS … 理由と外す条件を書いた台帳
      - fetch_pref_official.PREF_OFFICIAL[*]["known_bad_existing"]
      - sync_teams_from_pref.REGRESSION_EXEMPT
    台帳に書き忘れていても、実際に効いている例外は後ろ2つから拾えるようにしてある。
    """
    out = {}
    try:
        import fetch_pref_official as F
        out.update(dict(F.TEMP_EXCEPTIONS))
        for pref, cfg in F.PREF_OFFICIAL.items():
            if cfg.get("known_bad_existing"):
                n = len(cfg["known_bad_existing"])
                out[pref] = out.get(pref, "") + f"[known_bad_existing {n}件]"
    except Exception as e:
        out["(読めず)"] = f"fetch_pref_official: {e}"
    try:
        import sync_teams_from_pref as S
        for pref in (S.REGRESSION_EXEMPT or set()):
            out[pref] = out.get(pref, "") + "[REGRESSION_EXEMPT]"
    except Exception as e:
        out["(読めず2)"] = f"sync_teams_from_pref: {e}"
    return out


# ---------------------------------------------------------------------------
# 1県分を読む
# ---------------------------------------------------------------------------
def read_pref(path: Path) -> dict:
    # ⚠️ キーは「pref-」と「.json」を外しただけの名前にする（`osaka-2a` を `osaka` に潰さない）。
    #    1部は従来どおり末尾の「-1」を落として `osaka`・`tokyo` のままにする（既存の記録と互換）。
    pref = path.name[len("pref-"):-len(".json")]
    if pref.endswith("-1"):
        pref = pref[:-2]
    d = json.loads(path.read_text(encoding="utf-8"))
    ms = d.get("matches", [])
    played = [m for m in ms if m.get("status") == "played"]
    teams = len(d.get("official_standings") or d.get("teams") or [])

    # 同じ対戦カードが2回以上出てくるか（向きは問わない）
    pairs = collections.Counter(frozenset((m.get("home"), m.get("away"))) for m in ms)
    dup = sum(1 for v in pairs.values() if v >= 2)

    return {
        "pref": pref,
        "season": str(d.get("season") or ""),
        "teams": teams,
        "played": len(played),
        "total": len(ms),
        "latest_match": max((m["date"] for m in played if m.get("date")), default=""),
        "played_without_date": sum(1 for m in played if not m.get("date")),
        "dup_pairs": dup,
        # 1回戦制の枠か（10チームなら45・8チームなら28）
        "single_round": bool(teams) and len(ms) == teams * (teams - 1) // 2,
        "complete": bool(ms) and len(played) == len(ms),
        "sourceName": d.get("sourceName") or "",
        # 非公式県（Macの手動取り込み）の見張りに使う。update_pref_cross_tables.py が検算一致で保存したときだけ進む。
        "last_updated": str(d.get("lastUpdated") or "")[:10],
    }


def days_between(a: str, b: date) -> int | None:
    """a（YYYY-MM-DD）から b までの日数。a が空なら None。"""
    if not a:
        return None
    try:
        return (b - date.fromisoformat(a)).days
    except ValueError:
        return None


# ---------------------------------------------------------------------------
# 記録の更新（played が変わった日＝last_change を保つのが肝）
# ---------------------------------------------------------------------------
def update_record(rec: dict, cur: dict, today: date, is_official: bool,
                  manual_label: str = "junior-soccer (manual)") -> dict:
    """前回の記録 rec を、今回の実測 cur で更新して返す。"""
    out = dict(rec)
    prev_played = rec.get("played")
    out.update({
        "played": cur["played"], "total": cur["total"], "teams": cur["teams"],
        "latest_match": cur["latest_match"],
        "source": "official" if is_official else manual_label,
        "sourceName": cur["sourceName"],
        "last_updated": cur["last_updated"],
    })

    # last_change は played が変わったときだけ書き換える（毎日上書きしない）。
    if prev_played is None:
        # 初回は履歴が無い。最終試合日を「最後に動いた日」の代わりに置く。
        # 実際に played が動いた日はこれ以降のはずなので、停滞を過大評価しうるが、
        # 次回以降は本当の値に置き換わる。
        out["last_change"] = cur["latest_match"] or today.isoformat()
        out["last_change_note"] = "初回のため最終試合日で代用"
    elif prev_played != cur["played"]:
        out["last_change"] = today.isoformat()
        out.pop("last_change_note", None)
    else:
        out.setdefault("last_change", cur["latest_match"] or today.isoformat())

    # 赤①用。取得結果の連続日数を確定させる。
    # result は fetch_pref_official.py が書く。判定だけここで行う。
    result = rec.get("result", "")
    if not is_official or not result:
        out["result_since"] = ""
        out["result_streak"] = 0
    elif result == "ok":
        out["result_since"] = ""
        out["result_streak"] = 0
    else:
        # 失敗が始まった日。すでに失敗中なら引き継ぐ。
        out["result_since"] = rec.get("result_since") or rec.get("result_date") \
            or today.isoformat()
        out["result_streak"] = int(rec.get("result_streak") or 0) + 1
    return out


# ---------------------------------------------------------------------------
# 判定
# ---------------------------------------------------------------------------
def judge(records: dict, today: date, official: dict, jobs: dict,
          temp_exceptions: dict, excluded: dict | None = None,
          known_errors: dict | None = None, saved: set | None = None,
          outages: dict | None = None) -> dict:
    """赤・黄・情報・正常などをまとめて返す。"""
    offseason = today.month in OFFSEASON_MONTHS
    known_errors = known_errors or {}
    outages = outages or {}
    red, yellow, info, ok = [], [], [], []
    unrecorded, done = [], []
    excluded = excluded or {}
    skipped = []

    # --- 赤① 取得そのものが壊れている（公式県のみ） ---
    for pref in sorted(official):
        r = records.get(pref)
        if not r:
            continue
        result = r.get("result", "")
        if not result:
            unrecorded.append(pref)
            continue
        if result != "ok":
            n = days_between(r.get("result_since", ""), today)
            line = (f"{pref:12s} 取得が失敗しています: {result}"
                    f"（{r.get('result_since', '?')} から{n if n is not None else '?'}日）"
                    f" {r.get('result_note', '')[:60]}")
            # [2026-09-25] 既知の出典の誤り（台帳）。verify_failed のときだけ見る
            entry = known_errors.get(pref) if result == "verify_failed" else None
            if entry:
                lowered, why = known_error_verdict(r, entry, today)
                if lowered:
                    # 何を黙らせているか人が読めるよう、不一致は全件出す
                    yellow.append(
                        f"{pref:12s} 既知の出典の誤り（台帳・期限 {entry['expires']}）: {result}"
                        f"（{r.get('result_since', '?')} から{n if n is not None else '?'}日）"
                        f" 理由: {entry['reason']} ／ 不一致の全件: "
                        + " ／ ".join(x.get("item", "") for x in r.get("verify_items") or []))
                    continue
                line += f"  ※{why}"
            # [2026-10-25] 出典サイトの停止（台帳）。fetch_error のときだけ見る
            oentry = outages.get(pref) if result == "fetch_error" else None
            if oentry:
                lowered, why = outage_verdict(oentry, today)
                if lowered:
                    yellow.append(
                        f"{pref:12s} 出典サイトの停止（台帳・期限 {oentry['expires']}）: {result}"
                        f"（{r.get('result_since', '?')} から{n if n is not None else '?'}日）"
                        f" 理由: {oentry['reason']}")
                    continue
                line += f"  ※{why}"
            if n is not None and n >= FETCH_FAIL_DAYS and not offseason:
                red.append(line)
            else:
                yellow.append(line + f"  ※{FETCH_FAIL_DAYS}日続いたら赤")
            continue
        # result は ok だが、その記録自体が古い＝スクリプトが走っていない
        n = days_between(r.get("result_date", ""), today)
        if n is not None and n >= FETCH_FAIL_DAYS and not offseason:
            red.append(f"{pref:12s} 取得結果が{n}日更新されていません"
                       f"（{r.get('result_date')} が最後。ワークフローで走っていない疑い）")

    # --- ⚪️ 台帳の行が要らなくなったリーグ（2026-09-25） ---
    # 出典が直って検算が通ったのに台帳の行が残っていると、次に同じチームで本当の故障が
    # 起きたとき黙ってしまう。居座らせないよう、ok になったら消すよう知らせる。
    for pref, entry in sorted(known_errors.items()):
        r = records.get(pref) or {}
        if r.get("result") == "ok":
            info.append(f"{pref:12s} 検算が通りました。data/fetch_watch_exceptions.json の"
                        f" known_source_errors の {pref} の行はもう不要です。消してください")
    for pref, entry in sorted(outages.items()):
        r = records.get(pref) or {}
        if r.get("result") == "ok":
            info.append(f"{pref:12s} 取得が戻りました。data/fetch_watch_exceptions.json の"
                        f" known_source_outages の {pref} の行はもう不要です。消してください")

    # --- 赤③ teams.json を書く導出ジョブが失敗している（2026-09-07追加） ---
    # sync_teams_from_leagues / sync_teams_from_pref には continue-on-error: true が
    # 付いている（コミットより前のステップなので、赤くするとその日のサイト更新が
    # 丸ごと止まる）。握りつぶしたままだと、同期が失敗しても緑のまま古い teams.json で
    # ページが作られ、「県ページ・リーグページの上下が食い違う」状態が公開される。
    # → **握りつぶすが、必ず表に出す。** ここで拾って赤にする。
    #   この見張りはコミット・デプロイより後の最終ステップにいるので、
    #   赤にしてもサイトの更新は止まらない。
    # [2026-09-08] build_tournaments を追加。これも continue-on-error: true が付いた
    #   コミットより前のステップで、失敗しても data/tournaments.json は前回の内容が
    #   残るため、大会実績が古いまま静かに公開され続ける（見張りが無かった）。
    # [2026-10-07] U-15のページ生成2本（u15_hub_page / u15_pref_pages）を追加。
    #   generate_u15_pref_pages.py が長野の「日付未定のまま結果が入った試合」で落ち、
    #   後ろのコミットまで止まって U-18 の更新が3回連続で止まった。continue-on-error を付けて
    #   U-18 の更新は止めないかわりに、ここで赤にする。外部通信をしないので初回から赤。
    # [2026-12-17] 東京T2（pref_div2:tokyo）を追加。公式 tleague-u18.com から取る。
    #   読めない・検算不一致のときは既存の division2 を据え置くので、ここで表に出す。
    for job in ("sync_teams_from_leagues", "sync_teams_from_pref", "build_tournaments",
                "u15_hub_page", "u15_pref_pages", "pref_div2:tokyo"):
        e = jobs.get(job)
        if not e:
            info.append(f"{job:12s} まだ一度も記録されていません（初回実行前）")
            continue
        if e.get("result") != "ok":
            n = days_between(e.get("since", ""), today)
            line = (f"{job:12s} 失敗しています: {e.get('result')}"
                    f"（{e.get('since', '?')} から{n if n is not None else '?'}日）"
                    f" {str(e.get('note', ''))[:60]}")
            if job in NO_RETRY_JOBS:
                # 待っても直らない種類の失敗。初回から赤にする。
                # オフシーズンでも赤にする（YAMLの壊れは季節と無関係で、
                # 選手権・クラブユースは12〜1月が本番なので大会実績こそ効いてくる）。
                red.append(line + "  ※外部通信をしないジョブなので初回から赤")
            elif n is not None and n >= FETCH_FAIL_DAYS and not offseason:
                red.append(line)
            else:
                yellow.append(line + f"  ※{FETCH_FAIL_DAYS}日続いたら赤")
            continue
        # ok だが記録自体が古い＝ステップが走っていない
        n = days_between(e.get("date", ""), today)
        if n is not None and n >= FETCH_FAIL_DAYS and not offseason:
            red.append(f"{job:12s} 記録が{n}日更新されていません"
                       f"（{e.get('date')} が最後。ワークフローで走っていない疑い）")

    # --- 赤② 全国同時停止 ---
    national = max((r.get("latest_match", "") for r in records.values()), default="")
    n = days_between(national, today)
    if n is not None and n >= NATIONAL_STALE_DAYS and not offseason:
        red.append(f"{'（全国）':12s} どの県でも試合結果が{n}日入っていません"
                   f"（最新 {national}／基準 {NATIONAL_STALE_DAYS}日）")

    # --- 黄 個別の県の停滞 ---
    season = current_season(today)
    for pref in sorted(records):
        r = records[pref]
        if r.get("season") and r["season"] != season:
            continue                       # 旧シーズンのファイル
        # ★2026-09-15：非公式県（junior-soccer）は「手動取り込みが止まっていること」を見る。
        #   junior-soccer は Actions のIPを403で弾くので、Actionsから取りに行くのをやめ、Macから週1で
        #   update_pref_cross_tables.py を走らせる運用にした。消化数の停滞は試合が無い期間と区別できないので、
        #   取り込みが検算一致で保存したときだけ進む lastUpdated からの日数で黄にする（打つ手＝Macで走らせる）。
        #   赤にはしない（Actions側に打つ手が無い）。
        # ★2026-09-16：🟡は「打つ手」で区別する。行頭の記号がその区別。
        #   🟡A＝こちらが取り込めば直る（lastUpdated から14日）→ Macで走らせる
        #   🟡C＝消化数が14日増えていない（出典に結果が出ていないか、取得の不具合）→ 出典を確認する
        #   ❌ 「出典側が止まっている」を**全国基準日との差**で出す案（🟡B）は入れない。
        #      2026-09-16に5〜9月を1日ずつ再現して全49リーグで測ったところ、差の中央値8日に対し
        #      95%点55日・最大83日で、**夏の中断が全国一斉でない**（7/24まで試合がある県と6/13で前期を終える県がある）ため
        #      30日でも45日でも正常な県が高頻度で鳴った（30日＝延べ1204件・全49リーグが該当）。
        #      「打つ手のある🟡だけを出す」原則に反するので、指標の設計から見直す（宿題）。
        if pref not in official:
            if pref in excluded:
                skipped.append(pref)       # 手動取り込みの対象外（埼玉）。要約に必ず1行出す
                continue
            n_imp = days_between(r.get("last_updated", ""), today)
            # [2026-10-11] 2回戦制の枠が全部埋まった（＝完走した）リーグは、取り込む試合がもう無いので🟡Aに出さない
            #   （石川・岩手が⚪️「全試合消化済み」と🟡A「◯日止まっています」に同時に出て、日数だけ増え続けていた）。
            #   下の complete の分岐（⚪️の情報行）へ回す。⚠️ 枠が1回戦制のまま埋まっているリーグは
            #   「2回戦制／後期のデータが来ていない」疑いがあるので、今までどおり🟡Aに出す（2026-09-14 の大分）。
            finished = r.get("complete") and not r.get("single_round")
            if not finished and (n_imp is None or n_imp >= MANUAL_IMPORT_STALE_DAYS):
                # 🟡A（打つ手があるほう）を見出しにする。🟡Bにも当たる県は末尾に添えるだけ（1リーグ1行）。
                yellow.append(f"🟡A {pref:12s} 手動取り込みが{n_imp if n_imp is not None else '?'}日止まっています"
                              f"（lastUpdated {r.get('last_updated') or '—'}・{r['played']}/{r['total']}"
                              f"・最終試合 {r.get('latest_match') or '—'}"
                              + ("）→ 週1取り込み（GoalNote・熊本。ブラウザで保存したHTMLを読む）"
                                 if pref in (saved or set()) else
                                 "）→ Macで update_pref_cross_tables.py を実行"))
                continue
        if r.get("complete"):
            # ⚠️ 「全試合消化済み」は「シーズン終了」とは限らない。
            #    大分は前期45試合が埋まった時点で complete になるが、実際は後期がある
            #    （2026-09-14発覚：後期は9/12から結果あり。7/19から57日誰も気づけなかった）。
            #    情報行（⚪️）には出ていたが fetch_status の status が ok のままで、週次報告に届かなかった。
            #    枠が1回戦制のまま止まっている県は、2回戦制／後期に入った疑いとして必ず黄に出す。
            #    鳥取（後期グループ分けで34枠）は single_round でないので、ここには入らない。
            n_done = days_between(r.get("last_change", ""), today)
            if r.get("single_round") and n_done is not None and n_done >= PREF_STALE_DAYS:
                yellow.append(f"{pref:12s} 全試合消化済み（{r['played']}/{r['total']}）のまま"
                              f"{n_done}日動いていません＝2回戦制／後期に入った疑い"
                              f"（最終試合 {r.get('latest_match') or '—'}"
                              f"・{r.get('sourceName') or '出典不明'}）")
                continue
            done.append(pref)              # 全試合消化済み（情報行では出す）
            continue
        if pref not in official:
            ok.append(pref)                # 取り込みは14日以内に走っている
            continue
        n = days_between(r.get("last_change", ""), today)
        if n is not None and n >= PREF_STALE_DAYS:
            # 出典側の停滞が30日未満のもの（30日以上は上の🟡Bで拾っている）。
            yellow.append(f"🟡C {pref:12s} 消化数が{n}日変わっていません"
                          f"（{r['played']}/{r['total']}・最終試合 {r.get('latest_match') or '—'}"
                          f"・{r.get('sourceName') or '出典不明'}）"
                          f"→ 出典に新しい結果が出ていないか確認（出ていれば取得の不具合を疑う）")
        else:
            ok.append(pref)

    # --- ⚪️ 情報 ---
    for pref in sorted(records):
        r = records[pref]
        # (1) 1回戦制の枠のままなのに、同じ対戦が2回記録されている
        #     ＝2回戦制が始まったのに枠が増えていない。
        #     枠数そのもの（10チームなら90 or 45）で判定してはいけない。
        #     鳥取は後期がグループ分けで8チーム32枠だが、これは設計どおり。
        if r.get("single_round") and r.get("dup_pairs"):
            info.append(f"{pref:12s} 枠が1回戦制（{r['total']}）のまま、同じ対戦が"
                        f"{r['dup_pairs']}組で2回以上ある＝枠が足りていない疑い")
        # (2) 全試合消化済み＝黄の対象外。見張りが黙るので必ず目に見えるようにする。
        if r.get("complete"):
            info.append(f"{pref:12s} 全試合消化済み（{r['played']}/{r['total']}・"
                        f"最終 {r.get('latest_match') or '—'}）として見張りの対象外です"
                        f"{'／枠が1回戦制なので、2回戦制に入っていないか要確認' if r.get('single_round') else ''}")
        # (3) 消化済みなのに日付が無い試合がある（出典が試合日を公開していない県）
        if r.get("played_without_date"):
            info.append(f"{pref:12s} 消化済みなのに試合日が無い試合が"
                        f"{r['played_without_date']}件（出典が試合日を公開していない）")

    # --- ⚪️ 一時的な例外の可視化（2026-09-07追加） ---
    # 例外は書いた本人しか覚えていないので、放っておくと居座り、ガードが効かないまま
    # 何年も過ぎる。島根が「完了」扱いで7週間黙っていたのと同じ構図になる。
    # **例外がゼロなら「なし」と1行出るだけ。** 常に何か出ていると読み飛ばされる。
    info.append("一時的な例外が有効: " + (
        " ／ ".join(f"{k}（{v}）" for k, v in sorted(temp_exceptions.items()))
        if temp_exceptions else "なし"))

    return {"red": red, "yellow": yellow, "info": info, "ok": ok,
            "unrecorded": unrecorded, "done": done, "skipped": skipped}


def main() -> int:
    parser = argparse.ArgumentParser(description="県1部の更新が止まっていないか点検する")
    parser.add_argument("--report", action="store_true",
                        help="報告だけして常に成功で終わる（赤にしない）")
    parser.add_argument("--no-save", action="store_true",
                        help="data/fetch_status.json に書き込まない")
    args = parser.parse_args()

    today = jst_today()
    official = official_prefs()
    saved = saved_html_prefs()

    # ⚠️ 2026-09-16：対象を `pref-*-1.json`（46ファイル）から `pref-*.json`（＋大阪2部A/B/C＝49）へ広げた。
    #    大阪2部が2か月どの見張りにも入っていなかったのは、対象が「入れたものだけ」だったため。
    #    **既定を「全部入る」にして、新しいリーグが増えたら自動で見張りに入る**向きにする。
    #    ⚠️ 北海道は `pref-hokkaido-1.json` そのものが存在しない（上部の順位表だけ update.py が毎日作っている）。
    paths = sorted(MATCH_DIR.glob("pref-*.json"))
    if not paths:
        print("data/league_matches/pref-*.json が見つかりません。点検をスキップします。")
        return 0

    status = fetch_status.load()
    prev = status.get("pref_leagues", {})
    records = {}
    for p in paths:
        cur = read_pref(p)
        pref = cur["pref"]
        rec = dict(prev.get(pref, {}))
        rec.update({"season": cur["season"], "complete": cur["complete"],
                    "single_round": cur["single_round"], "dup_pairs": cur["dup_pairs"],
                    "played_without_date": cur["played_without_date"]})
        records[pref] = update_record(rec, cur, today, pref in official,
                                      "goalnote (saved HTML・manual)" if pref in saved
                                      else "junior-soccer (manual)")

    excluded = manual_excluded()
    known_errors = load_known_source_errors()
    outages = load_known_source_outages()
    temp_ex = collect_temp_exceptions()
    # 台帳の行も「一時的な例外が有効」に並べる（例外が見えない状態を作らない・4-2c）
    for pref, e in known_errors.items():
        temp_ex[pref] = temp_ex.get(pref, "") + (
            f"[既知の出典の誤り {'・'.join(e.get('teams') or [])} 期限{e.get('expires')}"
            f"・外す条件: {e.get('remove_when')}]")
    for pref, e in outages.items():
        temp_ex[pref] = temp_ex.get(pref, "") + (
            f"[出典サイトの停止 期限{e.get('expires')}・外す条件: {e.get('remove_when')}]")
    j = judge(records, today, official, status.get("jobs", {}),
              temp_ex, excluded, known_errors, saved, outages)
    red, yellow, info, ok = j["red"], j["yellow"], j["info"], j["ok"]

    national = max((r.get("latest_match", "") for r in records.values()), default="")
    print(f"=== 県1部 鮮度チェック（{today.isoformat()} JST）===")
    # ⚠️ 「47県」と書かない。実際は県1部46（北海道は戦績表そのものが無い）＋大阪2部A/B/C。
    n_pref1 = sum(1 for p in paths if p.name.endswith("-1.json"))
    print(f"  対象 {len(records)}リーグ（県1部{n_pref1}＝北海道は戦績表なし／"
          f"追加リーグ{len(records) - n_pref1}） ／ 全国基準日（どこかの県で試合があった最新日）{national}")
    if today.month in OFFSEASON_MONTHS:
        print(f"  ※ {today.month}月はオフシーズンのため赤にしません（情報としては出します）")
    print()
    print(f"🔴 要対応 {len(red)}件")
    for line in red:
        print("   " + line)
    print(f"🟡 情報（打つ手が無いもの・赤にしない） {len(yellow)}件")
    for line in yellow:
        print("   " + line)
    print(f"⚪️ 構造の確認 {len(info)}件")
    for line in info:
        print("   " + line)
    if j["unrecorded"]:
        print(f"   ※ 取得結果がまだ記録されていない公式県 {len(j['unrecorded'])}件"
              f"（fetch_pref_official.py の初回実行前）: {', '.join(j['unrecorded'])}")
    print(f"✅ 正常 {len(ok)}県"
          f"（ほかに全試合消化済みで対象外 {len(j['done'])}県: "
          f"{', '.join(j['done']) if j['done'] else 'なし'}）")
    for pref in j["skipped"]:
        print(f"⏸️ {pref}＝別運用のため見張りの対象外（{excluded.get(pref, '')}）")

    if not args.no_save:
        for pref, r in records.items():
            r["status"] = ("excluded" if pref in j["skipped"]
                           else "alert" if any(pref in line for line in red)
                           else "warn" if any(pref in line for line in yellow) else "ok")
            # 台帳で🟡に下げたリーグは、週次報告で分かるように印を残す
            if r["status"] == "warn" and any(line.startswith(f"{pref:12s} 既知の出典の誤り")
                                            for line in yellow):
                r["status_note"] = "既知の出典の誤り（data/fetch_watch_exceptions.json の台帳による🟡）"
            elif r["status"] == "warn" and any(line.startswith(f"{pref:12s} 出典サイトの停止")
                                              for line in yellow):
                r["status_note"] = "出典サイトの停止（data/fetch_watch_exceptions.json の台帳による🟡）"
            else:
                r.pop("status_note", None)
        status["pref_leagues"] = dict(sorted(records.items()))
        status["pref_leagues"]["_meta"] = {
            "checked": today.isoformat(),
            "national_latest": national,
            "nationalStaleDays": NATIONAL_STALE_DAYS,
            "prefStaleDays": PREF_STALE_DAYS,
            "fetchFailDays": FETCH_FAIL_DAYS,
        }
        fetch_status.save(status)

    if red:
        print()
        print("=" * 70)
        print("❌ 取得が壊れている可能性があります。確認してください。")
        print("   （出典が休みなだけの県は🟡にとどめてあります）")
        print("=" * 70)
        return 0 if args.report else 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
