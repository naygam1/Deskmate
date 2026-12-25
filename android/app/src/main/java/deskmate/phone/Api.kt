package deskmate.phone

import org.json.JSONArray
import org.json.JSONObject
import java.io.BufferedReader
import java.io.IOException
import java.net.HttpURLConnection
import java.net.URL

/** What was typed, as an address: the PC shows it without the "http://", and 8765 is what it uses unless it says otherwise. */
fun address(typed: String): String {
    val text = typed.trim().trimEnd('/')
    if (text.isEmpty()) return ""
    val full = if ("://" in text) text else "http://$text"
    return if (Regex(""":\d+$""").containsMatchIn(full) || full.startsWith("https")) full else "$full:8765"
}

/** Talks to Deskmate on the PC, over the same calls as its own window. */
class Api(var base: String, var session: String = "", var away: String = "") {
    class Failure(val code: Int, message: String) : Exception(message)

    /** Which address answered last: "home" or "away" (e.g. through Tailscale). */
    @Volatile var via = "home"
    @Volatile private var current = ""

    /** Nobody was there to hear it. */
    private class Unheard(why: IOException) : java.net.ConnectException(why.message)

    private fun open(method: String, path: String, body: ByteArray?, timeout: Int, type: String = "application/json"): HttpURLConnection {
        var at = current.takeIf { it.isNotEmpty() && (it == base || it == away) } ?: base
        return try {
            connect(at, method, path, body, timeout, type)
        } catch (e: IOException) {
            val other = if (at == base) away else base
            // asking twice does no harm, doing something twice does: then the other address is only tried if this one never heard of it
            if (other.isBlank() || method != "GET" && e !is Unheard) throw e
            at = other
            connect(at, method, path, body, timeout, type)
        }.also { current = at; via = if (at == base) "home" else "away" }
    }

    private fun connect(address: String, method: String, path: String, body: ByteArray?, timeout: Int, type: String): HttpURLConnection {
        val c = try {
            (URL(address.trimEnd('/') + path).openConnection() as HttpURLConnection).apply {
                requestMethod = method
                connectTimeout = 4000
                readTimeout = timeout
                setRequestProperty("Content-Type", type)
                if (session.isNotEmpty()) setRequestProperty("Cookie", "deskmate_session=$session")
                doOutput = body != null
                connect()
            }
        } catch (e: IOException) { throw Unheard(e) }
        if (body != null) c.outputStream.use { it.write(body) }
        if (c.responseCode >= 400) {
            val detail = c.errorStream?.bufferedReader()?.readText().orEmpty()
            val text = runCatching { JSONObject(detail).optString("detail") }.getOrNull()
            throw Failure(c.responseCode, text?.ifEmpty { null } ?: "Your PC answered ${c.responseCode}")
        }
        return c
    }

    fun call(method: String, path: String, body: JSONObject? = null, timeout: Int = 40000): String =
        open(method, path, body?.toString()?.toByteArray(), timeout).let { c -> c.inputStream.use { it.bufferedReader().readText() } }

    fun bytes(path: String, timeout: Int = 20000): ByteArray =
        open("GET", path, null, timeout).let { c -> c.inputStream.use { it.readBytes() } }

    fun askPhoto(jpeg: ByteArray, question: String): String {
        val body = JSONObject().put("image", android.util.Base64.encodeToString(jpeg, android.util.Base64.NO_WRAP))
            .put("question", question)
        return JSONObject(call("POST", "/api/photos/ask", body, 180000)).getString("answer")
    }

    /** One sentence in the character's voice (a WAV), made on the PC. */
    fun speech(text: String): ByteArray =
        open("POST", "/api/voice/speak", JSONObject().put("text", text).toString().toByteArray(), 60000)
            .let { c -> c.inputStream.use { it.readBytes() } }

    /** Something wanted in Vietnamese, as the English command. */
    fun english(text: String): String = JSONObject(call("POST", "/api/english", JSONObject().put("message", text))).getString("text")

    fun obj(path: String) = JSONObject(call("GET", path))
    fun arr(path: String) = JSONArray(call("GET", path))

    /** Returns the session cookie to keep. */
    fun login(user: String, password: String): String =
        signedIn(open("POST", "/api/auth/login", JSONObject().put("username", user).put("password", password).toString().toByteArray(), 15000))

    /** The same with the code from the PC's pairing picture, which works once. */
    fun pair(code: String): String = signedIn(open("POST", "/api/auth/pair/$code", "{}".toByteArray(), 15000))

    private fun signedIn(c: HttpURLConnection): String {
        // The server first deletes any old cookie (empty, Max-Age=0), then sets the new one: keep the live one.
        session = c.headerFields.entries.filter { it.key.equals("Set-Cookie", true) }
            .flatMap { it.value }.flatMap { java.net.HttpCookie.parse(it) }
            .lastOrNull { it.name == "deskmate_session" && !it.hasExpired() && it.value.trim('"').isNotEmpty() }?.value.orEmpty()
        if (session.isEmpty()) throw Failure(502, "Your PC let you in, but didn’t keep you signed in. Try again.")
        return session
    }

    /** $me's reply, piece by piece, from the same stream the PC uses. */
    fun chat(message: String, onChunk: (String) -> Unit) {
        val c = open("POST", "/api/chat/stream", JSONObject().put("message", message).toString().toByteArray(), 180000)
        var event = ""
        BufferedReader(c.inputStream.reader()).useLines { lines ->
            for (line in lines) {
                when {
                    line.startsWith("event:") -> event = line.removePrefix("event:").trim()
                    line.startsWith("data:") -> {
                        val data = JSONObject(line.removePrefix("data:"))
                        if (event == "error") throw Failure(502, data.optString("detail", "There was no answer"))
                        if (event == "chunk") onChunk(data.optString("text"))
                    }
                }
            }
        }
    }

    /** A tap, drag step, scroll, key or text for the PC (see /api/pc/input). */
    fun input(event: JSONObject) { call("POST", "/api/pc/input", event, timeout = 12000) }

    fun pc(text: String, timeout: Int = 40000): JSONObject =
        JSONObject(call("POST", "/api/pc/command", JSONObject().put("text", text), timeout))

}
