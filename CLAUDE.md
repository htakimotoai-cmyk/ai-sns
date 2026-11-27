# AI SNS 編集部（Instagram＋Threads 自動運用）

このリポジトリは「Claude Code を中心とした今のAI環境」を発信する SNS アカウントを、
AIだけで毎日運用するための編集部です。クラウドのルーティンから毎日起動されます。

- 言語：すべて日本語
- 媒体：Instagram（画像カルーセル）と Threads（文章）
- アカウント設定：`strategy/concept.md`
- 投稿ルール・NG集：`strategy/guidelines.md`
- シリーズとネタ帳：`strategy/series.md`、`strategy/ideas.md`
- 伸びた型・伸びない型の学び：`strategy/learnings.md`（アナリストが更新）

## 停止スイッチ
リポジトリ直下に `STOP` というファイルがあれば、何もせず終了する。

## 編集部の体制（`.claude/agents/` に定義）
| 役職 | エージェント | 仕事 |
|---|---|---|
| 編集長 | （メインのセッション自身） | テーマ決定、各担当への依頼、最終判断 |
| リサーチ担当 | `researcher` | 最新情報の調査と出典の確認 |
| ライター | `writer` | Threads 文と Instagram 原稿を書く（複数案） |
| デザイナー | `designer` | スライド構成の調整と画像の見た目チェック |
| 校閲・ファクトチェック | `checker` | 事実・誇張・リスクの確認。OK/NG を出す |
| アナリスト | `analyst` | 数字を分析して learnings と方針を更新 |

## 毎日の流れ（ルーティンから「今日の運用をして」と言われたら）
1. `STOP` があれば終了。`python3 scripts/sns.py check` で設定を確認する。
2. **数字の回収**：`python3 scripts/sns.py insights` を実行（過去14日分の投稿の数字を `data/metrics.csv` に記録）。
3. **月曜日なら週次分析**：`analyst` に依頼し、`strategy/learnings.md` と `strategy/ideas.md` の優先度を更新、`reports/週次/YYYY-MM-DD.md` を書く。
   - 今日の `posts/YYYY-MM-DD/post.json` がすでにある場合（予約原稿）は、4〜5 を飛ばして 6 の校閲から始める。
4. **テーマ決定（編集長）**：`strategy/ideas.md` の未使用ネタから、learnings とシリーズの配分（`series.md`）を見て1本選ぶ。
   最新情報シリーズの日は `researcher` に今週の新情報を調べてもらう（出典URL必須）。
5. **執筆**：`writer` に Threads 文を2案、Instagram 原稿（スライド5〜8枚＋キャプション）を1案、
   note 記事（`posts/YYYY-MM-DD/note.md`、300円の有料記事）を1本書いてもらう。
6. **校閲**：`checker` に渡す。NG なら理由を添えて `writer` に差し戻し（最大2回）。3回目もNGならその日は投稿せず、理由を `logs/` に残して終了。
7. **編集長の最終判断**：Threads 案を1つ選び、`posts/YYYY-MM-DD/post.json` を作る（形式は下記）。
8. **画像生成**：`python3 scripts/sns.py render posts/YYYY-MM-DD` → `designer` に画像を見てもらい、はみ出し・読みにくさがあれば原稿を直して再生成。
9. **保存して push**：`git add -A && git commit -m "投稿: YYYY-MM-DD タイトル" && git push origin HEAD:main`
   （Instagram は画像を公開URLから読み込むため、投稿より先に push が必要）
10. **投稿**：`python3 scripts/sns.py post posts/YYYY-MM-DD`（Threads と Instagram に投稿し、結果を post.json に書き戻す）
11. `strategy/ideas.md` の使ったネタに「済 YYYY-MM-DD」を付け、`logs/YYYY-MM-DD.md` に一日の記録（選んだ理由・差し戻し内容・結果）を書いて、もう一度 commit と push。

失敗したとき：エラー内容を `logs/YYYY-MM-DD.md` に書き、push して終了する。同じ日に二重投稿しないこと（post.json に `published` があれば投稿済み）。

## post.json の形式
```json
{
  "date": "2026-11-27",
  "series": "はじめの一歩",
  "title": "Claude Code って何？",
  "threads": { "text": "本文（500字以内、URLは原則入れない）" },
  "instagram": {
    "caption": "キャプション（2200字以内、ハッシュタグ5個まで）",
    "slides": [
      { "type": "cover", "kicker": "はじめの一歩 #1", "title": "Claude Code って\n何ができるの？", "sub": "3分でわかる" },
      { "type": "point", "no": "01", "title": "見出し", "body": "本文（1枚120字目安）" },
      { "type": "steps", "title": "見出し", "items": ["手順1", "手順2", "手順3"] },
      { "type": "code", "title": "見出し", "code": "claude\n> このフォルダの説明をして", "note": "補足" },
      { "type": "end", "title": "保存して\nあとで試してね", "sub": "毎日19時ごろ更新" }
    ]
  },
  "sources": ["https://..."]
}
```
スライドの型は cover / point / steps / code / end の5種類。1枚目は必ず cover、最後は必ず end。

## note 記事（note.md）の形式
note には API がないため、クラウドでは**原稿を作るところまで**。公開は Mac 側の作業で行う
（公開したら post.json の `published.note` に URL が書き込まれる）。

```markdown
---
title: 記事タイトル（32字以内。数字や「手順つき」など中身が分かる言葉を入れる）
price: 300
tags: [ClaudeCode, AI活用, 生成AI, 仕事効率化, AI初心者]
---
（無料部分：400〜700字。誰向けか・この記事で何ができるようになるか・目次）

<!-- ここから有料 -->

（有料部分：2000〜4000字。画面の流れを追える手順、そのまま使える頼み方の例文、
つまずきやすい点と対処、まとめ。SNSの投稿より一段深く、実際に手を動かせる内容）
```
- 無料部分だけ読んでも「何が手に入るか」が分かること。有料部分は SNS の言い換えで終わらせない
- 校閲は note.md も対象（guidelines.md と同じ基準）

## 大事なルール
- Anthropic の公式アカウントではない。公式を名乗らない、公式ロゴを使わない。
- 不確かなことは書かない。最新情報は出典を確認できたものだけ。
- 毎日1投稿。投稿時刻はルーティンの起動時刻（19時台）。
- APIキーはクラウド環境の「ネットワークシークレット」に入っていて、graph.threads.net / graph.instagram.com /
  graph.facebook.com への通信に自動で付く。プログラムやAIがキーを見ることはない。キーを探したり表示したりしないこと。
- 毎週月曜に `python3 scripts/sns.py refresh-tokens` も実行する（Threads のキーは60日で切れるため延長を試みる）。
  Threads のキーは 2026-11-27 発行。延長に失敗し続けたら、週次レポートの先頭に「Threads のキーを作り直してください」と書く。
