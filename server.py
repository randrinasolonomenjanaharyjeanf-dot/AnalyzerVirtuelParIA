
import os
import json
import logging
import re
from typing import Optional

from fastapi import FastAPI, UploadFile, File, HTTPException
from google import genai
from google.genai import types

# --------------------------------------------------
# CONFIGURATION
# --------------------------------------------------

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("analyzer")

app = FastAPI(
    title="Analyzer Virtuel Par IA",
    version="2.0.0"
)

MODEL_NAME = "gemini-3.8-flash"
MAX_IMAGE_SIZE = 10 * 1024 * 1024

api_key = os.getenv("GEMINI_API_KEY")
client = genai.Client(api_key=api_key) if api_key else None

ALLOWED_TYPES = {
    "image/jpeg",
    "image/png",
    "image/webp"
}


# --------------------------------------------------
# HOME
# --------------------------------------------------

@app.get("/")
def home():
    return {
        "status": "online",
        "server": "Analyzer Virtuel Par IA",
        "version": "2.0.0",
        "model": MODEL_NAME
    }


@app.get("/health")
def health():
    return {
        "status": "healthy",
        "gemini_configured": client is not None
    }


# --------------------------------------------------
# HELPERS
# --------------------------------------------------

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
    if value is None:
        return None

    if isinstance(value, bool):
        return None

    try:
        number = float(str(value).replace(",", "."))

        if number <= 1 or number > 10000:
            return None

        return number

    except (ValueError, TypeError):
        return None


def calculate_probabilities(v1, draw, v2):
    """
    Calcule les probabilités implicites normalisées
    à partir des cotes décimales.
    """

    odds = [v1, draw, v2]

    if v1 is None or v2 is None:
        return None, None, None

    if draw is None:
        inverse1 = 1 / v1
        inverse2 = 1 / v2

        total = inverse1 + inverse2

        if total <= 0:
            return None, None, None

        return (
            round((inverse1 / total) * 100, 2),
            None,
            round((inverse2 / total) * 100, 2)
        )

    inverses = [1 / value for value in odds]

    total = sum(inverses)

    if total <= 0:
        return None, None, None

    return (
        round((inverses[0] / total) * 100, 2),
        round((inverses[1] / total) * 100, 2),
        round((inverses[2] / total) * 100, 2)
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


# --------------------------------------------------
# IMAGE ANALYSIS
# --------------------------------------------------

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
            detail="Format non supporté. Utilisez JPG, PNG ou WEBP."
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
            detail="Image trop volumineuse. Maximum 10 MB."
        )

    prompt = """
Tu es un système professionnel de lecture et d'analyse
de captures d'écran de plateformes sportives.

MISSION :

Examine attentivement l'image et identifie le contenu réel.

1. IDENTIFICATION DU SPORT

Détermine si l'image montre :

- Football réel
- Football virtuel
- Basketball
- Hockey sur glace
- Autre sport
- Aucun match identifiable

2. IDENTIFICATION DU MATCH

Extrais exactement :
- Le nom de l'équipe V1
- Le nom de l'équipe V2
- Le nom du tournoi
- Le sport détecté
- Le type de match : réel, virtuel ou inconnu

3. LECTURE DES COTES

Lis uniquement les cotes réellement visibles.

Pour un marché 1X2 :
- V1 = première équipe gagne
- X = match nul
- V2 = deuxième équipe gagne

Pour un marché à deux résultats :
- V1 = première équipe gagne
- V2 = deuxième équipe gagne
- X = null

Ne confonds jamais les scores, les minutes,
les numéros de joueurs et les cotes.

Ne transforme jamais une cote illisible en une valeur inventée.

4. VALIDATION

Un match est confirmé uniquement si l'image montre
clairement un événement sportif et permet d'identifier
les deux équipes.

Si le match n'est pas identifiable :
is_valid_match = false.

Si une cote est absente :
utilise null.

5. ANALYSE

Décris seulement les informations visibles.
Ne prétends jamais connaître le résultat futur.
Ne fabrique aucune statistique, blessure ou forme d'équipe.

La probabilité sera calculée séparément par le serveur
à partir des cotes détectées.

Réponds uniquement avec un JSON valide :

{
  "is_valid_match": true,
  "sport": "Football",
  "match_type": "Réel",
  "market_type": "1X2",
  "team_v1": "Nom équipe 1",
  "team_v2": "Nom équipe 2",
  "tournament": "Nom tournoi",
  "odds_v1": 1.50,
  "odds_x": 3.50,
  "odds_v2": 5.00,
  "analysis": "Description des informations visibles",
  "confidence": 0.90
}

Les valeurs inconnues doivent être null.
confidence doit être un nombre entre 0 et 1.
Ne renvoie aucun texte en dehors du JSON.
"""

    try:
        logger.info("Analyse image avec %s", MODEL_NAME)

        response = client.models.generate_content(
            model=MODEL_NAME,
            contents=[
                prompt,
                types.Part.from_bytes(
                    data=data,
                    mime_type=image.content_type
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

        detected = clean_json(response.text)

        # ------------------------------------------
        # VALIDATION DES DONNÉES
        # ------------------------------------------

        confirmed = detected.get("is_valid_match") is True

        team1 = detected.get("team_v1")
        team2 = detected.get("team_v2")

        if not confirmed or not team1 or not team2:
            return invalid_result(
                "Cette image ne permet pas de confirmer "
                "un match et ses deux équipes."
            )

        sport = detected.get("sport") or "Non détecté"
        match_type = detected.get("match_type") or "Inconnu"

        odds1 = safe_number(detected.get("odds_v1"))
        oddsx = safe_number(detected.get("odds_x"))
        odds2 = safe_number(detected.get("odds_v2"))

        # ------------------------------------------
        # CALCUL DES PROBABILITÉS
        # ------------------------------------------

        p1, px, p2 = calculate_probabilities(
            odds1,
            oddsx,
            odds2
        )

        market_type = (
            "1X2" if oddsx is not None
            else "2WAY"
        )

        complete = (
            odds1 is not None
            and odds2 is not None
        )

        analysis = detected.get(
            "analysis",
            "Informations visibles extraites de l'image."
        )

        confidence = detected.get("confidence")

        try:
            confidence = float(confidence)
            confidence = max(0.0, min(1.0, confidence))
        except (TypeError, ValueError):
            confidence = None

        # ------------------------------------------
        # FINAL RESULT
        # ------------------------------------------

        result = {
            "success": True,
            "is_valid_match": True,

            "sport": sport,
            "match_type": match_type,
            "market_type": market_type,

            "team_v1": str(team1),
            "team_v2": str(team2),

            "tournament": detected.get("tournament"),

            "odds_v1": odds1,
            "odds_x": oddsx,
            "odds_v2": odds2,

            "probability_v1": p1,
            "probability_x": px,
            "probability_v2": p2,

            "analysis": str(analysis),
            "confidence": confidence,
            "complete": complete,

            "warning": (
                "Les probabilités sont calculées à partir "
                "des cotes visibles. Elles ne garantissent "
                "jamais le résultat du match."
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

    except json.JSONDecodeError:
        logger.exception("Réponse JSON invalide")

        raise HTTPException(
            status_code=502,
            detail="Réponse IA invalide. Réessayez avec une image claire."
        )

    except Exception as error:
        logger.exception("Erreur Gemini")

        error_message = str(error)

        if "503" in error_message or "UNAVAILABLE" in error_message:
            raise HTTPException(
                status_code=503,
                detail="Gemini est temporairement indisponible. Réessayez plus tard."
            )

        if "429" in error_message or "RESOURCE_EXHAUSTED" in error_message:
            raise HTTPException(
                status_code=429,
                detail="Limite d'utilisation Gemini atteinte. Réessayez plus tard."
            )

        raise HTTPException(
            status_code=500,
            detail=f"Erreur serveur : {type(error).__name__}: {error_message[:300]}"
        )
