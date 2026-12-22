response = None
last_error = None

for attempt in range(3):
    try:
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
        break

    except Exception as error:
        last_error = error

        if "503" not in str(error) and "UNAVAILABLE" not in str(error):
            raise

        if attempt < 2:
            logger.warning(
                "Gemini indisponible, nouvelle tentative %s",
                attempt + 1
            )
            await asyncio.sleep(3 * (2 ** attempt))

if response is None:
    raise last_error
