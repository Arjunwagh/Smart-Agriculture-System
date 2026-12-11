"""
disease_info.py
Maps model class names (PlantVillage folder names such as "Tomato___Early_blight")
to a clean crop / disease name and a treatment recommendation.

Treatments are general guidance for decision support - not a certified
prescription. Always confirm with a local agronomist / KVK before spraying.
"""
import re


def _norm(name: str) -> str:
    """'Corn_(maize)___Common_rust_' -> 'corn_maize_common_rust' (robust to folder-name variants)."""
    return re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")


HEALTHY_TEXT = "No treatment needed. Continue routine monitoring, balanced NPK feeding and proper irrigation."

_RAW = {
    "Apple___Apple_scab": "Apply a fungicide such as captan or mancozeb from green-tip stage; rake and destroy fallen leaves; prune for air flow.",
    "Apple___Black_rot": "Prune out cankers and mummified fruit, apply captan or thiophanate-methyl, and keep trees well pruned and nourished.",
    "Apple___Cedar_apple_rust": "Apply myclobutanil or mancozeb from pink bud stage; remove nearby juniper/cedar hosts where possible.",
    "Apple___healthy": HEALTHY_TEXT,
    "Blueberry___healthy": HEALTHY_TEXT,
    "Cherry_(including_sour)___Powdery_mildew": "Spray sulphur or a systemic fungicide (e.g. myclobutanil) at first sign; prune to improve airflow; avoid excess nitrogen.",
    "Cherry_(including_sour)___healthy": HEALTHY_TEXT,
    "Corn_(maize)___Cercospora_leaf_spot Gray_leaf_spot": "Apply a strobilurin or triazole fungicide at early tassel stage, rotate crops, and use tolerant hybrids; bury crop residue.",
    "Corn_(maize)___Common_rust_": "Apply a strobilurin fungicide when pustules appear on lower leaves, rotate crops next season, and use resistant hybrids.",
    "Corn_(maize)___Northern_Leaf_Blight": "Apply a triazole/strobilurin fungicide at first lesions, rotate crops, till residue, and plant resistant hybrids.",
    "Corn_(maize)___healthy": HEALTHY_TEXT,
    "Grape___Black_rot": "Remove mummified berries and infected shoots; spray mancozeb or myclobutanil from early shoot growth through fruit set.",
    "Grape___Esca_(Black_Measles)": "No cure: prune out and burn infected wood in dry weather, protect pruning wounds, and avoid vine stress.",
    "Grape___Leaf_blight_(Isariopsis_Leaf_Spot)": "Spray copper-based or mancozeb fungicide, remove infected leaves, and improve canopy ventilation.",
    "Grape___healthy": HEALTHY_TEXT,
    "Orange___Haunglongbing_(Citrus_greening)": "No cure. Remove and destroy infected trees, control the Asian citrus psyllid vector with approved insecticides, and use certified disease-free nursery stock. Report to your horticulture department.",
    "Peach___Bacterial_spot": "Apply copper-based bactericide at leaf fall and early spring, choose tolerant varieties, and avoid excess nitrogen and overhead irrigation.",
    "Peach___healthy": HEALTHY_TEXT,
    "Pepper,_bell___Bacterial_spot": "Use copper-based bactericide with mancozeb, avoid overhead irrigation, remove infected debris, and use certified seed.",
    "Pepper,_bell___healthy": HEALTHY_TEXT,
    "Potato___Early_blight": "Apply chlorothalonil or mancozeb at first symptoms, remove lower infected leaves, maintain balanced fertility and rotate crops.",
    "Potato___Late_blight": "Apply metalaxyl or mancozeb-based fungicide immediately, destroy severely infected plants, avoid evening irrigation, and monitor humid weather closely.",
    "Potato___healthy": HEALTHY_TEXT,
    "Raspberry___healthy": HEALTHY_TEXT,
    "Soybean___healthy": HEALTHY_TEXT,
    "Squash___Powdery_mildew": "Spray sulphur, potassium bicarbonate or a systemic fungicide at first white patches; space plants for airflow; use resistant varieties.",
    "Strawberry___Leaf_scorch": "Remove infected leaves, apply captan or myclobutanil, avoid overhead watering and renovate beds after harvest.",
    "Strawberry___healthy": HEALTHY_TEXT,
    "Tomato___Bacterial_spot": "Apply copper-based bactericide, avoid overhead irrigation, remove infected plant debris, and use disease-free seed and transplants.",
    "Tomato___Early_blight": "Remove infected lower leaves, apply a copper-based or chlorothalonil fungicide, improve air circulation, avoid overhead watering and mulch the soil.",
    "Tomato___Late_blight": "Apply metalaxyl or mancozeb immediately, remove and destroy infected plants, avoid wet foliage, and do not compost infected material.",
    "Tomato___Leaf_Mold": "Reduce humidity and improve ventilation, apply chlorothalonil or copper fungicide, and remove infected leaves.",
    "Tomato___Septoria_leaf_spot": "Remove infected lower leaves, apply chlorothalonil or mancozeb, mulch, avoid overhead watering and rotate crops.",
    "Tomato___Spider_mites Two-spotted_spider_mite": "Spray neem oil, insecticidal soap or an approved miticide (e.g. abamectin); hose down leaf undersides and reduce plant dust/stress.",
    "Tomato___Target_Spot": "Apply chlorothalonil or a strobilurin fungicide, remove infected leaves, improve airflow and avoid leaf wetness.",
    "Tomato___Tomato_Yellow_Leaf_Curl_Virus": "No cure. Rogue out infected plants, control whitefly with yellow sticky traps, neem and approved insecticides, and use resistant varieties or insect nets.",
    "Tomato___Tomato_mosaic_virus": "No cure. Remove and destroy infected plants, disinfect tools and hands, control weeds, and use resistant varieties and certified seed.",
    "Tomato___healthy": HEALTHY_TEXT,
}

TREATMENTS = {_norm(k): v for k, v in _RAW.items()}

GENERIC_TREATMENT = (
    "Isolate affected plants, remove badly infected leaves, avoid overhead watering and "
    "consult your local agronomist / Krishi Vigyan Kendra (KVK) before applying any chemical."
)

# Friendly crop names (so they line up with the website's crop dropdown where possible)
_CROP_NAMES = {
    "Corn_(maize)": "Maize",
    "Cherry_(including_sour)": "Cherry",
    "Pepper,_bell": "Bell Pepper",
}


def split_class_name(class_name: str):
    """'Tomato___Early_blight' -> ('Tomato', 'Early blight', is_healthy)"""
    if "___" in class_name:
        crop_raw, disease_raw = class_name.split("___", 1)
    else:
        crop_raw, disease_raw = "Unknown", class_name
    crop = _CROP_NAMES.get(crop_raw, crop_raw.replace("_", " ").strip())
    disease = disease_raw.replace("_", " ").strip()
    disease = disease[:1].upper() + disease[1:]
    is_healthy = disease.lower() == "healthy"
    return crop, disease, is_healthy


def treatment_for(class_name: str) -> str:
    return TREATMENTS.get(_norm(class_name), GENERIC_TREATMENT)
