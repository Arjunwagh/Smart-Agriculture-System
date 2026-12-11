"""
app.py - Flask backend for Smart Agriculture AI

  Website   : serves ../frontend   ->  http://127.0.0.1:5000/
  Database  : SQLite file database.db (created automatically next to this file)

  POST /api/register   {name, email, password, location, remember}  -> {token, user}
  POST /api/login      {email, password, remember}                  -> {token, user}
  GET  /api/me         (login)                            -> {user, profile}
  PUT  /api/profile    (login) {crop, stage, size, soil}  -> {profile}
  GET  /api/history    (login)                            -> {scans: [...]}
  POST /api/predict    multipart field "image"            -> diagnosis JSON
                       (saved to the user's history when logged in)
  GET  /api/health                                        -> is the model loaded?

Run:  python app.py

Required: flask, pillow, numpy      Needed for real predictions: tensorflow
"""
import io
import json
import os
import re
import secrets
import sqlite3
import sys
import threading
from datetime import datetime, timezone
from functools import wraps

# ------------------------------------------------------------------ dependency check
_PY = f"{sys.version_info.major}.{sys.version_info.minor}"


def _missing(pkg, pip_name=None):
    pip_name = pip_name or pkg
    print(
        f"\n[ERROR] Python package '{pkg}' is not installed for this Python ({_PY}).\n"
        f"        Fix:  {sys.executable} -m pip install {pip_name}\n"
        f"        (Use the SAME interpreter that runs app.py.)\n"
    )
    sys.exit(1)


try:
    from flask import Flask, g, jsonify, request, send_from_directory
    from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer
    from werkzeug.security import check_password_hash, generate_password_hash
except ImportError:
    _missing("flask")
try:
    import numpy as np
except ImportError:
    _missing("numpy")
try:
    from PIL import Image, UnidentifiedImageError
except ImportError:
    _missing("PIL", "pillow")

from disease_info import split_class_name, treatment_for

# ------------------------------------------------------------------ paths & settings
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
FRONTEND_DIR = os.path.abspath(os.path.join(BASE_DIR, "..", "frontend"))
DB_PATH = os.path.join(BASE_DIR, "database.db")
MODEL_PATH = os.path.join(BASE_DIR, "model", "plant_disease_model.keras")
CLASSES_PATH = os.path.join(BASE_DIR, "model", "class_names.json")
META_PATH = os.path.join(BASE_DIR, "model", "metadata.json")

IMG_SIZE = 224
LOW_CONFIDENCE = 60.0                       # % below which the UI shows a warning
ALLOWED_EXT = {"jpg", "jpeg", "png", "webp", "bmp"}
TTL_SHORT = 24 * 3600                       # login lasts 1 day  ("Keep me logged in" unticked)
TTL_LONG = 30 * 24 * 3600                   # login lasts 30 days ("Keep me logged in" ticked)
TTL_DEFAULT = 7 * 24 * 3600                 # fallback for tokens without a lifetime
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

app = Flask(__name__, static_folder=FRONTEND_DIR, static_url_path="")
app.config["MAX_CONTENT_LENGTH"] = 8 * 1024 * 1024   # 8 MB upload limit


def _get_secret():
    """SECRET_KEY env var, else a random key saved in backend/secret.key (created once)."""
    env = os.environ.get("SECRET_KEY")
    if env:
        return env
    path = os.path.join(BASE_DIR, "secret.key")
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            return f.read().strip()
    key = secrets.token_hex(32)
    with open(path, "w", encoding="utf-8") as f:
        f.write(key)
    return key


_serializer = URLSafeTimedSerializer(_get_secret(), salt="farmer-auth")


# ------------------------------------------------------------------ CORS (no flask-cors needed)
@app.before_request
def handle_preflight():
    if request.method == "OPTIONS":
        return ("", 204)


@app.after_request
def add_cors_headers(resp):
    resp.headers["Access-Control-Allow-Origin"] = "*"
    resp.headers["Access-Control-Allow-Headers"] = "Content-Type, Authorization"
    resp.headers["Access-Control-Allow-Methods"] = "GET, POST, PUT, OPTIONS"
    return resp


# ------------------------------------------------------------------ database
SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    name          TEXT NOT NULL,
    email         TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    location      TEXT NOT NULL DEFAULT '',
    crop          TEXT NOT NULL DEFAULT 'Tomato',
    stage         TEXT NOT NULL DEFAULT 'Vegetative',
    size          REAL NOT NULL DEFAULT 1.2,
    soil          TEXT NOT NULL DEFAULT 'Loamy',
    created_at    TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS scans (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id       INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    crop          TEXT NOT NULL,
    disease       TEXT NOT NULL,
    confidence    INTEGER NOT NULL,
    is_healthy    INTEGER NOT NULL,
    treatment     TEXT NOT NULL,
    model_version TEXT,
    created_at    TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_scans_user ON scans(user_id, id DESC);
"""


def init_db():
    with sqlite3.connect(DB_PATH) as conn:
        conn.executescript(SCHEMA)


def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(DB_PATH)
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db


@app.teardown_appcontext
def close_db(_exc):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def now_iso():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


init_db()


# ------------------------------------------------------------------ auth helpers
def user_json(row):
    return {"id": row["id"], "name": row["name"], "email": row["email"], "location": row["location"]}


def profile_json(row):
    return {"crop": row["crop"], "stage": row["stage"], "size": row["size"], "soil": row["soil"]}


def make_token(user_id, remember=False):
    return _serializer.dumps({"uid": user_id, "ttl": TTL_LONG if remember else TTL_SHORT})


def user_from_request():
    """Return the logged-in user row from 'Authorization: Bearer <token>', or None."""
    header = request.headers.get("Authorization", "")
    if not header.startswith("Bearer "):
        return None
    try:
        data, issued = _serializer.loads(header[7:], max_age=TTL_LONG, return_timestamp=True)
    except (BadSignature, SignatureExpired):
        return None
    if issued.tzinfo is None:
        issued = issued.replace(tzinfo=timezone.utc)
    age = (datetime.now(timezone.utc) - issued).total_seconds()
    if age > data.get("ttl", TTL_DEFAULT):          # this token's own lifetime (1 day or 30 days)
        return None
    return get_db().execute("SELECT * FROM users WHERE id = ?", (data.get("uid"),)).fetchone()


def login_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        user = user_from_request()
        if user is None:
            return jsonify(error="Please log in again."), 401
        g.user = user
        return fn(*args, **kwargs)
    return wrapper


def _json_body():
    data = request.get_json(silent=True)
    return data if isinstance(data, dict) else {}


# ------------------------------------------------------------------ auth routes
@app.route("/api/register", methods=["POST"])
def register():
    d = _json_body()
    name = str(d.get("name", "")).strip()
    email = str(d.get("email", "")).strip().lower()
    password = str(d.get("password", ""))
    location = str(d.get("location", "")).strip()
    remember = bool(d.get("remember", False))

    if not name or len(name) > 80:
        return jsonify(error="Please enter your name (max 80 characters)."), 400
    if not EMAIL_RE.match(email) or len(email) > 120:
        return jsonify(error="Please enter a valid email address."), 400
    if len(password) < 6 or len(password) > 128:
        return jsonify(error="Password must be 6 to 128 characters."), 400
    if len(location) > 120:
        return jsonify(error="Location is too long."), 400

    db = get_db()
    try:
        cur = db.execute(
            "INSERT INTO users (name, email, password_hash, location, created_at) VALUES (?,?,?,?,?)",
            (name, email, generate_password_hash(password), location, now_iso()),
        )
        db.commit()
    except sqlite3.IntegrityError:
        return jsonify(error="An account with that email already exists."), 409

    row = db.execute("SELECT * FROM users WHERE id = ?", (cur.lastrowid,)).fetchone()
    return jsonify(token=make_token(row["id"], remember), user=user_json(row), profile=profile_json(row)), 201


@app.route("/api/login", methods=["POST"])
def login():
    d = _json_body()
    email = str(d.get("email", "")).strip().lower()
    password = str(d.get("password", ""))
    remember = bool(d.get("remember", False))
    row = get_db().execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()
    if row is None or not check_password_hash(row["password_hash"], password):
        return jsonify(error="Wrong email or password."), 401
    return jsonify(token=make_token(row["id"], remember), user=user_json(row), profile=profile_json(row))


@app.route("/api/me")
@login_required
def me():
    return jsonify(user=user_json(g.user), profile=profile_json(g.user))


@app.route("/api/profile", methods=["PUT"])
@login_required
def update_profile():
    d = _json_body()
    crop = str(d.get("crop", "")).strip()[:40]
    stage = str(d.get("stage", "")).strip()[:40]
    soil = str(d.get("soil", "")).strip()[:40]
    try:
        size = float(d.get("size", 0))
    except (TypeError, ValueError):
        return jsonify(error="Farm size must be a number."), 400
    if not (0 <= size <= 100000) or not crop or not stage or not soil:
        return jsonify(error="Please fill crop, stage, soil and a valid farm size."), 400

    db = get_db()
    db.execute("UPDATE users SET crop=?, stage=?, size=?, soil=? WHERE id=?",
               (crop, stage, size, soil, g.user["id"]))
    db.commit()
    return jsonify(profile={"crop": crop, "stage": stage, "size": size, "soil": soil})


@app.route("/api/history")
@login_required
def history():
    rows = get_db().execute(
        "SELECT id, crop, disease, confidence, is_healthy, treatment, model_version, created_at "
        "FROM scans WHERE user_id = ? ORDER BY id DESC LIMIT 20", (g.user["id"],)
    ).fetchall()
    return jsonify(scans=[dict(r, is_healthy=bool(r["is_healthy"])) for r in rows])


# ------------------------------------------------------------------ model loading
_model = None
_class_names = None
_meta = {}
_load_error = None
_lock = threading.Lock()


def load_model():
    """Load the Keras model once (lazily, thread-safe). Returns True if ready."""
    global _model, _class_names, _meta, _load_error
    if _model is not None:
        return True
    with _lock:
        if _model is not None:
            return True
        if not (os.path.exists(MODEL_PATH) and os.path.exists(CLASSES_PATH)):
            _load_error = "Model files not found. Run train_model.py first (see README)."
            return False
        try:
            import tensorflow as tf  # type: ignore[import-not-found]  # imported here so the website still starts without TF
        except ImportError:
            _load_error = (
                f"TensorFlow is not installed for Python {_PY}. Run: "
                f"{sys.executable} -m pip install tensorflow  "
                "(TensorFlow needs Python 3.10-3.12; use tensorflow-cpu if the normal one fails)."
            )
            print("[model] ERROR:", _load_error)
            return False
        try:
            _model = tf.keras.models.load_model(MODEL_PATH)
            with open(CLASSES_PATH, encoding="utf-8") as f:
                _class_names = json.load(f)
            if os.path.exists(META_PATH):
                with open(META_PATH, encoding="utf-8") as f:
                    _meta = json.load(f)
            _load_error = None
            print(f"[model] loaded {MODEL_PATH} with {len(_class_names)} classes")
            return True
        except Exception as e:  # noqa: BLE001
            _model = None
            _load_error = (
                f"Could not load model: {e}. If this mentions a version mismatch, "
                "retrain with the same TensorFlow version you run the app with."
            )
            print("[model] ERROR:", _load_error)
            return False


def model_version():
    return _meta.get("version", "mobilenetv2-plantvillage")


# ------------------------------------------------------------------ website + health + predict
@app.route("/")
def index():
    # Always start at the login screen. The frontend verifies an existing token
    # and redirects authenticated users to the dashboard.
    login_page = os.path.join(FRONTEND_DIR, "login.html")
    if os.path.exists(login_page):
        return send_from_directory(FRONTEND_DIR, "login.html")
    return jsonify(message="Smart Agriculture AI API is running. Login page not found."), 200


@app.route("/api/health")
def health():
    ready = load_model()
    return jsonify(
        status="ok",
        model_loaded=ready,
        model_version=model_version() if ready else None,
        classes=len(_class_names) if ready else 0,
        val_accuracy=_meta.get("val_accuracy") if ready else None,
        detail=None if ready else _load_error,
    )


@app.route("/api/predict", methods=["POST"])
@login_required
def predict():
    if not load_model():
        return jsonify(error=_load_error or "Model not available."), 503

    file = request.files.get("image")
    if file is None or file.filename == "":
        return jsonify(error="No image uploaded (send it as form field 'image')."), 400
    ext = file.filename.rsplit(".", 1)[-1].lower() if "." in file.filename else ""
    if ext not in ALLOWED_EXT:
        return jsonify(error="Unsupported file type. Please upload a JPG or PNG image."), 400

    try:
        img = Image.open(io.BytesIO(file.read())).convert("RGB")
    except (UnidentifiedImageError, OSError):
        return jsonify(error="That file could not be read as an image."), 400

    img = img.resize((IMG_SIZE, IMG_SIZE), Image.BILINEAR)
    # Rescaling to [-1, 1] is built into the model, so we pass raw 0-255 pixels.
    x = np.expand_dims(np.asarray(img, dtype="float32"), axis=0)

    probs = _model.predict(x, verbose=0)[0]
    top_idx = np.argsort(probs)[::-1][:3]

    top3 = []
    for i in top_idx:
        crop, disease, _ = split_class_name(_class_names[int(i)])
        top3.append({"crop": crop, "disease": disease, "confidence": round(float(probs[i]) * 100, 1)})

    best = int(top_idx[0])
    class_name = _class_names[best]
    crop, disease, is_healthy = split_class_name(class_name)
    confidence = round(float(probs[best]) * 100)
    treatment = treatment_for(class_name)

    # Save to history if the request carries a valid login token (anonymous scans are not stored)
    saved = False
    user = user_from_request()
    if user is not None:
        db = get_db()
        db.execute(
            "INSERT INTO scans (user_id, crop, disease, confidence, is_healthy, treatment, model_version, created_at)"
            " VALUES (?,?,?,?,?,?,?,?)",
            (user["id"], crop, disease, confidence, int(is_healthy), treatment, model_version(), now_iso()),
        )
        db.commit()
        saved = True

    return jsonify(
        class_name=class_name,
        crop=crop,
        disease=disease,
        is_healthy=is_healthy,
        confidence=confidence,
        low_confidence=confidence < LOW_CONFIDENCE,
        treatment=treatment,
        top3=top3,
        model_version=model_version(),
        saved=saved,
    )


@app.errorhandler(413)
def too_large(_e):
    return jsonify(error="Image is too large (max 8 MB)."), 413

from datetime import date, timedelta
from flask import jsonify, request

# Approximate stage reminders (days relative to planting/sowing).
# No fertilizer quantities are prescribed because rates depend on local agronomy
# guidance, soil tests, variety, yield target, irrigation and production system.
CROP_LIFECYCLE_PLANS = {
    "Tomato": [
        (-14, "Before planting", "Soil test and field preparation",
         ["Arrange soil testing (pH, organic carbon, available N-P-K and locally relevant nutrients).",
          "Check drainage, rotation history, and local transplanting recommendations.",
          "Use soil-test results and local horticulture guidance to decide amendments."],
         "Do not calculate a dose without a validated local tomato recommendation and soil results."),
        (0, "Planting / transplanting", "Planting-day checklist",
         ["Use healthy seedlings and locally recommended spacing.",
          "Record transplanting date and maintain suitable moisture.",
          "Apply only basal nutrients recommended by soil test/local guidance."],
         "Basal nutrients vary by soil, variety, and production system."),
        (10, "Establishment", "Establishment check",
         ["Check survival, roots, moisture, drainage, and early symptoms.",
          "Do not assume slow growth is nutrient deficiency before checking water and root health."],
         "Apply nutrients only according to the validated crop plan or confirmed deficiency."),
        (25, "Vegetative growth", "Vegetative growth review",
         ["Review canopy growth and irrigation consistency.",
          "Inspect weeds, pests, and leaf symptoms.",
          "Follow locally recommended split nutrient applications if applicable."],
         "Avoid excess nitrogen; no numeric dose is calculated."),
        (40, "Flowering", "Flowering and fruit-set review",
         ["Maintain even soil moisture and monitor flowers and fruit set.",
          "Scout for pests and diseases; seek diagnosis if symptoms spread."],
         "Follow the soil-test-based plan; add micronutrients only when supported by diagnosis or guidance."),
        (55, "Fruit development", "Fruit development review",
         ["Maintain consistent irrigation and monitor fruit quality.",
          "Use only crop-approved products according to their labels."],
         "Adjustments require a validated crop plan and local guidance."),
        (75, "Harvest period (approximate)", "Harvest and continued monitoring",
         ["Harvest according to variety and market requirements.",
          "Record yield and issues for the next season.",
          "Follow all pre-harvest intervals for any plant-protection product."],
         "Do not apply late-season products unless specifically recommended and label-compliant.")
    ],
    "Potato": [
        (-14, "Before planting", "Soil test, seed and field preparation",
         ["Test soil pH and available nutrients; check drainage and rotation.",
          "Use healthy certified/quality seed tubers and locally recommended seed preparation.",
          "Confirm local potato nutrient guidance before selecting fertilizer."],
         "Rates depend strongly on soil test, variety, season, and local recommendations."),
        (0, "Planting", "Planting and basal nutrition",
         ["Plant at locally recommended depth and spacing.",
          "Apply basal nutrients only according to local potato recommendations.",
          "Record planting date and irrigation plan."],
         "Do not use a generic fertilizer dose."),
        (15, "Emergence", "Emergence check",
         ["Check plant stand, moisture, weeds, and disease symptoms.",
          "Investigate poor emergence before adding fertilizer."],
         "Nutrient application must follow the local schedule."),
        (30, "Vegetative growth / tuber initiation", "Canopy and tuber initiation review",
         ["Maintain suitable moisture and monitor hilling/earthing-up timing.",
          "Inspect leaves and stems for disease."],
         "Avoid excessive nitrogen, which can delay tuber maturity; follow local guidance."),
        (50, "Tuber bulking", "Tuber bulking review",
         ["Maintain even moisture and monitor crop health.",
          "Avoid waterlogging and unnecessary nutrient additions."],
         "Use soil-test-based and locally approved recommendations."),
        (80, "Maturity / harvest preparation", "Maturity and harvest preparation",
         ["Assess maturity and follow local haulm-management and harvest guidance.",
          "Avoid damaging tubers and store under appropriate conditions."],
         "Do not apply late fertilizer unless local recommendations specifically call for it.")
    ],
    "Rice": [
        (-14, "Before planting", "Soil and water planning",
         ["Test soil and review field water availability and drainage.",
          "Choose locally recommended variety and planting method (transplanted or direct-seeded).",
          "Confirm region/season-specific rice nutrient recommendations."],
         "Rice fertilizer plans differ by ecology, soil, season and establishment method."),
        (0, "Sowing / transplanting", "Establishment",
         ["Record sowing/transplanting date and maintain suitable water management.",
          "Use only the basal nutrients recommended for the local rice system."],
         "No blanket dose is supplied; follow local soil-test-based recommendations."),
        (15, "Early tillering", "Stand and tillering check",
         ["Check plant stand, weeds, water, and nutrient symptoms.",
          "Use field-specific split application timing recommended locally."],
         "Do not apply extra nitrogen solely from appearance without checking the crop and local plan."),
        (30, "Active tillering", "Tillering review",
         ["Review tiller density and weed control.",
          "Monitor water and pest/disease pressure."],
         "Use locally validated split nutrient recommendations."),
        (45, "Panicle initiation (approximate)", "Reproductive-stage preparation",
         ["Identify panicle initiation using local crop-stage guidance.",
          "Maintain appropriate water and scout for pests and diseases."],
         "Any top-dressing should follow the regional rice recommendation and crop condition."),
        (65, "Flowering / grain filling (approximate)", "Flowering and grain-filling review",
         ["Avoid moisture stress during sensitive stages where irrigation is available.",
          "Monitor lodging, pests, and disease."],
         "Avoid unplanned late nutrient applications."),
        (95, "Maturity (approximate)", "Harvest preparation",
         ["Use grain maturity and local harvest guidance rather than calendar days alone.",
          "Record yield and nutrient-management observations."],
         "Timing varies substantially by variety and season.")
    ],
    "Wheat": [
        (-14, "Before sowing", "Soil test and seedbed preparation",
         ["Test soil and confirm the locally recommended variety and sowing window.",
          "Prepare a suitable seedbed and check irrigation availability.",
          "Use state/region-specific wheat nutrient recommendations."],
         "Nutrient rates depend on soil test, variety, irrigation and target yield."),
        (0, "Sowing", "Sowing and basal nutrition",
         ["Record sowing date and use locally recommended seed rate and row spacing.",
          "Apply basal nutrients only according to local recommendations."],
         "No generic fertilizer dose is provided."),
        (20, "Crown-root initiation (approximate)", "Early growth and irrigation check",
         ["Identify the locally appropriate crown-root initiation timing.",
          "Check crop stand, soil moisture and weeds."],
         "If a split application is recommended locally, follow its timing and dose."),
        (40, "Tillering", "Tillering review",
         ["Review tiller density, weed pressure, and crop colour.",
          "Investigate symptoms before adding nutrients."],
         "Avoid duplicate applications; track what has already been applied."),
        (60, "Stem elongation / booting", "Stem growth review",
         ["Monitor lodging risk, irrigation, and disease.",
          "Use local crop guidance for any remaining scheduled nutrients."],
         "Do not add nutrients beyond the validated plan."),
        (80, "Heading / grain filling", "Grain development review",
         ["Monitor grain development, water stress, and disease.",
          "Follow locally recommended harvest and pre-harvest practices."],
         "Late nitrogen decisions require local guidance."),
        (110, "Maturity (approximate)", "Harvest preparation",
         ["Assess grain maturity and harvest conditions.",
          "Record yield and crop response for the next season."],
         "Calendar timing varies by cultivar, sowing date and climate.")
    ],
    "Cotton": [
        (-21, "Before sowing", "Soil test and field preparation",
         ["Test soil and confirm locally recommended cotton variety and sowing window.",
          "Review drainage, previous crop, and irrigation availability.",
          "Use locally approved nutrient recommendations."],
         "Cotton nutrient needs vary with soil, season, variety, and rainfed/irrigated system."),
        (0, "Sowing", "Sowing and establishment",
         ["Record sowing date and field area.",
          "Apply basal nutrients only as recommended for the local cotton system."],
         "Do not use a generic dose across rainfed and irrigated cotton."),
        (15, "Seedling establishment", "Stand check",
         ["Check germination, plant stand, weeds, and early pests.",
          "Investigate poor growth before adding fertilizer."],
         "Use locally recommended timing and rates."),
        (35, "Vegetative growth", "Vegetative growth review",
         ["Monitor canopy growth, moisture, weeds, and sucking pests.",
          "Keep a record of all nutrient applications."],
         "Avoid excess nitrogen that can promote excessive vegetative growth."),
        (55, "Squaring / flowering", "Squaring and flowering review",
         ["Scout for pests and disease; monitor flower retention and water status.",
          "Follow local integrated pest management advice."],
         "Nutrient adjustments require the local cotton schedule and field assessment."),
        (80, "Boll development", "Boll development review",
         ["Monitor boll retention, moisture, and crop health.",
          "Avoid unverified foliar nutrient mixtures."],
         "Apply only products and doses supported by local recommendations."),
        (130, "Boll opening / harvest", "Harvest preparation",
         ["Follow local harvest timing and safe pesticide pre-harvest guidance.",
          "Record yield and field observations."],
         "Crop duration varies by variety and growing conditions.")
    ],
    "Grapes": [
        (-30, "Before planting / season start", "Vineyard soil and water assessment",
         ["Test soil and irrigation water; assess drainage and salinity where relevant.",
          "For established vines, identify growth stage and review prior pruning/yield records.",
          "Use local viticulture recommendations for the cultivar and production purpose."],
         "Grape nutrient programs depend on vine age, rootstock, soil, water, and table/wine/raisin use."),
        (0, "Planting / bud break reference", "Establishment or bud-break review",
         ["For new vines, use healthy planting material and local planting guidance.",
          "For established vines, record bud-break date and inspect irrigation system."],
         "New-vine and established-vine programs are different; this date is only a reference."),
        (20, "Shoot growth", "Shoot growth review",
         ["Monitor shoot growth, canopy, irrigation, and weeds.",
          "Use leaf/petiole analysis when advised by local viticulture guidance."],
         "Avoid routine high nitrogen without evidence; excessive growth can affect canopy and fruit."),
        (40, "Pre-flowering / flowering", "Flowering review",
         ["Monitor flowering and water status.",
          "Scout for disease and pests and follow vineyard sanitation practices."],
         "Do not use fertilizer as a treatment for fungal or bacterial disease."),
        (60, "Fruit set / berry development", "Fruit set review",
         ["Monitor fruit set, canopy balance, and irrigation.",
          "Use tissue/soil results and local guidance for nutrient adjustments."],
         "Avoid unverified foliar mixtures or micronutrient additions."),
        (90, "Berry growth / ripening (approximate)", "Berry development review",
         ["Monitor berry development, canopy exposure, water, and disease pressure.",
          "Follow cultivar- and market-specific harvest practices."],
         "Timing differs by cultivar and season; no universal grape calendar is implied."),
        (120, "Harvest / post-harvest", "Harvest and post-harvest review",
         ["Harvest at target maturity for the intended market.",
          "For perennial vines, follow local post-harvest and dormancy management guidance."],
         "Post-harvest nutrition must be based on vine condition and local viticulture guidance.")
    ],
    "Maize": [
        (-14, "Before sowing", "Soil test and seedbed preparation",
         ["Test soil and confirm variety, sowing window, and rainfed/irrigated system.",
          "Review drainage and weed history.",
          "Use region-specific maize nutrient recommendations."],
         "Rates vary with soil test, rainfall, yield target and hybrid."),
        (0, "Sowing", "Sowing and basal nutrition",
         ["Record sowing date and field area.",
          "Use locally recommended spacing and basal nutrients."],
         "No blanket fertilizer dose is generated."),
        (10, "Emergence", "Emergence and stand check",
         ["Check plant stand, soil moisture, weeds and early symptoms.",
          "Avoid applying additional fertilizer before identifying the cause of poor growth."],
         "Follow local recommendations for split applications."),
        (25, "Early vegetative growth", "Early vegetative review",
         ["Scout weeds and monitor crop uniformity.",
          "Use the locally approved nutrient schedule, accounting for nutrients already applied."],
         "Timing of top-dressing depends on local practice and rainfall/irrigation."),
        (40, "Rapid growth / knee-high (approximate)", "Rapid growth review",
         ["Monitor crop growth and moisture; keep fertilizer away from direct seed/plant contact unless the approved method specifies otherwise.",
          "Follow local split nitrogen guidance where applicable."],
         "Do not apply before heavy rain or where runoff risk is high; follow local advice."),
        (60, "Tasseling / silking (approximate)", "Reproductive-stage review",
         ["Avoid moisture stress during flowering where possible.",
          "Monitor pests, disease and pollination."],
         "Avoid unplanned late fertilizer; follow validated local recommendations."),
        (95, "Grain filling / maturity (approximate)", "Grain development and harvest review",
         ["Monitor grain filling and maturity.",
          "Record yield, lodging and nutrient observations."],
         "Calendar timing varies by hybrid and growing conditions.")
    ]
}

VALID_STAGES = {
    "before_planting", "planting", "establishment", "vegetative",
    "flowering", "fruit_development", "grain_filling", "harvest"
}

@app.route("/api/crop-plan", methods=["POST"])
def create_crop_plan():
    data = request.get_json(silent=True) or {}
    crop_raw = str(data.get("crop", "Tomato")).strip().lower()
    crop_lookup = {name.lower(): name for name in CROP_LIFECYCLE_PLANS}
    crop = crop_lookup.get(crop_raw)
    if crop is None:
        return jsonify(error="Unsupported crop. Choose Tomato, Potato, Rice, Wheat, Cotton, Grapes, or Maize."), 400

    try:
        planting_date = date.fromisoformat(str(data.get("planting_date", "")).strip())
    except ValueError:
        return jsonify(error="Please provide planting_date in YYYY-MM-DD format."), 400

    soil_test = str(data.get("soil_test", "unknown")).lower()
    if soil_test not in {"unknown", "tested"}:
        return jsonify(error="soil_test must be 'unknown' or 'tested'."), 400

    try:
        area_acres = float(data.get("area_acres", 0))
    except (TypeError, ValueError):
        return jsonify(error="area_acres must be a number."), 400
    if not 0 < area_acres <= 10000:
        return jsonify(error="area_acres must be greater than 0 and no more than 10000."), 400

    current_stage = str(data.get("current_stage", "before_planting")).strip()
    if current_stage not in VALID_STAGES:
        return jsonify(error="Invalid current_stage."), 400

    schedule = []
    for day_offset, stage, title, actions, fertilizer in CROP_LIFECYCLE_PLANS[crop]:
        due_date = planting_date + timedelta(days=day_offset)
        schedule.append({
            "day": day_offset,
            "stage": stage,
            "title": title,
            "actions": actions,
            "fertilizer": fertilizer,
            "due_date": due_date.isoformat(),
            "status": "upcoming" if due_date >= date.today() else "review"
        })

    warnings = [
        "This is a general crop-stage checklist, not a validated fertilizer prescription.",
        "Soil test status is unknown; arrange soil testing and use local state/region crop recommendations before selecting a product or dose.",
        "Stage dates are approximate reminders. Actual timing varies by cultivar, season, region, climate and cultivation method.",
        "Fertilizer does not cure infectious fungal, bacterial or viral disease. Use diagnosis-led integrated pest management; use only registered plant-protection products as labeled and locally approved."
    ]
    if soil_test == "tested":
        warnings[1] = "Soil is marked tested, but this starter API does not interpret lab values or calculate fertilizer doses. Use a validated local recommendation engine with the actual report."
    return jsonify(
        crop=crop,
        planting_date=planting_date.isoformat(),
        area_acres=area_acres,
        soil_test=soil_test,
        current_stage=current_stage,
        source="general_rule_based_starter",
        schedule=schedule,
        warnings=warnings
    )

@app.route("/api/supabase-test", methods=["POST"])
def supabase_test():
    try:
        result = (
            supabase.table("connection_test")
            .insert({"message": "Smart Agriculture AI connected"})
            .execute()
        )

        return jsonify({
            "success": True,
            "data": result.data
        }), 200

    except Exception as e:
        app.logger.exception("Supabase test failed")
        return jsonify({
            "success": False,
            "error": "Database test failed. Check the server logs."
        }), 500


import os
from pathlib import Path
from dotenv import load_dotenv
from supabase import create_client

# Load .env from the same folder as app.py
ENV_FILE = Path(__file__).resolve().parent / ".env"
load_dotenv(ENV_FILE, override=True)

SUPABASE_URL = os.getenv("SUPABASE_URL")
SUPABASE_KEY = os.getenv("SUPABASE_PUBLISHABLE_KEY")

if not SUPABASE_URL or not SUPABASE_KEY:
    raise RuntimeError(
        f"Supabase credentials missing. Check: {ENV_FILE}"
    )

supabase = create_client(SUPABASE_URL, SUPABASE_KEY)


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    print(f"[start] Python {_PY} | database: {DB_PATH}")
    print(f"[start] Open http://127.0.0.1:{port}")
    if not load_model():
        print(f"[start] Model not ready: {_load_error}\n"
              "[start] The website and login still work; Disease Scan shows demo mode until the model is trained.")
    app.run(host="127.0.0.1", port=port, debug=False)



