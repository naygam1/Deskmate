package deskmate.phone

import android.provider.Settings as Sys
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.selected
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp

/** The parts of Settings: key, name, sign, and the group each belongs to. Other pages open them by key. */
private enum class Part(val title: String, val icon: I, val group: String) {
    themes("Themes", I.palette, "Look"), background("Background", I.image, "Look"), type("Text and movement", I.text, "Look"),
    home("Home", I.home, "Pages"), bar("Bar", I.bar, "Pages"), chat("Chat", I.chat, "Pages"), calendar("Calendar", I.calendar, "Pages"),
    voice("Voice", I.voice, "This app"), pc("PC", I.monitor, "This app"), connection("Connection", I.wifi, "This app");
}

@Composable
fun Settings(mate: Mate, nav: Nav, signOut: () -> Unit) {
    val ui = ui; val context = LocalContext.current; val change = softly()
    val list = rememberLazyListState()  // stays where it was while a part is open
    val part = Part.entries.find { it.name == nav.part }
    if (part != null) return key(part) {
        ListPage(part.title, back = { nav.part = null }) {
            item {
                Column(verticalArrangement = Arrangement.spacedBy(ui.gap)) {
                    when (part) {
                        Part.themes -> Themes(nav); Part.background -> Background(nav); Part.type -> Typography()
                        Part.home -> HomeOptions(); Part.bar -> BarOptions(); Part.chat -> ChatOptions(nav); Part.calendar -> CalendarOptions(nav)
                        Part.voice -> VoiceOptions(mate); Part.pc -> PcOptions(); Part.connection -> Connection(mate, nav)
                    }
                }
            }
        }
    }
    ListPage("Settings", state = list) {
        item {
            Row(Modifier.fillMaxWidth().feature(ui).padding(16.dp), Arrangement.spacedBy(14.dp), Alignment.CenterVertically) {
                Face(58.dp)
                Column(Modifier.weight(1f)) {
                    Words(me, ui.big, lines = 1)
                    Words(if (mate.reachable == false) "Your PC can’t be reached" else if (mate.api.via == "home") "At home, on your Wi-Fi" else "Away from home", ui.small, ui.soft)
                }
                Round(I.logout, "Sign out", size = 48.dp) { nav.ask("Sign out?", "Your chats and memories stay on your PC.", "Sign out", act = signOut) }
            }
        }
        for ((group, parts) in Part.entries.groupBy { it.group }) item(key = group) {
            Label(group)
            Lines(parts) { Line(it.title, about(it, mate), icon = it.icon, onClick = { nav.part = it.name }) { Sign(I.right, 18.dp, ui.soft) } }
        }
        item {
            Column(Modifier.fillMaxWidth(), horizontalAlignment = Alignment.CenterHorizontally) {
                Btn("Reset the look", icon = I.undo, quiet = true) { nav.ask("Reset the look?", "Colours, sizes and the order of pages go back to how they were at first.", "Reset") { change { Looks.reset() } } }
                Words("Deskmate ${context.packageManager.getPackageInfo(context.packageName, 0).versionName}", ui.small, ui.soft)
            }
        }
    }
}

/** What a part is set to now. */
@Composable
private fun about(part: Part, mate: Mate): String {
    val look = ui.look
    return when (part) {
        Part.themes -> THEMES.entries.find { look.wears(it.value) }?.key ?: "Your own"
        Part.background -> if (look.back == "glow") "A soft glow" else "Plain"
        Part.type -> "${FONTS[look.font] ?: "Phone's own"} · ${look.size}%"
        Part.home -> "${homeWidgets(look).size} cards"
        Part.bar -> barPages(look).joinToString { it.title }
        Part.chat -> "Bubbles, text size"
        Part.calendar -> "Starts with ${look.view}"
        Part.voice -> if (mate.speaks) "Answers are read out loud" else "Quiet"
        Part.pc -> "Screen quality"
        Part.connection -> mate.api.base.substringAfter("//")
    }
}

/** A card with a name above it. */
@Composable
private fun Group(title: String = "", body: @Composable ColumnScope.() -> Unit) = Column {
    if (title.isNotEmpty()) Label(title)
    Column(Modifier.fillMaxWidth().card(ui).padding(horizontal = 16.dp, vertical = 14.dp), Arrangement.spacedBy(12.dp), content = body)
}

@Composable
private fun Switch(title: String, key: String, hint: String = "") {
    Row(Modifier.fillMaxWidth().heightIn(min = 48.dp), Arrangement.spacedBy(12.dp), Alignment.CenterVertically) {
        Column(Modifier.weight(1f)) { Words(title); if (hint.isNotEmpty()) Words(hint, ui.small, ui.soft) }
        Toggle(ui.look.all[key] as Boolean, title) { Looks.set(key to it) }
    }
}

@Composable
private fun SliderOption(title: String, key: String, range: IntRange, step: Int = 1, show: (Int) -> String = Int::toString) {
    val value = ui.look.all[key] as Int
    Column {
        Row(Modifier.fillMaxWidth(), Arrangement.SpaceBetween) { Words(title); Words(show(value), ui.head.copy(fontFeatureSettings = "tnum"), ui.accentInk) }
        Slide(value, range, title, step = step) { Looks.set(key to it) }
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun Options(title: String, key: String, values: List<String>, name: (String) -> String = { value -> value.replaceFirstChar { it.uppercase() } }) {
    val selected = ui.look.all[key]
    Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
        if (title.isNotEmpty()) Words(title)
        if (key != "font" && values.size <= 4) Segments(values.map { it to name(it) }, selected, Modifier.fillMaxWidth()) { Looks.set(key to it as Any) }
        else FlowRow(horizontalArrangement = Arrangement.spacedBy(7.dp), verticalArrangement = Arrangement.spacedBy(7.dp)) {
            for (value in values) Chip(name(value), on = selected == value, font = if (key == "font") fontOf(value) else null) { Looks.set(key to value) }
        }
    }
}

@Composable
private fun Arrange(key: String, options: Map<String, String>, active: List<String>, range: IntRange) {
    fun save(next: List<String>) = Looks.set(key to next.joinToString(" "))
    fun move(from: Int, to: Int) = save(active.toMutableList().apply { add(to, removeAt(from)) })
    Column {
        active.forEachIndexed { i, value -> key(value) {
            val name = options.getValue(value)
            Row(Modifier.fillMaxWidth().heightIn(min = 48.dp), verticalAlignment = Alignment.CenterVertically) {
                Words(name, modifier = Modifier.weight(1f), lines = 1)
                Round(I.up, "Move $name up", bare = true, enabled = i > 0) { move(i, i - 1) }
                Round(I.down, "Move $name down", bare = true, enabled = i < active.lastIndex) { move(i, i + 1) }
                Round(I.minus, "Hide $name", bare = true, tint = ui.bad, enabled = active.size > range.first) { save(active - value) }
            }
        } }
        val more = options.filterKeys { it !in active }
        if (more.isNotEmpty()) Words(if (active.size >= range.last) "It's full. Take one out first." else "Not shown", ui.small, ui.soft, Modifier.padding(top = 10.dp, bottom = 2.dp))
        for ((value, name) in more) key(value) {
            Row(Modifier.fillMaxWidth().heightIn(min = 48.dp), verticalAlignment = Alignment.CenterVertically) {
                Words(name, color = ui.soft, modifier = Modifier.weight(1f), lines = 1)
                Round(I.plus, "Show $name", bare = true, tint = ui.accentInk, enabled = active.size < range.last) { save(active + value) }
            }
        }
    }
}

@Composable
private fun Themes(nav: Nav) {
    val ui = ui; val change = softly(); val look = ui.look
    Segments(listOf("auto" to "Auto", "light" to "Light", "dark" to "Dark"), look.mode, Modifier.fillMaxWidth()) { change { Looks.set("mode" to it) } }
    Group {
        for (row in THEMES.entries.chunked(3)) Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
            for ((name, theme) in row) Mini(name, remember(name) { Ui(Look(DEFAULTS + theme), theme["mode"] == "dark") }, look.wears(theme), Modifier.weight(1f)) { change { Looks.wear(theme) } }
        }
    }
    Group("Accent") { Swatches(look.accent, "Accent", nav) { Looks.set("accent" to it) } }
    Group("Yours") {
        for ((name, saved) in Looks.saved) Line(name, icon = I.palette, tint = colour(saved.accent), onClick = { change { Looks.wear(saved.all) } }) {
            Round(I.trash, "Delete $name", bare = true) { nav.ask("Delete this look?", name, "Delete") { Looks.drop(name) } }
        }
        Btn("Keep how it looks now", Modifier.fillMaxWidth(), I.plus) {
            nav.show { close ->
                var name by remember { mutableStateOf("") }; val taken = Looks.saved.any { it.first == name.trim() }
                Words("What do we call it?", ui.big)
                Entry(name, { name = it }, "Its name")
                if (taken) Words("You already have one with that name.", ui.small, ui.bad)
                Btn("Keep", Modifier.fillMaxWidth(), main = true, enabled = name.isNotBlank() && !taken) { Looks.keep(name.trim()); close() }
            }
        }
    }
}

/** The app as it would be in another theme, very small. */
@Composable
private fun Mini(name: String, its: Ui, on: Boolean, modifier: Modifier, pick: () -> Unit) {
    val ui = ui
    Column(modifier.press(role = Role.RadioButton, deep = .95f, click = pick).semantics(mergeDescendants = true) { selected = on }, Arrangement.spacedBy(6.dp), Alignment.CenterHorizontally) {
        Canvas(Modifier.fillMaxWidth().aspectRatio(.86f).border(2.dp, if (on) ui.accent else ui.line, RoundedCornerShape(16.dp)).padding(if (on) 5.dp else 2.dp).clip(RoundedCornerShape(if (on) 11.dp else 14.dp))) {
            val u = size.width / 100; val round = CornerRadius(minOf(its.look.round * .42f, 11f) * u)
            fun card(x: Float, y: Float, w: Float, h: Float, fill: Color) = drawRoundRect(fill, Offset(x * u, y * u), Size(w * u, h * u), round)
            drawRect(its.page)
            its.glows.zip(listOf(Offset(0f, 0f), Offset(size.width, size.height), Offset(size.width, 0f))).forEach { (glow, at) -> drawCircle(Brush.radialGradient(listOf(glow, glow.copy(alpha = 0f)), at, size.width * .9f), size.width * .9f, at) }
            card(9f, 10f, 40f, 8f, its.ink)
            card(9f, 27f, 82f, 30f, its.solid); drawCircle(its.primary, 8 * u, Offset(23 * u, 42 * u)); card(37f, 35f, 34f, 5f, its.ink); card(37f, 45f, 24f, 4f, its.soft)
            card(9f, 63f, 38f, 24f, its.solid.mix(its.amber, .3f)); card(53f, 63f, 38f, 24f, its.tinted)
            drawRoundRect(its.solid, Offset(20 * u, 95 * u), Size(60 * u, 13 * u), CornerRadius(7 * u)); drawCircle(its.accent, 4 * u, Offset(32 * u, 101.5f * u)); drawCircle(its.faint, 3 * u, Offset(50 * u, 101.5f * u)); drawCircle(its.faint, 3 * u, Offset(68 * u, 101.5f * u))
        }
        Words(name, ui.small.copy(fontWeight = FontWeight(if (on) 650 else 480)), if (on) ui.accentInk else ui.ink, Modifier.fit(), lines = 1)
    }
}

@Composable
private fun Background(nav: Nav) {
    val ui = ui
    Group {
        Options("", "back", listOf("glow", "plain"))
        if (ui.look.back == "glow") Switch("The glow drifts slowly", "drift")
    }
    Group("Tint") {
        Swatches(ui.look.tint, "Tint", nav) { Looks.set("tint" to it) }
        SliderOption("Strength", "tintAmount", 0..100) { "$it%" }
    }
    Group("Cards") {
        SliderOption("See-through", "glass", 0..100) { "$it%" }
        SliderOption("Shadows", "shadow", 0..100) { "$it%" }
        SliderOption("Round corners", "round", 0..36)
        Switch("Thin outlines", "lines")
    }
}

@Composable
private fun Typography() {
    Group("Text") {
        Options("Font", "font", FONTS.keys.toList(), FONTS::getValue)
        SliderOption("Size", "size", 85..125, 5) { "$it%" }
        Options("Weight", "weight", listOf("light", "normal", "strong"))
        Options("Space around things", "room", listOf("tight", "normal", "roomy"))
    }
    Group("Movement") {
        Options("How things move", "motion", listOf("off", "quick", "smooth", "bouncy"))
        Options("From page to page", "change", listOf("none", "fade", "slide"))
        Switch("Small clicks under your finger", "buzz")
    }
}

@Composable
private fun HomeOptions() {
    val ui = ui; val active = homeWidgets(ui.look)
    Group("Cards") { Arrange("widgets", widgets, active, 0..widgets.size) }
    Group("Greeting") {
        Options("", "hero", listOf("off", "small", "medium", "large"))
        if (ui.look.hero != "off") {
            Entry(ui.look.hello, { Looks.set("hello" to it) }, "Your own greeting")
            Switch("Chat button", "heroAsk")
            Switch("Call button", "heroCall")
        }
    }
}

@Composable
private fun BarOptions() {
    Group("Pages in the bar") { Arrange("tabs", Spot.entries.associate { it.name to it.title }, barPages(ui.look).map { it.name }, 1..5) }
    Group {
        Options("The app opens with", "start", Spot.entries.map { it.name }) { Spot.valueOf(it).title }
        Switch("The bar floats", "barFloat")
        Switch("Names below the signs", "barNames")
    }
}

@Composable
private fun ChatOptions(nav: Nav) {
    val ui = ui; val look = ui.look
    val style = ui.body.copy(fontSize = look.chatSize.sp); val round = RoundedCornerShape(look.bubbleRound.dp)
    Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {  // what the choices below do
        for ((mine, text) in listOf(false to "You changed something.", true to "I like it better this way.")) {
            val own = (if (mine) look.mine else look.hers).takeIf { it.isNotEmpty() }?.let(::colour)
            val fill = own ?: if (mine) ui.accent else ui.card
            Row(Modifier.fillMaxWidth(), Arrangement.spacedBy(8.dp, if (mine) Alignment.End else Alignment.Start), Alignment.Bottom) {
                if (!mine && look.faces) Face(30.dp)
                Words(text, style, if (own == null && !mine) ui.ink else fill.words(), Modifier.background(fill, round).padding(horizontal = 14.dp, vertical = 9.dp))
            }
        }
    }
    Group("Bubbles") {
        Options("", "bubble", listOf("soft", "solid", "round"))
        Switch("$me’s face next to the messages", "faces")
        SliderOption("Round corners", "bubbleRound", 0..30)
        SliderOption("Text size", "chatSize", 12..24)
        for ((key, label) in listOf("mine" to "Yours", "hers" to me)) Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
            Row(Modifier.fillMaxWidth(), Arrangement.SpaceBetween, Alignment.CenterVertically) { Words(label); Chip("Like the theme", on = (look.all[key] as String).isEmpty()) { Looks.set(key to "") } }
            Swatches(look.all[key] as String, label, nav) { Looks.set(key to it) }
        }
    }
    Group("Writing") {
        Switch("Quick replies", "quick", "Small suggestions above the keyboard")
        Switch("Enter sends", "enterSends", "Off: Enter starts a new line")
    }
}

@Composable
private fun CalendarOptions(nav: Nav) {
    val ui = ui; val hidden = ui.look.hideKinds.split(" ").filter { it.isNotBlank() }
    Group {
        Options("Starts with", "view", listOf("List", "Day", "3 Days", "Week", "Month"))
        Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
            Words("The week begins on")
            Segments(listOf(1 to "Monday", 6 to "Saturday", 0 to "Sunday"), ui.look.weekStart, Modifier.fillMaxWidth()) { Looks.set("weekStart" to it) }
        }
        Switch("24-hour clock", "clock24")
        Switch("Weekends in the week", "weekends")
        Switch("Names in the month", "monthNames", "Off: dots, and the day below")
    }
    Group("Hours") {
        SliderOption("Starts at", "dayStart", 0..23) { displayTime(it * 60, ui.look.clock24) }
        SliderOption("Height of an hour", "hourHeight", 36..96)
    }
    Group("Kinds") {
        for (kind in KINDS + "Reminders") Column {
            Row(Modifier.fillMaxWidth().heightIn(min = 48.dp), Arrangement.SpaceBetween, Alignment.CenterVertically) {
                Words(kind)
                Toggle(kind !in hidden, "Show $kind") { show -> Looks.set("hideKinds" to (if (show) hidden - kind else hidden + kind).joinToString(" ")) }
            }
            if (kind in KINDS && kind !in hidden) Swatches(ui.look.all.getValue(kind) as String, kind, nav) { Looks.set(kind to it) }
        }
        Switch("Strong colours", "solidEvents")
    }
}

@Composable
private fun VoiceOptions(mate: Mate) {
    Lines(listOf(0)) { Line("Read answers out loud", "In $me’s voice, made by your PC", icon = I.voice) { Toggle(mate.speaks, "Read answers out loud", change = mate::speakReplies) } }
}

@Composable
private fun PcOptions() {
    val store = prefs(LocalContext.current)
    var preset by remember { mutableIntStateOf(store.getInt("screen_quality", 1)) }
    Group("Remote screen") {
        Segments(QUALITY.mapIndexed { i, q -> i to q.first }, preset, Modifier.fillMaxWidth()) { preset = it; store.edit().putInt("screen_quality", it).apply() }
        Words("Saver is quick on a slow line, Sharp is easy to read.", ui.small, ui.soft)
    }
}

@Composable
private fun Connection(mate: Mate, nav: Nav) {
    val api = mate.api; val store = prefs(LocalContext.current)
    Lines(listOf(Triple("url", "At home", I.home), Triple("away", "Away", I.wifi))) { (key, label, icon) ->
        var address by remember { mutableStateOf(if (key == "url") api.base else api.away) }
        Line(label, address.ifBlank { "None" }, icon = icon, onClick = {
            nav.show { close ->
                var text by remember { mutableStateOf(address) }
                Words(if (key == "url") "Your PC’s address" else "Your PC’s address when you’re away", ui.big)
                if (key == "away") Words("Only if you use something like Tailscale. At home the first one is used.", ui.small, ui.soft)
                Entry(text, { text = it }, "192.168.…", keyboard = KeyboardType.Uri)
                Btn("Save", Modifier.fillMaxWidth(), main = true, enabled = key == "away" || text.isNotBlank()) {
                    address = address(text)
                    if (key == "url") api.base = address else api.away = address
                    store.edit().putString(key, address).apply()
                    mate.refresh("status"); close()
                }
            }
        }) { Sign(I.right, 18.dp, ui.soft) }
    }
}
