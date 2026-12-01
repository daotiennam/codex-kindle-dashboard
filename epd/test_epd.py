from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from PIL import Image

from epd.ble_send import block_packet, crc16, image_planes
from epd.render_epd import WIDTH, HEIGHT, render


class EpdProtocolTests(unittest.TestCase):
    def test_crc_and_block_header_match_controller_protocol(self) -> None:
        self.assertEqual(crc16(b""), 0xFFFF)
        payload = b"\x12\x34\x56"
        packet = block_packet(1, 2, 0xFF, payload)
        self.assertEqual(packet[:6], b"\x30\x01\x00\x02\x00\xff")
        self.assertEqual(packet[6:9], payload)
        self.assertEqual(int.from_bytes(packet[-2:], "little"), crc16(payload))

    def test_plane_polarity_for_black_white_and_red(self) -> None:
        image = Image.new("RGB", (WIDTH, HEIGHT), "white")
        image.putpixel((0, 0), (0, 0, 0))
        image.putpixel((1, 0), (215, 0, 0))
        black_white, red_white = image_planes(image)
        self.assertEqual(len(black_white), 48_000)
        self.assertEqual(len(red_white), 48_000)
        self.assertEqual(black_white[0], 0b01111111)
        self.assertEqual(red_white[0], 0b10111111)


class EpdRendererTests(unittest.TestCase):
    def test_sample_renders_native_size_and_exact_three_color_palette(self) -> None:
        sample_path = Path(__file__).with_name("sample-data.json")
        sample = json.loads(sample_path.read_text(encoding="utf-8"))
        with tempfile.TemporaryDirectory() as temporary:
            output = Path(temporary) / "dashboard.png"
            render(sample, output)
            image = Image.open(output)
            self.assertEqual(image.size, (800, 480))
            self.assertEqual(set(image.get_flattened_data()),
                             {(0, 0, 0), (255, 255, 255), (215, 0, 0)})
            self.assertEqual(image.getpixel((5, 5)), (255, 255, 255))


if __name__ == "__main__":
    unittest.main()

