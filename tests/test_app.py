"""Unit tests for the local app. They do not download or load the model."""

import base64
import io
import json
import threading
import unittest
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))

from PIL import Image  # noqa: E402

import unlimited_svg_app as app  # noqa: E402


def png_bytes(size=(40, 20), mode="RGBA", color=(255, 0, 0, 0)):
    buffer = io.BytesIO()
    Image.new(mode, size, color).save(buffer, format="PNG")
    return buffer.getvalue()


class ImageHelpers(unittest.TestCase):
    def test_prepare_image_is_2048_square(self):
        prepared = Image.open(io.BytesIO(app.prepare_image(png_bytes((300, 100), "RGB", (0, 0, 0)))))
        self.assertEqual(prepared.size, (2048, 2048))

    def test_transparent_pixels_become_white_not_black(self):
        flat = app.flatten_alpha(Image.new("RGBA", (4, 4), (0, 0, 0, 0)))
        self.assertEqual(flat.getpixel((0, 0)), (255, 255, 255))

    def test_decode_data_url_and_plain_base64(self):
        raw = b"hello"
        self.assertEqual(app.decode_data_url("data:image/png;base64," + base64.b64encode(raw).decode()), raw)
        self.assertEqual(app.decode_data_url(base64.b64encode(raw).decode()), raw)

    def test_decode_rejects_garbage(self):
        with self.assertRaises(ValueError):
            app.decode_data_url("data:image/png;base64,@@@not-base64@@@")
        with self.assertRaises(ValueError):
            app.decode_data_url("")


class SvgExtraction(unittest.TestCase):
    def test_extracts_svg_from_surrounding_text(self):
        raw = 'noise <svg xmlns="http://www.w3.org/2000/svg"><rect/></svg> trailing'
        self.assertEqual(app.extract_svg(raw), '<svg xmlns="http://www.w3.org/2000/svg"><rect/></svg>')

    def test_incomplete_svg_is_rejected(self):
        with self.assertRaises(ValueError):
            app.extract_svg('<svg xmlns="http://www.w3.org/2000/svg"><rect/>')

    def test_malformed_svg_is_rejected(self):
        with self.assertRaises(Exception):
            app.extract_svg("<svg><rect></svg>")


class FakeEngine:
    def __init__(self, result=None, error=None):
        self.result, self.error = result, error

    def status(self):
        return {"loaded": False, "device": "cpu"}

    def convert(self, image_bytes, temperature=0.0, max_new_tokens=30000):
        if self.error:
            raise self.error
        return self.result


class HttpEndpoints(unittest.TestCase):
    def setUp(self):
        self.server = None

    def start(self, engine):
        app.Handler.engine = engine
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), app.Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.base = f"http://127.0.0.1:{self.server.server_address[1]}"

    def tearDown(self):
        if self.server:
            self.server.shutdown()
            self.server.server_close()

    def post(self, payload):
        data = json.dumps(payload).encode()
        request = urllib.request.Request(self.base + "/api/convert", data=data,
                                         headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(request) as response:
                return response.status, json.loads(response.read())
        except urllib.error.HTTPError as error:
            return error.code, json.loads(error.read())

    def test_page_and_status(self):
        self.start(FakeEngine())
        with urllib.request.urlopen(self.base + "/") as response:
            self.assertIn(b"Convert to SVG", response.read())
        with urllib.request.urlopen(self.base + "/api/status") as response:
            self.assertEqual(json.loads(response.read())["device"], "cpu")

    def test_convert_success(self):
        self.start(FakeEngine(result="<svg/>"))
        image = "data:image/png;base64," + base64.b64encode(png_bytes()).decode()
        status, body = self.post({"image": image, "temperature": 0.3})
        self.assertEqual(status, 200)
        self.assertEqual(body["svg"], "<svg/>")

    def test_convert_reports_model_failure_as_500(self):
        self.start(FakeEngine(error=RuntimeError("boom")))
        image = "data:image/png;base64," + base64.b64encode(png_bytes()).decode()
        status, body = self.post({"image": image})
        self.assertEqual(status, 500)
        self.assertIn("boom", body["error"])

    def test_convert_rejects_missing_image(self):
        self.start(FakeEngine(result="<svg/>"))
        status, body = self.post({"temperature": 0})
        self.assertEqual(status, 400)


if __name__ == "__main__":
    unittest.main()
