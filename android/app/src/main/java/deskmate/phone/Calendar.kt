package deskmate.phone

import androidx.compose.foundation.clickable
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.clearAndSetSemantics
import androidx.compose.ui.semantics.setProgress
import androidx.compose.foundation.gestures.snapping.rememberSnapFlingBehavior
import androidx.compose.ui.unit.sp
import androidx.compose.foundation.background
import androidx.compose.ui.semantics.ProgressBarRangeInfo
import androidx.compose.ui.semantics.progressBarRangeInfo
import androidx.compose.ui.semantics.stateDescription
import androidx.compose.ui.unit.dp
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.animation.*
import androidx.compose.animation.core.Animatable
import androidx.compose.foundation.*
import androidx.compose.foundation.gestures.*
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicText
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.*
import androidx.compose.ui.geometry.*
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.semantics.*
import androidx.compose.ui.text.*
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.*
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.compose.LocalLifecycleOwner
import androidx.lifecycle.repeatOnLifecycle
import java.time.LocalDate
import java.time.LocalDateTime
import java.time.LocalTime
import java.time.format.DateTimeFormatter
import java.time.format.TextStyle as DateStyle
import java.util.Locale
import kotlin.math.abs
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import org.json.JSONArray
import org.json.JSONObject

private val VIEWS = listOf("List", "Day", "3 Days", "Week", "Month")
private val DAYS = listOf("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")

private class CalEntry(val row: JSONObject, val day: LocalDate, val start: Int, val end: Int,
                       val allDay: Boolean, val reminder: Boolean, val lane: Int, val lanes: Int) {
    val fromGoogle = row.optString("source") == "google"

    /** Google rows share ID zero, so compare the details the user actually sees. */
    fun removedFromGoogle(updated: List<JSONObject>): Boolean {
        if (!fromGoogle) return false
        val fields = listOf("source", "first", "start", "end", "all_day", "title")
        return updated.none { event -> fields.all { key -> event.opt(key) == row.opt(key) } }
    }
}

private data class Draft(val id: Int?, val title: String, val first: String, val start: String, val end: String,
                         val allDay: Boolean, val repeat: String, val weekdays: Set<Int>, val color: String, val place: String)

private fun minuteOf(text: String): Int? = runCatching { LocalTime.parse(text).let { it.hour * 60 + it.minute } }.getOrNull()
private fun clock(minutes: Int): String = "%02d:%02d".format(Locale.ROOT, minutes / 60 % 24, minutes % 60)

internal fun displayTime(minutes: Int, clock24: Boolean): String {
    if (clock24) return clock(minutes)
    val hour = minutes / 60 % 24
    return "%d:%02d %s".format(Locale.ROOT, (hour + 11) % 12 + 1, minutes % 60, if (hour < 12) "am" else "pm")
}

private fun ints(a: JSONArray?): List<Int> = if (a == null) emptyList() else (0 until a.length()).map { a.optInt(it, -1) }.filter { it in 0..6 }

private fun CalEntry.time(clock24: Boolean): String = when {
    allDay -> "All day"
    reminder -> displayTime(start, clock24)
    else -> "${displayTime(start, clock24)} – ${displayTime(end, clock24)}"
}

private fun Ui.eventColor(entry: CalEntry): Color =
    if (entry.reminder) Color(0xFFE4AC33) else look.kind(entry.row.optString("color"))

private fun Ui.eventFill(entry: CalEntry): Color {
    val color = eventColor(entry)
    return if (look.solidEvents) color else solid.mix(color, if (dark) .36f else .24f)
}

private fun visibleDays(day: LocalDate, view: String, look: Look): List<LocalDate> {
    fun startOfWeek(date: LocalDate) =
        date.minusDays(Math.floorMod(date.dayOfWeek.value - look.weekStart, 7).toLong())
    return when (view) {
        "Month" -> {
            val start = startOfWeek(day.withDayOfMonth(1))
            val end = startOfWeek(day.withDayOfMonth(day.lengthOfMonth())).plusDays(6)
            generateSequence(start) { it.plusDays(1) }.takeWhile { !it.isAfter(end) }.toList()
        }
        "Week" -> (0L..6L).map(startOfWeek(day)::plusDays).filter { look.weekends || it.dayOfWeek.value <= 5 }
        "3 Days" -> (0L..2L).map(day::plusDays)
        "List" -> (0L..29L).map(day::plusDays)
        else -> listOf(day)
    }
}

private fun entriesFor(
    days: List<LocalDate>, routines: List<JSONObject>, reminders: List<Reminder>, hidden: String
): Map<LocalDate, List<CalEntry>> {
    val calendar = Native.calendar(days, routines, reminders, hidden)
    return days.associateWith { day ->
        calendar.optJSONArray(day.toString())?.objects().orEmpty().map { entry ->
            CalEntry(
                entry.getJSONObject("row"), LocalDate.parse(entry.getString("day")),
                entry.getInt("start"), entry.getInt("end"), entry.getBoolean("allDay"),
                entry.getBoolean("reminder"), entry.getInt("lane"), entry.getInt("lanes")
            )
        }
    }
}

private fun draftOf(row: JSONObject) = Draft(row.optInt("id"), row.optString("title"), row.optString("first"),
    row.optString("start", "09:00"), row.optString("end", "10:00"), row.optBoolean("all_day"),
    row.optString("repeat", "Once"), ints(row.optJSONArray("weekdays")).toSet(), row.optString("color", "Personal"),
    row.optString("place", "Activity"))

private fun body(d: Draft): JSONObject = JSONObject().put("title", d.title.trim()).put("first", d.first)
    .put("start", if (d.allDay) "00:00" else d.start).put("end", if (d.allDay) "23:59" else d.end)
    .put("repeat", d.repeat).put("place", d.place)
    .put("weekdays", JSONArray(if (d.repeat == "Weekly") d.weekdays.sorted() else emptyList<Int>()))
    .put("all_day", d.allDay).put("color", d.color)

/** Edits use PUT; plain new events use the original route, so older servers still save them. */
private fun target(d: Draft): Pair<String, String> {
    if (d.id != null) return "PUT" to "/api/routines/${d.id}"
    val plain = !d.allDay && d.weekdays.isEmpty() && d.repeat != "Monthly" && d.color == "Personal"
    return "POST" to if (plain) "/api/routines" else "/api/routines/calendar"
}

/** As many whole words as [lines] lines hold; "…" stands for the rest. Only a word that is wider than the line itself is cut. */
internal fun fitWords(text: String, lines: Int, wide: Float, measure: (String) -> Float): String {
    val left = text.split(Regex("\\s+")).filter { it.isNotEmpty() }.toMutableList(); val out = ArrayList<String>()
    while (left.isNotEmpty() && out.size < lines) {
        var line = ""
        while (left.isNotEmpty() && measure("$line ${left[0]}".trim()) <= wide) line = "$line ${left.removeAt(0)}".trim()
        if (line.isEmpty()) {
            line = left.removeAt(0)
            while (line.length > 1 && measure("$line…") > wide) line = line.dropLast(1)
            line += "…"
        }
        out += line
    }
    if (left.isNotEmpty() && out.isNotEmpty() && !out.last().endsWith("…")) {
        var line = out.last()
        while (measure("$line…") > wide && ' ' in line) line = line.substringBeforeLast(' ')
        out[out.size - 1] = "$line…"
    }
    return out.joinToString("\n")
}

/** The days on screen: [view] around [day]. */
private data class Range(val view: String, val day: LocalDate)

private val LONG = DateTimeFormatter.ofPattern("EEEE, d MMMM")
private fun LocalDate.short(): String = dayOfWeek.getDisplayName(DateStyle.SHORT, Locale.getDefault())

private fun Range.title(days: List<LocalDate>): String = when (view) {
    "Day" -> day.format(LONG)
    "Month" -> day.format(DateTimeFormatter.ofPattern("MMMM yyyy"))
    else -> {
        val a = days.first(); val b = days.last()
        a.format(DateTimeFormatter.ofPattern(if (a.month == b.month) "d" else "d MMM")) + " – " + b.format(DateTimeFormatter.ofPattern(if (view == "List") "d MMM" else "d MMMM"))
    }
}

@Composable
fun CalendarPage(mate: Mate, nav: Nav) {
    val ui = ui; val look = ui.look; val scope = rememberCoroutineScope()
    var view by rememberSaveable(look.view) { mutableStateOf(look.view.takeIf { it in VIEWS } ?: "3 Days") }
    var shown by rememberSaveable { mutableStateOf(LocalDate.now().toString()) }
    val day = LocalDate.parse(shown)
    var now by remember { mutableStateOf(LocalDateTime.now()) }
    val lifecycle = LocalLifecycleOwner.current.lifecycle
    if (LocalShown.current) LaunchedEffect(lifecycle) {
        lifecycle.repeatOnLifecycle(Lifecycle.State.RESUMED) {
            mate.refresh("plans", "reminders")
            while (true) { now = LocalDateTime.now(); delay(30_000) }
        }
    }
    val today = thisDay
    val hourPx = with(LocalDensity.current) { look.hourHeight.coerceIn(30, 120).dp.toPx() }
    /** Where the day view starts: at his usual hour, or lower when now would be out of sight. */
    fun top(withNow: Boolean) = ((maxOf(look.dayStart.coerceIn(0, 23).toFloat(), if (withNow) now.hour - 3f else 0f) - .25f) * hourPx).toInt().coerceAtLeast(0)
    val scroll = remember(look.dayStart, hourPx) { ScrollState(top(true)) }
    var seen by rememberSaveable { mutableStateOf(shown) }  // the day it was when he last looked
    LaunchedEffect(today) {  // whoever looked at today still does so the next morning
        if (shown == seen && shown != today.toString()) { shown = today.toString(); now = LocalDateTime.now(); scroll.scrollTo(top(true)) }
        seen = today.toString()
    }

    fun step(way: Long) {
        shown = when (view) {
            "Month" -> day.plusMonths(way); "Week" -> day.plusWeeks(way); "3 Days" -> day.plusDays(3 * way); "List" -> day.plusDays(30 * way); else -> day.plusDays(way)
        }.toString()
    }
    fun edit(draft: Draft) = nav.show { close -> Editor(mate, draft, close) }
    fun create(on: LocalDate, minute: Int) {
        val start = minute.coerceIn(0, 23 * 60)
        edit(Draft(null, "", on.toString(), clock(start), clock(minOf(start + 60, 23 * 60 + 59)), false, "Once", emptySet(), "Personal", "Activity"))
    }
    fun open(entry: CalEntry) = nav.show { close -> Details(entry, mate, nav, close, ::edit) }
    fun openDay(on: LocalDate) { shown = on.toString(); view = "Day" }

    Page("Calendar", tools = {
        Chip("Today") { shown = today.toString(); scope.launch { scroll.animateScrollTo(top(true), ui.move()) } }
        Round(I.plus, "New event", main = true) { create(day, if (day == today) now.hour * 60 else 9 * 60) }
    }) { padding ->
        Column(Modifier.fillMaxSize().padding(top = padding.calculateTopPadding(), bottom = padding.calculateBottomPadding())) {
            Segments(VIEWS.map { it to it }, view, Modifier.fillMaxWidth().padding(horizontal = 16.dp)) { view = it }
            val range = Range(view, day)
            Row(Modifier.fillMaxWidth().padding(start = 20.dp, end = 12.dp, top = 4.dp, bottom = 4.dp), verticalAlignment = Alignment.CenterVertically) {
                Row(Modifier.weight(1f).press(label = "Choose a day") { nav.show { close -> PickDay(day) { shown = it.toString(); close() } } }.heightIn(min = 48.dp), Arrangement.spacedBy(4.dp), Alignment.CenterVertically) {
                    Words(range.title(visibleDays(day, view, look)), ui.big, modifier = Modifier.weight(1f, fill = false).fit(), lines = 1)
                    Sign(I.down, 18.dp, ui.soft)
                }
                Round(I.left, "Previous", bare = true) { step(-1) }
                Round(I.right, "Next", bare = true) { step(1) }
            }
            if (mate.plansError.isNotBlank()) Words(mate.plansError, ui.small, ui.bad, Modifier.padding(horizontal = 20.dp, vertical = 4.dp))
            val pull = remember { Animatable(0f) }; val far = with(LocalDensity.current) { 56.dp.toPx() }
            if (mate.plans == null && mate.plansError.isEmpty()) Box(Modifier.weight(1f).fillMaxWidth(), Alignment.Center) { Dots() }
            else AnimatedContent(range, Modifier.weight(1f).draggable(rememberDraggableState { scope.launch { pull.snapTo(pull.value + it) } }, Orientation.Horizontal, onDragStopped = { speed ->
                val at = pull.value
                if (abs(at) > far || abs(speed) > far * 12) step(if (if (abs(at) > far) at < 0 else speed < 0) 1 else -1)
                pull.animateTo(0f, ui.move(240))
            }).graphicsLayer { translationX = pull.value * .4f }, transitionSpec = {
                val way = if (targetState.day >= initialState.day) 1 else -1
                (if (targetState.view != initialState.view) fadeIn(ui.fade(180)) togetherWith fadeOut(ui.fade(100))
                else slideInHorizontally(ui.move(280)) { it / 3 * way } + fadeIn(ui.fade(200)) togetherWith slideOutHorizontally(ui.move(280)) { -it / 3 * way } + fadeOut(ui.fade(140))) using null
            }, contentKey = { (view, day) -> view to if (view == "Month") day.withDayOfMonth(1) else visibleDays(day, view, look).first() }, label = "days") { (view, day) ->
                val plans = mate.plans.orEmpty(); val reminders = mate.reminders.orEmpty()
                val days = remember(day, view, look.weekStart, look.weekends) { visibleDays(day, view, look) }
                val entries = remember(days, plans, reminders, look.hideKinds) { entriesFor(days, plans, reminders, look.hideKinds) }
                when (view) {
                    "List" -> Agenda(days, entries, now, ::open)
                    "Month" -> if (look.monthNames) MonthNames(day, days, entries, today, ::openDay) else MonthDots(day, entries, now, { shown = it.toString() }, ::openDay, ::open)
                    else -> TimeGrid(days, entries, now, scroll, ::open, ::create, ::openDay) { d ->
                        nav.show { close ->
                            Words(d.format(LONG), ui.big)
                            Lines(entries[d].orEmpty().filter { it.allDay }) { Plan(it, null) { close(); open(it) } }
                        }
                    }
                }
            }
        }
    }
}

/** Is it over? Then it steps back a little. */
private fun CalEntry.past(now: LocalDateTime) = day < now.toLocalDate() || day == now.toLocalDate() && !allDay && maxOf(end, start + 1) <= now.hour * 60 + now.minute

@Composable
private fun EventBlock(entry: CalEntry, wide: Dp, tall: Dp, past: Boolean, measurer: TextMeasurer, modifier: Modifier = Modifier, open: (CalEntry) -> Unit) {
    val ui = ui; val density = LocalDensity.current; val clock24 = ui.look.clock24
    val fill = ui.eventFill(entry); val ink = fill.words(); val edge = ui.eventColor(entry)
    val name = entry.row.optString("title")
    val style = ui.tiny.copy(fontWeight = FontWeight(640), lineHeight = 1.18.em); val small = ui.tiny.copy(lineHeight = 1.18.em)
    val shape = RoundedCornerShape(minOf(ui.low, 8.dp))
    val words = remember(name, entry, wide, tall, style, density) {
        with(density) {
            val room = (wide - 10.dp).toPx()
            if (room < 18.dp.toPx()) return@remember "" to ""  // too narrow to read anything: only its colour, and all of it after a tap
            fun size(text: String, of: TextStyle) = measurer.measure(text, of, softWrap = false).size
            val lines = maxOf(1, ((tall - 4.dp).toPx() / size("Ag", style).height).toInt())
            val title = fitWords(name, if (lines > 2) minOf(lines - 1, 5) else lines, room) { size(it, style).width.toFloat() }
            val time = if (entry.allDay || lines <= title.count { it == '\n' } + 1) "" else listOf(entry.time(clock24), displayTime(entry.start, clock24)).firstOrNull { size(it, small).width <= room }.orEmpty()
            title to time
        }
    }
    Column(modifier.height(tall).padding(1.dp).alpha(if (past) .58f else 1f).clip(shape).background(fill).drawBehind { drawRect(edge, size = Size(3.dp.toPx(), size.height)) }
        .clickable(onClickLabel = "Open") { open(entry) }.semantics(mergeDescendants = true) { contentDescription = "$name, ${entry.time(clock24)}" }.padding(start = 6.dp, end = 2.dp, top = 1.dp)) {
        if (words.first.isNotEmpty()) BasicText(words.first, style = style.copy(color = ink), softWrap = false)
        if (words.second.isNotEmpty()) BasicText(words.second, style = small.copy(color = ink.copy(alpha = .78f)), softWrap = false)
    }
}

/** Days next to each other, hour by hour. */
@Composable
private fun TimeGrid(days: List<LocalDate>, entries: Map<LocalDate, List<CalEntry>>, now: LocalDateTime, scroll: ScrollState, open: (CalEntry) -> Unit,
                     create: (LocalDate, Int) -> Unit, showDay: (LocalDate) -> Unit, more: (LocalDate) -> Unit) {
    val ui = ui; val look = ui.look; val today = now.toLocalDate(); val measurer = rememberTextMeasurer(64)
    val hour = look.hourHeight.coerceIn(30, 120).dp; val hourPx = with(LocalDensity.current) { hour.toPx() }
    val text = LocalDensity.current.fontScale * look.size / 100f
    BoxWithConstraints(Modifier.fillMaxSize().padding(start = 8.dp, end = 10.dp)) {
        val gutter = 40.dp * maxOf(1f, text); val column = (maxWidth - gutter) / days.size
        Column(Modifier.fillMaxSize()) {
            if (days.size > 1) Row(Modifier.fillMaxWidth().padding(start = gutter, bottom = 4.dp)) {
                for (d in days) Column(Modifier.weight(1f).press(label = "Show this day") { showDay(d) }.semantics(mergeDescendants = true) { contentDescription = d.format(LONG) + if (d == today) ", today" else "" }, Arrangement.spacedBy(2.dp), Alignment.CenterHorizontally) {
                    Words(d.short(), ui.tiny, if (d == today) ui.accentInk else ui.soft, lines = 1)
                    Box(Modifier.size(34.dp).background(if (d == today) ui.primary else SolidColor(Color.Transparent), ui.pill), Alignment.Center) {
                        Words("${d.dayOfMonth}", ui.head.copy(fontFeatureSettings = "tnum"), if (d == today) ui.onAccent else ui.ink, Modifier.fit(), lines = 1)
                    }
                }
            }
            if (days.any { d -> entries[d].orEmpty().any { it.allDay } }) Row(Modifier.fillMaxWidth().padding(start = gutter, bottom = 4.dp)) {
                for (d in days) {
                    val all = entries[d].orEmpty().filter { it.allDay }
                    Column(Modifier.weight(1f)) {
                        all.take(2).forEach { EventBlock(it, column, 21.dp * maxOf(1f, text), it.past(now), measurer, Modifier.fillMaxWidth(), open) }
                        if (all.size > 2) Words("+${all.size - 2}", ui.small, ui.accentInk, Modifier.fillMaxWidth().press(label = "All-day events") { more(d) }.padding(6.dp), align = TextAlign.Center)
                    }
                }
            }
            Box(Modifier.weight(1f).fadeEdges(10.dp) { 18.dp.toPx() }.verticalScroll(scroll)) {
                val minute = now.hour * 60 + now.minute; val here = days.indexOf(today)
                Canvas(Modifier.fillMaxWidth().height(hour * 24)) {
                    val left = gutter.toPx(); val step = column.toPx()
                    if (here >= 0 && days.size > 1) drawRoundRect(ui.accent.copy(alpha = if (ui.dark) .09f else .06f), Offset(left + here * step, 0f), Size(step, size.height), CornerRadius(10.dp.toPx()))
                    for (h in 1 until 24) drawLine(ui.line, Offset(left, h * hourPx), Offset(size.width, h * hourPx), 1.dp.toPx())
                }
                val style = ui.tiny.copy(fontFeatureSettings = "tnum")
                for (h in 1 until 24) if (here < 0 || abs(h * 60 - minute) > 16 * maxOf(1f, text)) Words(if (look.clock24) "%02d:00".format(Locale.ROOT, h) else "${(h + 11) % 12 + 1} ${if (h < 12) "am" else "pm"}", style, if (look.back == "picture") ui.ink else ui.faint,
                    Modifier.offset(y = hour * h - 8.dp * text).width(gutter - 6.dp), lines = 1, align = TextAlign.End)
                Row(Modifier.padding(start = gutter).height(hour * 24)) {
                    for (d in days) Box(Modifier.weight(1f).fillMaxHeight().pointerInput(d, hourPx) { detectTapGestures { create(d, (it.y / hourPx * 60).toInt() / 30 * 30) } }) {
                        for (entry in entries[d].orEmpty()) if (!entry.allDay) key(entry.row.optInt("id"), entry.start, entry.row.optString("title")) {
                            val slot = column / entry.lanes
                            EventBlock(entry, slot, maxOf(hour * (entry.end - entry.start) / 60, 19.dp * maxOf(1f, text)), entry.past(now), measurer, Modifier.offset(slot * entry.lane, hour * entry.start / 60).width(slot), open)
                        }
                    }
                }
                if (here >= 0) {
                    val y = hour * minute / 60
                    Canvas(Modifier.fillMaxWidth().height(hour * 24)) {
                        val a = gutter.toPx() + here * column.toPx()
                        drawLine(ui.bad.copy(alpha = .3f), Offset(gutter.toPx(), y.toPx()), Offset(size.width, y.toPx()), 1.dp.toPx())
                        drawLine(ui.bad, Offset(a, y.toPx()), Offset(a + column.toPx(), y.toPx()), 2.dp.toPx()); drawCircle(ui.bad, 4.dp.toPx(), Offset(a, y.toPx()))
                    }
                    Words(displayTime(minute, look.clock24).substringBefore(' '), style.copy(fontWeight = FontWeight(650)), ui.bad.words(),
                        Modifier.offset(y = y - 9.dp * text).width(gutter - 3.dp).background(ui.bad, ui.pill).padding(vertical = 2.dp).semantics { contentDescription = "Now" }, lines = 1, align = TextAlign.Center)
                }
            }
        }
    }
}

/** A month of round days. [marks] are the dots under a day. */
@Composable
private fun Days(month: LocalDate, chosen: LocalDate, today: LocalDate, marks: (LocalDate) -> List<Color> = { emptyList() }, pick: (LocalDate) -> Unit) {
    val ui = ui; val days = remember(month.year, month.month, ui.look.weekStart) { visibleDays(month, "Month", ui.look) }
    Column(Modifier.fillMaxWidth()) {
        Row(Modifier.padding(bottom = 4.dp)) { for (d in days.take(7)) Words(d.short(), ui.tiny, ui.soft, Modifier.weight(1f), 1, TextAlign.Center) }
        for (week in days.chunked(7)) Row {
            for (d in week) {
                val on = d == chosen
                Column(Modifier.weight(1f).heightIn(min = 48.dp).press(role = Role.RadioButton, deep = .9f) { pick(d) }.semantics(mergeDescendants = true) { contentDescription = d.format(LONG) + if (d == today) ", today" else ""; selected = on }, horizontalAlignment = Alignment.CenterHorizontally) {
                    Box(Modifier.size(35.dp).background(if (on) ui.primary else SolidColor(if (d == today) ui.accentSoft else Color.Transparent), ui.pill), Alignment.Center) {
                        Words("${d.dayOfMonth}", ui.body.copy(fontWeight = FontWeight(if (on || d == today) 650 else 440), fontFeatureSettings = "tnum"), when { on -> ui.onAccent; d == today -> ui.accentInk; d.month == month.month -> ui.ink; else -> ui.faint.copy(alpha = .6f) }, Modifier.fit(), lines = 1)
                    }
                    Row(Modifier.padding(top = 2.dp).height(6.dp), Arrangement.spacedBy(3.dp), Alignment.CenterVertically) { for (color in marks(d).take(4)) Box(Modifier.size(5.dp).background(color, CircleShape)) }
                }
            }
        }
    }
}

/** The month as dots, and below it what the chosen day holds. */
@Composable
private fun MonthDots(day: LocalDate, entries: Map<LocalDate, List<CalEntry>>, now: LocalDateTime, pick: (LocalDate) -> Unit, showDay: (LocalDate) -> Unit, open: (CalEntry) -> Unit) {
    val ui = ui; val today = now.toLocalDate(); val plans = entries[day].orEmpty()
    Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(horizontal = 12.dp).padding(bottom = 12.dp)) {
        Days(day, day, today, { d -> entries[d].orEmpty().map(ui::eventColor).distinct() }, pick)
        Row(Modifier.fillMaxWidth().press(label = "Show this day", deep = .985f) { showDay(day) }.heightIn(min = 48.dp).padding(start = 8.dp, end = 4.dp), verticalAlignment = Alignment.CenterVertically) {
            Words(if (day == today) "Today" else day.format(LONG), ui.head, modifier = Modifier.weight(1f), lines = 1)
            Sign(I.right, 18.dp, ui.soft)
        }
        if (plans.isEmpty()) Words(if (day < today) "Nothing was planned." else "Nothing planned.", ui.body, ui.soft, Modifier.padding(horizontal = 8.dp, vertical = 6.dp))
        else Lines(plans) { Plan(it, now) { open(it) } }
    }
}

/** The month with the names of things on every day. */
@Composable
private fun MonthNames(month: LocalDate, days: List<LocalDate>, entries: Map<LocalDate, List<CalEntry>>, today: LocalDate, showDay: (LocalDate) -> Unit) {
    val ui = ui; val measurer = rememberTextMeasurer(64); val style = ui.tiny.copy(fontSize = ui.tiny.fontSize * .9f, fontWeight = FontWeight(600), lineHeight = 1.15.em)
    Column(Modifier.fillMaxSize().padding(horizontal = 8.dp)) {
        Row(Modifier.padding(bottom = 4.dp)) { for (d in days.take(7)) Words(d.short(), ui.tiny, ui.soft, Modifier.weight(1f), 1, TextAlign.Center) }
        val weeks = days.chunked(7)
        BoxWithConstraints(Modifier.weight(1f)) {
            val wide = maxWidth / 7; val tall = maxHeight / weeks.size
            val line = with(LocalDensity.current) { measurer.measure("Ag", style).size.height.toDp() + 3.dp }
            val fits = ((tall - 30.dp) / line).toInt().coerceAtLeast(0)
            Column {
                for (week in weeks) Row(Modifier.height(tall).drawBehind { drawLine(ui.line, Offset(0f, 0f), Offset(size.width, 0f), 1.dp.toPx()) }) {
                    for (d in week) {
                        val plans = entries[d].orEmpty(); val room = if (plans.size > fits) fits - 1 else fits
                        Column(Modifier.width(wide).fillMaxHeight().press(deep = .95f) { showDay(d) }.semantics(mergeDescendants = true) { contentDescription = d.format(LONG) + ": " + plans.joinToString { it.row.optString("title") }.ifEmpty { "nothing" } }.padding(horizontal = 1.dp, vertical = 2.dp), Arrangement.spacedBy(2.dp), Alignment.CenterHorizontally) {
                            Box(Modifier.size(24.dp).background(if (d == today) ui.primary else SolidColor(Color.Transparent), ui.pill), Alignment.Center) {
                                Words("${d.dayOfMonth}", ui.tiny.copy(fontWeight = FontWeight(650)), when { d == today -> ui.onAccent; d.month == month.month -> ui.ink; else -> ui.faint }, Modifier.fit(), lines = 1)
                            }
                            for (plan in plans.take(maxOf(0, room))) {
                                val fill = ui.eventFill(plan); val name = plan.row.optString("title")
                                val text = with(LocalDensity.current) { remember(name, wide, style) { fitWords(name, 1, (wide - 8.dp).toPx()) { measurer.measure(it, style, softWrap = false).size.width.toFloat() } } }
                                BasicText(text, Modifier.fillMaxWidth().background(fill, RoundedCornerShape(4.dp)).padding(horizontal = 3.dp, vertical = 1.dp), style.copy(color = fill.words()), softWrap = false, maxLines = 1)
                            }
                            if (plans.size > room) Words("+${plans.size - maxOf(0, room)}", style, ui.accentInk)
                        }
                    }
                }
            }
        }
    }
}

/** One thing on a day: when, its colour, what and where. */
@Composable
private fun Plan(entry: CalEntry, now: LocalDateTime?, open: () -> Unit) {
    val ui = ui; val clock24 = ui.look.clock24; val style = ui.small.copy(fontWeight = FontWeight(560), fontFeatureSettings = "tnum")
    val minute = if (now == null || entry.day != now.toLocalDate() || entry.allDay || entry.reminder) -1 else now.hour * 60 + now.minute
    val place = entry.row.optString("place").takeIf { it.isNotEmpty() && it != "Activity" }.orEmpty()
    Row(Modifier.fillMaxWidth().alpha(if (now != null && entry.past(now)) .55f else 1f).press(label = "Open", deep = .985f, click = open).height(IntrinsicSize.Min).heightIn(min = 52.dp).padding(horizontal = 14.dp, vertical = 8.dp), Arrangement.spacedBy(11.dp), Alignment.CenterVertically) {
        Column(Modifier.widthIn(min = if (clock24) 42.dp else 62.dp)) {
            if (entry.allDay) Words("All day", style, ui.soft, lines = 1) else {
                Words(displayTime(entry.start, clock24), style, lines = 1)
                if (!entry.reminder) Words(displayTime(entry.end, clock24), ui.tiny.copy(fontFeatureSettings = "tnum"), ui.soft, lines = 1)
            }
        }
        Box(Modifier.width(4.dp).fillMaxHeight().background(ui.eventColor(entry), CircleShape))
        Column(Modifier.weight(1f)) {
            Words(entry.row.optString("title"), ui.body.copy(fontWeight = FontWeight(560)), lines = 2)
            val under = if (entry.reminder) "Reminder" else place
            if (under.isNotEmpty()) Words(under, ui.tiny, ui.soft, lines = 1)
        }
        if (minute in entry.start until entry.end) Words("Now", ui.tiny.copy(fontWeight = FontWeight(650)), ui.bad.words(), Modifier.background(ui.bad, ui.pill).padding(horizontal = 8.dp, vertical = 3.dp))
    }
}

/** The coming days one below the other. */
@Composable
private fun Agenda(days: List<LocalDate>, entries: Map<LocalDate, List<CalEntry>>, now: LocalDateTime, open: (CalEntry) -> Unit) {
    val ui = ui; val today = now.toLocalDate()
    val busy = days.filter { it == today || entries[it].orEmpty().isNotEmpty() }
    LazyColumn(Modifier.fillMaxSize().fadeEdges(10.dp) { 18.dp.toPx() }, contentPadding = PaddingValues(start = 8.dp, end = 16.dp, top = 6.dp, bottom = 16.dp), verticalArrangement = Arrangement.spacedBy(ui.gap)) {
        if (busy.isEmpty()) item { Empty(null, "Nothing planned.", hint = "Tap + to plan something.") }
        items(busy, { it.toString() }) { day ->
            val plans = entries[day].orEmpty()
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                Column(Modifier.width(52.dp).padding(top = 6.dp).semantics(mergeDescendants = true) { contentDescription = day.format(LONG); heading() }, horizontalAlignment = Alignment.CenterHorizontally) {
                    Words(if (day == today) "Today" else day.short(), ui.tiny.copy(fontWeight = FontWeight(600)), if (day == today) ui.accentInk else ui.soft, Modifier.fit(), lines = 1)
                    Box(Modifier.padding(top = 2.dp).size(40.dp).background(if (day == today) ui.primary else SolidColor(Color.Transparent), ui.pill), Alignment.Center) {
                        Words("${day.dayOfMonth}", ui.big.copy(fontFeatureSettings = "tnum"), if (day == today) ui.onAccent else ui.ink, Modifier.fit(), lines = 1)
                    }
                    if (day.month != days.first().month) Words(day.month.getDisplayName(DateStyle.SHORT, Locale.getDefault()), ui.tiny, ui.soft, lines = 1)
                }
                if (plans.isEmpty()) Words("Nothing today.", ui.body, ui.soft, Modifier.weight(1f).align(Alignment.CenterVertically))
                else Lines(plans, Modifier.weight(1f)) { Plan(it, now) { open(it) } }
            }
        }
    }
}

/** A day to choose, with arrows to the other months. */
@Composable
private fun PickDay(day: LocalDate, pick: (LocalDate) -> Unit) {
    var month by remember { mutableStateOf(day.withDayOfMonth(1)) }
    Row(verticalAlignment = Alignment.CenterVertically) {
        Words(month.format(DateTimeFormatter.ofPattern("MMMM yyyy")), ui.big, modifier = Modifier.weight(1f), lines = 1)
        Round(I.left, "Previous month", bare = true) { month = month.minusMonths(1) }
        Round(I.right, "Next month", bare = true) { month = month.plusMonths(1) }
    }
    Days(month, day, LocalDate.now(), pick = pick)
}

@Composable
private fun ColumnScope.Details(entry: CalEntry, mate: Mate, nav: Nav, close: () -> Unit, edit: (Draft) -> Unit) {
    val ui = ui; val row = entry.row; val title = row.optString("title"); val clock24 = ui.look.clock24
    LaunchedEffect(mate.plans) { if (entry.removedFromGoogle(mate.plans.orEmpty())) close() }
    val start = minuteOf(row.optString("start")) ?: entry.start; val end = minuteOf(row.optString("end")) ?: entry.end
    val series = !entry.reminder && !entry.fromGoogle && row.optString("repeat", "Once") != "Once"
    val repeat = when (row.optString("repeat")) {
        "Daily" -> "Every day"
        "Monthly" -> "Every month"
        "Weekly" -> "Every " + ints(row.optJSONArray("weekdays")).ifEmpty { listOf(runCatching { LocalDate.parse(row.optString("first")).dayOfWeek.value - 1 }.getOrDefault(0)) }.sorted().joinToString(", ") { DAYS[it] }
        else -> ""
    }
    Row(horizontalArrangement = Arrangement.spacedBy(12.dp), verticalAlignment = Alignment.CenterVertically) {
        Badge(if (entry.reminder) I.bell else I.calendar, ui.eventColor(entry), 46.dp)
        Column(Modifier.weight(1f)) {
            Words(title, ui.big, lines = 4)
            Words(if (entry.reminder) "Reminder" else if (entry.fromGoogle) "From Google Calendar" else row.optString("color", "Personal"), ui.small, ui.soft)
        }
    }
    Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
        @Composable fun fact(icon: I, text: String) = Row(horizontalArrangement = Arrangement.spacedBy(12.dp), verticalAlignment = Alignment.CenterVertically) { Sign(icon, 20.dp, ui.soft); Words(text, modifier = Modifier.weight(1f)) }
        fact(I.calendar, entry.day.format(DateTimeFormatter.ofPattern("EEEE, d MMMM yyyy")))
        fact(I.clock, when { entry.allDay -> "All day"; entry.reminder -> displayTime(start, clock24); else -> "${displayTime(start, clock24)} – ${displayTime(end, clock24)}" + if (end < start) ", ends the next day" else "" })
        if (series) fact(I.repeat, repeat)
        val place = row.optString("place", "Activity")
        if (place.isNotEmpty() && place != "Activity") fact(I.home, place)
    }
    if (entry.reminder) Btn("Open Reminders", Modifier.fillMaxWidth()) { close(); nav.go(Spot.notes) }
    else if (entry.fromGoogle) Words("Change it in Google Calendar. I only look.", ui.small, ui.soft)
    else {
        if (series) Words("Changing or deleting it does so for every one in the series.", ui.small, ui.soft)
        Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
            Btn("Delete", Modifier.weight(1f), I.trash, bad = true) {
                nav.ask("Delete this event?", if (series) "Every “$title” will be gone." else "“$title” will be gone.", "Delete") {
                    close(); mate.change("plans") { mate.api.call("DELETE", "/api/routines/${row.getInt("id")}") }
                }
            }
            Btn("Edit", Modifier.weight(1f), I.edit, main = true) { close(); edit(draftOf(row)) }
        }
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun ColumnScope.Editor(mate: Mate, start: Draft, close: () -> Unit) {
    val ui = ui; val api = mate.api; val clock24 = ui.look.clock24; val scope = rememberCoroutineScope()
    var d by remember { mutableStateOf(start) }
    var turning by remember { mutableStateOf("") }  // which wheel or month is open
    var error by remember { mutableStateOf("") }
    var busy by remember { mutableStateOf(false) }
    val from = minuteOf(d.start) ?: 540; val until = minuteOf(d.end) ?: 600
    val first = runCatching { LocalDate.parse(d.first) }.getOrDefault(LocalDate.now())
    val ready = !busy && d.title.isNotBlank() && d.title.trim().length <= 120 && (d.allDay || from != until)
    fun save() {
        busy = true; error = ""
        val (method, path) = target(d); val request = body(d)
        scope.launch {
            mate.changing("plans") { api.call(method, path, request) }.onSuccess { close() }.onFailure {
                error = friendly(it)
            }
            busy = false
        }
    }
    @Composable fun Turn(name: String, title: String, text: String, icon: I, modifier: Modifier = Modifier) {
        val open = turning == name
        val tone = if (open) ui.accentSoft else ui.fill
        Column(modifier.clip(RoundedCornerShape(ui.mid)).background(tone).press(label = "Change") { turning = if (open) "" else name }.padding(horizontal = 14.dp, vertical = 9.dp)) {
            Row(horizontalArrangement = Arrangement.spacedBy(5.dp), verticalAlignment = Alignment.CenterVertically) { Sign(icon, 14.dp, ui.soft); Words(title, ui.tiny, ui.soft, lines = 1) }
            Words(text, ui.head.copy(fontFeatureSettings = "tnum"), if (open) ui.accentInk else ui.ink, Modifier.fit(), lines = 1)
        }
    }
    @Composable fun <T> Pick(title: String, options: List<T>, name: (T) -> String, on: (T) -> Boolean, pick: (T) -> Unit) = Column {
        Words(title, ui.small, ui.soft, Modifier.padding(bottom = 7.dp))
        FlowRow(horizontalArrangement = Arrangement.spacedBy(7.dp), verticalArrangement = Arrangement.spacedBy(7.dp)) { for (it in options) Chip(name(it), on = on(it)) { pick(it) } }
        if (options.isEmpty()) Words("Nothing found.", ui.small, ui.faint)
    }

    Words(if (d.id == null) "New event" else "Edit event", ui.big)
    if (d.id != null && start.repeat != "Once") Words("This changes every one in the series.", ui.small, ui.soft)
    Entry(d.title, { d = d.copy(title = it) }, "What's it called?")
    if (d.title.trim().length > 120) Words("Shorter, please. 120 letters at most.", ui.small, ui.bad)
    Row(Modifier.fillMaxWidth(), Arrangement.SpaceBetween) {
        for (name in KINDS) {
            val color = ui.look.kind(name); val on = name == d.color
            Column(Modifier.weight(1f).press(role = Role.RadioButton, deep = .9f) { d = d.copy(color = name) }.semantics(mergeDescendants = true) { selected = on }, Arrangement.spacedBy(4.dp), Alignment.CenterHorizontally) {
                Box(Modifier.size(40.dp).border(if (on) 2.5.dp else 0.dp, if (on) color else Color.Transparent, ui.pill).padding(5.dp).background(color, ui.pill), Alignment.Center) { if (on) Sign(I.check, 18.dp, color.words()) }
                Words(name, ui.tiny, if (on) ui.ink else ui.soft, Modifier.fit(), lines = 1)
            }
        }
    }
    Column(Modifier.animateContentSize(ui.move()), Arrangement.spacedBy(10.dp)) {
        Turn("date", "Day", first.format(DateTimeFormatter.ofPattern(if (first.year == LocalDate.now().year) "EEEE, d MMMM" else "EEE, d MMMM yyyy")), I.calendar, Modifier.fillMaxWidth())
        if (turning == "date") PickDay(first) { d = d.copy(first = it.toString()); turning = "" }
        if (!d.allDay) {
            Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                Turn("from", "From", displayTime(from, clock24), I.clock, Modifier.weight(1f))
                Turn("until", if (until < from) "Until, the next day" else "Until", displayTime(until, clock24), I.clock, Modifier.weight(1f))
            }
            if (turning == "from") key("from") { TimeWheels(from) { d = d.copy(start = clock(it), end = clock((it + until - from + 1440) % 1440)) } }  // moving the start moves the end along
            if (turning == "until") key("until") { TimeWheels(until) { d = d.copy(end = clock(it)) } }
            if (from == until) Words("It has to last at least a minute.", ui.small, ui.bad)
        }
        Row(Modifier.fillMaxWidth().padding(start = 14.dp), Arrangement.SpaceBetween, Alignment.CenterVertically) { Words("All day"); Toggle(d.allDay, "All day") { d = d.copy(allDay = it); turning = "" } }
    }
    Column(verticalArrangement = Arrangement.spacedBy(9.dp)) {
        Words("Repeat", ui.small, ui.soft)
        Segments(listOf("Once" to "Once", "Daily" to "Daily", "Weekly" to "Weekly", "Monthly" to "Monthly"), d.repeat, Modifier.fillMaxWidth()) { d = d.copy(repeat = it, weekdays = if (it == "Weekly") d.weekdays else emptySet()) }
        if (d.repeat == "Weekly") Weekdays(d.weekdays) { d = d.copy(weekdays = it) }
    }
    Pick("Where", listOf("Activity", "Home", "School", "Away"), { if (it == "Activity") "Anywhere" else it }, { it == d.place }) { d = d.copy(place = it) }
    if (error.isNotBlank()) Words(error, ui.small, ui.bad)
    Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
        Btn("Cancel", Modifier.weight(1f), onClick = close)
        Btn(if (busy) "Saving…" else "Save", Modifier.weight(1f), main = true, enabled = ready, onClick = ::save)
    }
}

@Composable
private fun Weekdays(chosen: Set<Int>, change: (Set<Int>) -> Unit) {
    val ui = ui
    Row(horizontalArrangement = Arrangement.spacedBy(4.dp)) {
        for (offset in 0..6) {
            val i = Math.floorMod(ui.look.weekStart + offset - 1, 7); val on = i in chosen
            Box(Modifier.weight(1f).heightIn(min = 48.dp).press(role = Role.Checkbox, deep = .9f) { change(if (on) chosen - i else chosen + i) }.semantics { contentDescription = DAYS[i]; selected = on }, Alignment.Center) {
                val tone = if (on) ui.primary else SolidColor(ui.fill)
                Box(Modifier.size(40.dp).background(tone, CircleShape), Alignment.Center) { Words(DAYS[i].take(1), ui.small.copy(fontWeight = FontWeight(600)), if (on) ui.onAccent else ui.ink) }
            }
        }
    }
    if (chosen.isEmpty()) Words("It repeats on the weekday of its first day.", ui.small, ui.soft)
}

/** Hours and minutes on two wheels. */
@Composable
internal fun TimeWheels(minute: Int, change: (Int) -> Unit) {
    val ui = ui; val clock24 = ui.look.clock24
    val row = with(LocalDensity.current) { 46.sp.toDp() }
    Box(Modifier.fillMaxWidth(), Alignment.Center) {
        Box(Modifier.fillMaxWidth().height(row).background(ui.accentSoft, CircleShape))
        Row(verticalAlignment = Alignment.CenterVertically) {
            Wheel(24, minute / 60, "Hour", { if (clock24) "%02d".format(it) else "${(it + 11) % 12 + 1}" }) { change(it * 60 + minute % 60) }
            Words(":", ui.clock.copy(fontSize = 30.sp))
            Wheel(60, minute % 60, "Minute", { "%02d".format(it) }) { change(minute / 60 * 60 + it) }
            if (!clock24) Segments(listOf(false to "am", true to "pm"), minute >= 720, Modifier.width(112.dp)) { if (it != minute >= 720) change((minute + 720) % 1440) }
        }
    }
}

/** A wheel that goes round and round, ticks under the finger and clicks into place. */
@Composable
private fun Wheel(count: Int, value: Int, label: String, text: (Int) -> String, change: (Int) -> Unit) {
    val ui = ui; val tick = tick(); val scope = rememberCoroutineScope()
    val row = with(LocalDensity.current) { 46.sp.toDp() }; val tall = with(LocalDensity.current) { row.toPx() }
    val list = rememberLazyListState(1000 * count + value - 1)  // three rows show, the middle one counts
    val at by remember { derivedStateOf { list.firstVisibleItemIndex + (if (list.firstVisibleItemScrollOffset > tall / 2) 1 else 0) + 1 } }
    val now by rememberUpdatedState(value); val send by rememberUpdatedState(change)
    LaunchedEffect(Unit) { snapshotFlow { at }.collect { if (it % count != now) { tick(); send(it % count) } } }
    LaunchedEffect(value) { if (!list.isScrollInProgress && at % count != value) list.scrollToItem(at - at % count + value - 1) }  // a wheel that still turns is ahead of its value
    LazyColumn(Modifier.size(82.dp, row * 3).clearAndSetSemantics {
        contentDescription = label; stateDescription = text(value)
        progressBarRangeInfo = ProgressBarRangeInfo(value.toFloat(), 0f..(count - 1f), count - 2)
        setProgress { change(it.toInt().coerceIn(0, count - 1)); true }
    }, list, flingBehavior = rememberSnapFlingBehavior(list)) {
        items(2000 * count) { i ->
            Box(Modifier.fillMaxWidth().height(row).clickable(null, null) { scope.launch { list.animateScrollToItem(i - 1) } }.graphicsLayer {
                val far = Math.abs(i - 1 - list.firstVisibleItemIndex - list.firstVisibleItemScrollOffset / tall)
                alpha = (1 - .62f * far).coerceIn(0f, 1f); scaleX = 1 - .2f * minOf(far, 1.5f); scaleY = scaleX
            }, Alignment.Center) { Words(text(i % count), ui.clock.copy(fontSize = 34.sp), lines = 1) }
        }
    }
}
