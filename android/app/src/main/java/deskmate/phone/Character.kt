package deskmate.phone

import android.content.Context
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import org.json.JSONObject

/** The character that was picked on the PC. What is known of it is kept, so the app opens with it. */
object Character {
    var name by mutableStateOf("Deskmate"); private set
    /** Another one whenever its pictures have to be fetched again. */
    var stamp by mutableStateOf(""); private set
    /** It talks and understands Vietnamese, which is picked on the PC too. The app around it stays English. */
    var vietnamese by mutableStateOf(false); private set

    fun open(context: Context) {
        val kept = prefs(context)
        name = kept.getString("name", null) ?: "Deskmate"; stamp = kept.getString("stamp", null).orEmpty(); vietnamese = kept.getBoolean("vietnamese", false)
    }
    fun know(context: Context, row: JSONObject) {
        name = row.optString("name").ifBlank { "Deskmate" }; stamp = "${row.optString("key").hashCode()}-${row.optLong("stamp")}"; vietnamese = row.optString("language") == "vi"
        prefs(context).edit().putString("name", name).putString("stamp", stamp).putBoolean("vietnamese", vietnamese).apply()
    }
    /** Signed out: the next PC may have another one. */
    fun forget(context: Context) { prefs(context).edit().remove("name").remove("stamp").remove("vietnamese").apply(); open(context) }
}

/** Its name. */
val me: String get() = Character.name
/** One of its own lines, in its language. */
fun own(english: String, vietnamese: String) = if (Character.vietnamese) vietnamese else english
/** The language that this phone listens in. */
val tongue get() = own("en-US", "vi-VN")
