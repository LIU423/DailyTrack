# DailyTrack

[![License: MIT](https://img.shields.io/badge/License-MIT-2d5a3c?style=flat-square)](LICENSE)
![Python 3.12](https://img.shields.io/badge/Python-3.12-3776ab?style=flat-square&logo=python&logoColor=white)
![Node.js 22+](https://img.shields.io/badge/Node.js-22%2B-339933?style=flat-square&logo=node.js&logoColor=white)
![Storage: Local-first SQLite](https://img.shields.io/badge/Storage-Local--first%20SQLite-003B57?style=flat-square&logo=sqlite&logoColor=white)
![PWA: Zero-dep · 4 Locales](https://img.shields.io/badge/PWA-Zero--dep%20%C2%B7%204%20Locales-2d5a3c?style=flat-square)

[English](README.md) | [简体中文](README.zh-CN.md) | [繁體中文](README.zh-TW.md) | **日本語**

日々のちょっとした振り返りを残したいけれど、些細なことまでフォームに入力したくはない——そんな思いから作りました。DailyTrack は、ChatGPT からの自然言語チェックイン、ヘッドレスな Notion 中継層、手元の SQLite 正本データベース、そしてスマホ／デスクトップ向け独立 PWA をひとつにつなぐ個人記録システムです。予定なし・休息日・未回答・一部完了・未実施を明確に分け、空白日や休息日を失敗として数えません。完全ローカル・オフライン単体での運用にもいつでも対応しています。

[1日の流れ](#1日の流れ) · [Dot・AI アシスタントでゼロから構築（推奨）](#dotai-アシスタントでゼロから構築推奨) · [合成デモを試す](#合成デモを試す) · [手動でゼロから構築する](#手動でゼロから構築する) · [バックアップとプライバシー境界](#バックアップとプライバシー境界) · [ドキュメント一覧](#ドキュメント一覧)

<table>
  <tr>
    <td width="70%" valign="top">
      <img src="docs/images/demo-desktop-ja.gif" alt="DailyTrack デスクトップ Web ダッシュボードのデモ（合成データ）" />
      <br />
      <sub>デスクトップ Web ビュー：概要、30日推移、マトリクス＆日次詳細、分析、弾性プラン（ライト／ダーク切替）</sub>
    </td>
    <td width="30%" valign="top">
      <img src="docs/images/demo-mobile-ja.gif" alt="DailyTrack モバイル独立 PWA のデモ（合成データ）" />
      <br />
      <sub>モバイル独立 PWA：4 タブ下部ナビゲーション、コア成果物カード、テーマ切替</sub>
    </td>
  </tr>
</table>

<details>
<summary>純ローカルのオフライン HTML レポート画面を見る（Node.js・クラウド不要）</summary>

![DailyTrack ローカルオフライン HTML レポート デスクトップ表示（合成データ）](docs/images/dashboard-desktop.png)

<table>
  <tr>
    <td width="66%" valign="top">
      <img src="docs/images/dashboard-rhythm.png" alt="ローカルオフライン HTML レポートの直近7日活動リズムとモジュール一覧（合成データ）" />
      <br />
      <sub>単一ファイル HTML レポート：7/30日切替、時間グラフ／活動リズムマトリクス、サブツリー絞り込み</sub>
    </td>
    <td width="34%" valign="top">
      <img src="docs/images/dashboard-mobile.png" alt="ローカルオフライン HTML レポートのモバイル表示（合成データ）" />
      <br />
      <sub>狭幅・モバイル向けオフライン表示（外部ネットワーク通信ゼロ）</sub>
    </td>
  </tr>
</table>

</details>

## 1日の流れ

朝はその日の予定・休息区分と 1 つのコア成果物を確認し、夜は ChatGPT に会話感覚で数行の振り返りを送ります：

> 今日は英語のポッドキャストを25分聴いて完了。トレーニングはウォームアップ半分だけ。本日のコア成果物「1ページ概要を公開」を提出済み。ほかは予定なし。

送った振り返りは個人の Notion `Inbox` に一時保存されます。手元の PC が定期同期で検証・重複排除してローカル SQLite に書き込み、許可したモジュールの匿名化サマリーと 30 日スナップショットを Notion に戻します。翌朝（そして日中のいつでも）、スマホとデスクトップの PWA で本日の重点・活動記録・直近 30 日の推移を確認できます。

- **重点を変更しても履歴は壊れない**：途中で重点を差し替えても、以前の記録は元の日付と計画リビジョンにそのまま残ります。現在のリビジョンと一致する確認済み活動が揃ったときだけ重点が完了表示になり、計画を書いただけでは完了扱いになりません。
- **連続記録のプレッシャーを作らない**：休息日・予定外・未回答（`unknown`）・一部完了（`partial`）・明示的な未実施（`incomplete`）は独立して扱い、翌日に負債として自動繰り越ししません。
- **ローカル SQLite が唯一の正本**：Notion はヘッドレス中継層に徹し、ChatGPT の提案（`Advice`）は表示層のみにとどまり SQLite には書き戻されません。

```mermaid
flowchart LR
    B["ChatGPT / Notion MCP\n（自然言語チェックイン・提案）"] -->|"Inbox / Advice へ一時保存"| C["ヘッドレス Notion 中継層\n(Inbox / Modules / Summary / Advice / Widget State)"]
    C -->|"定期ローカル notion sync\n（検証・重複排除して保存）"| D["ローカル SQLite\n（唯一の正本）"]
    D -->|"許可リストで匿名化投影\n+ 30日状態スナップショット"| C
    C -->|"読み取り専用データ取得"| F["スマホ＆デスクトップ独立 PWA\n(Cloudflare Workers / Vercel)"]
    A["CLI / ローカル AI アシスタント\n（ローカル直接入力）"] -->|"submit"| D
    D -->|"report html"| E["単一ファイル HTML レポート"]
```

## Dot・AI アシスタントでゼロから構築（推奨）

いちばん手軽なのは、**ChatGPT アプリの Dot**（または **Codex**、**Claude Code**、**Antigravity** など、ローカルの端末とファイル操作権限を持つ AI アシスタント）に任せる方法です。以下のプロンプトをそのまま送ると、環境確認から Notion／PWA の接続、テストデータでの動作検証まで順に進めてくれます：

```text
DailyTrack の完全な日常ワークフローを構築してください：朝は本日のコア成果物と休息予定を確認し、夜は ChatGPT から自然言語で振り返りを提出、Notion Inbox に一時保存し、手元の PC で定期検証して SQLite に書き込み、スマホとデスクトップの PWA で当日状況と履歴を見られるようにしたいです。

公式リポジトリ https://github.com/LIU423/DailyTrack を使い、現在の README と関連ドキュメントに従ってください。

1. 確認とインストール。まずこの PC の Git、Python 3.12、および公式リポジトリ・データディレクトリ・Notion 設定・同期タスク・PWA が既にあるかを確認してください。新規環境ならリポジトリのクローン、Python 隔離環境の準備、DailyTrack のインストール、ローカル SQLite の初期化から始めてください。既存導入がある場合は内容を確認して引き継ぎ、既存の記録・設定・タスクを保持してください。

2. 記録と計画の設定。ドキュメントに従って個人 Notion の Inbox、Modules、Daily Summary、Advice、Widget State を構成し、プロジェクト入口・朝アクション・夜チェックイン・金曜レビュー・弾性プランの各テンプレートを生成してください。タイムゾーン、モジュール構成、定期休息日、記録範囲など私が決めるべき項目はまとめて質問してください。

3. 同期とダッシュボードの接続。まずローカル同期をドライランして対象範囲を確認し、この OS で対応している定期同期を設定したうえで、読み取り専用 PWA を接続またはデプロイしてください。ローカルで安全に完了できる手順はそのまま進めてください。ログイン、Notion 権限付与、シークレット設定、定期タスクの有効化、クラウドデプロイなど私の操作が必要な箇所はまとめて案内してください。

4. 一連のフローを検証。隔離されたテスト設定で 1 件の合成振り返りを使い、ChatGPT 送信、Notion 一時保存、ローカル SQLite 取り込み、再実行時の重複排除、Widget State 更新、PWA での実表示を検証してください。あわせて当日の重点または休息予定が正しく表示されることも確認してください。

最後に、毎日の振り返りをどこから送るか、朝どこで重点を確認するか、スマホで PWA をどう開くか、自動同期がいつ動くかを教えてください。まだ私の操作が必要な点や未検証の項目も一覧にしてください。
```

## 合成デモを試す

構築前に画面と操作感を試したい場合は **Node.js 22+** のみで動かせます。Python の導入や Notion アカウント・トークンは不要で、個人のデータベースには一切接続しません：

```sh
node widget/dev.js --demo
```

[ローカルデモボード](http://127.0.0.1:8787/?lang=ja) を開くと、「概要 / マトリクス / 分析 / 履歴」の 4 ビュー、ライト／ダーク切替、4 言語 UI（`zh-CN`, `zh-TW`, `en`, `ja`）を確認できます。セルフホストの SIL OFL フォントを使う場合は初回のみ `node widget/scripts/prepare-fonts.mjs` を実行してください。（※ UI 自体は 4 言語対応ですが、`widget/core.js` に同梱されたサンプル項目名は簡体字中国語です。上部の日本語 GIF では確認用にサンプル項目も日本語化しています。）

弾性プランの表示は、以下の 2 つの合成シナリオを開いて「概要」と「マトリクス」を切り替えて確認できます：

- [本日のコア成果物を完了](http://127.0.0.1:8787/?m12=revised_focus_complete&lang=ja)
- [終日休息](http://127.0.0.1:8787/?m12=range_rest_hides_prior_plan&lang=ja)（休息日は失敗にならず、自発的に記録した活動も引き続き確認可能）

## 手動でゼロから構築する

自分の手で順番にセットアップしたい場合は、次の 4 ステップに沿って進めます。**ステップ 1 を終えるだけでローカル記録とオフラインボードが使えるようになり**、ステップ 2〜4 で ChatGPT 入力・自動同期・スマホ PWA を順につなげます。

| 利用スタイル | 必要な環境 | 記録方法 | 確認方法 | データの外部送信 |
| --- | --- | --- | --- | --- |
| **フルワークフロー（ステップ 1〜4）** | Python 3.12 + 個人 Notion + ChatGPT + Cloudflare Workers / Vercel | ChatGPT で自然言語提出 → Notion Inbox → ローカル `notion sync` | スマホ＆デスクトップ独立 PWA + ローカル HTML | 許可済み匿名化項目と任意 `Advice` のみ |
| **ローカル + 弾性プラン** | Python 3.12 | v1 JSON マニフェスト + 確認済み活動実績 | `planning preview`（Notion／PWA 同期も可） | 既定ではなし |
| **完全ローカル（ステップ 1 のみ）** | Python 3.12 | CLI またはローカル AI アシスタント | 単一ファイル HTML / 端末集計 | なし（完全オフライン） |

### 1. インストールしてローカルボードを開く

公式リポジトリ `LIU423/DailyTrack` をクローンし、**Python 3.12**（`>=3.12, <3.13`）の隔離環境を作成・有効化します（Conda なら `conda env create -f environment.yml && conda activate dailytrack`、または通常の `venv`）。その後、リポジトリのルートで次を実行します：

```sh
python -m pip install -e .
python -m life_os setup
```

端末に表示された `dailytrack.html` をブラウザで開けばローカルボードが表示されます。SQLite データベース（`life-os.sqlite3`）とレポートは既定でリポジトリ外の `~/.personal-life-os` に保存されます（`--data-dir <ディレクトリ>`・`--timezone <IANAタイムゾーン>` で変更可能、リポジトリ内は拒否されます）。

> 完全ローカルだけで使いたい場合はここで完了です。[日常回執取り込みガイド](docs/AGENT_INTAKE_SOP.md)（簡体字中国語）に沿ってローカル AI に記録を任せるか、CLI を直接使えます（`life-os module`、`life-os submit`、`life-os analytics report`、`life-os report html`、仕様は [docs/CONTRACTS.md](docs/CONTRACTS.md)）。

### 2. ChatGPT と Notion を接続する

ガイドに従って個人の Notion ワークスペースに `Inbox`・`Modules`・`Daily Summary` の 3 テーブルを作成・権限付与したあと、ウィザードでローカル設定（既定で自動同期オフ・トークン入力なし）と読み取り専用テンプレートを生成します：

```sh
python -m life_os setup --notion
```

生成したプロジェクト入口と夜の振り返りテンプレートを ChatGPT に設定し、本番データを書き込む前に読み取り専用の同期プレビューを 1 回試しておきます。[Notion 設定ガイド](docs/NOTION_SETUP.md)（簡体字中国語） · [ChatGPT ワークフロー](docs/NOTION_WORKFLOW.md)（簡体字中国語）

### 3. テストデータで1回通してから定期同期をオンにする

自動化を有効にする前に、隔離テストデータで一連の流れを確認します：テスト振り返りを 1 件送信 → Notion `Inbox` に入ることを確認 → 手動同期でローカル SQLite に取り込まれることを確認 → もう一度同期しても重複しないことを確認。問題なければ PC の定期同期を設定します。[同期と定期タスク](docs/NOTION_SETUP.md)（簡体字中国語）

### 4. スマホで本日の重点と履歴を見る

契約に沿って日次プランマニフェスト（まずは `python -m life_os --json planning preview --plan examples/elastic-planning.synthetic.json --date 2025-07-03 --as-of 2025-07-03T19:00:00+08:00` で合成プレビューを試せます）、Notion `Advice`、`Widget State` を用意し、依存ゼロの読み取り専用 PWA（`widget/`）を Cloudflare Workers または Vercel にデプロイします。スマホのブラウザでワンタイム解除リンクを 1 度開いてホーム画面に追加し（`HttpOnly; Secure` Cookie を設定して `/` へ自動リダイレクトするためキーは URL バーに残りません）、テストデータで本日の重点・休息予定・活動記録が表示されることを確認します。[弾性プラン設定](docs/ELASTIC_PLANNING_CONTRACT.md)（簡体字中国語） · [PWA デプロイと導入](widget/README.md)（英語）

## バックアップとプライバシー境界

- **ローカル SQLite が唯一の正本**：オフライン環境や Notion 停止時、PWA 未導入時でも記録・集計・オフライン HTML 生成は動作します。SHA-256 検証付きの単一 UTF-8 JSONL バックアップは `life-os exchange export <パス>.jsonl`、復元前チェックは `life-os exchange import <パス>.jsonl --dry-run` で行えます（取り込みデータの SQL や設定は実行しません）。
- **クラウド送信の許可リスト**：Notion / PWA 同期を有効にしても、外部に出るのは許可したモジュールの表示別名・状態・7/30日集計・匿名化 30日状態コード・短いコア成果物ラベルに限られます。自由記述メモ・元の活動タイトル・機密ブランチや履歴・ローカルモジュール UUID・SQLite 本体ファイルは既定で送信されません。任意の ChatGPT `Advice` も表示層のみで扱い、SQLite には書き戻しません。
- **リポジトリの衛生管理**：個人データベース、バックアップ、ローカル設定、生成プロンプト、オフラインレポート、`NOTION_TOKEN` はすべてリポジトリ外に保管してください。本リポジトリ内のスクリーンショット・GIF・サンプル設定・デモデータはすべて合成データです。

## ドキュメント一覧

| ドキュメント | 内容 |
| --- | --- |
| [docs/NOTION_SETUP.md](docs/NOTION_SETUP.md)（簡体字中国語） | Notion データソース準備、ローカル設定、同期プレビュー、Windows サイレント定期同期 |
| [docs/NOTION_WORKFLOW.md](docs/NOTION_WORKFLOW.md)（簡体字中国語） | ChatGPT / Notion MCP ワークフローテンプレート、書き込み境界、受入チェックリスト |
| [widget/README.md](widget/README.md)（英語） | 独立 PWA のローカルプレビュー、環境変数、Cloudflare Workers / Vercel デプロイ、導入手順 |
| [docs/ELASTIC_PLANNING_CONTRACT.md](docs/ELASTIC_PLANNING_CONTRACT.md)（簡体字中国語） | 弾性プラン v1 マニフェスト、休息／半日休の意味論、コア実績検証、同期契約 |
| [docs/AGENT_INTAKE_SOP.md](docs/AGENT_INTAKE_SOP.md)（簡体字中国語） | ローカル AI アシスタントが日々の振り返りをマスキング保存・取り込み・HTML 更新する手順 |
| [docs/CONTRACTS.md](docs/CONTRACTS.md)（中国語／英語） | コマンドエンベロープ、モジュール／レコード仕様、集計定義、Notion 3テーブル契約、拡張ルール |

[MIT License](LICENSE)
