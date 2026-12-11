# Smart Agriculture AI — farmer-project

```
farmer-project/
├── frontend/
│   ├── index.html      main website (home, dashboard, disease scan, fertilizer, weather, market, schemes)
│   ├── login.html      login + register page
│   ├── script.js       all website logic  (backend address is the FIRST line you can edit)
│   └── style.css       shared styles for both pages
└── backend/
    ├── app.py          Flask server: login, profile, history, disease prediction
    ├── database.db     SQLite database (users, farm profiles, scan history)
    ├── disease_info.py treatment advice for each disease class
    ├── train_model.py  trains the disease-detection CNN
    ├── requirements.txt
    └── model/          trained model goes here (created by train_model.py)
```

`style.css`, `disease_info.py`, `train_model.py`, `requirements.txt` and `model/` are the few extra files
beyond your diagram — the pages need the stylesheet, and the AI model needs the other four.

## Setup (once)

Python 3.10 – 3.12 recommended.

```bash
cd farmer-project/backend
python -m venv venv
venv\Scripts\activate           # Windows      (macOS/Linux: source venv/bin/activate)
python -m pip install -r requirements.txt
```

## Run

```bash
cd backend
python app.py
```

Open **http://127.0.0.1:5000**. The backend also serves the `frontend/` folder, so that one command runs everything.
`database.db` is created/updated automatically.

**Running frontend and backend separately** (e.g. VS Code *Live Server* on port 5500): start the backend with
`python app.py`, then open `frontend/index.html` with Live Server. It works because the backend allows cross-origin
requests. If your backend is on a different address/port, edit this line at the top of `frontend/script.js`:

```js
const API_BASE = 'http://127.0.0.1:5000';
```

## Login & accounts

* **Login is the first page.** Opening the site when you are not logged in sends you to `login.html`.
  Click **"Continue without logging in"** to browse as a guest (guests can scan, but nothing is saved).
* **Register once.** Your account (name, email, hashed password, location, farm profile) is stored in
  `backend/database.db`, so you never need to register again — just log in.
* **Keep me logged in** (ticked by default): you stay logged in on this device for **30 days**, even after closing
  the browser. If you untick it, you stay logged in for the browser session only (max 1 day). Your **email is
  remembered** on the login page when the box is ticked.
* **Log out** (top right) ends the session on this device.
* Passwords are never stored in plain text and not in the browser. The login page is set up so Chrome/Edge/Firefox
  can offer to save your password themselves.
* **Do not delete or replace `backend/database.db`** when you update the project, or the accounts go with it.
  Copy your existing `database.db` into the new `backend/` folder first. To start fresh, delete it and restart.

## Train the disease model (needed for REAL diagnoses)

Login, profiles and history work without it. Without a trained model, Disease Scan shows a clearly-labelled demo estimate.

1. Download the **PlantVillage** dataset from Kaggle and unzip it (use the folder that directly contains
   class folders like `Tomato___Early_blight`, usually `color`).
2. ```bash
   cd backend
   python train_model.py --data_dir "path/to/plantvillage/color"
   ```
   Hours on a CPU — use free Google Colab (GPU) and copy the resulting `backend/model/` folder back, or train
   on just a few classes (e.g. only Tomato + Potato folders) for a quick demo.
3. Restart `python app.py`. The badge on the Disease Scan page turns green: "AI model online".

## What is stored in database.db

| Table | Contents |
|---|---|
| `users` | name, email, **hashed** password, location, farm profile (crop, stage, size, soil) |
| `scans` | each scan done while logged in: crop, disease, confidence, treatment, time |

Anonymous (logged-out) scans work but are not saved. Open `database.db` with *DB Browser for SQLite* to inspect it.

## API

| Method | URL | Notes |
|---|---|---|
| POST | `/api/register` | `{name, email, password (6+ chars), location, remember}` → token |
| POST | `/api/login` | `{email, password, remember}` → token (30 days if `remember`, else 1 day) |
| GET | `/api/me` | needs `Authorization: Bearer <token>` |
| PUT | `/api/profile` | `{crop, stage, size, soil}` |
| GET | `/api/history` | last 20 scans |
| POST | `/api/predict` | form field `image`; saved to history if logged in |
| GET | `/api/health` | model status |

## Where to make changes

| I want to… | Edit |
|---|---|
| Change colours, fonts, layout | `frontend/style.css` |
| Change page text / add a section | `frontend/index.html` (login page: `login.html`) |
| Change market prices, schemes, fertilizer rules, weather logic | `frontend/script.js` (search for `MARKET_DATA`, `SCHEMES`, `CROP_BASELINE`) |
| Change treatment advice | `backend/disease_info.py` |
| Add a field to users / a new table | `SCHEMA` in `backend/app.py` (delete `database.db` once so it is recreated) |
| Add a new API route | `backend/app.py` |
| Use another port | `PORT=5001 python app.py` **and** `API_BASE` in `script.js` |

## Honest limitations (mention in your report)

* PlantVillage = lab photos on plain backgrounds; accuracy on messy field photos is lower. The UI warns below 60 % confidence.
* PlantVillage has no wheat / rice / cotton — add your own labelled folders and retrain to support them.
* The model always picks *some* class, even for a non-leaf photo.
* Market prices, schemes and fertilizer rules are built-in demo data, not live feeds. Weather is live (Open-Meteo).
* Passwords are hashed and login tokens are signed (30 days with "Keep me logged in", otherwise 1 day), but there is no rate-limiting or HTTPS. Before
  real deployment: serve over HTTPS, use gunicorn/waitress, set a `SECRET_KEY` environment variable and restrict CORS.
* Treatments are general guidance, not a certified prescription.

## Troubleshooting

| Problem | Fix |
|---|---|
| "Cannot reach the server" on login | Backend isn't running, or `API_BASE` in `script.js` has the wrong port |
| `No module named flask` | `python -m pip install -r requirements.txt` with the same Python that runs `app.py` |
| `pip install tensorflow` fails | Use Python 3.10–3.12, or `pip install tensorflow-cpu` |
| Badge says "model not trained yet" | Run `train_model.py`; check `backend/model/` has 3 files |
| Sent back to the login page repeatedly | Session expired or `database.db` was replaced - log in again (or register if the database is new) |
| "Wrong email or password" for an account I made | You are running a different/new `database.db`; copy your old one into `backend/` |
| Want a fresh database | Stop the server, delete `backend/database.db`, start again |


## Download PlantVillage automatically (Windows)

The full PlantVillage image collection is several GB, so it is not bundled inside this project ZIP. Use the included downloader to fetch the public RGB images directly from the dataset's GitHub repository. Keep several GB of free disk space available. Dataset source: https://github.com/spMohanty/PlantVillage-Dataset

1. Install Git for Windows if `git --version` is not recognized: https://git-scm.com/download/win
2. Open a VS Code terminal in the extracted `farmer-project` folder.
3. Run:

```powershell
cd backend
python scripts\\download_plantvillage.py
```

4. When it finishes, train the model:

```powershell
python train_model.py --data_dir "dataset/color" --epochs 8 --fine_tune_epochs 5
```

Training may take hours on a CPU and downloads MobileNetV2 ImageNet weights unless you use `--no_pretrained` (which will usually reduce accuracy). When training finishes, `backend/model/` should contain `plant_disease_model.keras`, `class_names.json`, and `metadata.json`. Restart the Flask server after training.

**Note:** PlantVillage photos were mostly taken in controlled conditions. Test the model on separate field photos before relying on its predictions. Its predictions and treatment suggestions are informational, not a substitute for local agricultural advice.
