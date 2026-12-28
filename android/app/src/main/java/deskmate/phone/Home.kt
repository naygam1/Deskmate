package deskmate.phone

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.alpha
import androidx.compose.ui.draw.drawBehind
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.drawscope.rotate
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.compose.LocalLifecycleOwner
import androidx.lifecycle.repeatOnLifecycle
import java.time.LocalDate
import java.time.LocalDateTime
import java.time.format.DateTimeFormatter
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.withContext
import org.json.JSONObject

internal val widgets = linkedMapOf("today2" to "Today", "reminders2" to "Reminders", "pc1" to "PC", "memories1" to "Memories", "month3" to "Month")
/** While the PC can't be reached only what this phone remembers is worth a card. */
private fun unknown(mate: Mate): Set<String> = if (mate.reachable != false) emptySet() else buildSet {
    add("pc1")
    if (mate.plans == null) { add("today2"); add("month3") }
    if (mate.reminders == null) add("reminders2")
    if (mate.memories == null) add("memories1")
}

internal fun homeWidgets(look: Look) = look.widgets.split(" ").filter { it in widgets }.distinct()

internal fun widgetRows(look: Look, without: Set<String>): List<List<String>> {
    val rows = mutableListOf<List<String>>()
    for (key in homeWidgets(look)) if (key !in without) {
        val previous = rows.lastOrNull()?.singleOrNull()
        if (key.endsWith('1') && previous?.endsWith('1') == true)
            rows[rows.lastIndex] = listOf(previous, key)
        else rows += listOf(key)
    }
    return rows
}

/** The time, on the minute, while this page is shown. Whoever reads it late is the only one drawn again. */
@Composable
private fun clockNow(): State<LocalDateTime> {
    val shown = LocalShown.current; val life = LocalLifecycleOwner.current.lifecycle
    return produceState(LocalDateTime.now(), shown, life) {
        if (shown) life.repeatOnLifecycle(Lifecycle.State.STARTED) { while (true) { value = LocalDateTime.now(); delay(60_050 - System.currentTimeMillis() % 60_000) } }
    }
}

@Composable
fun Home(mate: Mate, nav: Nav, call: () -> Unit) {
    val look = ui.look
    val now = clockNow()
    val day by remember { derivedStateOf { now.value.toLocalDate() } }
    val without = unknown(mate)
    val edit = { nav.part = "home"; nav.go(Spot.settings) }
    val rows = remember(look.widgets, without) { widgetRows(look, without) }
    ListPage(day.format(DateTimeFormatter.ofPattern("EEE, d MMM")), when (mate.reachable) { true -> "Online"; false -> "Offline"; null -> "Connecting…" },
        when (mate.reachable) { true -> ui.good; false -> ui.bad; null -> ui.faint }, tools = {
            Round(I.edit, "Edit home", onClick = edit)
            Round(I.sliders, "Settings") { nav.part = null; nav.go(Spot.settings) }
        }) {
        if (look.hero != "off") item("hero") { Greeting(now, glide(), call) { nav.go(Spot.chat) } }
        if (mate.reachable == false) item("away") {
            Row(glide().fillMaxWidth().card(ui).padding(16.dp), Arrangement.spacedBy(16.dp), Alignment.CenterVertically) {
                Artwork("sitting", Modifier.height(104.dp), crop = ContentScale.Fit, frame = false)
                Column(Modifier.weight(1f), Arrangement.spacedBy(4.dp)) {
                    Words("I can’t reach your PC.", ui.head)
                    Words("Is it on, with Deskmate open, and is this phone on the same Wi-Fi?" + if (mate.plans == null) "" else " Until then, here’s what I remember.", ui.small, ui.soft)
                    Btn("Try again", Modifier.padding(top = 6.dp)) { mate.refresh("status", "pc", "plans", "reminders") }
                }
            }
        }
        items(rows, key = { it.joinToString() }) { row ->
            Row(glide().fillMaxWidth(), Arrangement.spacedBy(ui.gap)) {
                row.forEach { name -> Box(Modifier.weight(1f)) { Widget(name, mate, nav, now, day) } }
            }
        }
        if (look.hero == "off" && homeWidgets(look).isEmpty()) item("none") { Empty(null, "There’s nothing here yet.", glide(), button = "Add home cards", act = edit) }
    }
}

/** One thing at a glance: what it is in small, how it is in big. */
@Composable
private fun Tile(name: String, state: String, icon: I, tone: Color = ui.accent, on: Boolean = false, open: () -> Unit) {
    Row(Modifier.press(deep = .97f, click = open).fillMaxWidth().card(ui, fill = if (on) ui.solid.mix(tone, if (ui.dark) .18f else .13f) else ui.card).heightIn(min = 68.dp).padding(horizontal = 14.dp, vertical = 12.dp),
        Arrangement.spacedBy(11.dp), Alignment.CenterVertically) {
        Badge(icon, tone)
        Column(Modifier.weight(1f), Arrangement.spacedBy(1.dp)) {
            Words(name, ui.tiny.copy(fontSize = ui.small.fontSize * .93f), ui.soft, Modifier.fit(), lines = 1)
            Words(state, ui.head, modifier = Modifier.fit(), lines = 1)
        }
    }
}

private fun pcState(mate: Mate) = when (mate.pc.on) { true -> mate.pc.app.ifBlank { "Online" }; false -> "Off"; null -> "Checking…" }

@Composable
private fun Widget(key: String, mate: Mate, nav: Nav, now: State<LocalDateTime>, day: LocalDate) {
    val look = ui.look
    when (key) {
        "today2" -> Today(mate, now, day) { nav.go(Spot.calendar) }
        "pc1" -> Tile("PC", pcState(mate), I.monitor, if (mate.pc.on == true) ui.green else ui.faint) { nav.go(Spot.pc) }
        "reminders2" -> RemindersCard(mate, nav)
        "memories1" -> Tile("Memories", mate.memories?.let { if (it.size == 1) "1 thing" else "${it.size} things" } ?: "Checking…", I.heart, ui.partner) { nav.go(Spot.notes) }
        "month3" -> MonthCard(mate, day) { nav.go(Spot.calendar) }
    }
}

// ------------------------------------------------------------------ today and the month

internal class Plan(val title: String, val start: Int, val end: Int, val allDay: Boolean, val color: Color)

internal fun plansOn(days: List<LocalDate>, rows: List<JSONObject>, look: Look): Map<LocalDate, List<Plan>> = runCatching {
    val all = Native.calendar(days, rows, emptyList(), look.hideKinds)
    days.associateWith { day ->
        all.optJSONArray(day.toString())?.objects().orEmpty().map {
            val row = it.getJSONObject("row")
            Plan(row.optString("title").ifBlank { "Event" }, it.getInt("start"), it.getInt("end"), it.getBoolean("allDay"), look.kind(row.optString("color")))
        }
    }
}.getOrDefault(emptyMap())  // one odd event from the server must not take Home down

internal fun lasts(minutes: Int): String = when { minutes < 60 -> "$minutes min"; minutes % 60 == 0 -> "${minutes / 60} h"; else -> "${minutes / 60} h ${minutes % 60} min" }

/** Your day as a thread: what is over turns pale, what is on now shines. */
@Composable
private fun Today(mate: Mate, now: State<LocalDateTime>, day: LocalDate, open: () -> Unit) {
    val ui = ui; val look = ui.look
    val plans = remember(day, mate.plans, look) { plansOn(listOf(day), mate.plans.orEmpty(), look)[day].orEmpty() }
    val minute by remember { derivedStateOf { now.value.hour * 60 + now.value.minute } }
    fun over(plan: Plan) = !plan.allDay && plan.end <= minute
    val next = plans.firstOrNull { !it.allDay && it.end > minute }
    val shown = if (plans.size <= 5) plans else plans.filterNot(::over).ifEmpty { plans }.take(4)
    Column(Modifier.press(label = "Open calendar", deep = .985f, click = open).fillMaxWidth().card(ui).padding(start = 16.dp, end = 16.dp, top = 6.dp, bottom = if (plans.isEmpty()) 6.dp else 12.dp)) {
        Line("Today", when {
            next != null && next.start <= minute -> "${next.title} until ${displayTime(next.end, look.clock24)}"
            next != null -> "${next.title} in ${lasts(next.start - minute)}"
            plans.any { !it.allDay } -> "All done for today"
            plans.isNotEmpty() -> "Nothing at a fixed time"
            mate.plansError.isNotEmpty() -> mate.plansError
            mate.plans == null -> "Checking your day…"
            else -> "Nothing planned"
        }, icon = I.calendar, lines = 1) { Sign(I.right, 18.dp, ui.soft) }
        val wide = with(LocalDensity.current) { ui.small.fontSize.toDp() } * if (look.clock24) 3.3f else 4.5f
        shown.forEachIndexed { i, plan ->
            val past = over(plan); val on = !plan.allDay && !past && plan.start <= minute
            Row(Modifier.fillMaxWidth().drawBehind {
                val x = wide.toPx() + 16.dp.toPx(); val y = size.height / 2; val r = 4.5.dp.toPx()
                if (i > 0) drawLine(ui.line, Offset(x, 0f), Offset(x, y - r - 3.dp.toPx()), 2.dp.toPx())
                if (i < shown.lastIndex) drawLine(ui.line, Offset(x, y + r + 3.dp.toPx()), Offset(x, size.height), 2.dp.toPx())
                if (on) drawCircle(plan.color.copy(alpha = .25f), r * 2, Offset(x, y))
                if (past) drawCircle(ui.faint, r - 1.dp.toPx(), Offset(x, y), alpha = .6f, style = Stroke(1.6.dp.toPx())) else drawCircle(plan.color, r, Offset(x, y))
            }.heightIn(min = 36.dp).padding(vertical = 4.dp), verticalAlignment = Alignment.CenterVertically) {
                Words(if (plan.allDay) "All day" else displayTime(plan.start, look.clock24), ui.small.copy(fontFeatureSettings = "tnum"), if (on) ui.accentInk else if (past) ui.faint else ui.soft, Modifier.width(wide), lines = 1)
                Spacer(Modifier.width(32.dp))
                Words(plan.title, ui.body.copy(fontWeight = FontWeight(if (on) 620 else 480)), if (past) ui.faint else ui.ink, Modifier.weight(1f), lines = 2)
                if (on) Words("Now", ui.tiny.copy(fontWeight = FontWeight(650)), ui.accentInk, Modifier.padding(start = 8.dp).background(ui.accentSoft, ui.pill).padding(horizontal = 9.dp, vertical = 3.dp))
            }
        }
        if (plans.size > shown.size) Words("${plans.size - shown.size} more", ui.small, ui.soft, Modifier.padding(start = wide + 32.dp, top = 2.dp))
    }
}

@Composable
private fun MonthCard(mate: Mate, day: LocalDate, open: () -> Unit) {
    val ui = ui; val look = ui.look
    val start = day.withDayOfMonth(1)
    val first = start.minusDays(Math.floorMod(start.dayOfWeek.value - look.weekStart, 7).toLong())
    val plans by produceState(emptyMap<LocalDate, List<Plan>>(), start, mate.plans, look) {
        value = withContext(Dispatchers.Default) { plansOn((0L until start.lengthOfMonth()).map(start::plusDays), mate.plans.orEmpty(), look) }
    }
    Column(Modifier.press(label = "Open calendar", deep = .985f, click = open).fillMaxWidth().card(ui).padding(horizontal = 14.dp, vertical = 16.dp), Arrangement.spacedBy(6.dp)) {
        Words(day.format(DateTimeFormatter.ofPattern("MMMM yyyy")), ui.head, modifier = Modifier.padding(start = 6.dp, bottom = 4.dp))
        Row { for (i in 0L..6L) Words(first.plusDays(i).format(DateTimeFormatter.ofPattern("EEE")), ui.tiny, ui.soft, Modifier.weight(1f), lines = 1, align = TextAlign.Center) }
        for (week in 0L..5L) {
            if (first.plusWeeks(week) > start.plusDays(start.lengthOfMonth() - 1L)) break
            Row {
                for (i in 0L..6L) {
                    val date = first.plusWeeks(week).plusDays(i); val here = date == day
                    Column(Modifier.weight(1f).heightIn(min = 40.dp), horizontalAlignment = Alignment.CenterHorizontally) {
                        if (date.month != day.month) return@Column
                        Box(Modifier.size(30.dp).then(if (here) Modifier.background(ui.primary, ui.pill) else Modifier), Alignment.Center) {
                            Words(date.dayOfMonth.toString(), ui.small.copy(fontWeight = FontWeight(if (here) 650 else 450)), if (here) ui.onAccent else if (date < day) ui.faint else ui.ink, lines = 1)
                        }
                        Row(Modifier.padding(top = 3.dp), Arrangement.spacedBy(3.dp)) {
                            for (color in plans[date].orEmpty().map { it.color }.distinct().take(3)) Box(Modifier.size(4.5.dp).background(if (date < day) color.copy(alpha = .4f) else color, CircleShape))
                        }
                    }
                }
            }
        }
    }
}

/** The star of Home: the character itself, its hello, and two ways to answer. */
@Composable
private fun Greeting(now: State<LocalDateTime>, modifier: Modifier = Modifier, call: () -> Unit, chat: () -> Unit) {
    val look = ui.look
    val hour by remember { derivedStateOf { now.value.hour } }
    val hello = remember(hour) { Native.obj("greeting", JSONObject().put("hour", hour)) }
    val face = ui.accentInk
    val height = when { lying -> 96.dp; look.hero == "small" -> 110.dp; look.hero == "large" -> 300.dp; else -> 200.dp }
    Column(modifier.fillMaxWidth().card(ui, fill = ui.tinted).padding(16.dp), horizontalAlignment = Alignment.CenterHorizontally) {
        Artwork("figure", Modifier.fillMaxWidth().height(height).drawBehind {
            val radius = size.minDimension / 2
            drawCircle(face, radius, alpha = .07f)
            repeat(60) { minute ->
                val hourMark = minute % 5 == 0
                val length = radius * if (hourMark) .11f else .045f
                rotate(minute * 6f) {
                    val start = Offset(center.x, center.y - radius)
                    drawLine(face, start, start + Offset(0f, length), (if (hourMark) 2.dp else 1.dp).toPx(), alpha = if (hourMark) .8f else .32f)
                }
            }
        }.press(label = "Open chat", deep = .97f, click = chat), 900, ContentScale.Fit, Alignment.Center, frame = false)
        Words(hello.getString("heading"), ui.title, modifier = Modifier.padding(top = 10.dp).fit(), lines = 1)
        Words(look.hello.ifBlank { hello.getString("line") }, ui.body, ui.ink.copy(alpha = .82f), lines = 4, align = TextAlign.Center)
        if (look.heroAsk || look.heroCall) Row(Modifier.padding(top = 13.dp), Arrangement.spacedBy(10.dp)) {
            if (look.heroAsk) Btn("Chat", Modifier.weight(1f), I.chat, main = true, onClick = chat)
            if (look.heroCall) Btn("Call $me", Modifier.weight(1f), I.call, onClick = call)
        }
    }
}
