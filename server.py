
import os
import json
import logging
import re
import asyncio
from typing import Optional

from fastapi import FastAPI, UploadFile, File, HTTPException
from google import genai
from google.genai import types

# ==========================================
# CONFIGURATION
# ==========================================

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("analyzer")

app = FastAPI(
    title="Analyzer Virtuel Par IA",
    version="4.0.0"
)

MODEL_NAME = "gemini-3.8-flash"

MAX_IMAGE_SIZE = 10 * 1024 * 1024

MAX_ATTEMPTS = 2

api_key = os.getenv("GEMINI_API_KEY")

client = (
    genai.Client(
        api_key=api_key,
        http_options=types.HttpOptions(
            timeout=45000
        )
    )
    if api_key else None
)

ALLOWED_TYPES = {
    "image/jpeg",
    "image/png",
    "image/webp"
}


# ==========================================
# HOME
# ==========================================

@app.get("/")
def home():
    return {
        "status": "online",
        "server": "Analyzer Virtuel Par IA",
        "version": "4.0.0",
        "model": MODEL_NAME
    }


@app.get("/health")
def health():
    return {
        "status": "healthy",
        "gemini_configured": client is not None,
        "model": MODEL_NAME
    }


# ==========================================
# HELPERS
# ==========================================

def clean_json(text: str) -> dict:

    text = text.strip()

    text = re.sub(
        r"^```(?:json)?\s*",
        "",
        text,
        flags=re.IGNORECASE
    )

    text = re.sub(r"\s*```$", "", text)

    return json.loads(text)


def safe_number(value) -> Optional[float]:

    if value is None or isinstance(value, bool):
        return None

    try:
        number = float(str(value).replace(",", "."))

        if number <= 1 or number > 10000:
            return None

        return number

    except (ValueError, TypeError):
        return None


def calculate_probabilities(v1, draw, v2):

    if v1 is None or v2 is None:
        return None, None, None

    if draw is None:

        a = 1 / v1
        b = 1 / v2
        total = a + b

        return (
            round(a / total * 100, 2),
            None,
            round(b / total * 100, 2)
        )

    inverses = [
        1 / v1,
        1 / draw,
        1 / v2
    ]

    total = sum(inverses)

    return tuple(
        round(value / total * 100, 2)
        for value in inverses
    )


def invalid_result(message):

    return {
        "success": True,
        "is_valid_match": False,
        "sport": "Non détecté",
        "match_type": "Non confirmé",
        "market_type": None,
        "team_v1": None,
        "team_v2": None,
        "tournament": None,
        "odds_v1": None,
        "odds_x": None,
        "odds_v2": None,
        "probability_v1": None,
        "probability_x": None,
        "probability_v2": None,
        "analysis": message,
        "confidence": None,
        "complete": False,
        "warning": "Aucune prédiction garantie."
    }


def get_error_code(error):

    code = getattr(error, "code", None)

    if code is None:
        code = getattr(error, "status_code", None)

    if code is not None:
        try:
            return int(code)
        except (ValueError, TypeError):
            pass

    message = str(error)

    if "504" in message or "DEADLINE_EXCEEDED" in message:
        return 504

    if "503" in message or "UNAVAILABLE" in message:
        return 503

    if "429" in message or "RESOURCE_EXHAUSTED" in message:
        return 429

    return None


# ==========================================
# AI PROMPT
# ==========================================

PROMPT = """
Tu es un système professionnel de lecture
et d'analyse de captures d'écran sportives.

MISSION :

Analyse attentivement l'image réelle.

1. IDENTIFICATION

Détermine si l'image montre :

- Football réel
- Football virtuel
- Basketball
- Hockey
- Autre sport
- Aucun match identifiable

2. MATCH

Extrais exactement :

- team_v1
- team_v2
- tournament
- sport
- match_type

3. COTES

Lis uniquement les valeurs réellement visibles.

Pour un marché 1X2 :

- odds_v1 = victoire équipe 1
- odds_x = match nul
- odds_v2 = victoire équipe 2

Pour un marché 2WAY :

- odds_v1 = victoire équipe 1
- odds_v2 = victoire équipe 2
- odds_x = null

Ne confonds jamais les scores, minutes,
numéros de joueurs et cotes.

Ne fabrique aucune cote.

4. VALIDATION

is_valid_match = true uniquement si
les deux équipes sont clairement identifiables.

Sinon false.

5. ANALYSE

Décris uniquement les informations visibles.
N'invente aucune statistique ou information.

Réponds uniquement avec un JSON valide :

{
  "is_valid_match": true,
  "sport": "Football",
  "match_type": "Virtuel",
  "market_type": "1X2",
  "team_v1": "Equipe 1",
  "team_v2": "Equipe 2",
  "tournament": "Nom tournoi",
  "odds_v1": 1.50,
  "odds_x": 3.50,
  "odds_v2": 5.00,
  "analysis": "Analyse des informations visibles",
  "confidence": 0.90
}

Toutes les valeurs inconnues doivent être null.
confidence doit être compris entre 0 et 1.
Aucun texte en dehors du JSON.
"""


# ==========================================
# GEMINI ANALYSIS WITH RETRY
# ==========================================

async def analyze_with_gemini(data, mime_type):

    for attempt in range(MAX_ATTEMPTS):

        try:

            logger.info(
                "Gemini analysis attempt %s/%s",
                attempt + 1,
                MAX_ATTEMPTS
            )

            response = await client.aio.models.generate_content(

                model=MODEL_NAME,

                contents=[
                    PROMPT,
                    types.Part.from_bytes(
                        data=data,
                        mime_type=mime_type
                    )
                ],

                config=types.GenerateContentConfig(
                    response_mime_type="application/json",
                    temperature=0.1,
                    max_output_tokens=1500
                )
            )

            if not response.text:
                raise ValueError("Réponse vide de Gemini.")

            return clean_json(response.text)

        except Exception as error:

            error_code = get_error_code(error)

            logger.warning(
                "Gemini error: code=%s attempt=%s",
                error_code,
                attempt + 1
            )

            if error_code in (503, 504) and attempt < MAX_ATTEMPTS - 1:

                logger.warning(
                    "Nouvelle tentative dans 3 secondes..."
                )

                await asyncio.sleep(3)

                continue

            raise


# ==========================================
# IMAGE ANALYSIS
# ==========================================

@app.post("/analyze")
async def analyze(image: UploadFile = File(...)):

    if client is None:

        raise HTTPException(
            status_code=500,
            detail="GEMINI_API_KEY manquant sur Render."
        )

    if image.content_type not in ALLOWED_TYPES:

        raise HTTPException(
            status_code=400,
            detail="Format JPG, PNG ou WEBP requis."
        )

    data = await image.read()

    if not data:

        raise HTTPException(
            status_code=400,
            detail="Image vide."
        )

    if len(data) > MAX_IMAGE_SIZE:

        raise HTTPException(
            status_code=413,
            detail="Image supérieure à 10 MB."
        )

    try:

        logger.info(
            "Début analyse image avec %s",
            MODEL_NAME
        )

        detected = await analyze_with_gemini(
            data,
            image.content_type
        )

        # ======================================
        # VALIDATION MATCH
        # ======================================

        confirmed = (
            detected.get("is_valid_match") is True
        )

        team1 = detected.get("team_v1")
        team2 = detected.get("team_v2")

        if (
            not confirmed
            or not isinstance(team1, str)
            or not isinstance(team2, str)
            or not team1.strip()
            or not team2.strip()
        ):

            return invalid_result(
                "Impossible de confirmer les deux équipes."
            )

        sport = detected.get("sport") or "Non détecté"

        match_type = (
            detected.get("match_type") or "Inconnu"
        )

        # ======================================
        # ODDS
        # ======================================

        odds1 = safe_number(
            detected.get("odds_v1")
        )

        oddsx = safe_number(
            detected.get("odds_x")
        )

        odds2 = safe_number(
            detected.get("odds_v2")
        )

        # ======================================
        # PROBABILITIES
        # ======================================

        p1, px, p2 = calculate_probabilities(
            odds1,
            oddsx,
            odds2
        )

        complete = (
            odds1 is not None
            and odds2 is not None
        )

        market_type = (
            "1X2" if oddsx is not None else "2WAY"
        )

        # ======================================
        # CONFIDENCE
        # ======================================

        confidence = detected.get("confidence")

        try:

            confidence = float(confidence)

            confidence = max(
                0.0,
                min(1.0, confidence)
            )

        except (TypeError, ValueError):

            confidence = None

        # ======================================
        # FINAL RESULT
        # ======================================

        result = {

            "success": True,

            "is_valid_match": True,

            "sport": sport,

            "match_type": match_type,

            "market_type": market_type,

            "team_v1": team1.strip(),

            "team_v2": team2.strip(),

            "tournament": detected.get("tournament"),

            "odds_v1": odds1,

            "odds_x": oddsx,

            "odds_v2": odds2,

            "probability_v1": p1,

            "probability_x": px,

            "probability_v2": p2,

            "analysis": str(
                detected.get("analysis") or ""
            ),

            "confidence": confidence,

            "complete": complete,

            "warning": (
                "Probabilités calculées à partir "
                "des cotes visibles. Aucun résultat garanti."
            ),

            "server": "Analyzer Virtuel Par IA",

            "model": MODEL_NAME
        }

        logger.info(
            "Analyse terminée : %s VS %s",
            team1,
            team2
        )

        return result

    except Exception as error:

        logger.exception(
            "Erreur pendant analyse Gemini"
        )

        error_code = get_error_code(error)

        if error_code == 429:

            raise HTTPException(
                status_code=429,
                detail="Limite Gemini atteinte. Réessayez plus tard."
            )

        if error_code == 503:

            raise HTTPException(
                status_code=503,
                detail="Gemini temporairement indisponible après une nouvelle tentative."
            )

        if error_code == 504:

            raise HTTPException(
                status_code=504,
                detail="Gemini a dépassé le temps d'attente après une nouvelle tentative."
            )

        if isinstance(error, (json.JSONDecodeError, ValueError)):

            raise HTTPException(
                status_code=502,
                detail="Réponse Gemini invalide ou vide."
            )

        raise HTTPException(
            status_code=500,
            detail=(
                f"Erreur serveur : "
                f"{type(error).__name__}: "
                f"{str(error)[:300]}"
            )
        )
