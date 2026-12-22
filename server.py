
import os
import json
import logging
import re
import math
import asyncio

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
    version="3.0.0"
)

MODEL_NAME = "gemini-3.5-flash-lite"

api_key = os.environ.get("GEMINI_API_KEY")

if not api_key:
    logger.error("GEMINI_API_KEY is missing")

client = genai.Client(api_key=api_key) if api_key else None


# ==========================================
# JSON AND NUMBER HELPERS
# ==========================================

def clean_json(output):

    output = output.strip()

    output = re.sub(
        r"^```(?:json)?\s*",
        "",
        output,
        flags=re.IGNORECASE
    )

    output = re.sub(
        r"\s*```$",
        "",
        output
    )

    return json.loads(output)


def valid_number(value):

    if value is None:
        return None

    try:
        number = float(
            str(value).replace(",", ".")
        )

        if not math.isfinite(number):
            return None

        if number <= 1:
            return None

        return number

    except (ValueError, TypeError):
        return None


def calculate_probabilities(odds1, oddsx, odds2):

    if not all([odds1, oddsx, odds2]):
        return None, None, None

    inv1 = 1 / odds1
    invx = 1 / oddsx
    inv2 = 1 / odds2

    total = inv1 + invx + inv2

    if total <= 0:
        return None, None, None

    p1 = round((inv1 / total) * 100, 2)
    px = round((invx / total) * 100, 2)
    p2 = round((inv2 / total) * 100, 2)

    return p1, px, p2


# ==========================================
# HOME
# ==========================================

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


# ==========================================
# GEMINI REQUEST WITH RETRIES
# ==========================================

async def request_gemini(prompt, image_data, mime_type):

    last_error = None

    for attempt in range(3):

        try:

            logger.info(
                "Gemini request: attempt %s/3",
                attempt + 1
            )

            response = await asyncio.to_thread(
                client.models.generate_content,
                model=MODEL_NAME,
                contents=[
                    prompt,
                    types.Part.from_bytes(
                        data=image_data,
                        mime_type=mime_type
                    )
                ],
                config=types.GenerateContentConfig(
                    response_mime_type="application/json"
                )
            )

            return response

        except Exception as error:

            last_error = error

            error_text = str(error).upper()

            temporary_error = (
                "503" in error_text
                or "UNAVAILABLE" in error_text
                or "429" in error_text
                or "RESOURCE_EXHAUSTED" in error_text
            )

            if not temporary_error:
                raise

            if attempt < 2:

                delay = 3 * (2 ** attempt)

                logger.warning(
                    "Gemini temporarily unavailable. "
                    "Retrying in %s seconds.",
                    delay
                )

                await asyncio.sleep(delay)

    if last_error is not None:
        raise last_error

    raise RuntimeError("Gemini request failed")


# ==========================================
# IMAGE ANALYSIS
# ==========================================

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
Tu es un assistant spécialisé dans l'analyse
des captures d'écran de matchs sportifs.

Examine attentivement l'image.

EXTRACTION :

- Identifie l'équipe V1.
- Identifie l'équipe V2.
- Identifie le tournoi si visible.
- Lis la cote V1.
- Lis la cote X.
- Lis la cote V2.

RÈGLES :

- Ne devine jamais une information.
- Ne crée jamais une cote manquante.
- Ne confonds pas le score et les cotes.
- Utilise null si une information est illisible.
- Ne prétends jamais connaître le résultat futur.
- Identifie le sport réellement visible.
- Décris uniquement les informations observables.

La confiance de lecture doit être un nombre entre
0 et 1.

complete doit être true uniquement si les deux
équipes et les trois cotes sont clairement lisibles.

Réponds uniquement avec un JSON valide :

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

Les cotes doivent être des nombres ou null.
Les informations inconnues doivent être null.
"""

    try:

        logger.info("Starting image analysis")

        response = await request_gemini(
            prompt,
            data,
            image.content_type
        )

        output = response.text

        if not output:

            raise ValueError(
                "Réponse vide de Gemini"
            )

        result = clean_json(output)

        # ==================================
        # VALIDATE ODDS
        # ==================================

        odds1 = valid_number(
            result.get("odds_v1")
        )

        oddsx = valid_number(
            result.get("odds_x")
        )

        odds2 = valid_number(
            result.get("odds_v2")
        )

        # ==================================
        # CALCULATE PROBABILITIES
        # ==================================

        p1, px, p2 = calculate_probabilities(
            odds1,
            oddsx,
            odds2
        )

        # ==================================
        # CONFIDENCE
        # ==================================

        confidence = result.get("confidence")

        try:

            confidence = float(confidence)

            if (
                not math.isfinite(confidence)
                or confidence < 0
                or confidence > 1
            ):
                confidence = None

        except (ValueError, TypeError):

            confidence = None

        # ==================================
        # COMPLETENESS
        # ==================================

        complete = bool(
            result.get("team_v1")
            and result.get("team_v2")
            and odds1 is not None
            and oddsx is not None
            and odds2 is not None
        )

        # ==================================
        # FINAL RESULT
        # ==================================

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

        logger.info("Analysis completed successfully")

        return {

            "success": True,

            "server": "Analyzer Virtuel Par IA",

            "model": MODEL_NAME,

            "result": final_result
        }

    except HTTPException:

        raise

    except Exception as error:

        logger.exception(
            "GEMINI ANALYSIS ERROR"
        )

        raise HTTPException(
            status_code=500,
            detail=(
                f"{type(error).__name__}: "
                f"{str(error)[:400]}"
            )
        )
