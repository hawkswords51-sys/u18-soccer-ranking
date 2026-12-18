# u18-soccer-ranking 作業ルール（Claude Code 以外のAIツール用）

このファイルは、Claude Code 以外のAIツールがこのリポジトリで作業するときのルール。必ず守ること。
対象：**Antigravity**（Gemini のアプリ・agy CLI）、**Muse**、そのほか AGENTS.md を読むツールすべて。
以下「AIツール」と書く。

背景の詳しい説明は CLAUDE.md にあるが、CLAUDE.md の「任せている範囲」（git 操作すべてを任せる、など）は
**Claude Code だけ**に当てはまる。AIツールの範囲はこのファイルのとおり。CLAUDE.md と食い違ったら、
このファイルを優先する。

## このリポジトリ
- 全国U-18サッカーのリーグ・大会情報サイト https://u18-soccer.com
- 運営者 Kei（救急科専門医・非エンジニア）。返答は日本語で、専門用語を避け、素人にわかる言葉で説明する。
- 運営ルールの正本：~/Documents/Claude/Projects/u18-soccer.com運営/運営マスター手順書.md
  判断に迷ったら読む。

## AIツールの担当範囲
| 工程 | 担当 |
|---|---|
| 調べる・読む・計画を立てる | AIツール |
| ファイルの書き換え（スクリプト・CSS・JS・データ・チームページ） | AIツール |
| /tmp にコピーしての検証 | AIツール |
| **main への commit・push、git の書き込み操作**（add・commit・push・rebase・stash・reset・checkout・restore・merge・pull） | **Claude Code（AIツールはやらない）** ※下の「GitHub上で直接作業するツール」は例外あり |
| ファイル削除 | Kei の承認が要る（AIツールは勝手にやらない） |

作業が終わったら、**変えたファイルの一覧と、それぞれ何を変えたか、出典のURL**を Kei に報告して止まる。
main への commit と push は Kei が Claude Code に頼む。Claude Code が出典を照合してから公開する。
git status・git diff・git log など「見るだけ」の git コマンドは使ってよい。

### GitHub上で直接作業するツール（Muse など）
Kei のパソコンのフォルダではなく、GitHub のリポジトリを直接書き換えるツールは、変更を残すために
commit が要る。その場合だけ、次の形に限って commit・push してよい。
- **main ブランチには絶対に commit・push しない。** main に入ると GitHub Actions が動き、
  2〜3分で本番サイト（u18-soccer.com）に出てしまう。
- 作業ごとに **別のブランチ**（名前は `ツール名/内容-YYYYMMDD`、例 `muse/tohoku-playoff-20261219`）を作り、
  そこにだけ commit・push する。プルリクエストを作るのはよいが、**マージはしない**。
- 意図したファイルだけを commit する。生成スクリプトが作り直した HTML・sitemap.xml は入れない。
- 終わったら、ブランチ名と変えたファイルの一覧を Kei に報告して止まる。main への取り込みは
  Kei が Claude Code に頼む。

## 絶対に守ること
1. **生成スクリプトをリポジトリ内で実行しない。** scraper/generate_*.py などをこのフォルダで
   走らせると sitemap.xml が壊れる。「--help」を付けても本体が動くので、引数付きでも同じ。
   検証は必ず `cp -R` でリポジトリを /tmp にコピーし、コピーの中で実行する。
2. **git add -A / git add . を使わない。** そもそも add・commit は AIツールの担当外（GitHub上で直接作業するツールも、ファイルを1つずつ選ぶ）。
3. **git push --force は絶対に使わない。** main への push も AIツールの担当外。
4. **ファイルを削除しない。** 削除が必要なら理由を添えて Kei に聞く。
5. **自分が変えていないファイルの変更を元に戻さない。** 作業フォルダには、別の作業の
   書きかけが残っていることがある（git status に出る）。git checkout / restore / stash で
   消すと取り戻せない。
6. 実装指示書（`〇〇_実装指示書_YYYY-MM-DD.md`）に沿う作業では、指示書の期待値と実物を
   突き合わせる。食い違ったら勝手に直さず Kei に報告する。
7. 指示書に無い、サイトの方針が絡む、他の機能を壊しうる作業は、実行前に
   「これは進めてよいですか」と Kei に確認する。

## 公開の仕組み（知識として）
- main に push すると GitHub Actions がページを再生成してデプロイする。反映まで2〜3分。
- main への push は Claude Code がやるので、AIツールが main に push してはいけない。

## チームページ（data/team-profiles/**）を書くときのチェック
- frontmatter の YAML が壊れていないか。`name:` は data/teams.json の表記と完全一致か。
- 本文に書いた創部年・監督名などが frontmatter にも入っているか。
- 本文の見出しは `##` から始める。
- 検算：勝点＝勝×3＋分、得失点差＝得点−失点。
- 順位表と食い違うときは JFA の個別試合ページ（m番号）が正。JFAの星取表PDFは根拠に使わない。

## 事実確認のルール（サイトの信頼性の根幹）
- 出典は必ず公式ページ本体で確認する。調査資料（docx/PDF）の主張は誤りが多い。
- 頻出の誤り：OBの他校混入・中学のみ在籍・現所属の陳腐化、野球部など他部の実績との混同、
  「優勝」と「全国出場」の取り違え、年度と暦年の取り違え。
- 確認できない事実は載せない。推測で補わない。

## 自サイトの実物確認
- キャッシュで古い版が返ることがある。確認時はURLに `?nocache=日付` を付ける。
