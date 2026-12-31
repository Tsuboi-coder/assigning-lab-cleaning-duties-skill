# assigning-lab-cleaning-duties-skill

研究室ごとに掃除当番を設定し，Codex CLI または Antigravity CLI から翌月分の週次通知をSlackに一括予約する．月間表はPNGで生成する．2027年専用，macOS / Linux で利用．公開リポジトリの推奨名は `assign-cleaning-duties-skill`．

## 1　初回の組み込み

ZIPを展開し，README.md のあるディレクトリをプロジェクトとして開く．`.agents/skills/assign-cleaning-duties/SKILL.md` は同梱済み．名簿の初期化前から利用できる．macOSのFinderで隠しファイルを確認するには ⌘ + Shift + . を押す．フォルダごと利用し，隠しディレクトリを省略しない．

[uv](https://docs.astral.sh/uv/getting-started/installation/) と日本語フォントを用意する．自動検出できない場合は JP_FONT に日本語フォントファイルの絶対パスを設定．ターミナルでこのディレクトリに移動し，次のどちらか一方を選ぶ．

**A　架空の名簿で試す**　初回は依存関係を取得する．実1〜実10と居1〜居7を任意の表示名に置き換えられる．

```sh
uv run duties.py init
uv run duties.py preview 2027-01
```

**B　既存の当番表から始める**　履歴は作業フォルダ外に保管する．2026年の「### 実験室」「### 居室」のMarkdown表に対応．各行は `| 12/21 | 実1・実2・実3・実4 | 実5・実6・実7 | 実8・実9・実10 |` の形式．11/09，11/16，11/24，11/30，12/07，12/14，12/21 の両所属の順序と人数を検証する．他形式は A で設定する．

```sh
uv run duties.py init "$HOME/Downloads/history.md"
uv run duties.py preview 2027-01
```

init の書き込み先は local/ のみ．初期化済みなら上書きしない．設定は local/2027.json，履歴を取り込んだ場合は local/history-2026.json，生成画像は local/2027-01.png．初期値は送信無効．

同じフォルダで信頼できるプロジェクトとしてCLIを新規起動する．Codexでは `codex`，Antigravityでは `agy` を使う．以下は各CLIの入力例．

> $assign-cleaning-duties 2027年1月の当番とSlack投稿時刻を表示．送信はしないで．

> /assign-cleaning-duties 2月の当番表画像を生成して，実験室と居室で重複がないか確認して．

一覧に出ない環境では「.agents/skills/assign-cleaning-duties/SKILL.md を読んで，この手順で1月をプレビュー」と指示する．CLIから実行すると名簿がAIに渡り得る．外部に出せない場合はPythonコマンドを直接使う．

## 2　初期配置を決める

履歴取込では2026年12月28日週を休止とし，2027年1月4日(月)に開始する．12月21日の順を1枠だけ回した結果が初期配置．匿名例の場合は設定した名簿順が1月4日の配置となる．

| 固定所属 | 人数 | 先頭から割り付ける順番 |
|---|---:|---|
| 実験室 | 10 | ピペット・器具・溶媒 4 → イオン交換水・エバポ 3 → 掃除機・ごみ捨て 3 |
| 居室 | 7 | 掃除機 3 → 水道 2 → クイックルワイパー・はたき 2 |

週ごとの自動移籍はない．各所属で掃除実施1回につき1人分左に回す．履歴の再読込は初期化時のみ．以降の計算元は日付別の編成とカレンダー．実作業の記録機能はない．

## 3　年度途中の変更例

`local/2027.json` を編集する．次の例は全員仮名．変更日には両方の所属を登録し，変更しない側もその週に本来来る順を使う．前の編成を残す．names の順は適用週の配置そのもの．同姓の人は表示名で区別する．

```json
{
  "ready": false,
  "closed": [],
  "opened": [],
  "skip": ["2027-08-09"],
  "force": [],
  "rosters": {
    "2027-01-04": {
      "実験室": {"names":["実1","実2","実3","実4","実5","実6","実7","実8","実9","実10"],"counts":[4,3,3]},
      "居室": {"names":["居1","居2","居3","居4","居5","居6","居7"],"counts":[3,2,2]}
    },
    "2027-01-11": {
      "実験室": {"names":["実2","実3","実4","実5","実6","実7","実8","実9","実10","実1","実11"],"counts":[5,3,3]},
      "居室": {"names":["居2","居3","居4","居5","居6","居7","居1"],"counts":[3,2,2]}
    }
  }
}
```

この例では初週が1/4開始，次週は1/12開始．1/11週に実11だけが実験室へ加入する．公開用の例を実名設定の上から貼り付けない．

> 4/5週から実験室の実3が抜けて実12が入ります．実3の位置を引き継ぎ，居室は通常通り．変更前後の2週ずつを見せて．送信しないで．

> 5/3週は木金しかありませんが掃除します．forceに追加して5月の表を作り直して．

月〜金から[日本の祝休日](https://www8.cao.go.jp/chosei/shukujitsu/gaiyou.html)と closed の日を除く．opened は臨時活動日．skip と force は月曜の日付で指定．通常は活動日3日以上で実施，1〜2日は休止を通知，全休は通知なし．休止中は順番を保持．週の所属月は最初の活動日で決める．全休のみ月曜を基準とする．

## 4　Slackの初期設定と送信

1. [Slack Apps](https://api.slack.com/apps) で研究室用Appを作成し，OAuth & Permissions の Bot Token Scopes に chat:write と files:write を設定．ワークスペースにインストールし，Botをテストチャンネルに招待する．
2. 投稿先のチャンネルIDを確認．各自の端末で認証する．BotトークンはチャットやGitに貼らない．例はbash．CLIは同じシェルから起動し，環境変数の継承設定を確認する．個人ごとのSlack IDは不要．
3. テストは別の作業フォルダで行い，名簿・年末の実施有無・投稿先を確認してから local/2027.json の ready を true にする．本番の予約担当は1人に限定する．

```bash
read -rs -p 'Bot token> ' SLACK_BOT_TOKEN
export SLACK_BOT_TOKEN
export SLACK_CHANNEL_ID='ここをチャンネルIDに置換'
```

> 2027年2月分を指定チャンネルに予約して．各対象週の直前の金曜17:30．月間画像は今は送らないで．

```sh
uv run duties.py schedule 2027-02 --send
```

2/1週の通知は1/29なので前月中に実行する．対象週の前の金曜17:30 JSTを予約し，過去は飛ばす．予約可能な120日以内で使う．予約後はPCを閉じても配信される．氏名は通常の文字列で，メンションなし．

> 2月の休止日を修正したので，2月分の変更対象を確認し，旧予約を取り消して再予約して．

```sh
uv run duties.py schedule 2027-02 --replace --send
```

自分の台帳とSlackの予約IDが一致するものだけ変更する．削除と新規予約は別の操作．失敗した場合はSlackの予約と local/ledger.json を照合する．後続月も予約済みなら各月で再実行する．活動開始日が別の月に移動した週は移動先の月でも実行する．

> 今月の画像を指定チャンネルに投稿してください．

```sh
uv run duties.py upload --send
```

画像は当月のみ即時投稿．台帳で同月の再送を防ぐ．訂正版の送信は手動．月が替わってもCLI単体では起動しない．

## 5　毎月の自動起動を加える場合

Mac Studioなどの常時稼働機で，OSの定期実行に次の2件を登録する．例は日本時間で動くcron．/path/to/project は絶対パスに置換し，uv の絶対パスと安全な認証情報の読み込みを実行環境に設定する．対話シェルでの export はcronには引き継がれない．CLIから同じコマンドを依頼してもよい．

```cron
0 9 1 * * cd /path/to/project && uv run duties.py upload --send
0 9 20 * * cd /path/to/project && uv run duties.py schedule $(date -d 'next month' +\%Y-\%m) --send
```

2行目はGNU date用．macOSでは日付部分を `$(date -v+1m +\%Y-\%m)` に置換．2027年1月分は前年12/20を過ぎていれば手動で先に予約．2027年12月の次月予約は対象外なので停止する．端末停止・通信障害時はログを確認し手動実行する．

## 6　配布と引き継ぎ

公開対象は README.md，duties.py，同梱の .agents/skills/，tests/ と .gitignore．git add . は避け，git ls-files で実名データがないか確認する．名簿・履歴・画像・台帳を含む local/ は研究室内の認可された方法で次の担当者に渡す．台帳と同じSlack App，同じ送信先を引き継ぎ，旧端末の定期実行を停止してから新担当者に切り替える．別のBotでは旧予約を管理できない可能性がある．

参考　[Antigravity Skills](https://antigravity.google/docs/skills/) ・ [Slack予約投稿](https://docs.slack.dev/reference/methods/chat.scheduleMessage/) ・ [Slackファイル共有](https://docs.slack.dev/reference/methods/files.completeUploadExternal/)

## 7　公開前の確認

空のGitHubリポジトリに公開する場合，展開したフォルダで以下を実行．URLは自分のリポジトリに合わせる．ZIPそのものをリポジトリに置くだけではSkillは検出されない．

```sh
uv run --with pillow python -m unittest discover -s tests
git init -b main
git add .gitignore .agents/skills/assign-cleaning-duties README.md duties.py tests
git diff --cached --name-only
```

実名，外部の履歴，local/，認証情報が含まれないことを確認してから実行する．

```sh
git commit -m "Add assign-cleaning-duties skill"
git remote add origin https://github.com/OWNER/assign-cleaning-duties-skill.git
git push -u origin main
```
