package deskmate.phone

import android.app.Activity
import android.content.pm.ActivityInfo
import android.content.res.Configuration
import androidx.compose.animation.AnimatedVisibility
import androidx.compose.animation.core.Animatable
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.animation.slideInVertically
import androidx.compose.animation.slideOutVertically
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.gestures.awaitEachGesture
import androidx.compose.foundation.gestures.awaitFirstDown
import androidx.compose.foundation.gestures.calculatePan
import androidx.compose.foundation.gestures.calculateZoom
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.focus.FocusRequester
import androidx.compose.ui.focus.focusRequester
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.ImageBitmap
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.hapticfeedback.HapticFeedbackType
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.input.pointer.positionChange
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.layout.onSizeChanged
import androidx.compose.ui.platform.LocalConfiguration
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalHapticFeedback
import androidx.compose.ui.platform.LocalView
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.unit.IntSize
import androidx.compose.ui.unit.dp
import androidx.core.view.WindowCompat
import androidx.core.view.WindowInsetsCompat
import androidx.core.view.WindowInsetsControllerCompat
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.compose.LocalLifecycleOwner
import androidx.lifecycle.repeatOnLifecycle
import kotlin.concurrent.thread
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.channels.Channel
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import org.json.JSONObject

private val Glass = Color(0xCC1C1C1E)
private val GlassLine = Color(0x33FFFFFF)
private val Accent = Color(0xFF82A9E6)

/** Where on the PC's screen (0..1) a finger at [p] is, given how the picture is fitted and zoomed. */
fun toScreen(p: Offset, box: IntSize, image: ImageBitmap, scale: Float, offset: Offset): Offset? {
    if (box.width == 0 || box.height == 0) return null
    val cx = box.width / 2f; val cy = box.height / 2f
    val x = (p.x - cx - offset.x) / scale + cx
    val y = (p.y - cy - offset.y) / scale + cy
    val fit = minOf(box.width / image.width.toFloat(), box.height / image.height.toFloat())
    val w = image.width * fit; val h = image.height * fit
    val nx = (x - (box.width - w) / 2f) / w
    val ny = (y - (box.height - h) / 2f) / h
    return if (nx in 0f..1f && ny in 0f..1f) Offset(nx, ny) else null
}

/** Full-screen live picture of the PC. View mode: pinch to zoom. Control mode: your finger is the mouse. */
@Composable
fun ScreenViewer(api: Api, onClose: () -> Unit) {
    val context = LocalContext.current
    val view = LocalView.current
    val haptic = LocalHapticFeedback.current
    val scope = rememberCoroutineScope()
    val ui = ui; val life = LocalLifecycleOwner.current.lifecycle
    var image by remember { mutableStateOf<ImageBitmap?>(null) }
    var error by remember { mutableStateOf("") }
    var notice by remember { mutableStateOf("") }
    var paused by remember { mutableStateOf(false) }
    var chrome by remember { mutableStateOf(true) }
    var control by remember { mutableStateOf(prefs(context).getBoolean("remote_control", true)) }
    var keyboard by remember { mutableStateOf(false) }
    var landscape by remember { mutableStateOf(false) }
    var preset by remember { mutableIntStateOf(prefs(context).getInt("screen_quality", 1)) }
    var fps by remember { mutableStateOf(0f) }
    var scale by remember { mutableStateOf(1f) }
    var offset by remember { mutableStateOf(Offset.Zero) }
    var box by remember { mutableStateOf(IntSize.Zero) }
    var touchAt by remember { mutableStateOf<Offset?>(null) }
    val ripple = remember { Animatable(0f) }

    // Full screen while watching; put everything back afterwards.
    DisposableEffect(Unit) {
        val activity = context as? Activity
        val window = activity?.window
        val bars = window?.let { WindowCompat.getInsetsController(it, view) }
        bars?.systemBarsBehavior = WindowInsetsControllerCompat.BEHAVIOR_SHOW_TRANSIENT_BARS_BY_SWIPE
        bars?.hide(WindowInsetsCompat.Type.systemBars())
        view.keepScreenOn = true
        onDispose {
            bars?.show(WindowInsetsCompat.Type.systemBars())
            view.keepScreenOn = false
            activity?.requestedOrientation = ActivityInfo.SCREEN_ORIENTATION_UNSPECIFIED
        }
    }
    LaunchedEffect(landscape) {
        (context as? Activity)?.requestedOrientation =
            if (landscape) ActivityInfo.SCREEN_ORIENTATION_SENSOR_LANDSCAPE else ActivityInfo.SCREEN_ORIENTATION_UNSPECIFIED
    }
    LaunchedEffect(control) { prefs(context).edit().putBoolean("remote_control", control).apply() }

    // Frames: a few on the way at once, so the PC never sits waiting for the next request
    // (one at a time, the trip from phone to PC and back capped it near 10 per second).
    // Only a newer frame than the one on screen is shown.
    LaunchedEffect(paused, preset) {
        prefs(context).edit().putInt("screen_quality", preset).apply()
        var last = System.nanoTime()
        var asked = 0L
        var shown = 0L
        if (!paused) life.repeatOnLifecycle(Lifecycle.State.STARTED) { repeat(FRAMES_ON_THE_WAY) {
            launch {
                while (true) {
                    val mine = ++asked
                    runCatching { frame(api, preset) }
                        .onSuccess {
                            if (mine > shown) {
                                shown = mine; image = it; error = ""
                                val now = System.nanoTime(); fps = fps * 0.8f + 0.2f * (1e9f / (now - last)); last = now
                            }
                        }
                        .onFailure { if (it is CancellationException) throw it; error = friendly(it); delay(1500); last = System.nanoTime() }
                }
            }
        } }
    }

    // Input goes out in order, one at a time. While a drag is busy, only the newest
    // mouse position is sent; older in-between positions are dropped, so drags never lag behind.
    val outbox = remember { Channel<JSONObject>(capacity = Channel.UNLIMITED) }
    LaunchedEffect(Unit) {
        val waiting = ArrayDeque<JSONObject>()
        while (true) {
            if (waiting.isEmpty()) waiting.addLast(outbox.receive())
            while (true) { waiting.addLast(outbox.tryReceive().getOrNull() ?: break) }
            var event = waiting.removeFirst()
            while (event.optString("kind") == "move" && waiting.firstOrNull()?.optString("kind") == "move") {
                event = waiting.removeFirst()
            }
            io { api.input(event) }.onFailure { notice = friendly(it) }
        }
    }
    var lastMove by remember { mutableLongStateOf(0L) }
    var held by remember { mutableStateOf<Offset?>(null) }  // where the mouse button is down
    DisposableEffect(Unit) { onDispose { held?.let { at -> thread { runCatching { api.input(JSONObject().put("kind", "up").put("x", at.x.toDouble()).put("y", at.y.toDouble())) } } } } }  // closed half way through a drag: let go
    fun send(kind: String, at: Offset? = null, build: JSONObject.() -> Unit = {}) {
        val e = JSONObject().put("kind", kind)
        if (at != null) e.put("x", at.x.toDouble()).put("y", at.y.toDouble())
        e.build()
        if (kind == "move") {
            val now = System.currentTimeMillis()
            if (now - lastMove < 50) return
            lastMove = now
        }
        when (kind) { "down", "move" -> held = at; "up" -> held = null }
        outbox.trySend(e)
    }
    fun flash(p: Offset) { touchAt = p; scope.launch { ripple.snapTo(0f); ripple.animateTo(1f, ui.fade(380)) } }
    fun inside(o: Offset) = (box.width * (scale - 1) / 2).let { x -> (box.height * (scale - 1) / 2).let { y -> Offset(o.x.coerceIn(-x, x), o.y.coerceIn(-y, y)) } }
    var pendingTap by remember { mutableStateOf<kotlinx.coroutines.Job?>(null) }
    var lastTapAt by remember { mutableStateOf(0L) }
    // Sideways: the picture gets the whole screen; the controls hide behind a small button.
    val sideways = LocalConfiguration.current.orientation == Configuration.ORIENTATION_LANDSCAPE
    var peek by remember { mutableStateOf(false) }
    LaunchedEffect(sideways) { peek = false }
    val showChrome = if (sideways) peek else chrome
    // The newest frame, read inside the gesture without restarting it on every frame.
    val currentImage by rememberUpdatedState(image)
    val sidewaysNow by rememberUpdatedState(sideways)

    Box(Modifier.fillMaxSize().background(Color.Black).onSizeChanged { box = it }
        .pointerInput(control) {
            awaitEachGesture {
                val first = awaitFirstDown(requireUnconsumed = false)
                val img = currentImage
                val start = first.position
                val downAt = System.currentTimeMillis()
                var last = start
                var multi = false; var dragging = false; var long = false
                while (true) {
                    val event = withTimeoutOrNull(60) { awaitPointerEvent() }
                    if (event == null) {  // finger resting: long press = right click
                        if (control && !multi && !dragging && !long && img != null &&
                            System.currentTimeMillis() - downAt > 520) {
                            long = true
                            toScreen(start, box, img, scale, offset)?.let { haptic.performHapticFeedback(HapticFeedbackType.LongPress); flash(start); send("right", it) }
                        }
                        continue
                    }
                    val down = event.changes.filter { it.pressed }
                    if (down.isEmpty()) break
                    if (down.size >= 2) {  // two fingers: zoom and move the picture
                        if (dragging && img != null) { toScreen(last, box, img, scale, offset)?.let { send("up", it) }; dragging = false }
                        multi = true
                        scale = (scale * event.calculateZoom()).coerceIn(1f, 6f)
                        offset = inside(offset + event.calculatePan())
                        event.changes.forEach { it.consume() }
                        continue
                    }
                    val change = down.first()
                    val pos = change.position
                    if (!multi && !long) {
                        if (control && img != null) {
                            if (!dragging && (pos - start).getDistance() > viewConfiguration.touchSlop) {
                                toScreen(start, box, img, scale, offset)?.let { dragging = true; send("down", it) }
                            }
                            if (dragging) toScreen(pos, box, img, scale, offset)?.let { send("move", it) }
                        } else if (!control && scale > 1f) {
                            offset = inside(offset + change.positionChange())
                        }
                    }
                    change.consume()
                    last = pos
                }
                val img2 = currentImage ?: return@awaitEachGesture
                when {
                    dragging -> toScreen(last, box, img2, scale, offset)?.let { send("up", it) }
                    multi || long -> Unit
                    !control -> {  // view mode: tap shows/hides the controls, double tap zooms
                        val now = System.currentTimeMillis()
                        if (now - lastTapAt < 300) { scale = if (scale > 1f) 1f else 2.5f; offset = Offset.Zero; lastTapAt = 0 }
                        else { lastTapAt = now; if (sidewaysNow) peek = !peek else chrome = !chrome }
                    }
                    else -> toScreen(start, box, img2, scale, offset)?.let { at ->
                        flash(start)
                        val now = System.currentTimeMillis()
                        if (now - lastTapAt < 300 && pendingTap != null) {  // second tap: double click
                            pendingTap?.cancel(); pendingTap = null; lastTapAt = 0
                            send("double", at)
                        } else {
                            lastTapAt = now
                            pendingTap = scope.launch { delay(220); send("tap", at); pendingTap = null }
                        }
                    }
                }
            }
        }, contentAlignment = Alignment.Center) {
        val img = image
        if (img != null) Image(img, "PC screen", Modifier.fillMaxSize().graphicsLayer {
            scaleX = scale; scaleY = scale; translationX = offset.x; translationY = offset.y
        }, contentScale = ContentScale.Fit)
        else Column(horizontalAlignment = Alignment.CenterHorizontally) {
            Dots(Color.White)
            Spacer(Modifier.height(12.dp))
            Words(error.ifEmpty { "Connecting to your PC…" }, style = ui.small, color = Color.White.copy(alpha = 0.75f))
        }
        // touch ripple
        touchAt?.let { p ->
            Canvas(Modifier.fillMaxSize()) {
                val r = 18.dp.toPx() + 26.dp.toPx() * ripple.value
                drawCircle(Accent.copy(alpha = 0.55f * (1f - ripple.value)), r, p, style = Stroke(3.dp.toPx()))
                drawCircle(Color.White.copy(alpha = 0.35f * (1f - ripple.value)), 7.dp.toPx(), p)
            }
        }

        // Sideways: one small button to bring the controls back (or hide them again)
        if (sideways) {
            Box(Modifier.align(Alignment.TopEnd).displayCutoutPadding().padding(10.dp).size(48.dp).clip(CircleShape)
                .background(Color.Black.copy(alpha = if (peek) 0.7f else 0.35f))
                .border(0.5.dp, GlassLine, CircleShape)
                .clickable(onClickLabel = if (peek) "Hide the buttons" else "Show the buttons") { peek = !peek; haptic.performHapticFeedback(HapticFeedbackType.TextHandleMove) }
                .semantics { contentDescription = "Buttons" },
                contentAlignment = Alignment.Center) {
                Sign(if (peek) I.close else I.sliders, 18.dp, Color.White.copy(alpha = 0.85f))
            }
        }

        // top bar
        AnimatedVisibility(showChrome, Modifier.align(Alignment.TopCenter), enter = fadeIn(ui.fade()) + slideInVertically(ui.move(280)) { -it }, exit = fadeOut(ui.fade(140)) + slideOutVertically(ui.fade(160)) { -it }) {
            Row(Modifier.fillMaxWidth().statusBarsPadding().padding(10.dp).clip(RoundedCornerShape(18.dp)).background(Glass)
                .border(0.5.dp, GlassLine, RoundedCornerShape(18.dp)).padding(horizontal = 8.dp, vertical = 6.dp),
                verticalAlignment = Alignment.CenterVertically) {
                Words("Done", style = ui.head, color = Accent, modifier = Modifier.clip(CircleShape).clickable { onClose() }.heightIn(min = 48.dp).wrapContentHeight().padding(horizontal = 12.dp))
                Spacer(Modifier.weight(1f))
                Column(horizontalAlignment = Alignment.CenterHorizontally) {
                    Words("Your PC", style = ui.head, color = Color.White)
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Box(Modifier.size(6.dp).clip(CircleShape).background(if (paused) Color.Gray else if (error.isEmpty()) Color(0xFF30D158) else Color(0xFFFF9F0A)))
                        Spacer(Modifier.width(5.dp))
                        Words(if (paused) "Paused" else if (error.isNotEmpty() && image != null) "Reconnecting…" else "Live · %.1f fps".format(fps),
                            style = ui.tiny, color = Color.White.copy(alpha = 0.7f))
                    }
                }
                Spacer(Modifier.weight(1f))
                ChromeButton(if (paused) I.play else I.pause, if (paused) "Go on" else "Pause the picture") { paused = !paused }
                ChromeButton(I.turn, "Turn sideways") { landscape = !landscape }
            }
        }

        // bottom controls
        AnimatedVisibility(showChrome, Modifier.align(Alignment.BottomCenter), enter = fadeIn(ui.fade()) + slideInVertically(ui.move(280)) { it }, exit = fadeOut(ui.fade(140)) + slideOutVertically(ui.fade(160)) { it }) {
            Column(Modifier.fillMaxWidth().navigationBarsPadding().imePadding().padding(10.dp).clip(RoundedCornerShape(22.dp)).background(Glass)
                .border(0.5.dp, GlassLine, RoundedCornerShape(22.dp)).padding(12.dp)) {
                CompositionLocalProvider(LocalUi provides remember(ui.look) { Ui(Looks.now, true) }) {
                    Segments(listOf(false to "View", true to "Control"), control, Modifier.fillMaxWidth()) { control = it }
                }
                if (control) {
                    Spacer(Modifier.height(10.dp))
                    Row(Modifier.fillMaxWidth().horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        KeyChip("Scroll ▲") { send("scroll", Offset(0.5f, 0.5f)) { put("amount", 3) } }
                        KeyChip("Scroll ▼") { send("scroll", Offset(0.5f, 0.5f)) { put("amount", -3) } }
                        KeyChip(if (keyboard) "Hide keys" else "Keyboard") { keyboard = !keyboard }
                        KeyChip("Enter") { send("key") { put("key", "enter") } }
                        KeyChip("⌫") { send("key") { put("key", "backspace") } }
                        KeyChip("Esc") { send("key") { put("key", "escape") } }
                        KeyChip("Alt+Tab") { send("key") { put("key", "alt_tab") } }
                        KeyChip("Win") { send("key") { put("key", "win") } }
                    }
                    if (keyboard) KeyboardPanel(onText = { t -> send("text") { put("text", t) } }, onKey = { k -> send("key") { put("key", k) } })
                    Words("Tap = click · double tap = double click · hold = right click · drag = drag · two fingers = zoom",
                        style = ui.tiny, color = Color.White.copy(alpha = 0.55f), modifier = Modifier.padding(top = 8.dp))
                } else {
                    Spacer(Modifier.height(10.dp))
                    CompositionLocalProvider(LocalUi provides remember(ui.look) { Ui(Looks.now, true) }) {
                        Segments(QUALITY.mapIndexed { i, q -> i to q.first }, preset, Modifier.fillMaxWidth()) { preset = it }
                    }
                    Words("Pinch or double-tap to zoom. Switch to Control to use the mouse.",
                        style = ui.tiny, color = Color.White.copy(alpha = 0.55f), modifier = Modifier.padding(top = 8.dp))
                }
            }
        }
        if (notice.isNotEmpty()) {
            LaunchedEffect(notice) { delay(3500); notice = "" }
            Words(notice, style = ui.small, color = Color.White, modifier = Modifier.align(Alignment.Center)
                .clip(RoundedCornerShape(14.dp)).background(Glass).padding(horizontal = 16.dp, vertical = 10.dp))
        }
    }
}

@Composable
private fun ChromeButton(glyph: I, label: String, onClick: () -> Unit) {
    Box(Modifier.size(48.dp).clip(CircleShape).clickable { onClick() }.semantics { contentDescription = label }, contentAlignment = Alignment.Center) {
        Box(Modifier.size(38.dp).background(Color.White.copy(alpha = 0.14f), CircleShape), Alignment.Center) { Sign(glyph, 18.dp, Color.White) }
    }
}

@Composable
private fun KeyChip(label: String, onClick: () -> Unit) {
    val haptic = LocalHapticFeedback.current
    Words(label, style = ui.small.copy(fontWeight = FontWeight.Medium), color = Color.White,
        modifier = Modifier.clip(RoundedCornerShape(11.dp)).background(Color.White.copy(alpha = 0.14f))
            .clickable { haptic.performHapticFeedback(HapticFeedbackType.TextHandleMove); onClick() }
            .heightIn(min = 44.dp).wrapContentHeight().padding(horizontal = 14.dp))
}

@Composable
private fun KeyboardPanel(onText: (String) -> Unit, onKey: (String) -> Unit) {
    var text by remember { mutableStateOf("") }
    val focus = remember { FocusRequester() }
    LaunchedEffect(Unit) { delay(120); runCatching { focus.requestFocus() } }
    Column(Modifier.padding(top = 10.dp)) {
        Row(Modifier.fillMaxWidth().clip(RoundedCornerShape(14.dp)).background(Color.White.copy(alpha = 0.10f))
            .padding(start = 14.dp, end = 6.dp, top = 6.dp, bottom = 6.dp), verticalAlignment = Alignment.CenterVertically) {
            Box(Modifier.weight(1f)) {
                if (text.isEmpty()) Words("Type on your PC…", style = ui.body, color = Color.White.copy(alpha = 0.4f))
                BasicTextField(text, { text = it }, Modifier.fillMaxWidth().focusRequester(focus), singleLine = true,
                    textStyle = ui.body.copy(color = Color.White), cursorBrush = SolidColor(Accent),
                    keyboardOptions = KeyboardOptions(imeAction = ImeAction.Send),
                    keyboardActions = KeyboardActions(onSend = { if (text.isNotEmpty()) onText(text); text = "" }))
            }
            Box(Modifier.size(44.dp).clip(CircleShape).background(Accent).clickable { if (text.isNotEmpty()) onText(text); text = "" }.semantics { contentDescription = "Send" },
                contentAlignment = Alignment.Center) { Sign(I.send, 16.dp, Color.White) }
        }
        Row(Modifier.padding(top = 8.dp).horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            listOf("Tab" to "tab", "←" to "left", "↑" to "up", "↓" to "down", "→" to "right", "Copy" to "copy",
                "Paste" to "paste", "Undo" to "undo", "Select all" to "select_all", "Del" to "delete").forEach { (label, key) ->
                KeyChip(label) { onKey(key) }
            }
        }
    }
}
