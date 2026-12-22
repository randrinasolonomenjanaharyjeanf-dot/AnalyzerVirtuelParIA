
package com.analyzer.virtuelparia

import android.app.Activity
import android.os.Bundle
import android.content.Intent
import android.net.Uri
import android.graphics.Color
import android.view.Gravity
import android.widget.*
import android.graphics.Typeface
import org.json.JSONObject
import java.util.Locale

class MainActivity : Activity() {

    private var selectedUri: Uri? = null

    private lateinit var status: TextView
    private lateinit var result: TextView
    private lateinit var imageInfo: TextView
    private lateinit var analyzeButton: Button

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)

        val root = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(24, 28, 24, 28)
            setBackgroundColor(Color.rgb(12, 20, 35))
        }

        val scroll = ScrollView(this)
        scroll.addView(root)

        val title = TextView(this).apply {
            text = "🧠 ANALYZER VIRTUEL PAR IA"
            textSize = 24f
            gravity = Gravity.CENTER
            setTextColor(Color.WHITE)
            setTypeface(null, Typeface.BOLD)
            setPadding(0, 15, 0, 8)
        }

        val subtitle = TextView(this).apply {
            text = "VIRTUAL FOOTBALL ANALYSIS"
            textSize = 13f
            gravity = Gravity.CENTER
            setTextColor(Color.CYAN)
        }

        status = TextView(this).apply {
            text = "● IA SERVER : CONNECTÉ"
            textSize = 16f
            gravity = Gravity.CENTER
            setTextColor(Color.GREEN)
            setPadding(0, 25, 0, 20)
        }

        val captureButton = Button(this).apply {
            text = "📷 IMPORTER UNE CAPTURE D'ÉCRAN"
        }

        imageInfo = TextView(this).apply {
            text = "Aucune capture sélectionnée"
            setTextColor(Color.LTGRAY)
            gravity = Gravity.CENTER
            setPadding(0, 12, 0, 12)
        }

        analyzeButton = Button(this).apply {
            text = "🔍 ANALYSER AVEC IA"
        }

        val resultTitle = TextView(this).apply {
            text = "RÉSULTAT D'ANALYSE IA"
            textSize = 21f
            gravity = Gravity.CENTER
            setTextColor(Color.WHITE)
            setTypeface(null, Typeface.BOLD)
            setPadding(0, 30, 0, 15)
        }

        result = TextView(this).apply {
            text = """
                ⚽ EN ATTENTE D'ANALYSE

                V1 : --
                X  : --
                V2 : --

                Importez une capture pour commencer.
            """.trimIndent()

            textSize = 18f
            gravity = Gravity.CENTER
            setTextColor(Color.WHITE)
            setPadding(15, 20, 15, 20)
        }

        val notice = TextView(this).apply {
            text = """
                ⚠️ IMPORTANT

                Les probabilités sont calculées à partir
                des cotes détectées.

                Elles ne prédisent pas avec certitude
                le résultat d'un match virtuel.

                Aucun résultat n'est garanti.
            """.trimIndent()

            textSize = 12f
            gravity = Gravity.CENTER
            setTextColor(Color.LTGRAY)
            setPadding(10, 25, 10, 20)
        }

        root.addView(title)
        root.addView(subtitle)
        root.addView(status)
        root.addView(captureButton)
        root.addView(imageInfo)
        root.addView(analyzeButton)
        root.addView(resultTitle)
        root.addView(result)
        root.addView(notice)

        setContentView(scroll)

        captureButton.setOnClickListener {
            val intent = Intent(Intent.ACTION_GET_CONTENT).apply {
                type = "image/*"
            }
            startActivityForResult(intent, 100)
        }

        analyzeButton.setOnClickListener {
            analyzeScreenshot()
        }
    }

    override fun onActivityResult(
        requestCode: Int,
        resultCode: Int,
        data: Intent?
    ) {
        super.onActivityResult(requestCode, resultCode, data)

        if (requestCode == 100 && resultCode == RESULT_OK) {
            selectedUri = data?.data

            if (selectedUri != null) {
                imageInfo.text = "✓ CAPTURE D'ÉCRAN IMPORTÉE"
                status.text = "● IMAGE PRÊTE POUR L'IA"
                status.setTextColor(Color.CYAN)
            } else {
                imageInfo.text = "Impossible de sélectionner l'image."
            }
        }
    }

    private fun analyzeScreenshot() {

        val uri = selectedUri

        if (uri == null) {
            Toast.makeText(
                this,
                "Veuillez importer une capture d'écran.",
                Toast.LENGTH_SHORT
            ).show()
            return
        }

        status.text = "● CONNEXION AU SERVEUR IA..."
        status.setTextColor(Color.CYAN)

        result.text = "Envoi de la capture et analyse en cours..."

        analyzeButton.isEnabled = false

        ServerApi.analyzeImage(
            context = this,
            imageUri = uri,

            onSuccess = { jsonResult ->

                try {
                    val data = JSONObject(jsonResult)

                    val team1 = getValue(data, "team_v1")
                    val team2 = getValue(data, "team_v2")
                    val tournament = getValue(data, "tournament")

                    val odds1 = getValue(data, "odds_v1")
                    val oddsX = getValue(data, "odds_x")
                    val odds2 = getValue(data, "odds_v2")

                    val probabilityText = calculateProbabilities(
                        data.opt("odds_v1"),
                        data.opt("odds_x"),
                        data.opt("odds_v2")
                    )

                    val analysis = getValue(data, "analysis")

                    val confidence = getValue(
                        data,
                        "confidence"
                    )

                    val complete = data.optBoolean(
                        "complete",
                        false
                    )

                    result.text = """
                        ⚽ MATCH ANALYSÉ

                        $team1  VS  $team2

                        TOURNOI :
                        $tournament

                        ━━━━━━━━━━━━━━━

                        COTES DÉTECTÉES

                        V1 : $odds1
                        X  : $oddsX
                        V2 : $odds2

                        ━━━━━━━━━━━━━━━

                        PROBABILITÉS NORMALISÉES

                        $probabilityText

                        ━━━━━━━━━━━━━━━

                        ANALYSE IA :

                        $analysis

                        ━━━━━━━━━━━━━━━

                        QUALITÉ DE LECTURE IA :
                        $confidence

                        ANALYSE COMPLÈTE :
                        ${if (complete) "OUI" else "NON"}

                        ━━━━━━━━━━━━━━━

                        ⚠️ Ces probabilités sont calculées
                        à partir des cotes détectées.

                        Elles ne garantissent jamais
                        le résultat du match.
                    """.trimIndent()

                    status.text = "● ANALYSE IA TERMINÉE"
                    status.setTextColor(Color.GREEN)

                } catch (e: Exception) {

                    result.text =
                        "Erreur de lecture de la réponse IA : ${e.message}"

                    status.text = "● ERREUR DE LECTURE"
                    status.setTextColor(Color.RED)
                }

                analyzeButton.isEnabled = true
            },

            onError = { error ->

                result.text = """
                    IMPOSSIBLE D'ANALYSER

                    $error

                    Vérifiez votre connexion Internet
                    et réessayez.
                """.trimIndent()

                status.text = "● ERREUR SERVEUR"
                status.setTextColor(Color.RED)

                analyzeButton.isEnabled = true
            }
        )
    }

    private fun calculateProbabilities(
        value1: Any?,
        valueX: Any?,
        value2: Any?
    ): String {

        val odds1 = parseOdds(value1)
        val oddsX = parseOdds(valueX)
        val odds2 = parseOdds(value2)

        if (odds1 == null || oddsX == null || odds2 == null) {
            return """
                V1 : Indisponible
                X  : Indisponible
                V2 : Indisponible

                Une ou plusieurs cotes sont absentes
                ou invalides.
            """.trimIndent()
        }

        val raw1 = 1.0 / odds1
        val rawX = 1.0 / oddsX
        val raw2 = 1.0 / odds2

        val total = raw1 + rawX + raw2

        if (total <= 0.0 || !total.isFinite()) {
            return "Calcul impossible."
        }

        val probability1 = (raw1 / total) * 100.0
        val probabilityX = (rawX / total) * 100.0
        val probability2 = (raw2 / total) * 100.0

        return """
            V1 : ${formatPercent(probability1)} %
            X  : ${formatPercent(probabilityX)} %
            V2 : ${formatPercent(probability2)} %

        """.trimIndent()
    }

    private fun parseOdds(value: Any?): Double? {

        if (value == null || value == JSONObject.NULL) {
            return null
        }

        val number = value.toString()
            .trim()
            .replace(",", ".")
            .toDoubleOrNull()

        return if (number != null &&
            number.isFinite() &&
            number > 1.0
        ) {
            number
        } else {
            null
        }
    }

    private fun formatPercent(value: Double): String {
        return String.format(Locale.US, "%.2f", value)
    }

    private fun getValue(
        data: JSONObject,
        key: String
    ): String {

        val value = data.opt(key)

        return if (
            value == null ||
            value == JSONObject.NULL ||
            value.toString().isBlank()
        ) {
            "Non détecté"
        } else {
            value.toString()
        }
    }
}
