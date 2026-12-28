package deskmate.phone

import android.graphics.BlurMaskFilter
import androidx.compose.animation.AnimatedContent
import androidx.compose.animation.animateColorAsState
import androidx.compose.animation.core.LinearEasing
import androidx.compose.animation.core.RepeatMode
import androidx.compose.animation.core.animateFloat
import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.animation.core.infiniteRepeatable
import androidx.compose.animation.core.rememberInfiniteTransition
import androidx.compose.animation.core.spring
import androidx.compose.animation.core.tween
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.animation.scaleIn
import androidx.compose.animation.scaleOut
import androidx.compose.animation.togetherWith
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.combinedClickable
import androidx.compose.foundation.gestures.Orientation
import androidx.compose.foundation.gestures.detectDragGestures
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.foundation.gestures.draggable
import androidx.compose.foundation.gestures.rememberDraggableState
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.interaction.collectIsFocusedAsState
import androidx.compose.foundation.interaction.collectIsPressedAsState
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyItemScope
import androidx.compose.foundation.lazy.LazyListScope
import androidx.compose.foundation.lazy.LazyListState
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.selection.toggleable
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicText
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.alpha
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.drawBehind
import androidx.compose.ui.draw.drawWithCache
import androidx.compose.ui.draw.drawWithContent
import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Rect
import androidx.compose.ui.geometry.RoundRect
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.*
import androidx.compose.ui.graphics.drawscope.DrawScope
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.drawscope.clipPath
import androidx.compose.ui.graphics.drawscope.clipRect
import androidx.compose.ui.graphics.drawscope.drawIntoCanvas
import androidx.compose.ui.hapticfeedback.HapticFeedbackType
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.layout.Layout
import androidx.compose.ui.layout.layout
import androidx.compose.ui.layout.onSizeChanged
import androidx.compose.ui.platform.LocalConfiguration
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.platform.LocalHapticFeedback
import androidx.compose.ui.semantics.ProgressBarRangeInfo
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.progressBarRangeInfo
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.setProgress
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardCapitalization
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.text.input.VisualTransformation
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Constraints
import androidx.compose.ui.unit.Density
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.LayoutDirection
import androidx.compose.ui.unit.dp
import androidx.compose.ui.util.lerp
import kotlin.math.roundToInt

// The pieces every page is made of. They all follow the look.

/** True on the page you are looking at. Pages that wait their turn stop moving and ticking. */
val LocalShown = compositionLocalOf { true }
/** How much of the bottom is covered by the bar, so lists can end above it. */
val LocalBottom = compositionLocalOf { 0.dp }

@Composable
fun Words(text: String, style: TextStyle = ui.body, color: Color = ui.ink, modifier: Modifier = Modifier, lines: Int = Int.MAX_VALUE, align: TextAlign = TextAlign.Unspecified) =
    BasicText(text, modifier, style.copy(color = color, textAlign = align), overflow = TextOverflow.Ellipsis, maxLines = lines)

/** The outline of buttons, chips and switches. */
val Ui.pill: Shape get() = CircleShape
/** The ground of something to press. */
fun Modifier.pill(ui: Ui, fill: Brush): Modifier = clip(ui.pill).background(fill)

/** For a short word on a button or tab: with big text on a small phone it gets a little smaller instead of being cut. [keep]: what is below stays where it is. */
fun Modifier.fit(keep: Boolean = false): Modifier = layout { words, room ->
    val wide = words.maxIntrinsicWidth(Constraints.Infinity)
    val k = if (room.hasBoundedWidth && wide > room.maxWidth) maxOf(.72f, room.maxWidth / wide.toFloat()) else 1f
    val it = words.measure(Constraints(maxWidth = if (k < 1f) (room.maxWidth / k).toInt() else room.maxWidth))
    layout(minOf((it.width * k).roundToInt(), room.maxWidth), if (keep) it.height else (it.height * k).roundToInt()) { it.placeWithLayer(0, if (keep) (it.height * (1 - k) / 2).roundToInt() else 0) { scaleX = k; scaleY = k; transformOrigin = TransformOrigin(0f, 0f) } }
}

// ------------------------------------------------------------------ surfaces

/** A light tick under the finger, unless it is turned off. */
@Composable
fun tick(): () -> Unit {
    val feel = LocalHapticFeedback.current
    return { feel.performHapticFeedback(HapticFeedbackType.TextHandleMove) }
}

/** Something you press: it gives a little under the finger and springs back. */
@OptIn(androidx.compose.foundation.ExperimentalFoundationApi::class)
@Composable
fun Modifier.press(enabled: Boolean = true, label: String? = null, role: Role? = Role.Button, deep: Float = .96f, holdLabel: String? = null, hold: (() -> Unit)? = null, click: () -> Unit): Modifier {
    val source = remember { MutableInteractionSource() }
    val down by source.collectIsPressedAsState()
    val scale by animateFloatAsState(if (down && ui.pace > 0) deep else 1f, spring(.62f, 900f), label = "press")
    val tick = tick()
    return graphicsLayer { scaleX = scale; scaleY = scale }
        .combinedClickable(source, null, enabled, label, role, holdLabel, hold) { tick(); click() }
}

internal fun softPaint(alpha: Float, blur: Float, tone: Color = Color.Black) = Paint().apply {
    color = tone.copy(alpha = alpha.coerceIn(0f, .75f))
    asFrameworkPaint().maskFilter = BlurMaskFilter(blur, BlurMaskFilter.Blur.NORMAL)
}

/** A card: its colour, a soft shadow that never shows through it, and a thin light along its top edge. */
fun Modifier.card(ui: Ui, radius: Dp = ui.r, fill: Color = ui.card, lift: Float = 1f): Modifier = drawWithCache {
    val r = minOf(radius.toPx(), size.minDimension / 2)
    val shape = Path().apply { addRoundRect(RoundRect(0f, 0f, size.width, size.height, CornerRadius(r))) }
    val strength = ui.look.shadow / 50f * lift * if (ui.dark) 2.2f else 1f
    val near = softPaint(.065f * strength, 1.5.dp.toPx(), ui.shadow); val far = softPaint(.15f * strength, 17.dp.toPx(), ui.shadow)
    val line = Stroke(1.dp.toPx()); val half = line.width / 2
    val shine = Brush.verticalGradient(0f to ui.shine, 1f to Color.Transparent, endY = maxOf(r, 10.dp.toPx()))
    val inside = Size(maxOf(0f, size.width - line.width), maxOf(0f, size.height - line.width))
    onDrawBehind {
        if (strength > 0f) clipPath(shape, ClipOp.Difference) {
            drawIntoCanvas {
                val by = 5.dp.toPx(); val drop = 8.dp.toPx()
                it.drawRoundRect(by, by + drop, size.width - by, size.height - by + drop, r, r, far)
                it.drawRoundRect(0f, 1.dp.toPx(), size.width, size.height + 1.dp.toPx(), r, r, near)
            }
        }
        drawPath(shape, fill)
        drawRoundRect(shine, Offset(half, half), inside, CornerRadius(maxOf(0f, r - half)), style = line)
        if (ui.look.lines) drawRoundRect(ui.line, Offset(half, half), inside, CornerRadius(maxOf(0f, r - half)), style = line)
    }
}.clip(RoundedCornerShape(radius))

/** The one star of a page: a card in the accent's own light. */
fun Modifier.feature(ui: Ui, radius: Dp = ui.r): Modifier = card(ui, radius, ui.tinted).drawWithCache {
    val wide = maxOf(1f, size.width * .95f)
    val right = Brush.radialGradient(listOf(ui.partner.copy(alpha = .30f), Color.Transparent), Offset(size.width, 0f), wide)
    val left = Brush.radialGradient(listOf(ui.accent.copy(alpha = .26f), Color.Transparent), Offset(0f, size.height), wide)
    onDrawBehind { drawRect(right); drawRect(left) }
}

/** A little light in its own colour under the main thing to press. */
private fun Modifier.glow(ui: Ui, color: Color): Modifier = drawWithCache {
    val r = size.height / 2; val by = minOf(7.dp.toPx(), size.width * .14f); val drop = 2.dp.toPx()
    val light = softPaint((if (ui.dark) .3f else .4f) * ui.look.shadow / 50f, 5.dp.toPx(), color)
    onDrawBehind { drawIntoCanvas { it.drawRoundRect(by, by + drop, size.width - by, size.height + drop * .5f, r, r, light) } }
}

/** Draws [what] between [a] and [b] only as strongly as [brush] is there. */
internal fun DrawScope.melt(a: Float, b: Float, brush: Brush, what: DrawScope.() -> Unit) {
    if (b - a >= 1f) drawIntoCanvas {
        it.saveLayer(Rect(0f, a, size.width, b), Paint())
        clipRect(top = a, bottom = b) { what() }
        drawRect(brush, Offset(0f, a), Size(size.width, b - a), blendMode = BlendMode.DstIn)
        it.restore()
    }
}
internal fun meltDown(from: Float, to: Float) = Brush.verticalGradient(0f to Color.Black, .55f to Color.Black.copy(alpha = .25f), 1f to Color.Transparent, startY = from, endY = to)

/** Whatever scrolls melts away at the top and bottom edge instead of being cut off. Nothing of it shows above [under]. */
fun Modifier.fadeEdges(top: Dp, under: DrawScope.() -> Float = { 0f }, bottom: DrawScope.() -> Float): Modifier = drawWithContent {
    val over = under(); val from = over + top.toPx(); val to = size.height - bottom()
    val what: DrawScope.() -> Unit = { this@drawWithContent.drawContent() }
    clipRect(top = from, bottom = to) { what() }
    melt(over, from, Brush.verticalGradient(listOf(Color.Transparent, Color.Black), over, from), what)
    melt(to, size.height, meltDown(to, size.height), what)
}

/** What everything lies on: a plain colour or a soft glow. It is drawn once and kept. */
@Composable
fun Backdrop(modifier: Modifier = Modifier) {
    val ui = ui
    val look = ui.look
    val moving = look.drift && look.back == "glow" && ui.pace > 0 && LocalShown.current
    val turn = if (moving) rememberInfiniteTransition(label = "drift").animateFloat(0f, (2 * Math.PI).toFloat(), infiniteRepeatable(tween(36_000, easing = LinearEasing)), label = "turn") else null
    Canvas(modifier.fillMaxSize().graphicsLayer { compositingStrategy = CompositingStrategy.Offscreen }) {
        drawRect(ui.page)
        if (look.back == "glow") listOf(Offset(.02f, .02f) to .5f, Offset(1f, 1f) to .56f, Offset(1.02f, -.02f) to .42f).forEachIndexed { i, (at, wide) ->
            val t = turn?.value ?: 0f
            val c = Offset(size.width * (at.x + Math.sin(t + i * 2.1).toFloat() * .12f * (if (turn == null) 0 else 1)), size.height * (at.y + Math.cos(t + i * 1.3).toFloat() * .05f * (if (turn == null) 0 else 1)))
            val glow = ui.glows[i]
            val r = size.height * wide
            drawCircle(Brush.radialGradient(0f to glow, .35f to glow.copy(alpha = glow.alpha * .72f), .7f to glow.copy(alpha = glow.alpha * .24f), 1f to glow.copy(alpha = 0f), center = c, radius = r), r, c)
        }
    }
}

// ------------------------------------------------------------------ a page

/** The phone lies down (or shares its screen): there is little height, so pictures and extras step back. */
internal val lying: Boolean @Composable get() = LocalConfiguration.current.screenHeightDp < 480

private val SMALL_HEAD = 52.dp

/** Room around what scrolls. Its top is the header, which is only measured on the way. */
private class Around(private val head: IntState?, private val density: Density, private val under: Dp) : PaddingValues {
    override fun calculateTopPadding() = if (head == null) 12.dp else with(density) { head.intValue.toDp() } + 8.dp
    override fun calculateBottomPadding() = under + 14.dp
    override fun calculateLeftPadding(layoutDirection: LayoutDirection) = 16.dp
    override fun calculateRightPadding(layoutDirection: LayoutDirection) = 16.dp
}

/** A page: its name and its buttons stay at the top, the rest scrolls under them.
 *  Tell it how far the body has [scrolled] (in pixels) and the name gets smaller on the way; the body then starts at the very top, so use its padding. */
@Composable
fun Page(title: String, line: String = "", dot: Color? = null, back: (() -> Unit)? = null, tools: @Composable RowScope.() -> Unit = {}, scrolled: (() -> Float)? = null, body: @Composable (PaddingValues) -> Unit) {
    val bottom = LocalBottom.current; val density = LocalDensity.current
    val tall = remember { mutableIntStateOf(0) }  // the header
    val moves = scrolled != null
    val around = remember(moves, density, bottom) { Around(if (moves) tall else null, density, bottom) }
    val far by rememberUpdatedState(scrolled)
    val small = remember(density) { { ((far?.invoke() ?: 0f) / with(density) { 56.dp.toPx() }).coerceIn(0f, 1f) } }
    Layout({
        Box(Modifier.imePadding().fadeEdges(12.dp, { if (moves) lerp(tall.intValue.toFloat(), SMALL_HEAD.toPx(), small()) - 6.dp.toPx() else 0f }) { 0f }) { body(around) }
        Head(title, line, dot, back, tools, small)
    }, Modifier.fillMaxSize().statusBarsPadding()) { (content, head), room ->
        val h = head.measure(room.copy(minHeight = 0))
        tall.intValue = h.height
        val top = if (moves) 0 else h.height
        val c = content.measure(Constraints.fixed(room.maxWidth, maxOf(0, room.maxHeight - top)))
        layout(room.maxWidth, room.maxHeight) { c.place(0, top); h.place(0, 0) }
    }
}

/** The name, one quiet line under it and the buttons. [small] goes from 0 to 1; then only a smaller name is left. */
@Composable
private fun Head(title: String, line: String, dot: Color?, back: (() -> Unit)?, tools: @Composable RowScope.() -> Unit, small: () -> Float) {
    val ui = ui
    Layout({
        Box { if (back != null) Round(I.left, "Back", bare = true, onClick = back) }
        Words(title, ui.title, modifier = Modifier.semantics { heading() }.fit(keep = true), lines = 1)
        Row(verticalAlignment = Alignment.CenterVertically) {
            if (line.isNotEmpty() && dot != null) { Box(Modifier.size(7.dp).background(dot, CircleShape)); Spacer(Modifier.width(6.dp)) }
            if (line.isNotEmpty()) Words(line, ui.small, ui.soft, lines = 1)
        }
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalAlignment = Alignment.CenterVertically, content = tools)
    }) { (arrow, name, status, side), room ->
        val any = Constraints(maxWidth = room.maxWidth)
        val a = arrow.measure(any); val s = side.measure(any)
        val left = (if (back != null) 8.dp.roundToPx() + a.width + 4.dp.roundToPx() else 20.dp.roundToPx())
        val right = 14.dp.roundToPx()
        val words = Constraints(maxWidth = maxOf(0, room.maxWidth - left - right - s.width - 8.dp.roundToPx()))
        val n = name.measure(words); val l = status.measure(words)
        val full = maxOf(60.dp.roundToPx(), n.height + l.height + 12.dp.roundToPx()); val less = SMALL_HEAD.roundToPx()
        layout(room.maxWidth, full) {
            val t = small(); val middle = lerp(full / 2f, less / 2f, t)
            a.place(8.dp.roundToPx(), (middle - a.height / 2f).roundToInt())
            s.place(room.maxWidth - right - s.width, (middle - s.height / 2f).roundToInt())
            val top = lerp((full - n.height - l.height) / 2f, less / 2f - n.height / 2f, t)
            n.placeWithLayer(left, 0) { translationY = top; scaleX = 1 - .25f * t; scaleY = scaleX; transformOrigin = TransformOrigin(0f, .5f) }
            l.placeWithLayer(left, 0) { translationY = top + n.height - 5.dp.toPx() * t; alpha = maxOf(0f, 1 - 1.8f * t) }
        }
    }
}

@Composable
fun ListPage(title: String, line: String = "", dot: Color? = null, back: (() -> Unit)? = null, state: LazyListState = rememberLazyListState(), tools: @Composable RowScope.() -> Unit = {}, content: LazyListScope.() -> Unit) =
    Box(Modifier.fillMaxSize(), Alignment.TopCenter) {
        Box(Modifier.widthIn(max = 680.dp)) {
            Page(title, line, dot, back, tools, { if (state.firstVisibleItemIndex > 0) Float.MAX_VALUE else state.firstVisibleItemScrollOffset.toFloat() }) {
                LazyColumn(Modifier.fillMaxSize(), state, it, verticalArrangement = Arrangement.spacedBy(ui.gap), content = content)
            }
        }
    }

/** For rows of a list (they need a key): known ones glide, new ones fade in, gone ones fade out. */
@Composable
fun LazyItemScope.glide(): Modifier { val ui = ui; return Modifier.animateItem(ui.fade(240), ui.move(320), ui.fade(140)) }

// ------------------------------------------------------------------ controls

/** A button: [main] is the one thing to do here, [quiet] has no ground, [bad] takes something away, and the plain one is soft. */
@Composable
fun Btn(text: String, modifier: Modifier = Modifier, icon: I? = null, main: Boolean = false, bad: Boolean = false, quiet: Boolean = false, enabled: Boolean = true, onClick: () -> Unit) {
    val fill = when { main && bad -> SolidColor(ui.bad); main -> ui.primary; quiet -> SolidColor(Color.Transparent); bad -> SolidColor(ui.bad.copy(alpha = .12f)); else -> SolidColor(ui.accentSoft) }
    val ink = when { main && bad -> ui.bad.words(); main -> ui.onAccent; bad -> ui.bad; else -> ui.accentInk }
    Row(modifier.alpha(if (enabled) 1f else .42f).press(enabled) { onClick() }.then(if (main) Modifier.glow(ui, if (bad) ui.bad else ui.accent) else Modifier)
        .clip(RoundedCornerShape(ui.mid)).background(fill).heightIn(min = 48.dp).padding(horizontal = 16.dp, vertical = 8.dp),
        Arrangement.spacedBy(7.dp, Alignment.CenterHorizontally), Alignment.CenterVertically) {
        if (icon != null) Sign(icon, 19.dp, ink)
        Words(text, ui.head.copy(fontWeight = FontWeight(560)), ink, Modifier.fit(), lines = 1)
    }
}

/** A sign that turns into another one. */
@Composable
private fun Morph(icon: I, size: Dp, color: Color) {
    val ui = ui
    AnimatedContent(icon, transitionSpec = { (fadeIn(ui.fade(140)) + scaleIn(ui.spring(), .4f)) togetherWith (fadeOut(ui.fade(100)) + scaleOut(ui.fade(140), .4f)) using null },
        contentAlignment = Alignment.Center, label = "sign") { Sign(it, size, color) }
}

/** A round button with a picture on it. [label] is what it does, for people who can't see it. */
@Composable
fun Round(icon: I, label: String, modifier: Modifier = Modifier, size: Dp = 48.dp, main: Boolean = false, bare: Boolean = false, enabled: Boolean = true, fill: Color? = null, tint: Color? = null, onClick: () -> Unit) {
    val back = fill?.let(::SolidColor) ?: when { main -> ui.primary; bare -> SolidColor(Color.Transparent); else -> SolidColor(ui.fill) }
    Box(modifier.size(size).alpha(if (enabled) 1f else .42f).press(enabled, deep = .9f) { onClick() }.then(if (main && fill == null) Modifier.glow(ui, ui.accent) else Modifier)
        .pill(ui, back).semantics { contentDescription = label }, Alignment.Center) {
        Morph(icon, size * .5f, tint ?: if (main) ui.onAccent else ui.ink)
    }
}

@Composable
fun Chip(text: String, modifier: Modifier = Modifier, icon: I? = null, on: Boolean = false, enabled: Boolean = true, fill: Color? = null, font: FontFamily? = null, onClick: () -> Unit) {
    val back by animateColorAsState(if (on) ui.accent else fill ?: ui.chip, ui.fade(), label = "chip")
    val ink = if (on) ui.onAccent else ui.ink
    Row(modifier.alpha(if (enabled) 1f else .42f).press(enabled) { onClick() }.clip(RoundedCornerShape(ui.mid)).background(back).heightIn(min = 44.dp).padding(horizontal = 14.dp, vertical = 6.dp),
        Arrangement.spacedBy(6.dp, Alignment.CenterHorizontally), Alignment.CenterVertically) {
        if (icon != null) Sign(icon, 17.dp, ink)
        Words(text, ui.small.copy(fontWeight = FontWeight(500), fontFamily = font ?: ui.small.fontFamily), ink, Modifier.fit(), lines = 1)
    }
}

/** An icon on a soft square of its own colour. */
@Composable
fun Badge(icon: I, tone: Color = ui.accent, size: Dp = 38.dp, modifier: Modifier = Modifier) =
    Box(modifier.size(size).clip(RoundedCornerShape(minOf(ui.mid, size * .25f))).background(tone.copy(alpha = if (ui.dark) .24f else .15f)), Alignment.Center) {
        Sign(icon, size * .56f, ui.inkOf(tone))
    }

/** A round check-off: the line is drawn as it fills. */
@Composable
fun Tick(done: Boolean, label: String, modifier: Modifier = Modifier, change: (Boolean) -> Unit) {
    val ui = ui; val tick = tick()
    val full by animateFloatAsState(if (done) 1f else 0f, ui.spring(), label = "tick")
    val drawn by animateFloatAsState(if (done) 1f else 0f, ui.fade(240), label = "check")
    Canvas(modifier.size(44.dp).toggleable(done, remember { MutableInteractionSource() }, null, true, Role.Checkbox) { tick(); change(it) }
        .semantics { contentDescription = label }) {
        val r = 13.dp.toPx(); val u = r / 12
        drawCircle(ui.accent.copy(alpha = .5f), r - 1.dp.toPx(), style = Stroke(2.dp.toPx()))
        if (full > 0f) drawCircle(ui.primary, r * full)
        if (drawn > 0f) {
            val a = center + Offset(-5.2f, .6f) * u; val b = center + Offset(-1.6f, 4.2f) * u; val c = center + Offset(5.6f, -3.8f) * u
            val line = Path().apply { moveTo(a.x, a.y); val one = minOf(1f, drawn * 2.5f); lineTo(a.x + (b.x - a.x) * one, a.y + (b.y - a.y) * one)
                if (drawn > .4f) { val two = (drawn - .4f) / .6f; lineTo(b.x + (c.x - b.x) * two, b.y + (c.y - b.y) * two) } }
            drawPath(line, ui.onAccent, style = Stroke(2.4.dp.toPx(), cap = StrokeCap.Round, join = StrokeJoin.Round))
        }
    }
}

/** A few choices side by side; the light one slides to what you picked. */
@Composable
fun <T> Segments(options: List<Pair<T, String>>, chosen: T, modifier: Modifier = Modifier, pick: (T) -> Unit) {
    val ui = ui; val tick = tick()
    val index = options.indexOfFirst { it.first == chosen }
    val at by animateFloatAsState(index.toFloat(), ui.move(260), label = "segments")
    val thumb = if (ui.dark) Color.White.copy(alpha = .2f) else ui.solid
    Row(modifier.pill(ui, SolidColor(ui.fill)).padding(3.dp).drawBehind {
        if (index < 0) return@drawBehind
        val w = size.width / options.size; val r = size.height / 2; val x = at * w
        if (!ui.dark) drawIntoCanvas { it.drawRoundRect(x, 1.dp.toPx(), x + w, size.height + 1.dp.toPx(), r, r, softPaint(.16f, 2.5.dp.toPx())) }
        drawRoundRect(thumb, Offset(x, 0f), Size(w, size.height), CornerRadius(r))
    }) {
        options.forEachIndexed { i, (value, text) ->
            Box(Modifier.weight(1f).selectable(i == index, remember { MutableInteractionSource() }, null, role = Role.RadioButton) { if (i != index) tick(); pick(value) }.padding(horizontal = 3.dp, vertical = 8.dp), Alignment.Center) {
                Words(text, ui.small.copy(fontWeight = FontWeight(if (i == index) 600 else 480)), if (i == index) ui.ink else ui.soft, Modifier.fit(), lines = 1)
            }
        }
    }
}

@Composable
fun Toggle(on: Boolean, label: String, enabled: Boolean = true, change: (Boolean) -> Unit) {
    val ui = ui; val tick = tick()
    val at by animateFloatAsState(if (on) 1f else 0f, ui.move(240), label = "toggle")
    val lit by animateFloatAsState(if (on) 1f else 0f, ui.fade(), label = "track")
    Canvas(Modifier.size(50.dp, 30.dp).alpha(if (enabled) 1f else .42f).toggleable(on, remember { MutableInteractionSource() }, null, enabled, Role.Switch) { tick(); change(it) }.semantics { contentDescription = label }) {
        val round = CornerRadius(size.height / 2)
        if (lit < 1f) drawRoundRect(ui.fillMore, cornerRadius = round)
        drawRoundRect(ui.primary, cornerRadius = round, alpha = lit)
        val r = size.height / 2 - 2.5.dp.toPx(); val x = size.height / 2 + (size.width - size.height) * at
        drawIntoCanvas { it.drawCircle(Offset(x, size.height / 2 + 1.dp.toPx()), r, softPaint(.28f, 3.dp.toPx())) }
        drawCircle(Color.White, r, Offset(x, size.height / 2))
    }
}

/** A slider. [done] runs when the finger lifts. */
@Composable
fun Slide(value: Int, range: IntRange, label: String, modifier: Modifier = Modifier, step: Int = 1, color: Color = ui.accent, enabled: Boolean = true, done: () -> Unit = {}, change: (Int) -> Unit) {
    val ui = ui; val tick = tick()
    var wide by remember { mutableIntStateOf(1) }
    var held by remember { mutableStateOf(false) }
    var x by remember { mutableFloatStateOf(0f) }
    val grow by animateFloatAsState(if (held) 1.14f else 1f, ui.move(160), label = "thumb")
    val end = with(androidx.compose.ui.platform.LocalDensity.current) { 13.dp.toPx() }
    val now by rememberUpdatedState(value); val send by rememberUpdatedState(change); val finish by rememberUpdatedState(done)
    fun to(at: Float) {
        val share = ((at - end) / (wide - 2 * end)).coerceIn(0f, 1f)
        val next = (range.first + (share * (range.last - range.first) / step).roundToInt() * step).coerceIn(range)
        if (next != now) { if (next == range.first || next == range.last) tick(); send(next) }
    }
    Canvas(modifier.fillMaxWidth().height(34.dp).alpha(if (enabled) 1f else .42f).onSizeChanged { wide = it.width }
        .semantics {
            contentDescription = label
            progressBarRangeInfo = ProgressBarRangeInfo(value.toFloat(), range.first.toFloat()..range.last.toFloat())
            if (enabled) setProgress { change(it.roundToInt().coerceIn(range)); done(); true }
        }
        .draggable(rememberDraggableState { x += it; if (held) to(x) }, Orientation.Horizontal, enabled, onDragStarted = { held = true; x += it.x; to(x) }, onDragStopped = { held = false; x = 0f; finish() })  // the first step comes before the start
        .pointerInput(enabled) { if (enabled) detectTapGestures { to(it.x); finish() } }) {
        val y = size.height / 2; val r = 11.5.dp.toPx(); val thick = 5.dp.toPx()
        val at = end + (size.width - 2 * end) * ((value - range.first) / maxOf(1, range.last - range.first).toFloat()).coerceIn(0f, 1f)
        drawLine(ui.fillMore, Offset(end, y), Offset(size.width - end, y), thick, StrokeCap.Round)
        drawLine(color, Offset(end, y), Offset(at, y), thick, StrokeCap.Round)
        drawIntoCanvas { it.drawCircle(Offset(at, y + 1.dp.toPx()), r * grow, softPaint(.3f, 3.dp.toPx())) }
        drawCircle(Color.White, r * grow, Offset(at, y))
    }
}

/** A place to type. Without [ring] it lies in something that is a field already. */
@Composable
fun Entry(value: String, change: (String) -> Unit, hint: String, modifier: Modifier = Modifier, secret: Boolean = false, keyboard: KeyboardType = KeyboardType.Text, ime: ImeAction = ImeAction.Done,
          lines: Int = 1, fill: Color = ui.fill, ink: Color = ui.ink, faint: Color = ui.faint, style: TextStyle = ui.body, ring: Boolean = true, done: () -> Unit = {}) {
    val source = remember { MutableInteractionSource() }
    val here by source.collectIsFocusedAsState()
    val edge by animateColorAsState(if (here && ring) ui.accent else Color.Transparent, ui.fade(140), label = "ring")
    val round = ui.mid
    BasicTextField(value, change, modifier.fillMaxWidth(), singleLine = lines == 1, maxLines = lines, textStyle = style.copy(color = ink), cursorBrush = SolidColor(ui.accent), interactionSource = source,
        visualTransformation = if (secret) PasswordVisualTransformation() else VisualTransformation.None,
        keyboardOptions = KeyboardOptions(if (keyboard == KeyboardType.Text) KeyboardCapitalization.Sentences else KeyboardCapitalization.None, keyboardType = keyboard, imeAction = ime),
        keyboardActions = KeyboardActions { if (ime == ImeAction.Next) defaultKeyboardAction(ime) else done() }) { field ->
        Box(Modifier.clip(RoundedCornerShape(round)).background(fill).drawBehind { drawRoundRect(edge, cornerRadius = CornerRadius(minOf(round.toPx(), size.height / 2)), style = Stroke(4.dp.toPx())) }
            .heightIn(min = 48.dp).padding(horizontal = if (ring) 15.dp else 6.dp, vertical = 10.dp), Alignment.CenterStart) {
            if (value.isEmpty()) Words(hint, style, faint, lines = 1)
            field()
        }
    }
}

private val RAINBOW = listOf(0xFFFF5B5B, 0xFFFFD34D, 0xFF58D364, 0xFF4DC3FF, 0xFF9A6BFF, 0xFFFF5BB0, 0xFFFF5B5B).map { Color(it) }

/** Colours to pick from. The last, rainbow one is for any colour you like. */
@OptIn(ExperimentalLayoutApi::class)
@Composable
fun Swatches(chosen: String, label: String, nav: Nav, colors: List<String> = ACCENTS, pick: (String) -> Unit) {
    val tick = tick()
    FlowRow(Modifier.fillMaxWidth(), Arrangement.spacedBy(9.dp), Arrangement.spacedBy(9.dp)) {
        for (hex in colors + "") {
            val on = if (hex.isEmpty()) chosen !in colors && chosen.isNotEmpty() else hex == chosen
            val brush = if (hex.isEmpty()) Brush.sweepGradient(RAINBOW) else SolidColor(colour(hex))
            Box(Modifier.size(34.dp).selectable(on, remember { MutableInteractionSource() }, null, role = Role.RadioButton) {
                tick(); if (hex.isEmpty()) nav.show { close -> AnyColour(if (chosen.isEmpty()) colors[0] else chosen, label, close, pick) } else pick(hex)
            }.semantics { contentDescription = if (hex.isEmpty()) "$label: any colour" else "$label: $hex" }.then(Modifier.ring(on, ui.accent)).padding(4.dp).background(brush, CircleShape))
        }
    }
}
private fun Modifier.ring(on: Boolean, color: Color) = if (on) drawBehind { drawCircle(color, size.minDimension / 2 - 1.dp.toPx(), style = Stroke(2.dp.toPx())) } else this

/** Any colour: how strong and how light on the square, which colour on the strip. */
@Composable
fun ColumnScope.AnyColour(start: String, label: String, close: () -> Unit, pick: (String) -> Unit) {
    val first = remember { FloatArray(3).also { android.graphics.Color.colorToHSV(colour(start).toArgb(), it) } }
    var hue by remember { mutableFloatStateOf(first[0]) }; var strong by remember { mutableFloatStateOf(first[1]) }; var light by remember { mutableFloatStateOf(first[2]) }
    val now = Color.hsv(hue.coerceIn(0f, 360f), strong, light)
    LaunchedEffect(now) { if (hex(now) != start) pick(hex(now)) }
    Words(label, ui.big)
    val ui = ui
    @Composable fun pad(name: String, modifier: Modifier, set: (Float, Float) -> Unit, draw: DrawScope.() -> Unit) {
        val put by rememberUpdatedState(set)
        Canvas(modifier.semantics { contentDescription = name }.clip(RoundedCornerShape(ui.mid))
            .pointerInput(Unit) { detectTapGestures { put(it.x / size.width, it.y / size.height) } }
            .pointerInput(Unit) { detectDragGestures { change, _ -> change.consume(); put((change.position.x / size.width).coerceIn(0f, 1f), (change.position.y / size.height).coerceIn(0f, 1f)) } }, draw)
    }
    fun DrawScope.knob(x: Float, y: Float, color: Color) {
        val at = Offset(x.coerceIn(12.dp.toPx(), size.width - 12.dp.toPx()), y.coerceIn(12.dp.toPx(), size.height - 12.dp.toPx()))
        drawCircle(Color.White, 12.dp.toPx(), at); drawCircle(color, 9.dp.toPx(), at)
    }
    pad("How strong and how light", Modifier.fillMaxWidth().height(170.dp), { x, y -> strong = x; light = 1 - y }) {
        drawRect(Brush.horizontalGradient(listOf(Color.White, Color.hsv(hue.coerceIn(0f, 360f), 1f, 1f))))
        drawRect(Brush.verticalGradient(listOf(Color.Transparent, Color.Black)))
        knob(strong * size.width, (1 - light) * size.height, now)
    }
    pad("Which colour", Modifier.fillMaxWidth().height(34.dp), { x, _ -> hue = x * 360 }) {
        drawRect(Brush.horizontalGradient((0..6).map { Color.hsv(it * 60f % 360f, 1f, 1f) }))
        knob(hue / 360 * size.width, size.height / 2, Color.hsv(hue.coerceIn(0f, 360f), 1f, 1f))
    }
    Btn("Done", Modifier.fillMaxWidth(), main = true, onClick = close)
}

// ------------------------------------------------------------------ lists

/** One line in a card: its badge in the colour [tint], what it is, a little more about it, and something at the end. */
@Composable
fun Line(title: String, hint: String = "", modifier: Modifier = Modifier, icon: I? = null, tint: Color = ui.accent, ink: Color = ui.ink, lines: Int = 2, onClick: (() -> Unit)? = null, end: @Composable RowScope.() -> Unit = {}) {
    Row(modifier.fillMaxWidth().then(if (onClick != null) Modifier.press(deep = .985f) { onClick() } else Modifier).heightIn(min = 50.dp * ui.room).padding(vertical = 7.dp * ui.room),
        Arrangement.spacedBy(12.dp), Alignment.CenterVertically) {
        if (icon != null) Badge(icon, tint, 36.dp)
        Column(Modifier.weight(1f)) {
            Words(title, ui.body, ink, lines = lines)
            if (hint.isNotEmpty()) Words(hint, ui.small, ui.soft, lines = 3)
        }
        end()
    }
}

/** A card with lines in it and a hairline between them. */
@Composable
fun <T> Lines(items: List<T>, modifier: Modifier = Modifier, line: @Composable (T) -> Unit) {
    val ui = ui
    Column(modifier.fillMaxWidth().card(ui).padding(horizontal = 16.dp, vertical = 4.dp)) {
        items.forEachIndexed { i, item ->
            if (i > 0) Box(Modifier.fillMaxWidth().height(.7.dp).background(ui.line))
            line(item)
        }
    }
}

/** The small name over a card. */
@Composable
fun Label(text: String, modifier: Modifier = Modifier) =
    Words(text, ui.small.copy(fontWeight = FontWeight(600)), ui.soft, modifier.padding(start = 16.dp, bottom = 7.dp, top = 4.dp).semantics { heading() })

/** Nothing here: an icon, or her when there is none, one line in her voice, and what to do about it. */
@Composable
fun Empty(icon: I?, text: String, modifier: Modifier = Modifier, hint: String = "", button: String = "", act: () -> Unit = {}) {
    Column(modifier.fillMaxWidth().padding(horizontal = 24.dp, vertical = 20.dp), Arrangement.spacedBy(6.dp, Alignment.CenterVertically), Alignment.CenterHorizontally) {
        if (icon != null) Badge(icon, size = 52.dp) else Artwork("sitting", Modifier.height(112.dp), crop = ContentScale.Fit, frame = false)
        Words(text, ui.head.copy(fontWeight = FontWeight(540)), modifier = Modifier.padding(top = 6.dp), align = TextAlign.Center)
        if (hint.isNotEmpty()) Words(hint, ui.small, ui.soft, align = TextAlign.Center)
        if (button.isNotEmpty()) Btn(button, Modifier.padding(top = 8.dp), onClick = act)
    }
}

/** Three dots that hop one after another, then rest a moment: she is thinking. */
@Composable
fun Dots(color: Color = ui.accent, size: Dp = 8.dp) {
    val to = ui.partner
    val turn = if (LocalShown.current && ui.pace > 0) rememberInfiniteTransition(label = "dots").animateFloat(0f, 1f, infiniteRepeatable(tween(1350, easing = LinearEasing)), label = "turn") else null
    Canvas(Modifier.size(size * 4.4f, size * 2f)) {
        repeat(3) { i ->
            val at = ((turn?.value ?: 0f) - i * .13f + 1f) % 1f
            val hop = if (turn != null && at < .42f) Math.sin(at / .42 * Math.PI).toFloat() else 0f
            val r = size.toPx() * (.42f + .08f * hop)
            drawCircle(color.mix(to, i / 2f).copy(alpha = .5f + .5f * hop), r, Offset(size.toPx() * (.6f + i * 1.6f), this.size.height - size.toPx() * (.55f + .75f * hop)))
        }
    }
}

/** Bars that dance while something plays, or while she listens. */
@Composable
fun Bars(color: Color = ui.accent, count: Int = 4, moving: Boolean = true, slow: Boolean = false, modifier: Modifier = Modifier) {
    val go = moving && LocalShown.current && ui.pace > 0
    val turn = if (go) rememberInfiniteTransition(label = "bars").animateFloat(0f, (2 * Math.PI).toFloat(), infiniteRepeatable(tween(if (slow) 2600 else 1300, easing = LinearEasing), RepeatMode.Restart), label = "turn") else null
    Canvas(modifier) {
        val wide = size.width / (count * 1.7f - .7f)
        repeat(count) { i ->
            val k = if (turn == null) .45f + .18f * (i * 7 % 3) else .56f + .42f * Math.sin(turn.value * (1 + i % 2) + i * 1.9).toFloat()
            val tall = maxOf(wide, size.height * k)
            drawRoundRect(color, Offset(i * wide * 1.7f, (size.height - tall) / 2), Size(wide, tall), CornerRadius(wide / 2))
        }
    }
}
