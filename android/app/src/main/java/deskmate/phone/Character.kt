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

    fun open(context: Context) {
        val kept = prefs(context)
        name = kept.getString("name", null) ?: "Deskmate"; stamp = kept.getString("stamp", null).orEmpty()
    }
    fun know(context: Context, row: JSONObject) {
        name = row.optString("name").ifBlank { "Deskmate" }; stamp = "${row.optString("key").hashCode()}-${row.optLong("stamp")}"
        prefs(context).edit().putString("name", name).putString("stamp", stamp).apply()
    }
    /** Signed out: the next PC may have another one. */
    fun forget(context: Context) { prefs(context).edit().remove("name").remove("stamp").apply(); open(context) }
}

/** Its name. */
val me: String get() = Character.name
