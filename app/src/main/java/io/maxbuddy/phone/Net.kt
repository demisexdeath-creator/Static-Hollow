package io.maxbuddy.phone

import org.json.JSONException
import org.json.JSONObject
import java.io.File
import java.io.IOException
import java.net.HttpURLConnection
import java.net.URL

/** Tiny HTTP helpers (no libraries). Call these off the main thread. */
object Net {
    class Response(val code: Int, val body: String)

    sealed class Hello {
        class Max(val name: String) : Hello()
        object NotMax : Hello()
        object Unreachable : Hello()
    }

    @Throws(IOException::class)
    fun get(url: String, token: String?, connectMs: Int, readMs: Int): Response {
        val c = URL(url).openConnection() as HttpURLConnection
        try {
            c.connectTimeout = connectMs
            c.readTimeout = readMs
            c.requestMethod = "GET"
            c.useCaches = false
            c.instanceFollowRedirects = false
            if (token != null) c.setRequestProperty("Authorization", "Bearer $token")
            return read(c)
        } finally {
            c.disconnect()
        }
    }

    @Throws(IOException::class)
    fun postFile(url: String, token: String?, contentType: String, file: File, connectMs: Int, readMs: Int): Response {
        val c = URL(url).openConnection() as HttpURLConnection
        try {
            c.connectTimeout = connectMs
            c.readTimeout = readMs
            c.requestMethod = "POST"
            c.doOutput = true
            c.useCaches = false
            c.instanceFollowRedirects = false
            c.setRequestProperty("Content-Type", contentType)
            if (token != null) c.setRequestProperty("Authorization", "Bearer $token")
            c.setFixedLengthStreamingMode(file.length())
            c.outputStream.use { out -> file.inputStream().use { it.copyTo(out) } }
            return read(c)
        } finally {
            c.disconnect()
        }
    }

    private fun read(c: HttpURLConnection): Response {
        val code = c.responseCode
        val stream = if (code in 200..299) c.inputStream else c.errorStream
        val body = stream?.use { it.readBytes().toString(Charsets.UTF_8) } ?: ""
        return Response(code, body)
    }

    /** Is Max's phone link answering at host:port? */
    fun hello(address: String, connectMs: Int, readMs: Int): Hello {
        return try {
            val r = get("http://$address/api/hello", null, connectMs, readMs)
            val j = JSONObject(r.body)
            if (r.code == 200 && j.optString("app") == "max-phone-link") {
                Hello.Max(j.optString("name", "Max").ifBlank { "Max" })
            } else {
                Hello.NotMax
            }
        } catch (e: JSONException) {
            Hello.NotMax
        } catch (e: IOException) {
            Hello.Unreachable
        } catch (e: RuntimeException) {
            Hello.Unreachable
        }
    }
}
