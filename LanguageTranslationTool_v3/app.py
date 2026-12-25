"""Flask application: REST API + single-page UI.   Run: python app.py  ->  http://127.0.0.1:5000"""
import logging
import os

from flask import Flask, jsonify, request, send_from_directory
from werkzeug.exceptions import RequestEntityTooLarge

import languages
from providers import FreeProvider, GoogleCloudProvider, MicrosoftProvider, MyMemoryProvider
from service import AllProvidersFailed, SlidingWindowLimiter, TranslationService, ValidationError

try:  # optional .env support
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

log = logging.getLogger("translator")
BASE = os.path.dirname(os.path.abspath(__file__))


def build_service(db_path=None):
    providers = [GoogleCloudProvider(os.getenv("GOOGLE_API_KEY", "")),
                 MicrosoftProvider(os.getenv("MICROSOFT_KEY", ""), os.getenv("MICROSOFT_REGION", "global")),
                 FreeProvider(), MyMemoryProvider(os.getenv("MYMEMORY_EMAIL", ""))]
    return TranslationService(providers, db_path or os.path.join(BASE, "translations.db"))


def create_app(service=None, rate_limit=30):
    app = Flask(__name__, static_folder="static", static_url_path="/static")
    app.config["MAX_CONTENT_LENGTH"] = 300 * 1024
    svc = service or build_service()
    limiter = SlidingWindowLimiter(limit=rate_limit, window=60)

    def error(msg, code):
        return jsonify({"error": msg}), code

    @app.before_request
    def throttle():
        if request.path.startswith("/api/") and request.method in ("POST", "DELETE"):
            if not limiter.allow(request.remote_addr or "?"):
                return error("Too many requests. Please wait a minute.", 429)

    @app.errorhandler(RequestEntityTooLarge)
    def too_big(_):
        return error("File too large (max 300 KB).", 413)

    @app.get("/")
    def index():
        return send_from_directory(app.static_folder, "index.html")

    @app.get("/api/health")
    def health():
        return jsonify({"status": "ok", "providers": svc.status()})

    @app.get("/api/languages")
    def langs():
        return jsonify(languages.as_list())

    def run_translation(text, source, target, provider):
        try:
            res = svc.translate(text, source, target, provider)
        except ValidationError as exc:
            return error(str(exc), 400)
        except AllProvidersFailed as exc:
            log.warning("all providers failed: %s", exc)
            return error(f"Translation service unavailable. {exc}", 502)
        res["chars"] = len(text)
        return jsonify(res)

    @app.post("/api/translate")
    def translate():
        data = request.get_json(silent=True) or {}
        return run_translation(data.get("text"), data.get("source", "auto"), data.get("target", "en"),
                               data.get("provider") or None)

    @app.post("/api/translate-file")
    def translate_file():
        f = request.files.get("file")
        if not f or not f.filename.lower().endswith(".txt"):
            return error("Upload a .txt file.", 400)
        try:
            text = f.read().decode("utf-8")
        except UnicodeDecodeError:
            return error("File must be UTF-8 text.", 400)
        return run_translation(text, request.form.get("source", "auto"), request.form.get("target", "en"),
                               request.form.get("provider") or None)

    @app.post("/api/detect")
    def detect():
        data = request.get_json(silent=True) or {}
        try:
            return jsonify(svc.detect(data.get("text")))
        except ValidationError as exc:
            return error(str(exc), 400)
        except AllProvidersFailed as exc:
            return error(f"Detection unavailable. {exc}", 502)

    @app.get("/api/history")
    def history():
        return jsonify(svc.history(request.args.get("limit", 30, type=int)))

    @app.delete("/api/history")
    def clear_history():
        svc.clear_history()
        return jsonify({"cleared": True})

    return app


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    create_app().run(host="127.0.0.1", port=int(os.getenv("PORT", 5000)), debug=False)
