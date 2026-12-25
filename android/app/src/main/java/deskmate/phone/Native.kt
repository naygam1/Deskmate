package deskmate.phone

import org.json.JSONArray
import org.json.JSONObject
import java.time.Instant
import java.time.LocalDate
import java.time.ZoneId

/** Compose owns the views. The same native library supplies their models on both devices. */
internal object Native {
    init {
        val testLibrary = System.getProperty("deskmate.testLibrary")
        if (testLibrary == null) System.loadLibrary("deskmate_ui") else System.load(testLibrary)
    }

    // UTF-8 byte arrays avoid JNI's modified UTF-8 encoding for emoji and non-Latin text.
    private external fun run(operation: String, payload: ByteArray): ByteArray

    private fun request(operation: String, data: Any): String {
        val reply = run(operation, data.toString().toByteArray()).decodeToString()
        if (reply.startsWith("{\"nativeError\":")) {
            throw IllegalArgumentException(JSONObject(reply).getString("nativeError"))
        }
        return reply
    }

    fun obj(operation: String, data: Any) = JSONObject(request(operation, data))
    /** For questions that may have no answer. */
    fun maybe(operation: String, data: Any) = request(operation, data).takeIf { it != "null" }?.let(::JSONObject)
    fun list(operation: String, data: Any) = JSONArray(request(operation, data))

    val design by lazy { obj("design", JSONObject().put("phone", true)) }

    fun calendar(days: List<LocalDate>, routines: List<JSONObject>, reminders: List<Reminder>, hidden: String): JSONObject {
        if (days.isEmpty()) return JSONObject()
        val zone = ZoneId.systemDefault()
        val local = JSONArray()
        for (item in reminders) {
            val time = Instant.ofEpochSecond(item.due).atZone(zone)
            val row = JSONObject().put("title", item.title).put("id", item.id)
            local.put(JSONObject().put("row", row).put("day", time.toLocalDate().toString())
                .put("minute", time.hour * 60 + time.minute))
        }
        return obj("calendar", JSONObject()
            .put("first", days.first().toString()).put("days", days.size)
            .put("routines", JSONArray(routines)).put("reminders", local)
            .put("hidden", JSONArray(hidden.split(' ', ','))).put("reminder_minutes", 30))
    }
}
