package deskmate.phone

import android.app.ActivityManager
import android.app.AlarmManager
import android.app.NotificationManager
import android.content.Context
import android.content.Intent
import android.net.Uri
import android.os.Build
import android.provider.Settings
import androidx.compose.animation.AnimatedVisibility
import androidx.compose.animation.animateColorAsState
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.animation.slideInVertically
import androidx.compose.animation.slideOutVertically
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.lazy.items
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalFocusManager
import androidx.compose.ui.text.style.TextDecoration
import androidx.compose.ui.unit.dp
import androidx.core.app.NotificationManagerCompat
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.compose.LocalLifecycleOwner
import androidx.lifecycle.repeatOnLifecycle
import java.time.Instant
import java.time.LocalDate
import java.time.LocalDateTime
import java.time.ZoneId
import java.time.format.DateTimeFormatter
import java.time.temporal.ChronoUnit
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import org.json.JSONObject

// The page Reminders: reminders, and what the character remembers.

internal fun dayName(day: LocalDate): String = when (ChronoUnit.DAYS.between(thisDay, day)) {
    0L -> "Today"; 1L -> "Tomorrow"
    in 2L..6L -> day.format(DateTimeFormatter.ofPattern("EEEE"))
    else -> day.format(DateTimeFormatter.ofPattern("EEE d MMM"))
}
internal fun whenDue(seconds: Long, clock24: Boolean): String {
    val due = Instant.ofEpochSecond(seconds).atZone(ZoneId.systemDefault())
    return dayName(due.toLocalDate()) + " · " + displayTime(due.hour * 60 + due.minute, clock24)
}
private fun Reminder.line(clock24: Boolean) = whenDue(due, clock24) + when (every) { 0L -> ""; 86_400L -> ", every day"; 604_800L -> ", every week"; else -> ", every ${spell(every.toInt())}" }

/** Times to pick with one tap. */
private fun soon(clock24: Boolean): List<Pair<String, () -> LocalDateTime>> {
    val today = LocalDate.now(); val tonight = today.atTime(20, 0)
    return listOfNotNull("In 10 min" to { LocalDateTime.now().plusMinutes(10) }, "In 1 hour" to { LocalDateTime.now().plusHours(1) },
        ("Tonight ${displayTime(20 * 60, clock24)}" to { tonight }).takeIf { LocalDateTime.now() < tonight },
        "Tomorrow ${displayTime(9 * 60, clock24)}" to { today.plusDays(1).atTime(9, 0) })
}

/** Something was removed; for a few seconds he can take that back. */
internal class Undo(val text: String, val back: () -> Unit)

@Composable
fun Notes(mate: Mate, nav: Nav) {
    val ui = ui
    var undo by remember { mutableStateOf<Undo?>(null) }
    val troubles = checked()
    Box(Modifier.fillMaxSize()) {
        ListPage("Reminders") {
            if (troubles.isNotEmpty()) item("troubles") { Troubles(troubles, glide()) }
            item("new") { NewReminder(mate, nav, glide()) }
            val reminders = mate.reminders
            if (reminders.isNullOrEmpty()) item("none") {
                Empty(I.bell, when { reminders != null -> "Nothing to remember."; mate.reachable == false -> "I can’t reach your PC right now."; else -> "One moment…" }, glide())
            } else items(reminders, { "reminder ${it.id}" }) { r ->
                ReminderRow(r, mate, glide().card(ui).padding(start = 6.dp, end = 16.dp)) {
                    nav.show { close -> ReminderSheet(r, mate, nav, close) { undo = it } }
                }
            }

            item("remembers") { Label("What $me remembers", glide().padding(top = 12.dp)) }
            item("fact") {
                var fact by rememberSaveable { mutableStateOf("") }
                fun add() { val typed = fact; if (typed.isNotBlank()) mate.remember(typed.trim()) { if (fact.isEmpty()) fact = typed }; fact = "" }
                Row(glide().card(ui).padding(12.dp), Arrangement.spacedBy(8.dp), Alignment.CenterVertically) {
                    Entry(fact, { fact = it }, "Something about you…", Modifier.weight(1f), done = ::add)
                    Round(I.plus, "Add memory", main = true, enabled = fact.isNotBlank(), onClick = ::add)
                }
            }
            items(mate.memories.orEmpty(), { "memory ${it.id}" }) { memory ->
                Line(memory.text, modifier = glide().card(ui).padding(start = 16.dp, end = 6.dp), lines = Int.MAX_VALUE) {
                    Round(I.trash, "Forget", bare = true, tint = ui.soft) { mate.forget(memory.id); undo = Undo("Forgotten.") { mate.remember(memory.text) } }
                }
            }
        }
        UndoBar(undo, Modifier.align(Alignment.BottomCenter)) { undo = null }
    }
}

@Composable
internal fun UndoBar(undo: Undo?, modifier: Modifier, over: () -> Unit) {
    var last by remember { mutableStateOf(undo) }  // stays while it slides away
    LaunchedEffect(undo) { if (undo != null) { last = undo; delay(5000); over() } }
    AnimatedVisibility(undo != null, modifier, enter = slideInVertically(ui.move()) { it / 2 } + fadeIn(ui.fade()), exit = slideOutVertically(ui.fade(140)) { it / 2 } + fadeOut(ui.fade(140))) {
        Row(Modifier.padding(start = 16.dp, end = 16.dp, bottom = LocalBottom.current + 10.dp).card(ui, 28.dp, ui.float, 1.7f).padding(start = 18.dp, end = 8.dp, top = 7.dp, bottom = 7.dp),
            Arrangement.spacedBy(14.dp), Alignment.CenterVertically) {
            Words(last?.text.orEmpty(), ui.small, modifier = Modifier.weight(1f, fill = false), lines = 1)
            Chip("Undo", icon = I.undo) { last?.back?.invoke(); over() }
        }
    }
}

// ------------------------------------------------------------------ reminders

@Composable
private fun NewReminder(mate: Mate, nav: Nav, modifier: Modifier) {
    val ui = ui; val clock24 = ui.look.clock24; val focus = LocalFocusManager.current
    var text by rememberSaveable { mutableStateOf("") }
    val heard = remember(text) { Native.obj("when", JSONObject().put("text", text).put("now", LocalDateTime.now().truncatedTo(ChronoUnit.MINUTES).toString())) }
    val title = heard.optString("title").ifBlank { text.trim() }
    val also = heard.optJSONArray("also")  // the other days of "every Monday and Friday"
    val times = (listOfNotNull(heard.optString("at").takeUnless { heard.isNull("at") }) + (0 until (also?.length() ?: 0)).map { also!!.getString(it) }).map { LocalDateTime.parse(it).millis() / 1000 }
    val every = heard.optLong("every")
    fun add(times: List<Long>, again: Long = 0) {
        if (times.isEmpty()) return
        val typed = text
        mate.remind(title, times, again) { if (text.isEmpty()) text = typed }  // what could not be sent is not typed twice
        text = ""; focus.clearFocus()
    }
    Column(modifier.card(ui).padding(12.dp), Arrangement.spacedBy(10.dp)) {
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalAlignment = Alignment.CenterVertically) {
            Entry(text, { text = it }, "Call mom tomorrow at 6pm", Modifier.weight(1f)) { add(times, every) }
            Round(I.plus, "Add reminder", main = true, enabled = times.isNotEmpty()) { add(times, every) }
        }
        // what she understood, before it is saved
        if (times.isNotEmpty()) {
            val days = times.dropLast(1).joinToString("") { whenDue(it, clock24).substringBefore(" · ") + ", " }
            Chip("$title · $days${Reminder(0, title, times.last(), every).line(clock24)}", icon = I.bell, on = true) { add(times, every) }
        }
        LazyRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            items(soon(clock24)) { (name, time) -> Chip(name, enabled = title.isNotBlank()) { add(listOf(time().millis() / 1000)) } }
            item { Chip("Pick a time", icon = I.clock, enabled = title.isNotBlank()) { nav.show { close -> TimeSheet(title, close) { add(listOf(it)) } } } }
        }
    }
}

/** One reminder. Ticked, it is struck through for a moment, so a slip can be taken back, and goes. */
@Composable
private fun ReminderRow(r: Reminder, mate: Mate, modifier: Modifier = Modifier, open: () -> Unit) {
    val ui = ui
    var done by remember(r.id, r.due) { mutableStateOf(false) }
    var going by remember { mutableStateOf<Job?>(null) }
    val ink by animateColorAsState(if (done) ui.faint else ui.ink, ui.fade(), label = "ink")
    Row(modifier.fillMaxWidth().heightIn(min = 56.dp), Arrangement.spacedBy(4.dp), Alignment.CenterVertically) {
        Tick(done, "Done: ${r.title}") { done = it; going?.cancel(); if (it) going = mate.tick(r) }
        Column(Modifier.weight(1f).press(deep = .985f, label = "Change", click = open).padding(vertical = 9.dp)) {
            Words(r.title, ui.body.copy(textDecoration = if (done) TextDecoration.LineThrough else null), ink, lines = 2)
            Words(r.line(ui.look.clock24), ui.small, ui.soft, lines = 1)
        }
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun ColumnScope.ReminderSheet(r: Reminder, mate: Mate, nav: Nav, close: () -> Unit, removed: (Undo) -> Unit) {
    val clock24 = ui.look.clock24
    Words(r.title, ui.big, lines = 3)
    Words(r.line(clock24), ui.small, ui.soft)
    FlowRow(Modifier.fillMaxWidth(), Arrangement.spacedBy(8.dp), Arrangement.spacedBy(8.dp)) {
        for ((name, time) in soon(clock24)) Chip(name) { mate.moveReminder(r, time().millis() / 1000); close() }
        Chip("Pick a time", icon = I.clock) { close(); nav.show { done -> TimeSheet(r.title, done) { mate.moveReminder(r, it) } } }
    }
    Btn("Delete", Modifier.fillMaxWidth(), I.trash, bad = true) { mate.dropReminder(r); close(); removed(Undo("Reminder deleted.") { mate.remind(r.title, listOf(r.due), r.every) }) }
}

/** Any day of the next two weeks and any time. For later days he can write "on 5 March" instead. */
@Composable
private fun ColumnScope.TimeSheet(title: String, close: () -> Unit, set: (Long) -> Unit) {
    val today = LocalDate.now()
    var day by remember { mutableStateOf(today) }
    var minute by remember { mutableIntStateOf(LocalDateTime.now().plusHours(1).hour * 60) }
    val at = day.atStartOfDay().plusMinutes(minute.toLong())
    Words(title, ui.big, lines = 2)
    LazyRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        items((0L..13L).map(today::plusDays)) { Chip(if (it < today.plusDays(2)) dayName(it) else it.format(DateTimeFormatter.ofPattern("EEE d")), on = it == day) { day = it } }
    }
    TimeWheels(minute) { minute = it }
    val over = at <= LocalDateTime.now()
    Btn(if (over) "That’s already over" else "Set", Modifier.fillMaxWidth(), main = true, enabled = !over) { set(at.millis() / 1000); close() }
}

/** The card on Home: the next few reminders. */
@Composable
fun RemindersCard(mate: Mate, nav: Nav) {
    val reminders = mate.reminders.orEmpty()
    val open = { nav.go(Spot.notes) }
    Column(Modifier.fillMaxWidth().card(ui).padding(bottom = 6.dp)) {
        Row(Modifier.fillMaxWidth().press(deep = .985f, click = open).padding(start = 14.dp, end = 14.dp, top = 12.dp, bottom = 8.dp), Arrangement.spacedBy(12.dp), Alignment.CenterVertically) {
            Badge(I.bell)
            Column(Modifier.weight(1f)) {
                Words("Reminders", ui.head)
                if (reminders.isEmpty()) Words("Nothing to remember.", ui.small, ui.soft, lines = 1)
            }
            Sign(I.right, color = ui.soft)
        }
        for (r in reminders.take(3)) key(r.id) { ReminderRow(r, mate, Modifier.padding(start = 11.dp, end = 14.dp), open) }
    }
}

// ------------------------------------------------------------------ what could keep a reminder from coming

internal class Trouble(val text: String, val button: String, val page: Intent, val pressed: () -> Unit = {})

private fun troubles(context: Context): List<Trouble> = buildList {
    val app = Uri.parse("package:${context.packageName}")
    val shade = context.getSystemService(NotificationManager::class.java)
    if (!context.getSystemService(AlarmManager::class.java).exact())
        add(Trouble("Android may bring reminders late.", "Allow", Intent(Settings.ACTION_REQUEST_SCHEDULE_EXACT_ALARM, app)))
    if (!NotificationManagerCompat.from(context).areNotificationsEnabled() || shade.getNotificationChannel("reminders")?.importance == NotificationManager.IMPORTANCE_NONE)
        add(Trouble("Notifications are off, so reminders can’t reach you.", "Turn on", Intent(Settings.ACTION_APP_NOTIFICATION_SETTINGS).putExtra(Settings.EXTRA_APP_PACKAGE, context.packageName)))
    if (context.getSystemService(ActivityManager::class.java).isBackgroundRestricted)
        add(Trouble("Battery saving keeps reminders from coming.", "Change", Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, app)))
    // nobody can ask a Xiaomi whether this is on, so it is said until it was looked at
    if (Build.MANUFACTURER.equals("Xiaomi", true) && !prefs(context).getBoolean("autostart", false))
        add(Trouble("Xiaomi phones silence apps: turn on Autostart for Deskmate.", "Open", Intent().setClassName("com.miui.securitycenter", "com.miui.permcenter.autostart.AutoStartManagementActivity")) { prefs(context).edit().putBoolean("autostart", true).apply() })
}

/** Looked up again whenever he comes back from the settings. */
@Composable
internal fun checked(): List<Trouble> {
    val context = LocalContext.current; val life = LocalLifecycleOwner.current.lifecycle
    var all by remember { mutableStateOf(troubles(context)) }
    LaunchedEffect(Unit) { life.repeatOnLifecycle(Lifecycle.State.RESUMED) { all = troubles(context) } }
    return all
}

@Composable
internal fun Troubles(all: List<Trouble>, modifier: Modifier) {
    val context = LocalContext.current
    Column(modifier.fillMaxWidth().card(ui).padding(horizontal = 14.dp, vertical = 8.dp)) {
        for (one in all) Row(Modifier.fillMaxWidth().padding(vertical = 6.dp), Arrangement.spacedBy(12.dp), Alignment.CenterVertically) {
            Badge(I.alarm, ui.amber)
            Words(one.text, ui.small, modifier = Modifier.weight(1f))
            Chip(one.button) {
                one.pressed()
                runCatching { context.startActivity(one.page) }.onFailure { context.startActivity(Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, Uri.parse("package:${context.packageName}"))) }
            }
        }
    }
}
