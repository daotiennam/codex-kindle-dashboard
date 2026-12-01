from __future__ import annotations

import asyncio
import logging
import math
import random
import struct
from pathlib import Path
from typing import Any

from PIL import Image

SERVICE_UUID = "62750001-d828-918d-fb46-b6c11c675aec"
WRITE_NOTIFY_UUID = "62750002-d828-918d-fb46-b6c11c675aec"
VERSION_UUID = "62750003-d828-918d-fb46-b6c11c675aec"
WIDTH, HEIGHT = 800, 480
PLANE_BYTES = WIDTH * HEIGHT // 8
MAX_BLOCKS = 512
BATCH_SIZE = 20


def image_planes(image: Image.Image) -> tuple[bytes, bytes]:
    """Make the UC8179 active-low black/white and red/white planes.

    Bit order and thresholds match the connected controller page's
    ``processImageData(..., 'threeColor')`` conversion.
    """
    rgb = image.convert("RGB")
    if rgb.size != (WIDTH, HEIGHT):
        raise ValueError(f"Expected {WIDTH}x{HEIGHT}, got {rgb.width}x{rgb.height}")
    pixels = rgb.load()
    black_white = bytearray(PLANE_BYTES)
    red_white = bytearray(PLANE_BYTES)
    byte_width = WIDTH // 8
    for y in range(HEIGHT):
        for x in range(WIDTH):
            red, green, blue = pixels[x, y]
            is_red = red > 160 and red > green and red > blue
            luminance = round(0.299 * red + 0.587 * green + 0.114 * blue)
            bit_index = 7 - (x % 8)
            byte_index = y * byte_width + x // 8
            if is_red or luminance >= 140:
                black_white[byte_index] |= 1 << bit_index
            if not is_red:
                red_white[byte_index] |= 1 << bit_index
    return bytes(black_white), bytes(red_white)


def crc16(data: bytes) -> int:
    """CRC variant used by the EPD web controller (reflected 0x8408)."""
    crc = 0xFFFF
    for byte in data:
        crc ^= byte
        for _ in range(8):
            crc = (crc >> 1) ^ 0x8408 if crc & 1 else crc >> 1
    return crc & 0xFFFF


def block_packet(block_id: int, total_blocks: int, cfg: int, payload: bytes) -> bytes:
    if not 0 <= block_id < total_blocks <= MAX_BLOCKS:
        raise ValueError("Invalid EPD image block range")
    header = struct.pack("<HHB", block_id, total_blocks, cfg)
    return bytes((0x30,)) + header + payload + struct.pack("<H", crc16(payload))


class EpdSender:
    def __init__(self, logger: logging.Logger | None = None) -> None:
        self.log = logger or logging.getLogger("codex_epd")
        self.notifications: asyncio.Queue[bytes] = asyncio.Queue(maxsize=4096)
        self.client: Any = None
        self.characteristic: Any = None
        self.restart_requested = False
        self.session_id = random.randint(1, 255)
        self.token = random.randint(1, 255)

    def _notification(self, _sender: Any, data: bytearray) -> None:
        message = bytes(data)
        if message[:1] == b"\xA0" and len(message) == 4 and message[3] == 3:
            self.restart_requested = True
        try:
            self.notifications.put_nowait(message)
        except asyncio.QueueFull:
            self.log.warning("EPD notification queue full; dropping an old status packet")
            try:
                self.notifications.get_nowait()
                self.notifications.put_nowait(message)
            except (asyncio.QueueEmpty, asyncio.QueueFull):
                pass

    async def _write(self, payload: bytes, response: bool = True) -> None:
        await self.client.write_gatt_char(self.characteristic, payload, response=response)

    async def _next(self, predicate, timeout: float) -> bytes | None:
        deadline = asyncio.get_running_loop().time() + timeout
        while True:
            remaining = deadline - asyncio.get_running_loop().time()
            if remaining <= 0:
                return None
            try:
                message = await asyncio.wait_for(self.notifications.get(), remaining)
            except asyncio.TimeoutError:
                return None
            if predicate(message):
                return message

    async def _initialize(self) -> int:
        version_char = self.client.services.get_characteristic(VERSION_UUID)
        version_bytes = await self.client.read_gatt_char(version_char)
        if not version_bytes:
            raise RuntimeError("EPD firmware version characteristic returned no data")
        firmware = version_bytes[0]
        if firmware < 0x38:
            raise RuntimeError(f"Firmware 0x{firmware:02x} is below the current image protocol minimum")
        self.characteristic = self.client.services.get_characteristic(WRITE_NOTIFY_UUID)
        await self.client.start_notify(self.characteristic, self._notification)

        token = self._next_token()
        await self._write(bytes((0x01, 0xFF, token)), response=True)
        ack = await self._next(lambda m: len(m) >= 5 and m[0] == 0xA6 and m[1] == token, 30)
        if not ack or ack[2] != 0:
            raise RuntimeError("EPD INIT/MTU negotiation did not complete")
        mtu = ack[3] | (ack[4] << 8)
        write_limit = getattr(self.characteristic, "max_write_without_response_size", None)
        # The EPD app reports ATT payload capacity (MTU - 3). Each block has
        # eight protocol bytes beyond image payload: command, header and CRC.
        if not write_limit or write_limit < 102:
            write_limit = mtu
        self.chunk_size = min(236, int(write_limit) - 8)
        if self.chunk_size < math.ceil(PLANE_BYTES / MAX_BLOCKS):
            raise RuntimeError(f"BLE payload too small for 800x480 image ({write_limit} bytes)")
        self.log.info("Connected EPD firmware=0x%02x, negotiated MTU=%d, image chunk=%d",
                      firmware, mtu, self.chunk_size)
        return firmware

    def _next_token(self) -> int:
        self.token = (self.token + 1) & 0xFF
        return self.token

    async def _send_layer(self, data: bytes, layer: str) -> None:
        total = math.ceil(len(data) / self.chunk_size)
        if total > MAX_BLOCKS:
            raise RuntimeError(f"Image layer requires {total} BLE blocks; firmware limit is {MAX_BLOCKS}")
        layer_number = 0x0F if layer == "bw" else 0x00

        for attempt in range(3):
            self.session_id = (self.session_id + 1) & 0xFF
            self.restart_requested = False
            await self._write(bytes((0x32, self.session_id)), response=True)
            await asyncio.sleep(0.1)
            for block_id in range(total):
                if self.restart_requested:
                    break
                start = block_id * self.chunk_size
                chunk = data[start:start + self.chunk_size]
                cfg = (layer_number & 0x0F) if block_id == 0 else (0xF0 | layer_number)
                packet = block_packet(block_id, total, cfg, chunk)
                final_in_batch = (block_id + 1) % BATCH_SIZE == 0 or block_id == total - 1
                await self._write(packet, response=final_in_batch)
                if block_id % 16 == 0:
                    self.log.info("Layer %s: %d/%d blocks", layer, block_id + 1, total)
                if not final_in_batch:
                    await asyncio.sleep(0)

            await asyncio.sleep(0.15)
            if self.restart_requested:
                self.log.warning("Firmware requested a layer restart (%s, pass %d)", layer, attempt + 1)
                continue

            self._next_token()
            await self._write(bytes((0x31,)), response=True)
            status = await self._next(lambda m: len(m) == 7 and m[0] == 0xA1 and m[5] == self.session_id, 2)
            if status and (status[1] | (status[2] << 8)) == total and \
                    (status[3] | (status[4] << 8)) == total and status[6] == 1:
                self.log.info("Layer %s verified (%d blocks)", layer, total)
                return
            self.log.warning("Layer %s status check incomplete (pass %d)", layer, attempt + 1)
        raise RuntimeError(f"EPD rejected the {layer} image layer after 3 transfer attempts")

    async def send(self, png_path: str | Path) -> None:
        from bleak import BleakClient, BleakScanner

        image = Image.open(png_path).convert("RGB")
        black_white, red_white = image_planes(image)
        self.log.info("Prepared 800x480 3-color image (%d bytes)", len(black_white) + len(red_white))

        device = await BleakScanner.find_device_by_filter(
            lambda d, _a: bool(d.name and d.name.upper().startswith("NRF_EPD")), timeout=12)
        if device is None:
            raise RuntimeError("NRF_EPD device is not advertising; close other BLE connections and try again")
        self.log.info("Found display: %s", device.name)

        async with BleakClient(device, timeout=15) as client:
            self.client = client
            self.characteristic = client.services.get_characteristic(WRITE_NOTIFY_UUID)
            if self.characteristic is None:
                raise RuntimeError("EPD write/notify characteristic is missing")
            firmware = await self._initialize()
            if firmware != 0x68:
                self.log.warning("Connected firmware differs from inspected 0x68: 0x%02x", firmware)
            await self._send_layer(black_white, "bw")
            await self._send_layer(red_white, "red")

            token = self._next_token()
            await self._write(bytes((0x03, 0x00, token)), response=True)
            refresh_ack = await self._next(
                lambda m: len(m) == 4 and m[0] == 0xAB and m[1] == token and m[3] == 0x03,
                90)
            if not refresh_ack or refresh_ack[2] != 0:
                status = refresh_ack[2] if refresh_ack else "timeout"
                raise RuntimeError(f"EPD refresh was not confirmed: {status}")
            self.log.info("Dashboard refresh confirmed by display firmware")
            self.client = None

