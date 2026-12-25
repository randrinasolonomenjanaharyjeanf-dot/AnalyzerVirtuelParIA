
package com.analyzer.virtuelparia

import android.content.Context
import android.net.Uri
import android.os.Handler
import android.os.Looper
import org.json.JSONObject
import java.net.HttpURLConnection
import java.net.URL
import java.util.UUID

object ServerApi {

    private const val SERVER_URL =
        "https://analyzervirtuelparia.onrender.com/analyze"

    private const val CONNECT_TIMEOUT = 60000
    private const val READ_TIMEOUT = 180000

    fun analyzeImage(
        context: Context,
        imageUri: Uri,
        onSuccess: (String) -> Unit,
        onError: (String) -> Unit
    ) {

        Thread {

            var connection: HttpURLConnection? = null

            try {

                val boundary = "Boundary-${UUID.randomUUID()}"

                connection = URL(SERVER_URL)
                    .openConnection() as HttpURLConnection

                connection.apply {
                    requestMethod = "POST"
                    connectTimeout = CONNECT_TIMEOUT
                    readTimeout = READ_TIMEOUT
                    doOutput = true
                    doInput = true
                    useCaches = false
                    setRequestProperty(
                        "Content-Type",
                        "multipart/form-data; boundary=$boundary"
                    )
                    setRequestProperty(
                        "Accept",
                        "application/json"
                    )
                }

                val mime = context.contentResolver
                    .getType(imageUri) ?: "image/jpeg"

                val inputStream = context.contentResolver
                    .openInputStream(imageUri)
                    ?: throw Exception("Impossible de lire l'image.")

                inputStream.use { input ->

                    connection.outputStream.use { output ->

                        val header = buildString {
                            append("--$boundary\r\n")
                            append(
                                "Content-Disposition: form-data; " +
                                "name=\"image\"; filename=\"capture\"\r\n"
                            )
                            append("Content-Type: $mime\r\n")
                            append("\r\n")
                        }

                        output.write(
                            header.toByteArray(Charsets.UTF_8)
                        )

                        input.copyTo(output)

                        output.write(
                            "\r\n--$boundary--\r\n"
                                .toByteArray(Charsets.UTF_8)
                        )

                        output.flush()
                    }
                }

                val responseCode = connection.responseCode

                val responseStream =
                    if (responseCode in 200..299) {
                        connection.inputStream
                    } else {
                        connection.errorStream
                    }

                val response = responseStream
                    ?.bufferedReader()
                    ?.use { it.readText() }
                    ?: throw Exception("Réponse serveur vide.")

                val json = JSONObject(response)

                if (responseCode !in 200..299) {

                    val detail = json.optString(
                        "detail",
                        "Erreur HTTP $responseCode"
                    )

                    throw Exception(detail)
                }

                if (!json.optBoolean("success", false)) {
                    throw Exception("Analyse non réussie.")
                }

                // Le serveur renvoie directement le résultat JSON.
                // Il n'existe pas d'objet "result" supplémentaire.

                Handler(Looper.getMainLooper()).post {
                    onSuccess(json.toString())
                }

            } catch (e: Exception) {

                val message = when (e) {
                    is java.net.SocketTimeoutException ->
                        "TIMEOUT : le serveur met trop de temps à répondre."

                    is java.net.UnknownHostException ->
                        "Connexion Internet ou serveur introuvable."

                    else ->
                        e.message ?: "Erreur de connexion."
                }

                Handler(Looper.getMainLooper()).post {
                    onError(message)
                }

            } finally {
                connection?.disconnect()
            }

        }.start()
    }
}
