# 実名データの準備と復旧

[README](../README.md) ｜ [当番変更とSlackの操作](usage.md)

必要なのは，**開始週の名簿または過去の当番表**です．Slackを使わずに当番表を作るだけなら，投稿先の設定は不要です．以下のコマンドはリポジトリ直下で実行します．

## ファイルの配置

`samples/` はGitで共有する仮名の見本です．実際のファイルは同じ相対位置で `local/` に置きます．原本や名簿を `samples/` や `tests/fixtures/` に入れないでください．

| ローカルのファイル | 用途と作成方法 | Gitで共有する見本 |
|---|---|---|
| `local/source/history-YYYY.md` | 取り込み前の原本．説明文や手動の取り消し線を含めて保存 | [履歴表](../samples/source/history-2026.md) |
| `local/config.json` | 当番計算に使う名簿と日付設定．初期化後はこのファイルを編集 | [名簿と設定](../samples/2027.json) |
| `local/destination.json` | Slack用のワークスペースとチャンネルのID．未設定時は両方とも `null` | [空の投稿先](../samples/destination.json) |
| `local/history-YYYY.json` | 履歴を指定した `init` が保存する解析結果．旧形式も読み取り可能 | 原本から生成 |
| `local/YYYY-MM.png`，`local/YYYY-MM-jobs.json` | `preview` で更新する当番表と投稿候補．実名を含む | 再生成可能 |
| `local/connector-ledger.json`，旧 `local/ledger.json` | 投稿や予約の受付記録．既存のものを保持 | 実際の記録は再生成不可 |
| `local/context.json`，`local/connector.lock` | 連携ごとの確認結果と排他制御用のファイル | 引き継ぎ不要 |

## 既存の名簿がある場合

新規の設定は `local/config.json` に保存します．旧版の `local/YYYY.json` が1つだけある場合は，そのまま読み込みます．複数の設定がある場合は取り違えを防ぐため停止します．年が変わっても名簿を複製したり初期化したりする必要はありません．

`uv run duties.py preview YYYY-MM` の年月を確認したい月に置き換えて実行します．生成された `local/YYYY-MM.png` で所属と作業の並びを確認してください．監査やプレビューの出力にも実名が含まれるので，公開ログや共有チャットには貼らないでください．

## 新規に始める場合

以下のA・Bのいずれかを選びます．コマンド中の年や日付は例です．

### A．履歴から名簿を作る

空の作業コピーで，過去の当番表を `local/source/` に保存します．以下は前年の履歴を引き継ぐ例です．

```sh
umask 077
mkdir -p local/source
cp -n "$HOME/Downloads/history.md" local/source/history-2026.md
uv run duties.py audit local/source/history-2026.md
uv run duties.py init local/source/history-2026.md
uv run duties.py preview 2027-01
```

当番日には `YYYY/MM/DD` または `YYYY-MM-DD` を使えます．複数年にまたがる表は各行に年を書いてください．`MM/DD` だけの場合は，ファイル名と文書タイトルに含まれる年が一意ならその年を使います．年を明示する場合は `audit` と `init` に `--history-year YYYY` を付けます．

開始週の既定値は，最終履歴の翌年最初の月曜です．すぐ次の週から引き継ぐ場合などは，最終履歴より後の月曜を `--start YYYY-MM-DD` で指定します．最後の並びから1枠だけ進め，間の週は巡回に数えません．履歴の解析結果は最終行の年を使って `local/history-YYYY.json` に保存します．

UTF-8のMarkdownで `### 実験室` と `### 居室` の各表に，当番日と3作業の列を置きます．氏名は「・」で区切ります．同姓の人には区別できる表示名を使います．全角括弧は手動の取り消し線です．人数と巡回には含め，翌週へ引き継ぎません．

`audit` は名簿を変更せず，加入・離脱・所属移動，順序，枠数の変化を表示します．`--json` で詳細を確認できます．旧形式の履歴も `uv run duties.py audit local/history-YYYY.json` で確認できますが，記録されていない取り消し線は復元できません．

仮名例には9/28〜12/21の13回分，計17人が登場します．12/28週は休止です．`init` は最新の両所属の並びをそれぞれ1枠進め，1/4週の配置を保存します．仮名例では実験室の先頭はM13，居室はM10です．ここから手でさらに回す必要はありません．

### B．履歴なしで名簿を入力する

開始する年の最初の月曜から始める場合は `uv run duties.py init --year 2030` のように指定します．年を省略すると日本時間の今年を使います．年度途中なら，代わりに次のように開始週を指定します．

```sh
uv run duties.py init --start 2030-04-01
```

`local/config.json` の `rosters` 内の開始日にある各所属の `names` を，その週の作業列の左から順に実名に置き換えます．`counts` は各列の人数で，合計を名簿の人数に合わせます．仮名と実名の対応表は不要です．`ready` は `false` のままプレビューしてください．

## 復旧と引き継ぎ

1. 名簿変更や予約の後に，原本，履歴JSON，現在使っている設定ファイル，投稿先，旧・新台帳を，研究室が認めたアクセス制限付きの別の保存先へバックアップします．認証情報は含めません．
2. 引き継ぎ時は旧端末の定期実行を停止します．新しい作業コピーの `local/` にバックアップを復元し，送信を再開する前に `ready` を `false` にして，名簿と投稿先を確認します．
3. 原本だけ残っている場合は，新しい作業コピーで手順Aを実行します．年度途中の変更，休止日，予約記録は原本から復元できません．原本も名簿もない場合は，手順Bで当時の配置を確認しながら再入力します．
4. 前担当者とSlack側の予約を照合します．台帳の欠落を未投稿の証拠にせず，確認できない対象は保留します．[送信の再開手順](usage.md)を参照してください．

## Gitへの混入を防ぐ

`local/` と `output/` はディレクトリごと除外します．履歴や設定によく使う名前も除外し，配布する仮名ファイルだけ例外にしています．ファイル名だけで実名を検出することはできません．

```sh
git check-ignore -v local/source/history-*.md local/config.json local/destination.json
git ls-files -- local/ output/
git status --short -uall
git diff --cached --name-only
```

1行目で除外規則が表示され，2行目が空であることを確認します．すでにGitが追跡しているファイルには除外規則が効きません．実名ファイルを強制追加したり，作業フォルダ全体を圧縮して配布したりしないでください．
