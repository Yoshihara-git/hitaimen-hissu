"""MESH 明るさブロック（MESH-100PA）の明るさから使用状況を判定し、スマホに通知するスクリプト。

通信仕様は MESHprj 公式 OSS「MESH.js」（packages/block/Base.ts, Brightness.ts）に合わせている。
"""

import asyncio
import threading
import urllib.request
from datetime import datetime
from pathlib import Path

from bleak import BleakClient, BleakScanner

# MESH ブロックのアドバタイズ名
BRIGHTNESS_BLOCK_SERIAL_NUMBER = "1054207"
BRIGHTNESS_BLOCK_NAME = f"MESH-100PA{BRIGHTNESS_BLOCK_SERIAL_NUMBER}"

# MESH ブロック共通の GATT キャラクタリスティック
WRITE_UUID = "72c90004-57a9-4d40-b746-534e22ec9f9e"
NOTIFY_UUID = "72c90003-57a9-4d40-b746-534e22ec9f9e"
INDICATE_UUID = "72c90005-57a9-4d40-b746-534e22ec9f9e"

# 通知を購読してからこれを書き込まないと、ブロックは一定時間で切断してしまう
ACTIVATE_COMMAND = bytes([0x00, 0x02, 0x01, 0x03])

# 明るさブロックの通知モード（MESH.js の Brightness.NotifyMode）
NOTIFY_MODE_UPDATE_BRIGHTNESS = 0x08
NOTIFY_MODE_ALWAYS = 0x20

# ブロックが送る明るさの生の値は 10 lx 単位
LUX_PER_RAW_UNIT = 10

# この明るさ（lx）を下回ったら「暗くなった」とみなす。部屋の照明に合わせて調整する
DARK_THRESHOLD_LUX = 50
# しきい値付近で明るさが揺れても通知が何度も届かないよう、ここまで明るくなるまで「使用中」のままにする
BRIGHT_AGAIN_LUX = 100

SCAN_TIMEOUT_SECONDS = 15

NTFY_SERVER_URL = "https://ntfy.sh"
# トピック名を知っている人は誰でも通知を読めるので、コードに書かず git 対象外の .env に置く
ENV_FILE = Path(__file__).parent / ".env"
NTFY_REQUEST_TIMEOUT_SECONDS = 10


def checksum(payload: bytes) -> int:
    return sum(payload) % 256


def build_brightness_setting_command() -> bytes:
    """明るさを繰り返し通知してもらうための設定コマンドを作る。"""
    request_id = 0
    notify_mode = NOTIFY_MODE_UPDATE_BRIGHTNESS | NOTIFY_MODE_ALWAYS
    # 途中の固定値は MESH.js の Brightness.createSetmodeCommand と同じ並び
    payload = bytes(
        [0x01, 0x00, request_id] + [0x00] * 10 + [0x02, 0x02, 0x02] + [notify_mode]
    )
    return payload + bytes([checksum(payload)])


def read_brightness_lux(data: bytearray) -> int | None:
    """明るさの通知なら lx の値を返し、それ以外の通知なら None を返す。"""
    is_brightness_message = len(data) >= 8 and data[0] == 0x01 and data[1] == 0x00
    if not is_brightness_message:
        return None
    raw_value = data[6] + data[7] * 256
    return raw_value * LUX_PER_RAW_UNIT


def load_ntfy_topic() -> str | None:
    """.env の NTFY_TOPIC を読む。見つからなければ None を返す。"""
    if not ENV_FILE.exists():
        return None
    for line in ENV_FILE.read_text(encoding="utf-8").splitlines():
        key, separator, value = line.partition("=")
        if separator and key.strip() == "NTFY_TOPIC":
            return value.strip() or None
    return None


def post_to_ntfy(topic: str, message: str) -> None:
    request = urllib.request.Request(
        f"{NTFY_SERVER_URL}/{topic}",
        data=message.encode("utf-8"),
        method="POST",
    )
    try:
        urllib.request.urlopen(request, timeout=NTFY_REQUEST_TIMEOUT_SECONDS).close()
    except OSError as error:
        # ネットが切れていても明るさの監視は続けたいので、失敗は表示だけにする
        print(f"ntfy への通知に失敗しました: {error}")


def send_phone_notification(topic: str | None, message: str) -> None:
    if topic is None:
        return
    # 送信を待つと BLE の通知の受信が止まるので、別スレッドで送る
    threading.Thread(target=post_to_ntfy, args=(topic, message), daemon=True).start()


class DarknessWatcher:
    """明るさが届くたびに使用状況を表示し、状態が変わったときだけスマホに通知する。"""

    def __init__(self, ntfy_topic: str | None) -> None:
        self.is_dark = False
        self.ntfy_topic = ntfy_topic

    def handle_block_message(self, _sender, data: bytearray) -> None:
        brightness_lux = read_brightness_lux(data)
        if brightness_lux is None:
            return

        state_changed = self.update_darkness(brightness_lux)

        now = datetime.now().strftime("%H:%M:%S")
        status_message = "現在使用中です" if self.is_dark else "現在使用可能です"
        print(f"{now} {status_message}")

        if state_changed:
            send_phone_notification(self.ntfy_topic, f"{now} {status_message}")

    def update_darkness(self, brightness_lux: int) -> bool:
        """暗いかどうかの状態を更新し、状態が変わったら True を返す。"""
        if self.is_dark and brightness_lux >= BRIGHT_AGAIN_LUX:
            self.is_dark = False
            return True
        if not self.is_dark and brightness_lux < DARK_THRESHOLD_LUX:
            self.is_dark = True
            return True
        return False


async def find_brightness_block():
    print(
        f"{BRIGHTNESS_BLOCK_NAME} を探しています（ブロックの電源を入れてください）..."
    )
    nearby_devices = await BleakScanner.discover(timeout=SCAN_TIMEOUT_SECONDS)
    for device in nearby_devices:
        if device.name == BRIGHTNESS_BLOCK_NAME:
            return device

    # シリアル番号の打ち間違いや別のブロックの電源を入れている場合に気づけるよう、見えたブロックを出す
    nearby_mesh_names = [
        device.name
        for device in nearby_devices
        if device.name and device.name.startswith("MESH-")
    ]
    print("明るさブロックが見つかりませんでした。")
    print(f"  見えている MESH ブロック: {nearby_mesh_names or 'なし'}")
    print(
        "  電源が入っているか、スマホの MESH アプリで接続中でないかを確認してください。"
    )
    return None


async def main() -> None:
    device = await find_brightness_block()
    if device is None:
        return

    ntfy_topic = load_ntfy_topic()
    if ntfy_topic is None:
        print(f"{ENV_FILE} に NTFY_TOPIC がないので、スマホへの通知は送りません。")
    watcher = DarknessWatcher(ntfy_topic)
    print(f"接続します: {device.name} ({device.address})")
    try:
        await watch_brightness(device, watcher)
    except TimeoutError:
        # このPCではイヤホンの通話用音声（SCO）が流れていると BLE 接続が打ち切られる
        print("接続がタイムアウトしました。")
        print(
            "  Bluetooth イヤホンがつながっていたら切断してから、もう一度実行してください。"
        )


async def watch_brightness(device, watcher: DarknessWatcher) -> None:
    async with BleakClient(device) as client:
        await client.start_notify(NOTIFY_UUID, watcher.handle_block_message)
        await client.start_notify(INDICATE_UUID, watcher.handle_block_message)
        await client.write_gatt_char(WRITE_UUID, ACTIVATE_COMMAND, response=True)
        await client.write_gatt_char(
            WRITE_UUID, build_brightness_setting_command(), response=True
        )

        print(
            f"待ち受け中です。{DARK_THRESHOLD_LUX} lx 未満で「使用中」と判定します（Ctrl+C で終了）"
        )
        while client.is_connected:
            await asyncio.sleep(1)

    print("ブロックとの接続が切れました。")


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
