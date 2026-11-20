# hitaimen-hissu

MESH 明るさブロック（MESH-100PA）の明るさから「使用中 / 使用可能」を判定し、状態が変わったときにスマホへ通知する Python スクリプトです。

- 暗い（50 lx 未満）→「現在使用中です」
- 明るい（100 lx 以上に戻った）→「現在使用可能です」
- ターミナルには明るさが届くたびに状態を表示し、スマホ（[ntfy](https://ntfy.sh)）には状態が変わったときだけ通知します。

MESH アプリは使わず、PC から Bluetooth Low Energy で直接ブロックに接続します。

## 必要なもの

- MESH 明るさブロック（MESH-100PA）
- Bluetooth を使える Linux PC（Ubuntu 系で確認）
- Python 3.10 以上
- スマホの [ntfy](https://ntfy.sh) アプリ（iOS / Android）

## セットアップ

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
cp .env.example .env
```

`.env` の `NTFY_TOPIC` に、推測されにくいトピック名を書きます。

```bash
# 例: ランダムなトピック名を作る
python3 -c "import secrets; print('mesh-' + secrets.token_hex(12))"
```

スマホの ntfy アプリで同じトピック名を購読してください。
ntfy.sh のトピックはパスワードがなく、名前を知っている人は誰でも読めます。`.env` は Git に含めないでください。

使う明るさブロックのシリアル番号（ブロック裏面の 7 桁）を、`brightness_notify.py` の `BRIGHTNESS_BLOCK_SERIAL_NUMBER` に設定します。

## 実行

```bash
.venv/bin/python brightness_notify.py
```

ブロックの電源を入れてから実行します。終了は `Ctrl+C` です。

暗い / 明るいのしきい値は、`brightness_notify.py` の `DARK_THRESHOLD_LUX` と `BRIGHT_AGAIN_LUX` で調整できます。

## うまく接続できないとき

- スマホの MESH アプリがブロックに接続していると、PC からは接続できません。アプリを閉じてください。
- `TimeoutError` で接続に失敗する場合は、Bluetooth イヤホンなど音声通話中の機器を切断してみてください。PC 内蔵の Bluetooth が通話音声で手一杯になり、BLE 接続を打ち切ることがあります。

## 通信仕様について

MESH ブロックとの通信内容は、MESH 公式の OSS [MESH.js](https://github.com/MESHprj/MESH.js)（`packages/block/Base.ts`, `Brightness.ts`）に合わせています。
