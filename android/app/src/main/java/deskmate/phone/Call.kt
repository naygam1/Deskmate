package deskmate.phone

import android.Manifest
import android.app.Activity
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.net.Uri
import android.provider.Settings
import androidx.activity.compose.BackHandler
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.animation.AnimatedContent
import androidx.compose.animation.core.*
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.animation.togetherWith
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.text.BasicText
import androidx.compose.foundation.verticalScroll
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.alpha
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.drawWithContent
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.drawscope.rotate
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalView
import androidx.compose.ui.semantics.clearAndSetSemantics
import androidx.compose.ui.text.SpanStyle
import androidx.compose.ui.text.TextLayoutResult
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.buildAnnotatedString
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.core.content.ContextCompat
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.compose.LifecycleEventEffect
import kotlin.math.cos
import kotlin.math.sin
import kotlinx.coroutines.flow.first

internal fun mayHear(context: Context) = ContextCompat.checkSelfPermission(context, Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED

/** A talk that lives as long as the page that shows it. Out of sight nothing may be heard, so a call ends then. */
@Composable
internal fun rememberTalk(api: Api, speaker: Speaker, once: Boolean = false, aloud: Boolean = true, over: () -> Unit = {}): Talk {
    val context = LocalContext.current; val scope = rememberCoroutineScope(); val end by rememberUpdatedState(over)
    val talk = remember { Talk(context.applicationContext, api, speaker, scope, once, aloud) { end() } }
    DisposableEffect(talk) { talk.open(); onDispose(talk::close) }
    LifecycleEventEffect(Lifecycle.Event.ON_PAUSE) { talk.pause() }
    LifecycleEventEffect(Lifecycle.Event.ON_RESUME) { talk.resume() }
    LifecycleEventEffect(Lifecycle.Event.ON_STOP) { if (once) talk.rest() else talk.end() }
    return talk
}

/** Talking with the character, hands free. What you say goes into the same chat as typing. */
@Composable
fun Call(api: Api, speaker: Speaker, hangUp: () -> Unit) {
    val ui = ui; val context = LocalContext.current; val view = LocalView.current
    val talk = rememberTalk(api, speaker, over = hangUp)
    var refused by remember { mutableStateOf(false) }
    val ask = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { ok ->
        if (ok) { refused = false; return@rememberLauncherForActivityResult talk.hello() }
        // after two refusals Android doesn't ask any more; then only its settings help
        if (refused && !(context as Activity).shouldShowRequestPermissionRationale(Manifest.permission.RECORD_AUDIO))
            context.startActivity(Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, Uri.fromParts("package", context.packageName, null)))
        refused = true; talk.stuck("I can't hear you without the microphone.")
    }
    LaunchedEffect(Unit) { if (mayHear(context)) talk.hello() else ask.launch(Manifest.permission.RECORD_AUDIO) }
    BackHandler(onBack = talk::end)
    DisposableEffect(talk.muted) { view.keepScreenOn = !talk.muted; onDispose { view.keepScreenOn = false } }

    val state = talk.state; val busy = state == Talking.Thinking || state == Talking.Speaking
    val head: @Composable () -> Unit = {
        Column(horizontalAlignment = Alignment.CenterHorizontally) {
            Words("$me", ui.title)
            StateLine(talk, Modifier.padding(top = 4.dp))
        }
    }
    val buttons: @Composable () -> Unit = {
        Row(Modifier.widthIn(max = 400.dp).fillMaxWidth()) {
            when {
                refused -> Act(I.mic, "Allow", "Allow the microphone", main = true) { ask.launch(Manifest.permission.RECORD_AUDIO) }
                state == Talking.Stuck -> Act(I.mic, "Try again", main = true, onClick = talk::mute)
                else -> Act(if (talk.muted) I.micOff else I.mic, if (talk.muted) "Unmute" else "Mute", main = talk.muted, onClick = talk::mute)
            }
            Act(I.end, "End", "End call", 78.dp, fill = ui.bad, tint = ui.bad.words(), onClick = talk::end)
            Act(I.stop, "Interrupt", enabled = busy, onClick = talk::interrupt)
        }
    }
    BoxWithConstraints(Modifier.fillMaxSize().pointerInput(Unit) { detectTapGestures { } }) {
        Backdrop()
        Haze("face", Modifier.fillMaxSize(), if (ui.dark) .24f else .3f, .12f)
        val inside = Modifier.fillMaxSize().safeDrawingPadding().padding(horizontal = 20.dp, vertical = 16.dp)
        val her: @Composable (Modifier) -> Unit = {
            BoxWithConstraints(it, Alignment.Center) { Portrait(talk, minOf(maxWidth * .56f, maxHeight * .6f, 300.dp)) }
        }
        if (maxWidth > maxHeight) Row(inside, Arrangement.spacedBy(20.dp), Alignment.CenterVertically) {
            her(Modifier.weight(1f).fillMaxHeight())
            Column(Modifier.weight(1.15f).fillMaxHeight(), Arrangement.spacedBy(12.dp), Alignment.CenterHorizontally) { head(); Captions(talk, Modifier.weight(1f)); buttons() }
        } else Column(inside, horizontalAlignment = Alignment.CenterHorizontally) {
            head()
            her(Modifier.weight(1.6f).fillMaxWidth())
            Captions(talk, Modifier.weight(1f)); Spacer(Modifier.height(16.dp)); buttons()
        }
    }
}

/** A round button with its name below. */
@Composable
private fun RowScope.Act(icon: I, name: String, label: String = name, size: Dp = 64.dp, main: Boolean = false, fill: Color? = null, tint: Color? = null, enabled: Boolean = true, onClick: () -> Unit) =
    Column(Modifier.weight(1f), horizontalAlignment = Alignment.CenterHorizontally) {
        Box(Modifier.height(80.dp), Alignment.Center) { Round(icon, label, size = size, main = main, enabled = enabled, fill = fill ?: if (main) null else ui.solid, tint = tint, onClick = onClick) }
        Words(name, ui.small, ui.soft, Modifier.padding(top = 4.dp).fit().clearAndSetSemantics { }, lines = 1)
    }

/** What is going on, in one word. */
@Composable
internal fun StateLine(talk: Talk, modifier: Modifier = Modifier, resting: String = "Muted") {
    val ui = ui
    val (icon, text) = when (talk.state) {
        Talking.Starting -> I.call to "Calling…"; Talking.Listening -> I.mic to "Listening"; Talking.Thinking -> I.sparkle to "Thinking"
        Talking.Speaking -> I.voice to "Speaking"; Talking.Resting -> (if (talk.muted) I.micOff else I.sparkle) to resting; Talking.Stuck -> I.micOff to "I can't hear you"; Talking.Over -> I.end to "Bye"
    }
    AnimatedContent(icon to text, modifier, transitionSpec = { fadeIn(ui.fade(160)) togetherWith fadeOut(ui.fade(100)) using null }, contentAlignment = Alignment.CenterStart, label = "state") { (icon, text) ->
        Row(horizontalArrangement = Arrangement.spacedBy(6.dp), verticalAlignment = Alignment.CenterVertically) {
            Sign(icon, 17.dp, ui.accentInk)
            Words(text, ui.small.copy(fontWeight = FontWeight(560)), ui.ink.mix(ui.soft, .4f), lines = 1)
        }
    }
}

/** Both sides in words: his while he talks, then hers with his above them. */
@Composable
private fun Captions(talk: Talk, modifier: Modifier) {
    val ui = ui
    val who = if (talk.said.isNotEmpty()) 2 else if (talk.heard.isNotEmpty()) 1 else 0
    Column(modifier.fillMaxWidth(), Arrangement.spacedBy(8.dp), Alignment.CenterHorizontally) {
        if (talk.note.isNotEmpty()) Words(talk.note, ui.body, ui.inkOf(ui.amber), align = TextAlign.Center, lines = 3)
        else if (who == 2 && talk.heard.isNotEmpty()) Words("“${talk.heard}”", ui.body, ui.soft, align = TextAlign.Center, lines = 2)
        AnimatedContent(who, transitionSpec = { fadeIn(ui.fade(200)) togetherWith fadeOut(ui.fade(120)) using null }, contentAlignment = Alignment.TopCenter, label = "words") {
            when (it) {
                2 -> Hers(talk, talk.said, align = TextAlign.Center)
                1 -> Words("“${talk.heard}”", ui.big, align = TextAlign.Center, lines = 4)
                else -> if (talk.state == Talking.Listening && talk.note.isEmpty()) Words("Say something.", ui.body, ui.soft)
            }
        }
        if (talk.state == Talking.Thinking && talk.said.isEmpty()) Dots()
    }
}

/** Her words. The sentence you hear stands out and is kept in sight. */
@Composable
internal fun Hers(talk: Talk, said: String, modifier: Modifier = Modifier, style: TextStyle = ui.big, align: TextAlign = TextAlign.Start) {
    val ui = ui; val now = talk.saying
    val from = if (talk.state == Talking.Speaking) said.indexOf(now.take(24)) else -1
    val scroll = rememberScrollState(); var lines by remember { mutableStateOf<TextLayoutResult?>(null) }
    LaunchedEffect(from) { lines?.let { if (from in 0..it.layoutInput.text.length) scroll.animateScrollTo((it.getLineTop(it.getLineForOffset(from)) - scroll.viewportSize * .2f).toInt(), ui.move(420)) } }
    val text = remember(said, now, from, ui) {
        buildAnnotatedString {
            append(said)
            if (from >= 0) { val to = minOf(from + now.length, said.length); addStyle(SpanStyle(ui.faint), 0, from); addStyle(SpanStyle(ui.faint), to, said.length) }
        }
    }
    BasicText(text, modifier.verticalScroll(scroll), style.copy(color = ui.ink, textAlign = align), onTextLayout = { lines = it })
}

/** Her picture in the light of the voice you hear: each moment of it starts above her and runs down both sides. */
@Composable
internal fun Portrait(talk: Talk, wide: Dp, modifier: Modifier = Modifier) {
    val ui = ui; val state = talk.state; val alive = LocalShown.current && ui.pace > 0
    val trail = remember { FloatArray(44) }; var beat by remember { mutableIntStateOf(0) }
    LaunchedEffect(talk, alive) {
        if (!alive) { trail.fill(0f); beat++; return@LaunchedEffect }
        while (true) {
            snapshotFlow { talk.state == Talking.Speaking || talk.loud() > .02f }.first { it }  // nothing moves while nobody talks
            var last = 0L
            do withFrameMillis { now ->
                val steps = if (last == 0L) 1L else (now - last) / 16
                last = if (last == 0L || steps > 4) now else last + steps * 16
                repeat(minOf(steps, 4L).toInt()) {
                    val loud = talk.loud()
                    trail.copyInto(trail, 1, 0, trail.size - 1)
                    trail[0] += (loud - trail[0]) * if (loud > trail[0]) .45f else .15f
                }
                beat++
            } while (talk.state == Talking.Speaking || talk.loud() > .02f || trail.any { it > .004f })
        }
    }
    val quiet = talk.muted || state == Talking.Stuck || state == Talking.Over
    val glow = animateFloatAsState(when { quiet -> .25f; state == Talking.Speaking || state == Talking.Listening -> 1f; else -> .65f }, ui.fade(420), label = "glow")
    val dim = animateFloatAsState(if (quiet) 1f else 0f, ui.move(420), label = "dim")
    Box(modifier.size(wide), Alignment.Center) {
        val path = remember { Path() }
        Canvas(Modifier.requiredSize(wide * 1.9f)) {
            beat
            val r = wide.toPx() / 2; val far = r * (1.5f + .38f * trail[0]); val on = glow.value
            drawCircle(Brush.radialGradient(0f to ui.accent.copy(alpha = .5f * on), .62f to ui.accent.copy(alpha = .34f * on), .8f to ui.partner.copy(alpha = .16f * on), 1f to ui.partner.copy(alpha = 0f), radius = far), far)
            for (i in 2 downTo 0) {
                path.around(center, r * (1.07f + .11f * i), r * (.2f + .12f * i), trail, i * 5)
                drawPath(path, Brush.linearGradient(listOf(ui.accent, ui.partner)), alpha = (.34f - .09f * i) * on)
            }
        }
        if (state == Talking.Thinking && alive) {
            val turn = rememberInfiniteTransition(label = "thinking").animateFloat(0f, 360f, infiniteRepeatable(tween(1500, easing = LinearEasing)), label = "turn")
            Canvas(Modifier.requiredSize(wide * 1.09f)) {
                rotate(turn.value) { drawArc(Brush.sweepGradient(0f to ui.accent.copy(alpha = 0f), .7f to ui.accentInk, .75f to ui.accentInk, .76f to Color.Transparent, 1f to Color.Transparent), 0f, 250f, false, style = Stroke(wide.toPx() * .018f, cap = StrokeCap.Round)) }
            }
        }
        Artwork("face", Modifier.size(wide).graphicsLayer { val k = 1 - .06f * dim.value; scaleX = k; scaleY = k }.background(ui.solid, CircleShape).padding(wide * .016f).clip(CircleShape)
            .drawWithContent { drawContent(); drawRect(ui.page, alpha = .5f * dim.value) }, 640)
    }
}

/** A circle that the voice pushes outwards: [trail] is how loud it was, newest first, from the top down both sides. */
private fun Path.around(middle: Offset, r: Float, reach: Float, trail: FloatArray, late: Int) {
    rewind()
    for (k in 0 until 96) {
        val a = k / 96f * 2 * Math.PI.toFloat()
        val down = (1 - cos(a)) / 2
        val at = late + down * (trail.size - 1 - late); val i = at.toInt()
        val loud = trail[i] + (trail[minOf(i + 1, trail.size - 1)] - trail[i]) * (at - i)
        val far = r + reach * loud * (1 - .5f * down)
        val x = middle.x + sin(a) * far; val y = middle.y - cos(a) * far
        if (k == 0) moveTo(x, y) else lineTo(x, y)
    }
    close()
}
