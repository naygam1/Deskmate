package deskmate.phone

import java.time.LocalDateTime
import android.os.Build
import android.content.Intent
import android.content.BroadcastReceiver
import android.app.PendingIntent
import android.app.AlarmManager
import android.app.NotificationManager
import android.app.job.JobInfo
import android.app.job.JobParameters
import android.app.job.JobScheduler
import android.app.job.JobService
import android.content.ComponentName
import android.content.Context
import android.net.Uri
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.nio.file.Files
import java.nio.file.StandardCopyOption
import java.time.Instant
import java.time.ZoneId
import kotlin.concurrent.thread

// Reminders live on the server. The phone keeps a copy and announces them itself: on time, with the app closed,
// and also where the server can't be reached.

/** [due] is in epoch seconds, [every] is 0 for one that comes once. [own] ones are only on this phone: put off for ten minutes from a notification. */
data class Reminder(val id: Int, val title: String, val due: Long, val every: Long = 0, val own: Boolean = false) {
    /** When a repeating one comes again after [now]; the server counts the same way. */
    fun following(now: Long): Long = due + (maxOf(0L, now - due) / every + 1) * every
}

internal fun readReminders(text: String): List<Reminder> =
    Native.list("reminders", text).objects().map { Reminder(it.getInt("id"), it.getString("title"), it.getLong("due"), it.optLong("every")) }

object Reminders {
    private const val JOB = 1
    private val LINES = listOf("It’s time.", "You asked me to remind you.", "Now would be a good moment.", "Here’s your reminder.")

    /** What is kept: the reminders (null before they were ever read), up to when each one was announced, and the time of the last message from the server. */
    private data class Book(val list: List<Reminder>?, val told: Map<Int, Long>, val heard: Long?) {
        fun waits(r: Reminder) = r.due > (told[r.id] ?: 0)
        /** Announced: this one is over, a repeating one moves on. */
        fun told(r: Reminder, now: Long) = copy(told = told + (r.id to r.due),
            list = list?.mapNotNull { if (it.id != r.id || it.due > r.due) it else if (it.every > 0) it.copy(due = it.following(now)) else null })
    }

    private fun seconds() = System.currentTimeMillis() / 1000
    internal fun signedIn(context: Context) = sessionOf(context).isNotEmpty()
    private fun file(context: Context) = File(context.noBackupFilesDir, "reminders")

    private fun read(context: Context): Book {
        val all = runCatching { JSONObject(file(context).readText()) }.getOrDefault(JSONObject())
        val told = all.optJSONObject("told") ?: JSONObject()
        return Book(all.optJSONArray("list")?.objects()?.map { Reminder(it.getInt("id"), it.getString("title"), it.getLong("due"), it.getLong("every"), it.getBoolean("own")) },
            told.keys().asSequence().associate { it.toInt() to told.getLong(it) }, if (all.has("heard")) all.getLong("heard") else null)
    }

    private fun keep(context: Context, book: Book) {
        val month = seconds() - 30 * 86_400
        val told = JSONObject().apply { for ((id, at) in book.told) if (at > month) put(id.toString(), at) }
        val all = JSONObject().put("told", told).putOpt("heard", book.heard).putOpt("list", book.list?.let { list ->
            JSONArray(list.map { JSONObject().put("id", it.id).put("title", it.title).put("due", it.due).put("every", it.every).put("own", it.own) })
        })
        val fresh = File(context.noBackupFilesDir, "reminders.new")  // if the phone dies half way, the old one is still whole
        fresh.writeText(all.toString())
        Files.move(fresh.toPath(), file(context).toPath(), StandardCopyOption.REPLACE_EXISTING)
        plan(context, book)
    }

    /** Asks Android to wake the phone for the first one that is still to be announced. */
    private fun plan(context: Context, book: Book) {
        val first = book.list.orEmpty().filter(book::waits).minOfOrNull { it.due }
        context.getSystemService(AlarmManager::class.java).wake(first?.times(1000), Bell.intent(context, "remind"))
    }

    /** What the phone knew last. */
    @Synchronized fun known(context: Context): List<Reminder>? = read(context).list

    /** The server's list, fresh. Gives it back with the ones that are only on this phone. */
    @Synchronized fun know(context: Context, fresh: List<Reminder>): List<Reminder> {
        val book = read(context)
        val own = book.list.orEmpty().filter { it.own && book.waits(it) && fresh.none { r -> r.id == it.id } }
        val list = (fresh + own).sortedBy { it.due }
        if (list != book.list && signedIn(context)) keep(context, book.copy(list = list))
        return list
    }

    /** Announces what is due, once, and waits for the next one. */
    @Synchronized fun due(context: Context) {
        if (!signedIn(context)) return
        val before = read(context)
        var book = before
        val now = seconds()
        for (r in before.list.orEmpty()) if (r.due <= now && book.waits(r)) { announce(context, r); book = book.told(r, now) }
        if (book === before) plan(context, book) else keep(context, book)
    }

    /** The server's own messages: check-ins, and reminders. A reminder is only shown if this phone has not announced it, because it did not know of it in time. */
    @Synchronized private fun hear(context: Context, feed: List<JSONObject>) {
        if (!signedIn(context)) return
        var book = read(context)
        val now = seconds()
        fun at(message: JSONObject) = (message.optDouble("created_at", 0.0) * 1000).toLong()
        val last = book.heard
        for (message in feed.sortedBy(::at)) if (last != null && at(message) > last) {  // the first time, everything there is old news
            val text = message.getString("message"); val then = at(message) / 1000
            if (message.isNull("reminder_id")) {
                if (then > now - 1800) notify(context, message.getInt("id"), text)  // "class in ten minutes" is no use an hour later
                continue
            }
            val id = message.getInt("reminder_id")
            val row = book.list?.find { it.id == id }
            // the one it is about: still in the list, or fired and gone before the phone heard of it
            val r = if (row != null && row.due <= then) row else Reminder(id, row?.title ?: me, then, row?.every ?: 0)
            if (r === row && !book.waits(r) || r !== row && id in book.told || then < now - 86_400) continue
            announce(context, r, text)
            book = book.told(r, now)
        }
        val newest = maxOf(last ?: 0, feed.maxOfOrNull(::at) ?: 0)
        if (newest != last) keep(context, book.copy(heard = newest))
    }

    /** Asks the server for reminders and messages. */
    fun sync(context: Context, api: Api) {
        know(context, readReminders(api.call("GET", "/api/reminders?status=pending")))
        hear(context, api.arr("/api/notifications").objects())
    }

    private fun announce(context: Context, r: Reminder, text: String = LINES[Math.floorMod(r.id, LINES.size)]) {
        fun press(what: String) = Bell.intent(context, what, Uri.parse("reminder:${r.id}")) { putExtra("id", r.id).putExtra("title", if (r.title == me) text else r.title).putExtra("due", r.due).putExtra("every", r.every) }
        val hour = Instant.now().atZone(ZoneId.systemDefault()).hour
        letter(context, "reminders", r.title, text, Spot.notes).setWhen(r.due * 1000)
            .setSilent(r.every in 1 until 86_400 && hour !in 7..22)  // "every two hours" must not wake him at night
            .addAction(0, "Done", press("done")).addAction(0, "In 10 min", press("later")).post(context, "reminder", r.id)
    }

    private fun away(context: Context, id: Int) = context.getSystemService(NotificationManager::class.java).cancel("reminder", id)

    /** Ticked off, here or on its notification. A repeating one only for this time. */
    fun done(context: Context, api: Api, r: Reminder) {
        away(context, r.id)
        drop(context, r)
        if (r.id > 0) api.call("PATCH", "/api/reminders/${r.id}", if (r.every > 0) JSONObject().put("next_due", r.following(seconds())) else JSONObject().put("status", "done"), 6000)
    }

    /** "In 10 min" on its notification. The phone sees to it itself, so it works away from home too; the server hears of it if it can. */
    fun later(context: Context, api: Api, r: Reminder) {
        away(context, r.id)
        val again = Reminder(if (r.every > 0) -r.id else r.id, r.title, seconds() + 600, own = true)  // a repeating one keeps its own time
        synchronized(this) { read(context).let { book -> keep(context, book.copy(list = book.list.orEmpty().filter { it.id != again.id } + again)) } }
        if (r.id == again.id && r.id > 0) api.call("PATCH", "/api/reminders/${r.id}", JSONObject().put("next_due", again.due), 6000)
    }

    /** Forgets one that is only on this phone. */
    @Synchronized fun drop(context: Context, r: Reminder) {
        val book = read(context)
        if (book.list.orEmpty().any { it.id == r.id && it.own }) keep(context, book.copy(list = book.list?.filter { it.id != r.id }))
    }

    /** From now on they come by themselves, also while the app is closed. */
    fun open(context: Context) {
        due(context)
        val jobs = context.getSystemService(JobScheduler::class.java)
        // whatever a phone has against it, the app itself must still open
        if (jobs.getPendingJob(JOB) == null) runCatching { jobs.schedule(JobInfo.Builder(JOB, ComponentName(context, ReminderJob::class.java))
            .setPeriodic(15 * 60_000L).setRequiredNetworkType(JobInfo.NETWORK_TYPE_ANY).setPersisted(true).build()) }
    }

    /** Signed out: nothing of his stays, and nothing comes any more. */
    @Synchronized fun forget(context: Context) {
        context.getSystemService(JobScheduler::class.java).cancel(JOB)
        context.getSystemService(AlarmManager::class.java).cancel(Bell.intent(context, "remind"))
        file(context).delete()
        val shade = context.getSystemService(NotificationManager::class.java)
        for (card in shade.activeNotifications) if (card.tag == "reminder" || card.tag == "character") shade.cancel(card.tag, card.id)
    }
}

/** Looks for new reminders every quarter of an hour, also while the app is closed. */
class ReminderJob : JobService() {
    override fun onStartJob(job: JobParameters): Boolean {
        thread {
            val api = apiFrom(this)
            runCatching { Reminders.sync(this, api) }
            jobFinished(job, false)
        }
        return true
    }
    override fun onStopJob(job: JobParameters) = false
}

/** What Android wakes this app for: a reminder is due, a button on one was pressed, or the phone or the app is new again. */
class Bell : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        val what = intent.action
        if (what != "done" && what != "later") return Reminders.due(context)
        val r = Reminder(intent.getIntExtra("id", 0), intent.getStringExtra("title").orEmpty(), intent.getLongExtra("due", 0), intent.getLongExtra("every", 0))
        val wait = goAsync()
        thread { runCatching { if (what == "done") Reminders.done(context, apiFrom(context), r) else Reminders.later(context, apiFrom(context), r) }; wait.finish() }
    }

    companion object {
        fun intent(context: Context, action: String, about: Uri? = null, more: Intent.() -> Unit = {}): PendingIntent =
            PendingIntent.getBroadcast(context, 0, Intent(action, about, context, Bell::class.java).apply(more), PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT)
    }
}

internal fun LocalDateTime.millis(): Long = atZone(ZoneId.systemDefault()).toInstant().toEpochMilli()
fun spell(seconds: Int): String = listOf(seconds / 3600 to "h", seconds / 60 % 60 to "min", seconds % 60 to "sec").filter { it.first > 0 }.joinToString(" ") { "${it.first} ${it.second}" }

/** Since Android 12 a person can forbid an app to be on time. */
internal fun AlarmManager.exact() = Build.VERSION.SDK_INT < 31 || canScheduleExactAlarms()
/** Wakes the phone for this [bell], on time if that is allowed: late is better than never. Without a time it is called off. */
internal fun AlarmManager.wake(at: Long?, bell: PendingIntent) = when {
    at == null -> cancel(bell)
    exact() -> setExactAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, at, bell)
    else -> setAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, at, bell)
}
