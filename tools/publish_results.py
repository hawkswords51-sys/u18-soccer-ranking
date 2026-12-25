#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""試合結果と、内定・代表ニュースの公開だけを安全に行う道具（2026-12-20 新設）。手順は tools/試合結果の公開手順.md。

  python3 tools/publish_results.py check   <種類> --source URL --expect "文字"
  python3 tools/publish_results.py publish <種類> --source URL --expect "文字" --message "日本語の説明"

種類: takamado-u15 ／ prince-playoff ／ senshuken ／ club-youth ／ news（内定・代表ニュース）
--source は値の出典（複数可）。--expect は公開ページに新しく出るはずの文字（複数可）。
news だけは --source "氏名=URL" の形も使い、--expect は省ける（足した氏名を自動で確かめる）。

check   … 公開はしない。リポジトリの外に作ったコピーで生成し、変わった点を出す。
publish … check をやり直し、Kei の画面に承認の窓を出す。「公開する」が押されたときだけ
          決まったファイルだけをコミットして push し、公開ページを確かめる。

1つでも予定と違えば [中止] を出して終わる（終了コード1）。そのときは直そうとせず Kei に報告する。
"""
import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
from html import unescape
from pathlib import Path

# AIツールの画面からだと、必要な部品（yaml）の無い Mac 標準の python3 や、gh の見えない状態で動くことがある
os.environ["PATH"] += os.pathsep + "/opt/homebrew/bin"
try:
    import yaml
except ModuleNotFoundError:
    PYTHON = "/opt/anaconda3/bin/python3"
    if sys.executable == PYTHON or not os.path.exists(PYTHON):
        sys.exit("[中止] yaml の入った python3 が見つかりません。Claude Code に回してください")
    os.execv(PYTHON, [PYTHON, *sys.argv])

sys.dont_write_bytecode = True
import news_rules  # noqa: E402  内定・代表ニュースの点検（同じ tools/ の中）

ROOT = Path(__file__).resolve().parent.parent
WAIT_DEPLOY = ROOT / ".claude" / "skills" / "kokai" / "wait_deploy.py"
SITE = "https://u18-soccer.com/"
MAX_LINES = 80  # 1回の結果反映でこれより多く変わるのはおかしい

# data    … AIツールが直すファイル。これ以外のデータはコミットしない
# scripts … コピーの中で動かす生成スクリプト
# pages   … 生成で変わってよいページ（確認もこのページで行う）
# prefixes… 生成で変わってよいページの場所（どのチームのページが変わるかは選手しだいのとき）
# commit_pages … GitHub の自動処理では作り直されないので、一緒にコミットするページ
KINDS = {
    "takamado-u15": {
        "label": "高円宮杯U-15選手権2026",
        "data": ["data/u15/takamado-u15-2026-bracket.md"],
        "scripts": ["build_takamado_u15_bracket.py"],
        "pages": ["tournaments/takamado-u15-2026/index.html"],
        "commit_pages": ["tournaments/takamado-u15-2026/index.html"],
    },
    "prince-playoff": {
        "label": "プリンスリーグ参入戦",
        "data": ["data/prince_playoff_outlook.yml", "data/promotion_history.yml"],
        "scripts": ["generate_prince_playoff_outlook.py", "generate_promotion_history_page.py"],
        "pages": ["tournaments/promotion-playoff-2026/index.html", "leagues/promotion-relegation/index.html"],
        "commit_pages": [],
    },
    "senshuken": {
        "label": "第105回選手権 本大会",
        "data": ["data/tournaments/senshuken-final-2026.md"],
        "scripts": ["generate_senshuken_page.py"],
        "pages": ["tournaments/senshuken-2026/index.html"],
        "commit_pages": [],
    },
    "club-youth": {
        "label": "クラブユース選手権U-18 2026",
        "data": ["data/club-youth/club-youth-u18-2026.md"],
        "scripts": ["build_club_youth_bracket.py"],
        "pages": ["tournaments/club-youth-2026/index.html"],
        "commit_pages": ["tournaments/club-youth-2026/index.html"],
    },
    "news": {
        "label": "内定・代表ニュース",
        "data": news_rules.DATA,
        # GitHub の自動処理と同じ順番
        "scripts": ["generate_team_pages.py", "generate_national_team_page.py", "generate_pro_signings_page.py",
                    "generate_university_signings.py", "generate_en_pages.py"],
        "pages": ["national-team/index.html", "pro-signings/index.html"],
        "prefixes": ("teams/", "en/", "university/pro-signings-"),
        "commit_pages": [],
    },
}
REGIONS = {"tohoku": "東北", "kanto": "関東", "hokushinetsu": "北信越", "tokai": "東海",
           "kansai": "関西", "chugoku": "中国", "shikoku": "四国", "kyushu": "九州"}


class Stop(Exception):
    """予定と違うことが起きた。"""


def git(*args, check=True):
    r = subprocess.run(["git", "-c", "core.quotepath=false", *args], cwd=ROOT, capture_output=True, text=True)
    if check and r.returncode:
        raise Stop(f"git {args[0]} が失敗しました：{(r.stderr or r.stdout).strip()}")
    return r


def prepare_git():
    """main にいて、未公開のコミットや add 済みのものが無いことを確かめ、最新にそろえる。"""
    branch = git("branch", "--show-current").stdout.strip()
    if branch != "main":
        raise Stop(f"いまのブランチが main ではありません（{branch or '不明'}）")
    if git("diff", "--cached", "--name-only").stdout.strip():
        raise Stop("add 済みのファイルが残っています")
    git("fetch", "-q", "origin", "main")
    if git("log", "--oneline", "origin/main..HEAD").stdout.strip():
        raise Stop("まだ push されていないコミットが手元にあります")
    git("merge", "-q", "--ff-only", "origin/main")


def changed_files(kind):
    files = [ln[3:].strip('"') for ln in git("status", "--porcelain", "--untracked-files=all").stdout.splitlines()]
    changed = [f for f in files if f in kind["data"]]
    others = [f for f in files if f not in kind["data"]]
    # sitemap.xml＝リポジトリの中で生成した印。この大会のページと道具そのものも、手で変えてはいけない
    bad = [f for f in others if f == "sitemap.xml" or f in kind["pages"] or f.startswith("tools/")
           or f.startswith(kind.get("prefixes", ("tools/",)))]
    if bad:
        raise Stop("この作業で変わるはずのないファイルが変わっています（元に戻さずに報告）：" + "、".join(bad))
    if not changed:
        raise Stop("データの変更がありません：" + "、".join(kind["data"]))
    if others:
        print("ℹ️ 次の変更は別の作業のものとみなし、コミットに入れません：" + "、".join(others))
    return changed


def check_prince(root):
    """参入戦ページとまとめページの元データで、スコアが食い違う・片方だけに入っているのを見つける。"""
    outlook, history = (yaml.safe_load((root / f).read_text(encoding="utf-8"))
                        for f in KINDS["prince-playoff"]["data"])
    season = next(s for s in history["seasons"] if s["id"].startswith(str(outlook["season"])))
    hist = {r["region"]: r for r in season["prince_playoffs"]}

    def score(res):
        if not res:
            return None
        pk = res.get("pk")
        return f"{res['home']}-{res['away']}" + (f" PK{pk[0]}-{pk[1]}" if pk else "")

    for key, name in REGIONS.items():
        a = [score(g.get("result")) for g in outlook[f"{key}_bracket"]["games"]]
        b = [m["score"] + (f" PK{m['pk']}" if m.get("pk") else "") if m.get("score") else None
             for rd in hist[name]["rounds"] for m in rd["matches"]]
        # 条件しだいで行う試合（代表③決定戦など）の枠は片方にしか無いので、結果の入った試合だけを順に比べる
        if [x for x in a if x] != [x for x in b if x]:
            raise Stop(f"{name}のスコアが2つのファイルで違います（片方の書き忘れかも）\n"
                       f"  参入戦ページ：{a}\n  昇格まとめ　：{b}")
        if all(b) and hist[name].get("status") == "in_progress":
            print(f"⚠️ {name}は昇格まとめの全試合に結果が入りましたが「進行中」のままです。"
                  "まだ試合が残る場合だけ、このままでよいです")


def run_scripts(kind, copy):
    """コピーの中で生成し、警告の行を返す。"""
    out = []
    for s in kind["scripts"]:
        r = subprocess.run([sys.executable, f"scraper/{s}"], cwd=copy, capture_output=True, text=True)
        if r.returncode:
            raise Stop(f"{s} がエラーで止まりました：\n{(r.stdout + r.stderr)[-1500:]}")
        out += (r.stdout + r.stderr).splitlines()
    return {ln.strip() for ln in out if re.search(r"要確認|⚠|❌|Traceback", ln)}


def plain(html):
    """タグを外した文字だけにする。"""
    html = re.sub(r"(?s)<(script|style)\b.*?</\1>", "", html)
    return unescape(re.sub(r"[ \t]+", " ", re.sub(r"<[^>]+>", "\n", html)))


def build(kind, changed, copy):
    """公開済みの状態で1回、変更を入れてもう1回生成し、前後のページを返す。"""
    archive = subprocess.run(["git", "archive", "HEAD"], cwd=ROOT, capture_output=True, check=True).stdout
    subprocess.run(["tar", "-x", "-C", str(copy)], input=archive, check=True)
    warn_before = run_scripts(kind, copy)
    # 変わったファイルを調べるため、一時コピーの中だけで git を使う（本物のリポジトリとは無関係）
    subprocess.run(["git", "init", "-q"], cwd=copy, check=True)
    subprocess.run(["git", "add", "-A"], cwd=copy, check=True)

    for f in changed:
        shutil.copyfile(ROOT / f, copy / f)
    if kind is KINDS["prince-playoff"]:
        check_prince(copy)
    new_warn = run_scripts(kind, copy) - warn_before
    if new_warn:
        raise Stop("生成のときに新しい警告が出ました：\n  " + "\n  ".join(sorted(new_warn)))
    got = subprocess.run(["git", "-c", "core.quotepath=false", "status", "--porcelain"],
                         cwd=copy, capture_output=True, text=True, check=True).stdout.splitlines()
    # 1文字目は add 済みの印（一時コピーでは全部 A）、2文字目が今回の生成での変化
    touched = [ln[3:].strip('"') for ln in got if ln[1] != " " and "__pycache__" not in ln]
    extra = [f for f in touched if f not in changed + kind["pages"] + ["sitemap.xml"]
             and not (f.startswith(kind.get("prefixes", ())) and f.endswith("index.html"))]
    if extra:
        raise Stop("予定外のファイルが変わりました：" + "、".join(extra))
    pages = kind["pages"] + [f for f in touched if f.endswith("index.html") and f not in kind["pages"]]
    # 変更前のページは、add しておいた一時コピーから取り出す（無ければ新しいページ）
    before = {p: subprocess.run(["git", "show", f":{p}"], cwd=copy, capture_output=True).stdout.decode("utf-8")
              for p in pages}
    after = {p: (copy / p).read_text(encoding="utf-8") for p in pages}
    if before == after:
        raise Stop("データを直したのに、ページが変わりませんでした（書き方が違うかも）")
    return before, after


def check(name, sources, expects):
    kind = KINDS[name]
    news = kind is KINDS["news"]
    for s in sources:
        if not news and not re.match(r"https?://\S+$", s):
            raise Stop(f"出典がURLではありません：{s}")
    prepare_git()
    changed = changed_files(kind)
    data = {f: (ROOT / f).read_bytes() for f in changed}
    diff = git("diff", "-U0", "HEAD", "--", *changed).stdout
    lines = [ln for ln in diff.splitlines() if re.match(r"[+-]", ln) and not re.match(r"(\+\+\+|---) ", ln)]
    if len(lines) > MAX_LINES:
        raise Stop(f"変更が{len(lines)}行あります。結果の反映にしては多すぎます")
    shown, warn = None, []
    if news:
        try:
            n = news_rules.inspect(changed, {f: git("show", f"HEAD:{f}").stdout for f in kind["data"]},
                                   {f: (ROOT / f).read_text(encoding="utf-8") for f in kind["data"]},
                                   sources, news_rules.team_finder(ROOT))
        except news_rules.Bad as err:
            raise Stop(str(err)) from None
        shown, warn, sources = n["lines"], n["warn"], n["sources"]
        # 人の目に見えない「# 説明」の行の変更も出す
        shown += [f"（説明の行）{ln[:90]}" for ln in lines if re.match(r"[+-]\s*#", ln)]
        expects = list(dict.fromkeys(expects + n["expects"]))
        if not expects:
            raise Stop("足した選手がいないので、公開後に確かめる文字を --expect で付けてください"
                       "（書き換えたあとの言葉など、ページに新しく出るもの）")
    with tempfile.TemporaryDirectory(prefix="u18-kekka-") as d:
        before, after = build(kind, changed, Path(d))

    text_b, text_a = ({p: plain(h) for p, h in x.items()} for x in (before, after))
    counts = {}
    for e in expects:
        n0, n1 = (sum(t.count(e) for t in x.values()) for x in (text_b, text_a))
        if n1 <= n0:
            raise Stop(f"「{e}」がページに増えていません（前{n0}か所→後{n1}か所）")
        # ニュースはどのページにも出る名前があるので、増えたページだけを公開後に確かめる
        counts[e] = {p: t.count(e) for p, t in text_a.items() if not news or t.count(e) > text_b[p].count(e)}
        print(f"✅ 「{e}」 {n0}か所 → {n1}か所")

    files = changed + [p for p in kind["commit_pages"] if before[p] != after[p]]
    print(f"\n■ {kind['label']}：データの変更（{len(lines)}行）\n" + "\n".join("  " + ln for ln in lines))
    if news:
        print("\n■ 選手ごとの変更\n" + "\n".join("  " + ln for ln in shown))
        print("\n■ 気をつける点\n" + "\n".join("  ⚠️ " + w for w in warn or ["なし"]))
        print("\n■ 変わるページ\n" + "\n".join("  " + p for p in after if before[p] != after[p]))
    print("\n■ コミットするファイル\n" + "\n".join("  " + f for f in files))
    print("\n■ 出典\n" + "\n".join("  " + s for s in sources))
    return {"kind": kind, "changed": changed, "files": files, "lines": lines, "shown": shown, "warn": warn, "sources": sources,
            "after": after, "counts": counts, "data": data}


def ask_kei(text):
    """Kei の画面に窓を出す。「公開する」を押したときだけ True。10分で自動的に閉じる。"""
    script = ('on run argv\n'
              'set r to display dialog (item 1 of argv) with title "u18-soccer.com の公開" '
              'buttons {"やめる", "公開する"} default button "やめる" with icon caution giving up after 600\n'
              'if gave up of r then return "時間切れ"\n'
              'return button returned of r\n'
              'end run')
    r = subprocess.run(["osascript", "-e", script, text], capture_output=True, text=True)
    if r.returncode:
        raise Stop(f"承認の窓を出せませんでした：{r.stderr.strip()}")
    return r.stdout.strip() == "公開する"


# ニュースは文が長く、普通の窓だと画面からはみ出すので、中身をスクロールできる窓にする
SCROLL_WINDOW = r"""
ObjC.import('Cocoa');
function build(text) {
  $.NSApplication.sharedApplication.setActivationPolicy($.NSApplicationActivationPolicyAccessory);
  const a = $.NSAlert.alloc.init;
  a.messageText = 'u18-soccer.com の公開';
  a.informativeText = '下の内容を最後まで見てから選んでください（10分で自動的に閉じます）。';
  a.addButtonWithTitle('やめる');
  a.addButtonWithTitle('公開する');
  const box = $.NSMakeRect(0, 0, 620, 420);
  const sc = $.NSScrollView.alloc.initWithFrame(box);
  sc.hasVerticalScroller = true;
  sc.borderType = $.NSBezelBorder;
  const tv = $.NSTextView.alloc.initWithFrame(box);
  tv.editable = false;
  tv.font = $.NSFont.systemFontOfSize(13);
  tv.string = text;
  sc.documentView = tv;
  a.accessoryView = sc;
  a.layout;
  return a;
}
function run(argv) {
  const a = build(argv[0]);
  $.NSApp.activateIgnoringOtherApps(true);
  $.NSApp.performSelectorWithObjectAfterDelayInModes('abortModal', $(), Number(argv[1]),
    $.NSArray.arrayWithObject($.NSModalPanelRunLoopMode));
  const r = a.runModal;
  return r == 1001 ? '公開する' : r == 1000 ? 'やめる' : '時間切れ';
}
"""


def ask_kei_long(text, wait=600):
    """長い内容用の承認の窓。「公開する」を押したときだけ True。"""
    r = subprocess.run(["osascript", "-l", "JavaScript", "-e", SCROLL_WINDOW, text, str(wait)],
                       capture_output=True, text=True)
    if r.returncode:
        raise Stop(f"承認の窓を出せませんでした：{r.stderr.strip()}")
    return r.stdout.strip() == "公開する"


def wait_deploy(sha):
    subprocess.run([sys.executable, str(WAIT_DEPLOY), sha[:9]], cwd=ROOT)


def check_live(page, want):
    """公開ページに、コピーで確かめたのと同じ数だけ文字があるかを見る。"""
    url = f"{SITE}{page.removesuffix('index.html')}"
    req = urllib.request.Request(f"{url}?nocache={int(time.time())}", headers={"User-Agent": "Mozilla/5.0"})
    text = plain(urllib.request.urlopen(req, timeout=30).read().decode("utf-8", "replace"))
    ok = True
    print(url)
    for e, n in want.items():
        hit = text.count(e)
        ok = ok and hit >= n
        print(f"  {'✅' if hit >= n else '❌'} 「{e}」 {hit}か所（予定 {n}か所）")
    return ok


def publish(name, sources, expects, message):
    c = check(name, sources, expects)
    # スコアは行の後ろの方にあるので、長い行は真ん中を省く
    sources = c["sources"]
    shown = c["shown"] or [ln if len(ln) <= 150 else f"{ln[:50]} … {ln[-95:]}" for ln in c["lines"]]
    if not c["shown"] and len(shown) > 24:
        shown = shown[:24] + [f"（ほか{len(c['lines']) - 24}行）"]
    print("\nKei の画面に承認の窓を出しました。押されるのを待っています…", flush=True)
    note = "【⚠️ 気をつける点】\n" + "\n".join(c["warn"]) + "\n\n" if c["warn"] else ""
    ask = ask_kei_long if c["shown"] else ask_kei
    if not ask(f"{message}\n\n{note}【変更】\n" + "\n".join(shown) + "\n\n【出典】\n" + "\n".join(sources)):
        raise Stop("Kei の承認がありませんでした。何も公開していません")
    if any((ROOT / f).read_bytes() != v for f, v in c["data"].items()):
        raise Stop("承認を待つ間にファイルが変わりました。check からやり直してください")

    pages = [f for f in c["files"] if f not in c["changed"]]
    original = {p: (ROOT / p).read_text(encoding="utf-8") for p in pages}
    start = git("rev-parse", "HEAD").stdout.strip()
    body = (f"{message}\n\n" + "\n".join(f"出典: {s}" for s in sources) +
            "\n\nPublished-with: tools/publish_results.py")
    try:
        for p in pages:
            (ROOT / p).write_text(c["after"][p], encoding="utf-8")
        git("commit", "-q", "-m", body, "--", *c["files"])
        sha = git("rev-parse", "HEAD").stdout.strip()
        push = git("push", "-q", "origin", "HEAD:main", check=False)
        if push.returncode:
            # 通信が切れただけで実は届いていることがあるので、GitHub 側を見てから判断する
            if git("fetch", "-q", "origin", "main", check=False).returncode:
                print(f"\n[中止] push の結果を確かめられません（コミット {sha[:9]}）。何もせず Claude Code に回してください",
                      file=sys.stderr)
                sys.exit(1)
            if git("merge-base", "--is-ancestor", sha, "origin/main", check=False).returncode:
                raise Stop(f"push できませんでした：{push.stderr.strip()}")
    except Stop as err:
        # 手元を承認前の状態に戻す（データの変更は残す）
        git("reset", "-q", "--soft", start, check=False)
        git("reset", "-q", "--", *c["files"], check=False)
        for p, t in original.items():
            (ROOT / p).write_text(t, encoding="utf-8")
        raise Stop(f"{err}\n  公開していません。手元は承認前の状態に戻しました。publish を1回だけやり直してよいです") from None

    print(f"✅ push しました（コミット {sha[:9]}）。GitHub の処理を待ちます（数分）…", flush=True)
    wait_deploy(sha)
    for p in c["after"]:
        want = {e: n[p] for e, n in c["counts"].items() if n.get(p)}
        try:
            ok = not want or check_live(p, want)
        except OSError as err:
            print(f"  公開ページを開けませんでした：{err}")
            ok = False
        if not ok:
            raise Stop(f"push は済んでいます（コミット {sha[:9]}）が、公開ページで確かめられませんでした。"
                       "もう一度 push せず、Claude Code に回してください")
    print(f"\n✅ 公開できました（コミット {sha[:9]}）")


def main():
    ap = argparse.ArgumentParser(description="試合結果・ニュースの公開（手順は tools/試合結果の公開手順.md）")
    ap.add_argument("command", choices=["check", "publish"])
    ap.add_argument("kind", choices=list(KINDS))
    ap.add_argument("--source", action="append", default=[], help="値の出典URL（複数可。news は 氏名=URL）")
    ap.add_argument("--expect", action="append", default=[], help="ページに新しく出るはずの文字（複数可）")
    ap.add_argument("--message", help="公開の説明（publish のとき必須）")
    a = ap.parse_args()
    if a.command == "publish" and not a.message:
        ap.error("publish には --message が要ります")
    if a.kind != "news" and not (a.source and a.expect):
        ap.error("--source と --expect が要ります")
    try:
        if a.command == "check":
            check(a.kind, a.source, a.expect)
            print("\n✅ 点検OK（まだ何も公開していません）")
        else:
            publish(a.kind, a.source, a.expect, a.message)
    except Stop as err:
        print(f"\n[中止] {err}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
