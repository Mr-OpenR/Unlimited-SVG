"""Local web app for Unlimited-SVG: upload an image, get an SVG back.

Runs entirely on this machine. Uses CUDA when available, Apple MPS on
Apple Silicon, and CPU otherwise (CPU works but is very slow).
Standard library HTTP server only; the heavy ML imports happen lazily
when the first conversion starts, so the UI opens immediately.
"""

import argparse
import base64
import binascii
import io
import json
import re
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from xml.etree import ElementTree

MODEL_NAME = "baidu/Unlimited-SVG"
DEFAULT_PORT = 7860
MAX_BODY_BYTES = 25 * 1024 * 1024
SVG_PATTERN = re.compile(r"<svg\b.*?</svg>", re.DOTALL)


def flatten_alpha(image):
    """Composite transparent pixels onto white so they do not turn black."""
    from PIL import Image

    if image.mode not in ("RGBA", "LA", "PA") and "transparency" not in image.info:
        return image.convert("RGB")
    rgba = image.convert("RGBA")
    white = Image.new("RGB", rgba.size, (255, 255, 255))
    white.paste(rgba, mask=rgba.getchannel("A"))
    return white


def prepare_image(image_bytes):
    """Return a 2048x2048 PNG (aspect kept, gray padding) as bytes."""
    from PIL import Image, ImageOps

    with Image.open(io.BytesIO(image_bytes)) as image:
        padded = ImageOps.pad(
            flatten_alpha(ImageOps.exif_transpose(image)), (2048, 2048),
            method=Image.Resampling.BICUBIC, color=(127, 127, 127),
        )
    buffer = io.BytesIO()
    padded.save(buffer, format="PNG")
    return buffer.getvalue()


def extract_svg(raw):
    """Pull the <svg> element out of raw model output and check it parses."""
    match = SVG_PATTERN.search(raw)
    if match is None:
        raise ValueError("The model did not finish a complete SVG. Try a smaller or simpler image.")
    svg = match.group()
    ElementTree.fromstring(svg)  # raises ParseError if malformed
    return svg


def decode_data_url(value):
    """Accept 'data:image/...;base64,...' or plain base64 and return bytes."""
    if not isinstance(value, str) or not value:
        raise ValueError("No image was received.")
    payload = value.split(",", 1)[1] if value.startswith("data:") else value
    try:
        return base64.b64decode(payload, validate=True)
    except (binascii.Error, ValueError) as error:
        raise ValueError("The image could not be read.") from error


def pick_device():
    import torch

    if torch.cuda.is_available():
        return "cuda", torch.bfloat16
    mps = getattr(torch.backends, "mps", None)
    if mps is not None and mps.is_available():
        return "mps", torch.float32
    return "cpu", torch.float32


class Engine:
    """Loads the model once and runs conversions one at a time."""

    def __init__(self):
        self._lock = threading.Lock()
        self._model = None
        self._tokenizer = None
        self.device = None
        self._options = {"temperature": 0.0, "max_new_tokens": 30000}

    def _load(self):
        import torch
        from huggingface_hub import snapshot_download
        from safetensors import safe_open
        from safetensors.torch import load_file
        from transformers import AutoModel, AutoTokenizer

        device, dtype = pick_device()
        path = snapshot_download(MODEL_NAME)
        tokenizer = AutoTokenizer.from_pretrained(path, trust_remote_code=True)

        options = {"low_cpu_mem_usage": True}
        weights = list(Path(path).glob("model*.safetensors"))
        if len(weights) == 1:
            with safe_open(weights[0], framework="pt", device="cpu") as shard:
                metadata = shard.metadata()
            if metadata is None:
                options = {"low_cpu_mem_usage": False, "state_dict": load_file(weights[0])}

        model = AutoModel.from_pretrained(
            path, trust_remote_code=True, use_safetensors=True,
            torch_dtype=dtype, attn_implementation="eager", **options,
        ).eval().to(device)

        original_generate = model.generate
        options_ref = self._options

        def generate(*args, **kwargs):
            # Upstream forced greedy decoding on every call, which made the
            # temperature setting in the README unreachable. Honour it here.
            kwargs.pop("temperature", None)
            temperature = options_ref["temperature"]
            if temperature > 0:
                kwargs.update(do_sample=True, temperature=temperature)
            else:
                kwargs.update(do_sample=False)
            kwargs.update(max_new_tokens=options_ref["max_new_tokens"],
                          no_repeat_ngram_size=0, repetition_penalty=1)
            return original_generate(*args, **kwargs)

        model.generate = generate
        self._model, self._tokenizer, self.device = model, tokenizer, device
        self._torch = torch

    def status(self):
        return {"loaded": self._model is not None, "device": self.device or pick_device()[0]}

    def convert(self, image_bytes, temperature=0.0, max_new_tokens=30000):
        with self._lock:
            if self._model is None:
                self._load()
            self._options["temperature"] = float(temperature)
            self._options["max_new_tokens"] = int(max_new_tokens)
            with TemporaryDirectory() as directory:
                prepared = Path(directory) / "input.png"
                prepared.write_bytes(prepare_image(image_bytes))
                with self._torch.inference_mode():
                    raw = self._model.infer(
                        self._tokenizer, prompt="<image> SVG:", image_file=str(prepared),
                        output_path=directory, base_size=2048, image_size=2048,
                        crop_mode=False, eval_mode=True,
                    )
            return extract_svg(raw)


PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Unlimited-SVG</title>
<style>
 body{font-family:system-ui,sans-serif;max-width:980px;margin:2rem auto;padding:0 1rem;color:#1d1d1f}
 h1{font-size:1.5rem} .row{display:flex;gap:1.5rem;flex-wrap:wrap}
 .panel{flex:1 1 400px;border:1px solid #d2d2d7;border-radius:10px;padding:1rem;min-height:300px}
 img{max-width:100%;height:auto;background:#f5f5f7}
 button{font-size:1rem;padding:.5rem 1.2rem;border-radius:8px;border:0;background:#0066cc;color:#fff;cursor:pointer}
 button:disabled{background:#8e8e93;cursor:default}
 #status{color:#555;margin:.5rem 0} #error{color:#b00020;white-space:pre-wrap}
 label{display:block;margin:.6rem 0 .2rem}
</style></head><body>
<h1>Unlimited-SVG</h1>
<p id="status">Checking…</p>
<label for="file">Image (PNG, JPG, WEBP)</label>
<input id="file" type="file" accept="image/*">
<label for="temp">Temperature: <span id="tv">0</span> (0 = deterministic; 0.5–0.8 for photos)</label>
<input id="temp" type="range" min="0" max="1" step="0.05" value="0">
<p><button id="go" disabled>Convert to SVG</button></p>
<p id="error"></p>
<div class="row">
 <div class="panel"><strong>Input</strong><p><img id="input" alt=""></p></div>
 <div class="panel"><strong>SVG output</strong><p><img id="output" alt=""></p>
 <p><a id="download" download="output.svg" hidden>Download output.svg</a></p></div>
</div>
<script>
const fileEl=document.getElementById('file'), go=document.getElementById('go'),
 temp=document.getElementById('temp'), err=document.getElementById('error');
temp.oninput=()=>document.getElementById('tv').textContent=temp.value;
fetch('/api/status').then(r=>r.json()).then(s=>{
 document.getElementById('status').textContent=
  'Running on: '+s.device.toUpperCase()+(s.device==='cpu'?' (slow: a few minutes or more per image)':'');
 go.disabled=false;});
fileEl.onchange=()=>{const f=fileEl.files[0]; if(f){document.getElementById('input').src=URL.createObjectURL(f);}};
go.onclick=async()=>{
 const f=fileEl.files[0]; if(!f){err.textContent='Choose an image first.';return;}
 err.textContent=''; go.disabled=true; go.textContent='Converting… (keep this window open)';
 try{
  const data=await new Promise((res,rej)=>{const r=new FileReader();r.onload=()=>res(r.result);r.onerror=rej;r.readAsDataURL(f);});
  const resp=await fetch('/api/convert',{method:'POST',headers:{'Content-Type':'application/json'},
    body:JSON.stringify({image:data,temperature:parseFloat(temp.value)})});
  const body=await resp.json();
  if(!resp.ok) throw new Error(body.error||'Conversion failed.');
  const url='data:image/svg+xml;base64,'+btoa(unescape(encodeURIComponent(body.svg)));
  document.getElementById('output').src=url;
  const a=document.getElementById('download'); a.href=url; a.hidden=false;
 }catch(e){err.textContent=e.message;}
 finally{go.disabled=false; go.textContent='Convert to SVG';}
};
</script></body></html>
"""


class Handler(BaseHTTPRequestHandler):
    engine = None  # set in main()

    def log_message(self, format, *args):  # keep the console quiet
        pass

    def _send(self, status, body, content_type):
        data = body.encode("utf-8") if isinstance(body, str) else body
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def _json(self, status, payload):
        self._send(status, json.dumps(payload), "application/json; charset=utf-8")

    def do_GET(self):
        if self.path in ("/", "/index.html"):
            self._send(200, PAGE, "text/html; charset=utf-8")
        elif self.path == "/api/status":
            self._json(200, self.engine.status())
        else:
            self._json(404, {"error": "Not found."})

    def do_POST(self):
        if self.path != "/api/convert":
            return self._json(404, {"error": "Not found."})
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            return self._json(400, {"error": "Bad request."})
        if length <= 0 or length > MAX_BODY_BYTES:
            return self._json(413, {"error": "Image is empty or larger than 25 MB."})
        try:
            body = json.loads(self.rfile.read(length).decode("utf-8"))
            image_bytes = decode_data_url(body.get("image"))
            temperature = min(max(float(body.get("temperature", 0.0)), 0.0), 1.0)
        except (ValueError, TypeError, json.JSONDecodeError) as error:
            return self._json(400, {"error": str(error) or "Bad request."})
        try:
            svg = self.engine.convert(image_bytes, temperature=temperature)
        except ValueError as error:  # bad image or incomplete SVG
            return self._json(422, {"error": str(error)})
        except Exception as error:  # model/runtime failure
            return self._json(500, {"error": f"Conversion failed: {error}"})
        self._json(200, {"svg": svg})


def main(argv=None):
    parser = argparse.ArgumentParser(description="Unlimited-SVG local app")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    parser.add_argument("--no-browser", action="store_true", help="do not open the browser")
    args = parser.parse_args(argv)

    Handler.engine = Engine()
    server = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    url = f"http://127.0.0.1:{args.port}/"
    print(f"Unlimited-SVG is running at {url}")
    print("Keep this window open while you use the app. Press Ctrl+C to stop.")
    if not args.no_browser:
        threading.Timer(1.5, webbrowser.open, [url]).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("Stopping...")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
