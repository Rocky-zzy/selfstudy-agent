"""Verify an optional offline CPU formula reader, or fetch its pinned public data files.

python scripts/setup_paper_formula.py --check      # offline
python scripts/setup_paper_formula.py --download   # HTTPS, model data only

Use a shared runtime providing numpy, cv2, tokenizers and onnxruntime.
The Flask application never downloads dependencies or model files on a request.
"""
import argparse
import hashlib
from pathlib import Path
import sys
from urllib.request import HTTPRedirectHandler, build_opener

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "platform"))
import paper_formula as reader


class SecureRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not newurl.startswith("https://"):
            raise ValueError("Refusing a non-HTTPS redirect.")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--check", action="store_true", help="Check local files and CPU runtime (default).")
    action.add_argument("--download", action="store_true", help="Fetch missing model data from Hugging Face.")
    args = parser.parse_args()
    for name in ("numpy", "cv2", "onnxruntime", "tokenizers"):
        try:
            __import__(name)
        except (ImportError, OSError):
            raise SystemExit(f"Missing or incompatible runtime module: {name}. See docs/platform/21_纸卷批改.md")
    root = reader.cache_dir()
    if args.download:
        root.mkdir(parents=True, exist_ok=True)
    for name, (size, expected) in reader.FILES.items():
        dest = root / name
        if dest.exists():
            if not dest.is_file() or dest.stat().st_size != size:
                raise SystemExit(f"Unexpected existing file (left unchanged): {dest}")
            with dest.open("rb") as stream:
                data = stream.read(size+1)
        elif args.download:
            url = f"https://huggingface.co/breezedeus/{reader.MODEL}/resolve/{reader.REVISION}/{name}"
            with build_opener(SecureRedirect()).open(url, timeout=120) as response:
                data = response.read(size+1)
        else:
            raise SystemExit(f"Model data absent: {dest}. Use --download to install.")
        if len(data) != size or hashlib.sha256(data).hexdigest() != expected:
            raise SystemExit(f"Invalid size or SHA-256 for {name}. No data overwritten.")
        if not dest.exists():
            with dest.open("xb") as stream:
                stream.write(data)
        print(f"{name} verified ({size:,} bytes)")
        del data
    if reader._load(root) is None:
        raise SystemExit("The model files changed during verification.")
    print(f"CPU reader ready: {reader.MODEL} @ {reader.REVISION}")


if __name__ == "__main__":
    main()
