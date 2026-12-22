
import os
import json
import logging
import re

from fastapi import FastAPI, UploadFile, File, HTTPException
from google import genai
from google.genai import types

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("analyzer")

app = FastAPI(
    title="Analyzer Virtuel Par IA",
    version="2.0.0"
)

api_key = os.environ.get("GEMINI_API_KEY")

if not api_key:
    logger.error("GEMINI_API_KEY is missing")

client = genai.Client(api_key=api_key) if api_key else None


@app.get("/")
def home():
    return {
        "status": "online",
        "server": "Analyzer Virtuel Par IA",
        "version": "2.0.0"
    }


@app.get("/health")
def health():
    return {"status": "healthy"}


@app.post("/analyze")
async def analyze(image: UploadFile = File(...)):

    if client is None:
        raise HTTPException(
            status_code=500,
            detail="GEMINI_API_KEY manquant sur Render"
        )

    allowed = ["image/png", "image/jpeg", "image/webp"]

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
            detail="Image trop volumineuse"
        )

    prompt = """
Tu es un système spécialisé dans l'analyse
des captures d'écran de football virtuel.

ÉTAPE 1 : IDENTIFICATION DU SPORT

Examine attentivement l'image.

Détermine si elle montre clairement un match
de FOOTBALL VIRTUEL.

Attention :
- Le hockey sur glace n'est pas du football.
- Le basketball n'est pas du football.
- Le football réel n'est pas du football virtuel.
- Ne confonds jamais les noms des équipes.
- Ne déduis pas qu'un match est virtuel uniquement
  parce qu'il possède des cotes.

is_virtual_football doit être true uniquement
si l'image montre clairement du football virtuel.

Si le sport ou le type de match est incertain,
utilise false.

ÉTAPE 2 : EXTRACTION

Si c'est bien du football virtuel, extrais :

- team_v1 : équipe 1
- team_v2 : équipe 2
- tournament : compétition si visible
- odds_v1 : cote V1
- odds_x : cote match nul
- odds_v2 : cote V2

Ne devine jamais une information illisible.
Utilise null si une donnée est inconnue.

ÉTAPE 3 : ANALYSE

Fais une courte analyse descriptive des
informations réellement visibles.

Ne prétends jamais connaître le résultat futur.
Ne donne aucune garantie de gain.

Réponds uniquement avec un objet JSON valide.

Format obligatoire :

{
  "sport_type": "football virtuel, hockey, basketball, autre ou inconnu",
  "is_virtual_football": false,
  "team_v1": null,
  "team_v2": null,
  "tournament": null,
  "odds_v1": null,
  "odds_x": null,
  "odds_v2": null,
  "analysis": "Explication basée sur l'image",
  "confidence": null,
  "complete": false
}

Les cotes doivent être des nombres ou null.
confidence doit être un nombre entre 0 et 1 ou null.
complete doit être true ou false.
"""

    try:
        logger.info("Début de l'analyse Gemini")

        response = client.models.generate_content(
            model="gemini-2.5-flash",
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

        output = output.strip()
        output = re.sub(r"^```(?:json)?\s*", "", output)
        output = re.sub(r"\s*```$", "", output)

        result = json.loads(output)

        if not isinstance(result, dict):
            raise ValueError("Réponse JSON invalide")

        is_virtual = result.get("is_virtual_football")

        if not isinstance(is_virtual, bool):
            result["is_virtual_football"] = False

        if not result.get("sport_type"):
            result["sport_type"] = "inconnu"

        if not result["is_virtual_football"]:
            result["analysis"] = (
                "Cette image ne peut pas être confirmée "
                "comme un match de football virtuel. "
                "Aucune analyse de football virtuel "
                "ne doit être effectuée."
            )
            result["complete"] = False

        logger.info(
            "Analyse terminée. Football virtuel : %s",
            result["is_virtual_football"]
        )

        return {
            "success": True,
            "server": "Analyzer Virtuel Par IA",
            "result": result
        }

    except Exception as error:
        logger.exception("ERREUR GEMINI")

        raise HTTPException(
            status_code=500,
            detail=f"{type(error).__name__}: {str(error)[:500]}"
        )
