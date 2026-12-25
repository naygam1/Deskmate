package deskmate.phone

import android.content.Context
import android.net.Uri
import android.os.SystemClock
import androidx.compose.runtime.*
import androidx.compose.ui.graphics.ImageBitmap
import java.io.File
import java.time.LocalDate
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Job
import kotlinx.coroutines.NonCancellable
import kotlinx.coroutines.currentCoroutineContext
import kotlinx.coroutines.delay
import kotlinx.coroutines.ensureActive
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import org.json.JSONArray
import org.json.JSONObject

// Everything the app knows from the character's server, in one place that outlives the pages. Changing tabs never waits for anything.

data class Memory(val id: Int, val text: String)
/** What the PC says about itself. [on] is null while nobody knows. */
data class Pc(val on: Boolean? = null, val app: String = "", val doing: String = "", val brain: Boolean = false)
/** One message. [local] ones are only on this phone: questions about a photo, and messages that never arrived. */
/** [at] is when this phone heard it, 0 if it wasn't there. */
data class Say(val id: Int, val mine: Boolean, val text: String, val at: Long = 0, val failed: Boolean = false, val local: Boolean = false)
data class Exchange(val asked: String, val said: String, val failed: Boolean = false)

fun JSONArray.objects(): List<JSONObject> = (0 until length()).map(::getJSONObject)
/** Like optString, but nothing stays nothing instead of turning into the word "null". */
internal fun JSONObject.words(name: String): String = if (isNull(name)) "" else optString(name)

/** The day it is. Pages stay open over midnight, so whoever writes "Today" or "Tomorrow" asks this and is written again when a new one begins. */
internal var thisDay by mutableStateOf(LocalDate.now()); private set

@Stable
class Mate(private val context: Context, val api: Api, val speaker: Speaker, val album: Album, private val scope: CoroutineScope) {
    /** A few words for you, shown on top for a moment. */
    var toast by mutableStateOf("")
    var signedOut by mutableStateOf(false); private set
    var reachable by mutableStateOf<Boolean?>(null); private set
    var pc by mutableStateOf(Pc()); private set
    var reminders by mutableStateOf<List<Reminder>?>(null); private set
    var memories by mutableStateOf<List<Memory>?>(null); private set
    var plans by mutableStateOf<List<JSONObject>?>(null); private set
    var plansError by mutableStateOf(""); private set

    private val kept = File(context.noBackupFilesDir, "seen")  // what was read last, so the app opens complete

    /** One thing to ask the server for. Read again after [every] seconds while one of [pages] is open, and every minute otherwise. */
    private inner class Source<T>(val name: String, val path: String, val every: Int, val pages: Set<Spot>, val keep: Boolean, val read: (String) -> T, val fail: (Throwable) -> Unit, val show: (T) -> Unit) {
        var asked = 0L
        var changes = 0; var open = 0  // changes made here, and the ones still on their way
        private var asking = false; private var again = false; private var last = ""

        fun recall() { if (keep) runCatching { last = File(kept, name).readText(); show(read(last)) } }
        suspend fun load() {
            if (asking) { again = true; return }
            asking = true; again = false; asked = SystemClock.elapsedRealtime()
            val before = changes
            val answer = io { api.call("GET", path).let { it to read(it) } }
            asking = false
            if (before == changes && open == 0) answer.onSuccess { (text, value) ->
                show(value)
                if (keep && text != last) { last = text; io { kept.mkdirs(); File(kept, name).writeText(text) } }
            }.onFailure { if (it is Api.Failure && it.code == 401) signedOut = true; fail(it) }
            if (again) load()  // it changed while this answer was on its way
        }
    }
    private fun <T> source(name: String, path: String, every: Int, vararg pages: Spot, keep: Boolean = false, read: (String) -> T, fail: (Throwable) -> Unit = {}, show: (T) -> Unit) =
        Source(name, path, every, pages.toSet(), keep, read, fail, show)

    private val sources = listOf(
        source("status", "/api/status", 8, Spot.home, read = ::JSONObject, fail = {
            if (it !is Api.Failure) { reachable = false; pc = Pc() }  // nothing old is shown as if it were now
        }) { if (reachable == false) album.again++; reachable = true },
        source("character", "/api/companion", 15, Spot.home, Spot.chat, read = ::JSONObject) { Character.know(context, it) },
        source("pc", "/api/pc/status", 6, Spot.home, Spot.pc, read = ::JSONObject, fail = { pc = Pc() }) {
            pc = Pc(it.optBoolean("online"), it.words("app"), it.words("activity"), it.optBoolean("brain"))
        },
        source("reminders", "/api/reminders?status=pending", 10, Spot.home, Spot.notes, Spot.calendar, read = { Reminders.know(context, readReminders(it)) }) { reminders = it },
        source("memories", "/api/memory", 20, Spot.notes, keep = true, read = { text ->
            Native.list("memories", text).objects().map { Memory(it.getInt("id"), it.getString("text")) }
        }) { memories = it },
        source("plans", "/api/routines", 30, Spot.home, Spot.calendar, keep = true, read = { JSONArray(it).objects() }, fail = { plansError = friendly(it) }) { plans = it; plansError = "" },
        source("chat", "/api/chat/history", 12, Spot.chat, read = { JSONObject(it).getJSONArray("messages") }, fail = { chatRead = true }) { history(it); chatRead = true },
    ).associateBy { it.name }

    init {
        sources.values.forEach { it.recall() }
        reminders = Reminders.known(context)
        Reminders.open(context)
    }

    fun refresh(vararg names: String) = names.forEach { scope.launch { sources.getValue(it).load() } }

    /** Keeps the page you look at fresh, and the rest fresh enough. Runs only while the app is open in front of you. */
    suspend fun watch(page: Spot) {
        while (true) {
            val now = SystemClock.elapsedRealtime(); thisDay = LocalDate.now()
            for (source in sources.values) {
                val wait = if (reachable == false) (if (source.name == "status") 5 else 30) else if (page in source.pages) source.every else 60
                if (source.asked == 0L || now - source.asked >= wait * 1000) {
                    source.asked = now
                    scope.launch { val was = reachable; source.load(); if (was == false && reachable == true) refresh(*sources.keys.toTypedArray()) }
                }
            }
            delay(1000)
        }
    }

    /** Changes something: shows it at once ([now]), sends it, waits for the house to catch up ([rest]), then reads back how it really is. */
    suspend fun changing(name: String, rest: Long = 0, now: () -> Unit = {}, send: () -> Unit): Result<Unit> {
        val source = sources.getValue(name)
        source.changes++; source.open++
        now()
        val done = withContext(NonCancellable) { io(send) }  // closing a sheet half way must not leave this source waiting for ever
        scope.launch {
            if (done.isSuccess) delay(rest)
            source.open--; source.changes++
            if (source.open == 0) source.load()
        }
        return done
    }
    /** [lost] runs when it could not be sent. */
    fun change(name: String, said: String = "", rest: Long = 0, now: () -> Unit = {}, lost: () -> Unit = {}, send: () -> Unit) {
        scope.launch { changing(name, rest, now, send).onSuccess { if (said.isNotEmpty()) toast = said }.onFailure { toast = friendly(it); lost() } }
    }

    // -- reminders and memories --------------------------------------------------------------------------------------

    /** [at] is in epoch seconds, [every] is 0 for once. */
    /** One for each time: "every Monday and Friday" are two weekly ones. */
    fun remind(title: String, times: List<Long>, every: Long = 0, lost: () -> Unit = {}) = change("reminders", lost = lost) { times.forEach { post(title, it, every) } }
    private fun post(title: String, at: Long, every: Long = 0) = api.call("POST", "/api/reminders", JSONObject().put("title", title).put("next_due", at).apply { if (every > 0) put("interval_seconds", every) })
    private fun without(r: Reminder) { reminders = reminders?.filter { it.id != r.id } }
    /** Ticked: a moment to take a slip back, then it is done, whether its row is still in sight or not. */
    fun tick(r: Reminder): Job = scope.launch { delay(650); reminderDone(r) }
    fun reminderDone(r: Reminder) = change("reminders", now = { without(r) }) { Reminders.done(context, api, r) }
    fun moveReminder(r: Reminder, at: Long) = change("reminders", now = { reminders = reminders?.map { if (it.id == r.id) it.copy(due = at) else it }?.sortedBy { it.due } }) {
        if (r.every > 0 || r.id < 0) { Reminders.done(context, api, r); post(r.title, at) }  // only this time: the ones after it keep theirs
        else api.call("PATCH", "/api/reminders/${r.id}", JSONObject().put("next_due", at))
    }
    fun dropReminder(r: Reminder) = change("reminders", now = { without(r) }) { Reminders.drop(context, r); if (r.id > 0) api.call("DELETE", "/api/reminders/${r.id}") }
    fun remember(text: String, lost: () -> Unit = {}) = change("memories", lost = lost) { api.call("POST", "/api/memory", JSONObject().put("content", text)) }
    fun forget(id: Int) = change("memories", now = { memories = memories?.filter { it.id != id } }) { api.call("DELETE", "/api/memory/$id") }

    // -- the PC ----------------------------------------------------------------------------------------------------------

    /** What you asked the PC, newest first. */
    val asked = mutableStateListOf<Exchange>()
    var asking by mutableStateOf(false); private set
    /** What the character wants a yes for before she does it. */
    var confirm by mutableStateOf<String?>(null)
    var preview by mutableStateOf<ImageBitmap?>(null); private set
    var previewError by mutableStateOf(""); private set

    fun askPc(raw: String, quiet: Boolean = false) {
        val text = raw.trim()
        if (text.isEmpty() || asking) return
        asking = true
        scope.launch {
            io { api.pc(text) }.onSuccess {
                val said = it.optString("say")
                asked.add(0, Exchange(text, said))
                if (it.optBoolean("confirm")) confirm = said else if (quiet && text != "play") toast = said  // that button also pauses, and the PC can't tell which it was
            }.onFailure { asked.add(0, Exchange(text, friendly(it), true)); if (quiet) toast = friendly(it) }
            while (asked.size > 12) asked.removeAt(asked.lastIndex)
            asking = false
        }
    }
    suspend fun look() {
        val seen = runCatching { frame(api, 0) }
        currentCoroutineContext().ensureActive()  // he left the page, and that is no error
        seen.onSuccess { preview = it; previewError = "" }.onFailure { previewError = friendly(it) }
    }

    // -- talking -------------------------------------------------------------------------------------------------------------

    val said = mutableStateListOf<Say>()
    var answering by mutableStateOf(false); private set   // she is busy with a message
    var typing by mutableStateOf(false); private set      // ...and has not said a word of it yet
    var chatRead by mutableStateOf(false); private set    // it is known what was said before
    var speaks by mutableStateOf(prefs(context).getBoolean("speak", true)); private set
    private var count = 0
    @Volatile private var turn = 0                        // goes up with every message, and when she is told to stop
    private var talk: Job? = null
    /** The server keeps no times, so this phone notes when it heard a line, under a hash of its words. */
    private val heard = runCatching { JSONObject(File(kept, "heard").readText()) }.getOrDefault(JSONObject())
    private fun hash(mine: Boolean, text: String) = "$mine ${text.filterNot(Char::isWhitespace).hashCode()}"
    private fun keepTimes() {
        val times = JSONObject()
        for (line in said) if (line.at > 0) times.put(hash(line.mine, line.text), line.at)
        scope.launch { io { kept.mkdirs(); File(kept, "heard").writeText(times.toString()) } }
    }

    fun speakReplies(on: Boolean) { speaks = on; prefs(context).edit().putBoolean("speak", on).apply(); if (!on) speaker.stop() }

    /** Your message; its number is returned and the next one kept free for her reply. */
    private fun ask(text: String, local: Boolean = false): Int { said += Say(count, true, text, System.currentTimeMillis(), local = local); count += 2; return count - 2 }
    /** Her reply to it: one line right below, which grows while she is still at it. */
    private fun answer(to: Int, text: String, failed: Boolean = false, local: Boolean = failed) {
        val at = said.indexOfFirst { it.id == to + 1 }; val asked = said.indexOfFirst { it.id == to }
        if (at >= 0) said[at] = said[at].copy(text = text)
        else if (asked >= 0) said.add(asked + 1, Say(to + 1, false, text, System.currentTimeMillis(), failed, local))
    }

    /** The server keeps the last messages. What is on screen stays; what was said elsewhere is added to it. */
    private fun history(turns: JSONArray) {
        if (talk?.isActive == true) return
        val here = JSONArray()
        for (line in said) if (!line.local) {
            here.put(JSONObject().put("role", if (line.mine) "user" else "assistant").put("content", line.text))
        }
        val merge = Native.obj("reconcile", JSONObject().put("here", here).put("there", turns))
        if (merge.getBoolean("reset")) said.clear()
        val shared = merge.getInt("shared")
        var next = Long.MAX_VALUE
        said += (turns.length() - 1 downTo shared).map { i ->
            val mine = turns.getJSONObject(i).optString("role") == "user"; val text = turns.getJSONObject(i).optString("content")
            val at = if (shared > 0) System.currentTimeMillis() else minOf(next, heard.optLong(hash(mine, text)))  // the same words may have come again later
            if (at > 0) next = at
            Say(count + i, mine, text, at)
        }.asReversed()
        count += turns.length()
    }

    fun send(raw: String) {
        val text = raw.trim()
        if (text.isEmpty() || answering) return
        answering = true; typing = true
        val mine = ask(text); val now = ++turn; val before = talk
        talk = scope.launch {
            val line = clock(context, api, text)  // alarms and timers are for this phone's own clock
            if (line != null) {
                said.replaceAll { if (it.id == mine) it.copy(local = true) else it }
                answer(mine, line, local = true)
                if (now == turn) { typing = false; answering = false; if (speaks) speaker.speak(line) }
            }
            before?.join()  // told to stop, she still finishes the last reply; the server remembers them in this order
            if (line != null) return@launch
            var reply = ""
            var spokenTo = 0  // how much of the reply is already being spoken
            val voice = if (speaks && now == turn) speaker.begin() else 0  // told to be quiet half way, she says nothing more of this
            val done = io {
                api.chat(text) { piece ->
                    reply += piece
                    if (now != turn) return@chat
                    // speak each sentence as soon as it is whole, so her voice keeps up with her text
                    val whole = wholeSentences(reply)
                    if (speaks && whole > spokenTo) { spoken(reply.substring(spokenTo, whole)).forEach { speaker.add(it, voice) }; spokenTo = whole }
                    val soFar = reply
                    scope.launch { if (now == turn) { typing = false; answer(mine, soFar) } }
                }
            }
            if (now == turn && speaks && done.isSuccess && reply.length > spokenTo) spoken(reply.substring(spokenTo)).forEach { speaker.add(it, voice) }
            if (reply.isNotEmpty()) answer(mine, reply)
            if (done.isFailure || reply.isEmpty()) {
                val at = said.indexOfFirst { it.id == mine }
                if (at >= 0) said[at] = said[at].copy(local = true)
                val why = done.exceptionOrNull()?.let(::friendly) ?: "There was no answer. Try again?"
                if (now == turn) if (reply.isEmpty()) answer(mine, why, failed = true) else said += Say(count++, false, why, System.currentTimeMillis(), failed = true, local = true)
            }
            if (now == turn) { typing = false; answering = false }
            keepTimes()
        }
    }

    /** Enough: her voice and her words stop. The server finishes the reply all the same, so the rest turns up quietly later. */
    fun hush() { turn++; speaker.stop(); typing = false; answering = false }

    /** A failed reply: drop it and the message it answered, then send that message again. */
    fun retry(line: Say) {
        val at = said.indexOf(line)
        val mine = (at downTo 0).firstOrNull { said[it].mine } ?: return
        val text = said[mine].text
        if (answering) return
        said.removeAt(at); said.removeAt(mine)
        send(text)
    }

    fun askPhoto(uri: Uri, question: String, lost: () -> Unit) {
        if (answering) return
        val prompt = question.trim().ifBlank { own("What's in this picture?", "Trong ảnh này có gì?") }
        answering = true; typing = true
        val mine = ask("Photo · $prompt", local = true); val now = ++turn; val before = talk
        talk = scope.launch {
            before?.join()
            io { api.askPhoto(smallPhoto(context, uri), prompt.take(500)) }
                .onSuccess { answer(mine, it, local = true); if (speaks && now == turn) speaker.speak(it) }
                .onFailure { said.removeAll { line -> line.id == mine }; toast = friendly(it); lost() }
            if (now == turn) { typing = false; answering = false }
        }
    }

    fun clearChat() = change("chat", now = { said.clear() }) { api.call("DELETE", "/api/chat/history") }

    /** Nothing of yours stays on this phone after signing out. */
    fun wipe() {
        kept.deleteRecursively(); Reminders.forget(context); album.wipe(); Character.forget(context)
        context.cacheDir.listFiles { file -> file.extension == "wav" }?.forEach { it.delete() }  // what was said
    }
}
