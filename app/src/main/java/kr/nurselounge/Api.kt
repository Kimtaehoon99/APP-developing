package kr.nurselounge

import android.os.Handler
import android.os.Looper
import org.json.JSONObject
import java.net.HttpURLConnection
import java.net.URL
import java.util.concurrent.Executors

object Api {
    val baseUrl = BuildConfig.API_URL
    var token = ""
    private val executor = Executors.newSingleThreadExecutor()
    private val main = Handler(Looper.getMainLooper())

    fun call(path: String, method: String = "GET", data: JSONObject? = null, done: (Result<JSONObject>) -> Unit) {
        val endpoint = baseUrl
        val session = token
        executor.execute {
            val result = runCatching {
                val connection = URL(endpoint.trimEnd('/') + path).openConnection() as HttpURLConnection
                try {
                    connection.requestMethod = method
                    connection.connectTimeout = 12_000
                    connection.readTimeout = 20_000
                    if (session.isNotEmpty()) connection.setRequestProperty("Authorization", "Bearer $session")
                    if (data != null) {
                        connection.doOutput = true
                        connection.setRequestProperty("Content-Type", "application/json; charset=utf-8")
                        connection.outputStream.use { it.write(data.toString().toByteArray(Charsets.UTF_8)) }
                    }
                    val code = connection.responseCode
                    val stream = if (code in 200..299) connection.inputStream else connection.errorStream
                    val body = stream?.bufferedReader(Charsets.UTF_8)?.use { it.readText() } ?: "{}"
                    val json = JSONObject(body)
                    if (code !in 200..299) throw IllegalStateException(json.optString("error", "서버 오류 ($code)"))
                    json
                } finally { connection.disconnect() }
            }
            main.post { done(result) }
        }
    }
}
