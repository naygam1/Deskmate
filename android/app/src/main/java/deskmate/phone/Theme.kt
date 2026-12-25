package deskmate.phone

import android.app.Activity
import android.content.Context
import android.content.SharedPreferences
import android.graphics.Bitmap
import android.os.Handler
import android.os.Looper
import android.view.PixelCopy
import androidx.compose.animation.core.Animatable
import androidx.compose.animation.core.CubicBezierEasing
import androidx.compose.animation.core.FiniteAnimationSpec
import androidx.compose.animation.core.LinearEasing
import androidx.compose.animation.core.snap
import androidx.compose.animation.core.spring
import androidx.compose.animation.core.tween
import androidx.compose.foundation.Image
import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.text.selection.LocalTextSelectionColors
import androidx.compose.foundation.text.selection.TextSelectionColors
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.ImageBitmap
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.graphics.colorspace.ColorSpaces
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.graphics.lerp
import androidx.compose.ui.hapticfeedback.HapticFeedback
import androidx.compose.ui.hapticfeedback.HapticFeedbackType
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalHapticFeedback
import androidx.compose.ui.platform.LocalView
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.DeviceFontFamilyName
import androidx.compose.ui.text.font.Font
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.em
import androidx.compose.ui.unit.sp
import androidx.core.view.WindowCompat
import org.json.JSONArray
import org.json.JSONObject

// How the app looks: every choice, the ready-made themes (the same twelve as on the PC), and what follows from them.

val DEFAULTS: Map<String, Any> = linkedMapOf(
    "mode" to "auto", "accent" to "#0a7aff", "tint" to "#a9d4ff", "tintAmount" to 50,
    "back" to "glow", "drift" to false,
    "glass" to 30, "shadow" to 50, "lines" to false,
    "font" to "", "size" to 100, "weight" to "normal", "round" to 22, "room" to "normal",
    "motion" to "smooth", "change" to "fade", "buzz" to true,
    "tabs" to "home chat calendar notes", "barFloat" to true, "barNames" to true, "start" to "home",
    "hero" to "medium", "heroAsk" to true, "heroCall" to true, "hello" to "", "widgets" to "today2 reminders2 pc1 memories1 month3",
    "bubble" to "soft", "mine" to "", "hers" to "", "bubbleRound" to 18, "chatSize" to 16, "faces" to true, "quick" to true, "enterSends" to true,
    "view" to "3 Days", "weekStart" to 1, "clock24" to true, "hourHeight" to 56, "dayStart" to 8, "weekends" to true, "solidEvents" to false, "monthNames" to false, "hideKinds" to "",
    "Personal" to "#d9668b", "Class" to "#3b82f0", "Work" to "#9a6bdc", "Gym" to "#34b36a", "Other" to "#e6982e",
)
val KINDS = listOf("Personal", "Class", "Work", "Gym", "Other")

val THEMES: Map<String, Map<String, Any>> by lazy {
    val themes = Native.design.getJSONArray("themes")
    (0 until themes.length()).associate { index ->
        val theme = themes.getJSONArray(index)
        val fields = theme.getJSONObject(1)
        theme.getString(0) to fields.keys().asSequence().associateWith { fields.get(it) }
    }
}
val ACCENTS: List<String> by lazy {
    val values = Native.design.getJSONArray("accents")
    (0 until values.length()).map(values::getString)
}
fun fontOf(name: String): FontFamily = if (name.isEmpty()) FontFamily.Default
    else FontFamily(listOf(300, 400, 500, 600, 700).map { Font(DeviceFontFamilyName(name), FontWeight(it)) })

val FONTS = linkedMapOf("" to "Phone's own", "serif" to "Book", "casual" to "Handwritten", "cursive" to "Script", "monospace" to "Typewriter", "sans-serif-condensed" to "Narrow")

class Look(val all: Map<String, Any>) {
    val barPages: List<Spot> by lazy {
        val pages = Native.list("tabs", JSONObject().put("tabs", tabs))
        (0 until pages.length()).map { Spot.valueOf(pages.getString(it)) }
    }
    val mode: String by all; val accent: String by all; val tint: String by all; val tintAmount: Int by all
    val back: String by all; val drift: Boolean by all
    val glass: Int by all; val shadow: Int by all; val lines: Boolean by all
    val font: String by all; val size: Int by all; val weight: String by all; val round: Int by all; val room: String by all
    val motion: String by all; val change: String by all; val buzz: Boolean by all
    val tabs: String by all; val barFloat: Boolean by all; val barNames: Boolean by all; val start: String by all
    val hero: String by all; val heroAsk: Boolean by all; val heroCall: Boolean by all
    val hello: String by all; val widgets: String by all
    val bubble: String by all; val mine: String by all; val hers: String by all; val bubbleRound: Int by all; val chatSize: Int by all
    val faces: Boolean by all; val quick: Boolean by all; val enterSends: Boolean by all
    val view: String by all; val weekStart: Int by all; val clock24: Boolean by all; val hourHeight: Int by all; val dayStart: Int by all
    val weekends: Boolean by all; val solidEvents: Boolean by all; val monthNames: Boolean by all; val hideKinds: String by all

    /** The colour of one kind of event. */
    fun kind(name: String): Color = colour((all[name.takeIf { it in KINDS }] ?: all.getValue("Personal")) as String)
    fun wears(some: Map<String, Any>) = some.all { (key, value) -> all[key] == value || key == "mode" && mode == "auto" }
}

/** A saved look on top of [usual]. A value that is missing, or not the kind of thing it should be, is left as usual. */
fun lookFrom(text: String?, usual: Map<String, Any> = DEFAULTS): Look {
    val saved = runCatching { JSONObject(text ?: "{}") }.getOrDefault(JSONObject())
    return Look(usual.mapValues { (key, value) -> saved.opt(key)?.takeIf { it::class == value::class } ?: value })
}

/** The look you have on now, and the ones you kept. Both live in the app's own settings. */
object Looks {
    var now by mutableStateOf(Look(DEFAULTS)); private set
    var saved by mutableStateOf(listOf<Pair<String, Look>>()); private set
    private lateinit var store: SharedPreferences
    private var usual = DEFAULTS

    fun open(context: Context) {
        store = prefs(context)
        usual = DEFAULTS + ("clock24" to android.text.format.DateFormat.is24HourFormat(context))
        now = lookFrom(store.getString("look", null), usual)
        val kept = runCatching { JSONArray(store.getString("looks", "[]")) }.getOrDefault(JSONArray())
        saved = (0 until kept.length()).mapNotNull { kept.optJSONObject(it) }.map { it.optString("name") to lookFrom(it.optString("look"), usual) }
    }
    fun set(vararg changes: Pair<String, Any>) = wear(changes.toMap())
    fun wear(changes: Map<String, Any>) {
        now = Look(now.all + changes)
        store.edit().putString("look", JSONObject(now.all).toString()).apply()
    }
    fun reset() = wear(usual)
    fun keep(name: String) = keepAll(saved.filter { it.first != name } + (name to now))
    fun drop(name: String) = keepAll(saved.filter { it.first != name })
    private fun keepAll(list: List<Pair<String, Look>>) {
        saved = list
        store.edit().putString("looks", JSONArray(list.map { JSONObject().put("name", it.first).put("look", JSONObject(it.second.all).toString()) }).toString()).apply()
    }
}

// ------------------------------------------------------------------ colours

fun colour(hex: String): Color = runCatching { Color(android.graphics.Color.parseColor(hex)) }.getOrDefault(Color(0xFFB4446C))
fun hex(color: Color): String = "#%02x%02x%02x".format((color.red * 255 + .5f).toInt(), (color.green * 255 + .5f).toInt(), (color.blue * 255 + .5f).toInt())

/** [share] of [over] mixed into this colour, the way eyes see it (Oklab). */
fun Color.mix(over: Color, share: Float): Color = lerp(this, over, share.coerceIn(0f, 1f))
fun Color.lightness(): Float = convert(ColorSpaces.Oklab).red
private fun Color.light(change: (Float) -> Float): Color = convert(ColorSpaces.Oklab).let { Color(change(it.red), it.green, it.blue, 1f, ColorSpaces.Oklab).convert(ColorSpaces.Srgb) }
private fun Color.turn(degrees: Float): Color = convert(ColorSpaces.Oklab).let {
    val a = Math.toRadians(degrees.toDouble()); val c = Math.cos(a).toFloat(); val s = Math.sin(a).toFloat()
    Color(it.red, it.green * c - it.blue * s, it.green * s + it.blue * c, 1f, ColorSpaces.Oklab).convert(ColorSpaces.Srgb)
}
/** The colour this one melts into: warm ones turn towards pink and violet, cool ones the other way round. */
private fun Color.partner(): Color {
    val lab = convert(ColorSpaces.Oklab)
    val hue = (Math.toDegrees(Math.atan2(lab.blue.toDouble(), lab.green.toDouble())) + 360) % 360
    return turn(if (hue in 118.0..325.0) 34f else -34f).light { it + .05f }
}
/** Black or white words, whichever reads better on this colour. */
fun Color.words(): Color = if (lightness() < .71f) Color.White else Color(0xFF1B1B1D)

private val EASE = CubicBezierEasing(.2f, .8f, .2f, 1f)

/** The look, worked out: colours, sizes, type and movement. */
@Immutable
class Ui(val look: Look, val dark: Boolean) {
    private val pick = colour(look.accent)
    private val plain = look.back == "plain"
    val tint = colour(look.tint).let { if (dark) it.light { l -> minOf(l, .48f) } else it }  // a light one would shine through white words
    val share = look.tintAmount / 100f
    val page = (if (dark) Color(0xFF161618) else Color(0xFFF8F8FA)).mix(tint, share * when { dark && plain -> 1f; dark -> .34f; plain -> .6f; else -> .42f })
    val solid = (if (dark) Color(0xFF262629) else Color.White).mix(tint, share * if (dark) .16f else .07f)
    val card = solid.copy(alpha = 1 - look.glass / 100f * .75f)
    val float = solid.copy(alpha = .96f)
    /** The bar at the bottom, with what is behind it out of focus. */
    val glass = solid.copy(alpha = 1 - look.glass / 100f * .8f)
    /** Shadows, lines, fills and quiet words take a little of the tint, so nothing looks dirty grey. */
    val shadow = if (dark) Color.Black else tint.light { .32f }
    val ink = if (dark) Color(0xFFF5F5F7) else Color(0xFF1D1D1F).mix(shadow, .12f)
    val soft = if (dark) Color(0xFFB0B1B9).mix(tint, .1f) else Color(0xFF62626A).mix(shadow, .35f)
    val faint = if (dark) Color(0xFF93939C).mix(tint, .08f) else Color(0xFF82828B).mix(shadow, .22f)
    private val wash = if (dark) Color.White.mix(tint, .25f) else shadow
    val line = wash.copy(alpha = if (dark) .11f else .13f)
    val fill = wash.copy(alpha = if (dark) .08f else .065f)
    val fillMore = wash.copy(alpha = if (dark) .17f else .14f)
    val shine = Color.White.copy(alpha = if (dark) .1f else .85f)
    val accent = pick.light { if (dark) maxOf(it, .6f) else minOf(it, .8f) }
    val accentInk = pick.light { if (dark) maxOf(it, .78f) else minOf(it, .5f) }
    val onAccent = accent.words()
    val accentSoft = accent.copy(alpha = if (dark) .22f else .13f)
    /** The ground of a chip that is not chosen. */
    val chip = accent.copy(alpha = if (dark) .16f else .09f)
    val partner = accent.partner()
    val grad = Brush.linearGradient(listOf(accent, partner))
    val tinted = solid.mix(accent, if (dark) .12f else .07f)
    val bad = if (dark) Color(0xFFFF6B72) else Color(0xFFD02B3C)
    val good = Color(0xFF34C759)
    val amber = if (dark) Color(0xFFFFBE4A) else Color(0xFFF0A01C); val green = if (dark) Color(0xFF45D08A) else Color(0xFF2CB56F)
    val blue = if (dark) Color(0xFF6AA8FF) else Color(0xFF3C8AF0); val violet = if (dark) Color(0xFFB294FF) else Color(0xFF8D69E6)
    /** A tone as ink on its own soft colour. */
    fun inkOf(tone: Color) = tone.light { if (dark) maxOf(it, .8f) else minOf(it, .53f) }
    val glows = listOf(tint.copy(alpha = minOf(1f, share * 1.5f)), accent.copy(alpha = share * .5f), tint.turn(45f).copy(alpha = share))

    val r = look.round.dp; val mid = r * .7f; val low = r * .46f
    val room = when (look.room) { "tight" -> .76f; "roomy" -> 1.24f; else -> 1f }
    val gap = 14.dp * room

    private val family = fontOf(look.font)
    private val extra = when (look.weight) { "light" -> -100; "strong" -> 100; else -> 0 }
    fun words(size: Float, weight: Int = 400, tight: Float = 0f, line: Float = 1.3f) = TextStyle(fontFamily = family, fontSize = (size * look.size / 100).sp,
        fontWeight = FontWeight((weight + extra).coerceIn(300, 800)), letterSpacing = tight.em, lineHeight = line.em)
    val title = words(28f, 700, -.02f, 1.15f)
    val big = words(21f, 650, -.015f, 1.2f)
    val head = words(16f, 600, -.005f)
    val body = words(16f)
    val small = words(13.5f)
    val tiny = words(11.5f, 500)
    /** Big light numbers for times; use copy(fontSize = …) for other sizes. */
    val clock = words(46f, 300, -.045f, 1.05f).copy(fontFeatureSettings = "tnum")

    val pace = when (look.motion) { "off" -> 0f; "quick" -> .6f; "bouncy" -> 1.15f; else -> 1f }
    /** For things that move. */
    fun <T> move(ms: Int = 340): FiniteAnimationSpec<T> = when (look.motion) {
        "off" -> snap()
        "bouncy" -> spring(.62f, 420f)
        else -> tween((ms * pace).toInt(), easing = EASE)
    }
    /** For small things that answer a touch: a hair past, and back. */
    fun <T> spring(): FiniteAnimationSpec<T> = if (pace == 0f) snap() else spring(.6f, 520f)
    /** For things that fade or change colour; these never bounce. */
    fun <T> fade(ms: Int = 200): FiniteAnimationSpec<T> = if (pace == 0f) snap() else tween((ms * pace).toInt(), easing = LinearEasing)
}

val LocalUi = compositionLocalOf { Ui(Look(DEFAULTS), false) }
val ui: Ui @Composable @ReadOnlyComposable get() = LocalUi.current

@Composable
fun AppTheme(content: @Composable () -> Unit) {
    val look = Looks.now
    val dark = look.mode == "dark" || look.mode == "auto" && isSystemInDarkTheme()
    val worn = remember(look, dark) { Ui(look, dark) }
    SystemSigns(!dark)
    CompositionLocalProvider(LocalUi provides worn, LocalTextSelectionColors provides TextSelectionColors(worn.accent, worn.accent.copy(alpha = .3f)),
        LocalHapticFeedback provides if (look.buzz) LocalHapticFeedback.current else Still, content = content)
}

/** The clock and battery at the top stay readable, whatever the phone itself uses. */
@Composable
fun SystemSigns(black: Boolean) {
    val view = LocalView.current
    LaunchedEffect(black) {
        val window = (view.context as? Activity)?.window ?: return@LaunchedEffect
        WindowCompat.getInsetsController(window, view).run { isAppearanceLightStatusBars = black; isAppearanceLightNavigationBars = black }
    }
}

/** With touch feedback turned off, a long press stays silent too. */
private object Still : HapticFeedback { override fun performHapticFeedback(hapticFeedbackType: HapticFeedbackType) {} }

// ------------------------------------------------------------------ changing the look softly

private var ghost by mutableStateOf<ImageBitmap?>(null)

/** Changes the look softly: a picture of the old one fades away over the new one. */
fun Activity.gently(change: () -> Unit) {
    val view = window.decorView
    if (Looks.now.motion == "off" || view.width == 0) return change()
    val picture = Bitmap.createBitmap(view.width, view.height, Bitmap.Config.ARGB_8888)
    runCatching {
        PixelCopy.request(window, picture, { if (it == PixelCopy.SUCCESS) ghost = picture.asImageBitmap(); change() }, Handler(Looper.getMainLooper()))
    }.onFailure { change() }
}

@Composable
fun Ghost() {
    val picture = ghost ?: return
    val left = remember(picture) { Animatable(1f) }
    LaunchedEffect(picture) {
        withFrameNanos { }  // the new look has been drawn under it
        left.animateTo(0f, tween(320))
        if (ghost === picture) ghost = null
    }
    Image(picture, null, Modifier.fillMaxSize().graphicsLayer { alpha = left.value }, contentScale = ContentScale.FillBounds)
}
