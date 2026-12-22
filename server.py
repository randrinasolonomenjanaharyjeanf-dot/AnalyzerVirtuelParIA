
import os
import json
import logging
import re
import math
import asyncio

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

MODEL_NAME = "gemini-3.5-flash-lite"

api_key = os.environ.get("GEMINI_API_KEY")

if not api_key:
    logger.error("GEMINI_API_KEY is missing")

client = genai.Client(api_key=api_key) if api_key else None


# --------------------------------------------------
# RESPONSE HELPERS
# --------------------------------------------------

def clean_json(output):
    output = output.strip()

    output = re.sub(
        r"^```(?:json)?\s*",
        "",
        output,
        flags=re.IGNORECASE
    )

    output = re.sub(r"\s*```$", "", output)

    return json.loads(output)


def valid_number(value):
    if value is None:
        return None

    try:
        number = float(str(value).replace(",", "."))

        if not math.isfinite(number) or number <= 0:
            return None

        return number

    except (ValueError, TypeError):
        return None


def calculate_probabilities(odds1, oddsx, odds2):
    odds1 = valid_number(odds1)
    oddsx = valid_number(oddsx)
    odds2 = valid_number(odds2)

    if not all([odds1, oddsx, odds2]):
        return None, None, None

    inv1 = 1 / odds1
    invx = 1 / oddsx
    inv2 = 1 / odds2

    total = inv1 + invx + inv2

    if total <= 0:
        return None, None, None

    return (
        round((inv1 / total) * 100, 2),
        round((invx / total) * 100, 2),
        round((inv2 / total) * 100, 2)
    )


# --------------------------------------------------
# HOME
# --------------------------------------------------

@app.get("/")
def home():
    return {
        "status": "online",
        "server": "Analyzer Virtuel Par IA",
        "model": MODEL_NAME
    }


@app.get("/health")
def health():
    return {
        "status": "healthy",
        "gemini_configured": client is not None
    }


# --------------------------------------------------
# IMAGE ANALYSIS
# --------------------------------------------------

@app.post("/analyze")
async def analyze(image: UploadFile = File(...)):

    if client is None:
        raise HTTPException(
            status_code=500,
            detail="GEMINI_API_KEY manquant sur Render"
        )

    allowed = [
        "image/png",
        "image/jpeg",
        "image/webp"
    ]

    if image.content_type not in allowed:
        raise HTTPException(
            status_code=400,
            detail="Format image non supporté"
        )

    data = await image.read()

    if not data:
        raise HTTPException(
            status_code=400,
            detail="Image vide"
        )

    if len(data) > 10 * 1024 * 1024:
        raise HTTPException(
            status_code=413,
            detail="Image trop volumineuse (maximum 10 MB)"
        )

    prompt = """
Tu es un assistant spécialisé dans la lecture
des captures d'écran de matchs sportifs et de
football virtuel.

Examine attentivement l'image fournie.

OBJECTIFS :

1. Identifier le nom de l'équipe V1.
2. Identifier le nom de l'équipe V2.
3. Identifier le tournoi si visible.
4. Lire les cotes V1, X et V2.

RÈGLES IMPORTANTES :

- Lis uniquement les informations réellement visibles.
- Ne devine jamais un nom ou une cote.
- Si une cote est illisible, retourne null.
- Ne confonds pas les scores avec les cotes.
- Ne confonds pas les noms des équipes.
- N'invente aucune probabilité.
- Ne prétends jamais connaître le résultat futur.
- Si l'image concerne un autre sport, indique-le
  dans le champ analysis.
- confidence doit être une estimation de la qualité
  de lecture entre 0 et 1.
- complete doit être true uniquement si les noms
  et les trois cotes sont lisibles.

Réponds uniquement avec un JSON valide ayant
exactement ces champs :

{
  "team_v1": "nom ou null",
  "team_v2": "nom ou null",
  "tournament": "nom ou null",
  "odds_v1": 1.50,
  "odds_x": 3.20,
  "odds_v2": 4.50,
  "analysis": "description factuelle",
  "confidence": 0.90,
  "complete": true
}

Les valeurs des cotes doivent être des nombres
ou null. Les champs inconnus doivent être null.
"""

    try:
        logger.info("Début de l'analyse avec Gemini")

        response = await asyncio.to_thread(
            client.models.generate_content,
            model=MODEL_NAME,
            contents=[
                prompt,
                types.Part.from_bytes(
                    data=data,
                    mime_type=image.content_type
                )
            ],
            config=types.GenerateContentConfig(
                response_mime_type="application/json"
            )
        )

        output = response.text

        if not output:
            raise ValueError("Réponse vide de Gemini")

        result = clean_json(output)

        # Vérification des données extraites
        odds1 = valid_number(result.get("odds_v1"))
        oddsx = valid_number(result.get("odds_x"))
        odds2 = valid_number(result.get("odds_v2"))

        # Calcul effectué par le serveur
        p1, px, p2 = calculate_probabilities(
            odds1,
            oddsx,
            odds2
        )

        complete = bool(
            result.get("team_v1")
            and result.get("team_v2")
            and odds1 is not None
            and oddsx is not None
            and odds2 is not None
        )

        confidence = result.get("confidence")

        try:
            confidence = float(confidence)
            if not 0 <= confidence <= 1:
                confidence = None
        except (TypeError, ValueError):
            confidence = None

        final_result = {
            "team_v1": result.get("team_v1"),
            "team_v2": result.get("team_v2"),
            "tournament": result.get("tournament"),
            "odds_v1": odds1,
            "odds_x": oddsx,
            "odds_v2": odds2,
            "probability_v1": p1,
            "probability_x": px,
            "probability_v2": p2,
            "analysis": result.get(
                "analysis",
                "Analyse descriptive indisponible."
            ),
            "confidence": confidence,
            "complete": complete
        }

        logger.info("Analyse terminée avec succès")

        return {
            "success": True,
            "server": "Analyzer Virtuel Par IA",
            "model": MODEL_NAME,
            "result": final_result
        }

    except HTTPException:
        raise

    except Exception as error:
        logger.exception("ERREUR GEMINI")

        raise HTTPException(
            status_code=500,
            detail=(
                f"{type(error).__name__}: "
                f"{str(error)[:400]}"
            )
        )
