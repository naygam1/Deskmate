package deskmate.phone

import org.json.JSONArray
import org.json.JSONObject
import java.net.InetAddress
import java.net.ServerSocket
import java.net.Socket
import java.net.URI
import java.time.LocalDate
import java.util.concurrent.CopyOnWriteArrayList
import kotlin.concurrent.thread

/** A pretend PC with made-up data. It remembers what the app changes, and [asked] lists every call. */
class FakePc(private val wait: Long = 60) {
    val asked = CopyOnWriteArrayList<String>()
    @Volatile var down = false
    @Volatile var think = 0L  // how long it takes before the first word
    private val now = System.currentTimeMillis() / 1000.0
    private var next = 100
    private fun obj(vararg pairs: Pair<String, Any?>) = JSONObject().apply { pairs.forEach { (k, v) -> put(k, v ?: JSONObject.NULL) } }
    private fun reminder(id: Int, title: String, hours: Double) = obj("id" to id, "title" to title, "next_due" to now + hours * 3600, "interval_seconds" to null, "status" to "pending")
    val reminders = mutableListOf(reminder(1, "Stretch", 0.4), reminder(2, "Call mom", 1.5), reminder(3, "Take the laundry out", 2.6), reminder(4, "Pay the electricity bill", 25.0))
    val memories = mutableListOf(obj("id" to 1, "content" to "Likes iced coffee, not too sweet", "category" to "preference"),
        obj("id" to 2, "content" to "Has a maths exam on Friday", "category" to "fact"), obj("id" to 3, "content" to "Goes to the gym after class", "category" to "fact"))
    private val today = LocalDate.now()
    private fun plan(id: Int, title: String, first: LocalDate, start: String, end: String, repeat: String, color: String, days: List<Int> = emptyList(), allDay: Boolean = false, google: Boolean = false) =
        obj("id" to id, "title" to title, "first" to first.toString(), "start" to start, "end" to end, "repeat" to repeat, "place" to "Activity",
            "weekdays" to JSONArray(days), "all_day" to allDay, "color" to color).apply { if (google) put("source", "google") }
    val plans = mutableListOf(plan(1, "Class", today.minusDays(30), "08:00", "11:30", "Weekly", "Class", listOf(0, 2, 4)), plan(2, "Guitar", today.minusDays(30), "16:00", "17:00", "Weekly", "Other", listOf(1, 3)),
        plan(3, "Gym", today.minusDays(30), "18:00", "19:00", "Daily", "Gym"), plan(4, "Dentist", today, "17:05", "18:25", "Once", "Personal"),
        plan(5, "Mom's birthday", today, "00:00", "23:59", "Once", "Other", allDay = true), plan(6, "Study group", today.plusDays(1), "10:30", "12:00", "Once", "Work"),
        plan(0, "Dinner with Ren", today.plusDays(2), "19:30", "21:00", "Once", "Personal", google = true))
    val chat = mutableListOf("user" to "hey, what's on today?", "assistant" to "Class at eight, then the gym at six. And you wanted to call your mom.",
        "user" to "can you remind me at 5?", "assistant" to "Sure, at five.")
    val notifications = java.util.concurrent.CopyOnWriteArrayList<JSONObject>()
    var pcOnline = true
    @Volatile var voice: ByteArray? = null
    /** Another character was picked on the PC whenever this changes. */
    @Volatile var character = "bolt"
    @Volatile var language = "en"

    /** One request, read from the wire; `send` answers it. */
    private class Asked(private val line: Socket) {
        private val input = line.getInputStream().buffered()
        private fun readLine(): String { val out = StringBuilder(); while (true) { val c = input.read(); if (c < 0 || c == 10) break; if (c != 13) out.append(c.toChar()) }; return out.toString() }
        private val first = readLine().split(" ")
        val method = first[0]
        val uri = URI(first.getOrElse(1) { "/" })
        private val heads = generateSequence { readLine().ifEmpty { null } }.associate { it.substringBefore(":").lowercase() to it.substringAfter(":").trim() }
        val body: ByteArray = ByteArray(heads["content-length"]?.toInt() ?: 0).also { var n = 0; while (n < it.size) n += input.read(it, n, it.size - n) }
        val out = line.getOutputStream()
        fun start(code: Int, type: String, size: Int?, extra: String = "") =
            out.write("HTTP/1.1 $code OK\r\nContent-Type: $type\r\n${if (size == null) "" else "Content-Length: $size\r\n"}${extra}Connection: close\r\n\r\n".toByteArray())
        fun close() = line.close()
    }

    private val server = ServerSocket(0, 50, InetAddress.getByName("127.0.0.1"))
    val url = "http://127.0.0.1:${server.localPort}"
    fun close() = server.close()

    init {
        thread(isDaemon = true) {
            while (!server.isClosed) {
                val line = runCatching { server.accept() }.getOrNull() ?: break
                thread(isDaemon = true) { line.use { runCatching { answer(Asked(it)) } } }
            }
        }
    }

    private fun send(x: Asked, code: Int, body: ByteArray, type: String = "application/json", extra: String = "") { x.start(code, type, body.size, extra); x.out.write(body); x.out.flush() }

    private fun answer(x: Asked) {
        val path = x.uri.path; val query = x.uri.query.orEmpty(); val method = x.method; val bytes = x.body
        if (path != "/api/notifications") asked += "$method $path" + (if (query.isEmpty()) "" else "?$query") + (if (bytes.isEmpty() || bytes[0] != '{'.code.toByte()) "" else " " + String(bytes))
        if (down) { x.close(); return }
        Thread.sleep(wait)
        val body = runCatching { JSONObject(String(bytes)) }.getOrDefault(JSONObject())
        val id = path.substringAfterLast('/').toIntOrNull()
        fun ok(value: Any) = send(x, 200, value.toString().toByteArray())
        synchronized(this) {
            when {
                path == "/api/auth/login" -> if (body.optString("password") == "right") send(x, 200, obj("ok" to true).toString().toByteArray(), extra = "Set-Cookie: deskmate_session=\"\"; expires=Mon, 21 Dec 2026 21:20:36 GMT; Max-Age=0; Path=/; SameSite=lax\r\nSet-Cookie: deskmate_session=made-up; HttpOnly; Max-Age=604800; Path=/api; SameSite=strict\r\n") else send(x, 401, obj("detail" to "wrong").toString().toByteArray())
                path == "/api/auth/pair/k7m2q9x4wd" -> send(x, 200, obj("ok" to true).toString().toByteArray(), extra = "Set-Cookie: deskmate_session=paired; Max-Age=2592000; Path=/; HttpOnly\r\n")
                path.startsWith("/api/auth/pair/") -> send(x, 401, obj("detail" to "That code is used up. Scan the new one.").toString().toByteArray())
                path == "/api/status" -> ok(obj("status" to "ok", "llm_available" to true, "uptime_s" to 5000))
                path == "/api/companion" -> ok(obj("key" to character, "name" to character.replaceFirstChar { it.uppercase() }, "stamp" to 7, "language" to language))
                path == "/api/english" -> ok(obj("text" to if ("trứng" in body.getString("message")) "set a timer for 90 minutes called luộc trứng" else "set an alarm for 6:30am"))
                path.startsWith("/api/companion/") -> send(x, 200, java.io.File("../../characters/$character/" + mapOf("face" to "portrait", "figure" to "stand", "sitting" to "sit")[path.substringAfterLast('/').removeSuffix(".png")] + ".png").readBytes(), "image/png")
                path == "/api/pc/status" -> ok(obj("online" to pcOnline, "app" to "Blender", "activity" to "creating", "brain" to true))
                path == "/api/pc/screen" -> send(x, 200, screen, "image/jpeg")
                path == "/api/pc/command" -> ok(obj("say" to if ("shut" in body.optString("text")) "Shut down the PC? You'd have 30 seconds to cancel." else "Done. ${body.optString("text").replaceFirstChar { it.uppercase() }}.", "confirm" to ("shut" in body.optString("text"))))
                path == "/api/pc/input" -> ok(obj("status" to "ok"))
                path == "/api/reminders" && method == "POST" -> { reminders += reminder(next++, body.getString("title"), body.optDouble("in_seconds", 3600.0) / 3600).apply { if (body.has("next_due")) put("next_due", body.getDouble("next_due")); if (body.has("interval_seconds")) put("interval_seconds", body.getInt("interval_seconds")) }; ok(reminders.last()) }
                path == "/api/reminders" -> ok(JSONArray(reminders))
                path.startsWith("/api/reminders/") -> { if (method == "DELETE" || body.optString("status") == "done") reminders.removeAll { it.getInt("id") == id } else if (body.has("next_due")) reminders.first { it.getInt("id") == id }.put("next_due", body.getDouble("next_due")); ok(obj("status" to "ok")) }
                path == "/api/memory" && method == "POST" -> { memories.add(0, obj("id" to next++, "content" to body.getString("content"))); ok(memories[0]) }
                path == "/api/memory" -> ok(JSONArray(memories))
                path.startsWith("/api/memory/") -> { memories.removeAll { it.getInt("id") == id }; ok(obj("status" to "ok")) }
                path.startsWith("/api/routines") -> when (method) {
                    "GET" -> ok(JSONArray(plans))
                    "DELETE" -> { plans.removeAll { it.getInt("id") == id }; ok(obj("ok" to true)) }
                    "PUT" -> { plans.replaceAll { if (it.getInt("id") == id) JSONObject(body.toString()).put("id", id) else it }; ok(obj("id" to id)) }
                    else -> { plans += JSONObject(body.toString()).put("id", next++); ok(obj("id" to next)) }
                }
                path == "/api/notifications" -> ok(JSONArray(notifications))
                path == "/api/chat/history" -> { if (method == "DELETE") chat.clear(); ok(obj("messages" to JSONArray(chat.map { obj("role" to it.first, "content" to it.second) }))) }
                path == "/api/chat/stream" -> {
                    val reply = "I heard you. Give me a second, okay?"
                    chat += "user" to body.getString("message"); chat += "assistant" to reply
                    x.start(200, "text/event-stream", null)
                    Thread.sleep(think)
                    for (piece in reply.split(Regex("(?<= )"))) { x.out.write("event: chunk\ndata: ${obj("text" to piece)}\n\n".toByteArray()); x.out.flush(); Thread.sleep(15) }
                    x.out.write("event: done\ndata: {}\n\n".toByteArray())
                }
                path == "/api/photos/ask" -> ok(obj("answer" to "A cat."))
                path == "/api/voice/speak" -> voice?.let { send(x, 200, it, "audio/wav") } ?: send(x, 503, obj("detail" to "no voice here").toString().toByteArray())
                else -> send(x, 404, obj("detail" to "Not Found").toString().toByteArray())
            }
        }
    }

    companion object {
        init {
            // a phone knows PATCH; the Java these tests run on would refuse it
            val unsafe = Class.forName("sun.misc.Unsafe").getDeclaredField("theUnsafe").apply { isAccessible = true }.get(null)!!
            fun ask(name: String, vararg with: Any?) = unsafe.javaClass.methods.first { it.name == name && it.parameterCount == with.size }.invoke(unsafe, *with)
            val known = Class.forName("java.net.HttpURLConnection").getDeclaredField("methods")  // by name: that also gets it ready
            @Suppress("UNCHECKED_CAST") (ask("getObject", ask("staticFieldBase", known), ask("staticFieldOffset", known)) as Array<String>)[6] = "PATCH"
        }

        /** A drawn desktop, so no real screen is ever in a test. */
        val screen: ByteArray by lazy {
            val b = android.graphics.Bitmap.createBitmap(960, 540, android.graphics.Bitmap.Config.ARGB_8888)
            val c = android.graphics.Canvas(b); val p = android.graphics.Paint()
            c.drawColor(0xFF27406B.toInt()); p.color = 0xFFF4F5F9.toInt(); c.drawRect(120f, 60f, 620f, 420f, p); p.color = 0xFFD9668B.toInt(); c.drawRect(120f, 60f, 620f, 90f, p)
            p.color = 0xFF1B2440.toInt(); c.drawRect(0f, 505f, 960f, 540f, p); p.color = 0xFF9DB4E0.toInt(); for (i in 0..5) c.drawRect(330f + i * 50, 512f, 360f + i * 50, 533f, p)
            java.io.ByteArrayOutputStream().also { b.compress(android.graphics.Bitmap.CompressFormat.JPEG, 80, it) }.toByteArray()
        }
    }
}
