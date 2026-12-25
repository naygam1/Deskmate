package deskmate.phone

import android.content.ActivityNotFoundException
import android.content.ClipData
import android.content.ClipboardManager
import android.content.Intent
import android.graphics.BitmapFactory
import android.net.Uri
import android.os.Build
import android.speech.RecognizerIntent
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.animation.*
import androidx.compose.animation.core.Animatable
import androidx.compose.animation.core.AnimationVector1D
import androidx.compose.animation.core.MutableTransitionState
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.itemsIndexed
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicText
import androidx.compose.foundation.verticalScroll
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.drawWithContent
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.ImageBitmap
import androidx.compose.ui.graphics.Shape
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.graphics.drawscope.clipRect
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.layout.LayoutCoordinates
import androidx.compose.ui.layout.boundsInRoot
import androidx.compose.ui.layout.onPlaced
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalView
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.stateDescription
import androidx.compose.ui.text.TextLayoutResult
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import java.time.Instant
import java.time.ZoneId
import java.time.format.DateTimeFormatter
import kotlinx.coroutines.launch

val QUICK = listOf("How are you?", "What can you do?", "What's on my PC?", "Tell me something nice")

@Composable
fun Chat(mate: Mate, nav: Nav, call: () -> Unit) {
    val keys = WindowInsets.ime.add(WindowInsets(bottom = 8.dp)).union(WindowInsets(bottom = LocalBottom.current + 4.dp))
    Column(Modifier.fillMaxSize().statusBarsPadding().windowInsetsPadding(keys), horizontalAlignment = Alignment.CenterHorizontally) {
        val wide = Modifier.widthIn(max = 680.dp).fillMaxWidth()
        ChatHead(mate, nav, wide, call)
        Talk(mate, nav, wide.weight(1f))
        Composer(mate, wide)
    }
}

@Composable
private fun ChatHead(mate: Mate, nav: Nav, modifier: Modifier, call: () -> Unit) {
    val ui = ui
    val (state, tone) = when {
        mate.typing -> "Thinking…" to ui.accent
        mate.answering -> "Typing…" to ui.accent
        mate.speaker.speaking -> "Speaking…" to ui.accent
        mate.reachable == false -> "Offline" to ui.bad
        mate.reachable == null -> "Connecting…" to ui.faint
        else -> "Online" to ui.good
    }
    Row(modifier.padding(start = 16.dp, end = 14.dp, top = 8.dp, bottom = 6.dp), Arrangement.spacedBy(8.dp), Alignment.CenterVertically) {
        Box {
            Face(44.dp)
            Box(Modifier.align(Alignment.BottomEnd).size(14.dp).background(ui.page, CircleShape).padding(2.5.dp).background(tone, CircleShape))
        }
        Column(Modifier.weight(1f).padding(start = 4.dp)) {
            Words("$me", ui.big, modifier = Modifier.semantics { heading() }, lines = 1)
            Words(state, ui.small, ui.soft, lines = 1)
        }
        Round(if (mate.speaks) I.voice else I.mute, if (mate.speaks) "Mute replies" else "Speak replies") {
            mate.speakReplies(!mate.speaks)
            mate.toast = if (mate.speaks) "I’ll read my replies out loud." else "Text only now."
        }
        Round(I.call, "Call $me", enabled = !mate.answering, onClick = call)
        Round(I.more, "Chat options") {
            nav.show { close ->
                Words("Chat", ui.big)
                Line("Chat appearance", icon = I.palette, onClick = { close(); nav.part = "chat"; nav.go(Spot.settings) })
                val can = !mate.answering && mate.said.isNotEmpty()
                Line("Clear chat", icon = I.trash, tint = if (can) ui.bad else ui.faint, ink = if (can) ui.bad else ui.faint, onClick = if (!can) null else {{
                    close()
                    nav.ask("Clear conversation?", "The recent chat is removed on your PC too.", "Clear", act = mate::clearChat)
                }})
            }
        }
    }
}

/** The lines with the time above them: the first one this phone was there for, and the first after half an hour of silence. */
internal fun pauses(lines: List<Say>): Set<Int> = buildSet {
    var last = 0L
    for (line in lines) if (line.at > 0) { if (line.at - last > 30 * 60_000) add(line.id); last = line.at }
}

private fun moment(at: Long, clock24: Boolean): String {
    val then = Instant.ofEpochMilli(at).atZone(ZoneId.systemDefault()); val today = thisDay
    val day = when (then.toLocalDate()) { today -> "Today"; today.minusDays(1) -> "Yesterday"; else -> then.format(DateTimeFormatter.ofPattern("EEE, d MMM")) }
    return "$day, " + displayTime(then.hour * 60 + then.minute, clock24)
}

@Composable
private fun Talk(mate: Mate, nav: Nav, modifier: Modifier) {
    val ui = ui; val scope = rememberCoroutineScope(); val list = rememberLazyListState(); val view = LocalView.current
    val said = mate.said.toList()
    // while she thinks, her line is there without words; they come into the same bubble, so it grows instead of being replaced
    val lines = if (mate.typing && said.isNotEmpty()) said + Say(said.last().id + 1, false, "") else said
    val timed = remember(lines) { pauses(lines) }
    val newest = lines.lastOrNull()?.id ?: -1
    val read = remember { intArrayOf(newest) }
    SideEffect {  // the newest line stays in view, unless you are reading further up
        if (newest > read[0] && (list.firstVisibleItemIndex <= 1 || lines.any { it.mine && it.id > read[0] })) list.requestScrollToItem(0)
        read[0] = newest
    }
    LaunchedEffect(mate.answering) {  // read out when it is complete, not with every word
        if (!mate.answering) said.lastOrNull()?.let { if (!it.mine && System.currentTimeMillis() - it.at < 60_000) view.announceForAccessibility("$me: ${it.text}") }
    }
    Box(modifier) {
        LazyColumn(Modifier.fillMaxSize().fadeEdges(16.dp) { 12.dp.toPx() }, list, PaddingValues(14.dp, 16.dp, 14.dp, 12.dp), reverseLayout = true) {
            itemsIndexed(lines.asReversed(), { _, line -> line.id }) { i, line ->
                val above = lines.getOrNull(lines.lastIndex - i - 1); val below = lines.getOrNull(lines.size - i)
                Bubble(line, above?.mine == line.mine && line.id !in timed, below?.mine == line.mine && below.id !in timed, line.id in timed, i == 0, mate, nav)
            }
        }
        AnimatedVisibility(lines.isEmpty() && mate.chatRead, enter = fadeIn(ui.fade(260)), exit = fadeOut(ui.fade(130))) { Start(mate) }
        val away by remember { derivedStateOf { list.firstVisibleItemIndex > 1 } }
        AnimatedVisibility(away, Modifier.align(Alignment.BottomCenter).padding(bottom = 12.dp), enter = fadeIn(ui.fade(160)) + scaleIn(ui.spring(), .8f), exit = fadeOut(ui.fade(130)) + scaleOut(ui.fade(130), .8f)) {
            Row(Modifier.press { scope.launch { if (ui.pace > 0) list.animateScrollToItem(0) else list.scrollToItem(0) } }.card(ui, 24.dp, ui.float, 1.4f).heightIn(min = 48.dp).padding(horizontal = 18.dp),
                Arrangement.spacedBy(7.dp), Alignment.CenterVertically) {
                Sign(I.down, 18.dp, ui.accentInk)
                Words("Newest", ui.small.copy(fontWeight = FontWeight(580)), ui.accentInk, lines = 1)
            }
        }
    }
}

/** One line. [up] and [down] say whether the one above or below belongs to it. */
@Composable
private fun Bubble(line: Say, up: Boolean, down: Boolean, time: Boolean, newest: Boolean, mate: Mate, nav: Nav) {
    val ui = ui; val look = ui.look; val context = LocalContext.current; val mine = line.mine
    val place = remember { arrayOfNulls<LayoutCoordinates>(1) }
    val written = remember { Animatable(line.text.length.toFloat()) }  // how many letters are there already
    LaunchedEffect(line.text) { written.animateTo(line.text.length.toFloat(), ui.move(450)) }
    // Something new takes its room little by little and so pushes the rest up. That is a layout per frame, but only of this one line.
    val here = remember { MutableTransitionState(line.text.isNotEmpty() && System.currentTimeMillis() - line.at > 800) }.apply { targetState = true }
    fun options() {
        val from = place[0]?.takeIf { it.isAttached }?.boundsInRoot() ?: return
        if (line.text.isNotEmpty()) nav.menu = Menu(from, mine, if (line.at > 0) moment(line.at, look.clock24) else "", listOf(
            Triple(I.copy, "Copy") {
                context.getSystemService(ClipboardManager::class.java).setPrimaryClip(ClipData.newPlainText("$me", line.text))
                if (Build.VERSION.SDK_INT < 33) mate.toast = "Copied"  // newer phones say so themselves
            },
            Triple(I.voice, "Read aloud") { mate.speaker.speak(line.text) },
            Triple(I.share, "Share") { context.startActivity(Intent.createChooser(Intent(Intent.ACTION_SEND).setType("text/plain").putExtra(Intent.EXTRA_TEXT, line.text), null)) }))
    }
    AnimatedVisibility(here, enter = expandVertically(ui.move(300), Alignment.Top, clip = false) + fadeIn(ui.fade(220)), exit = ExitTransition.None) {
        Column(Modifier.fillMaxWidth().padding(top = if (up) 3.dp else 14.dp)) {
            if (time) Words(moment(line.at, look.clock24), ui.tiny, ui.soft, Modifier.align(Alignment.CenterHorizontally).padding(top = 4.dp, bottom = 12.dp))
            Row(Modifier.fillMaxWidth().padding(start = if (mine) 52.dp else 0.dp, end = if (mine) 0.dp else 40.dp), if (mine) Arrangement.End else Arrangement.Start, Alignment.Bottom) {
                if (!mine && look.faces) Box(Modifier.width(36.dp)) { if (!down) Face(28.dp) }
                val big = look.bubbleRound.dp; val small = if (look.bubble == "round") big else minOf(big, 5.dp); val top = if (up) small else big
                val shape: Shape = if (mine) RoundedCornerShape(big, top, small, big) else RoundedCornerShape(top, big, big, small)
                val own = if (mine) look.mine else look.hers
                val color = when {
                    line.failed -> ui.solid.mix(ui.bad, .12f)
                    own.isNotEmpty() -> colour(own)
                    !mine -> ui.float
                    look.bubble == "soft" -> ui.solid.mix(ui.accent, .31f)
                    else -> ui.accent
                }
                val fill = if (!mine || own.isNotEmpty()) SolidColor(color) else if (look.bubble == "soft") Brush.linearGradient(listOf(color, ui.solid.mix(ui.partner, .38f))) else ui.grad
                val ink = when { line.failed -> ui.bad; mine && own.isEmpty() && look.bubble != "soft" -> ui.onAccent; else -> color.words() }
                Box(Modifier.onPlaced { place[0] = it }.press(line.text.isNotEmpty(), if (line.failed) "Try again" else "Copy, read aloud or share", deep = .98f, hold = ::options) { if (line.failed) mate.retry(line) else options() }
                    .clip(shape).background(fill).then(if (mine || own.isNotEmpty()) Modifier else Modifier.border(1.dp, ui.line, shape))
                    .semantics { stateDescription = if (mine) "You" else "$me" }.animateContentSize(ui.move(200)).padding(horizontal = 14.dp, vertical = 9.dp)) {
                    if (line.text.isEmpty()) Dots()
                    else Written(if (line.failed) line.text + "\nTap to try again" else line.text, ui.words(look.chatSize.toFloat()).copy(color = ink), written)
                }
            }
        }
    }
}

/** Words that appear from left to right instead of in jumps. They are laid out once; only drawing goes on. */
@Composable
internal fun Written(text: String, style: TextStyle, far: Animatable<Float, AnimationVector1D>) {
    var laid by remember { mutableStateOf<TextLayoutResult?>(null) }
    BasicText(text, Modifier.drawWithContent {
        val at = far.value.toInt(); val words = laid
        if (words == null || !far.isRunning || at >= words.layoutInput.text.length) return@drawWithContent drawContent()
        val row = words.getLineForOffset(at); val top = words.getLineTop(row); val x = words.getHorizontalPosition(at, true)
        clipRect(bottom = top) { this@drawWithContent.drawContent() }
        melt(top, words.getLineBottom(row), Brush.horizontalGradient(listOf(Color.Black, Color.Transparent), x, x + 44.dp.toPx())) { this@drawWithContent.drawContent() }
    }, style, onTextLayout = { laid = it })
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun Start(mate: Mate) {
    val ui = ui
    Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(horizontal = 24.dp, vertical = 12.dp), Arrangement.spacedBy(5.dp, Alignment.CenterVertically), Alignment.CenterHorizontally) {
        Artwork("sitting", Modifier.height(176.dp), 700, ContentScale.Fit, frame = false)
        Words("What’s on your mind?", ui.big, modifier = Modifier.padding(top = 14.dp), align = TextAlign.Center)
        Words("Ask me something, or just talk.", ui.body, ui.soft, align = TextAlign.Center)
        if (ui.look.quick) FlowRow(Modifier.padding(top = 12.dp), Arrangement.spacedBy(8.dp, Alignment.CenterHorizontally), Arrangement.spacedBy(8.dp)) {
            for (text in QUICK) Chip(text, fill = if (ui.dark) ui.fillMore else ui.float) { mate.send(text) }
        }
    }
}

@Composable
private fun Composer(mate: Mate, modifier: Modifier) {
    val ui = ui; val look = ui.look; val context = LocalContext.current
    val busy = mate.answering
    var input by rememberSaveable { mutableStateOf("") }
    var photo by rememberSaveable { mutableStateOf<Uri?>(null) }
    var small by remember { mutableStateOf<ImageBitmap?>(null) }  // stays while its place closes
    LaunchedEffect(photo) {
        val uri = photo ?: return@LaunchedEffect
        small = null
        small = io { smallPhoto(context, uri).let { BitmapFactory.decodeByteArray(it, 0, it.size, BitmapFactory.Options().apply { inSampleSize = 4 }).asImageBitmap() } }.getOrNull()
    }
    fun send() {
        if (mate.answering) return
        val picked = photo; val typed = input
        if (picked != null) mate.askPhoto(picked, typed) { if (photo == null && input.isEmpty()) { photo = picked; input = typed } } else if (input.isNotBlank()) mate.send(input) else return
        input = ""; photo = null
    }
    val listen = rememberLauncherForActivityResult(ActivityResultContracts.StartActivityForResult()) { result ->
        result.data?.getStringArrayListExtra(RecognizerIntent.EXTRA_RESULTS)?.firstOrNull()?.let(mate::send)
    }
    val pick = rememberLauncherForActivityResult(ActivityResultContracts.GetContent()) { if (it != null) photo = it }
    fun talk() = try {
        listen.launch(Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH)
            .putExtra(RecognizerIntent.EXTRA_LANGUAGE_MODEL, RecognizerIntent.LANGUAGE_MODEL_FREE_FORM)
            .putExtra(RecognizerIntent.EXTRA_LANGUAGE, "en-US").putExtra(RecognizerIntent.EXTRA_PROMPT, "Talk to $me"))
    } catch (_: ActivityNotFoundException) {
        mate.toast = "No speech service. Try your keyboard’s mic."
    }
    val talked by remember(mate) { derivedStateOf { mate.said.isNotEmpty() } }
    Column(modifier) {
        AnimatedVisibility(look.quick && talked && !busy && input.isEmpty() && photo == null && !lying, enter = expandVertically(ui.move(260)) + fadeIn(ui.fade(200)), exit = shrinkVertically(ui.move(200)) + fadeOut(ui.fade(120))) {
            LazyRow(horizontalArrangement = Arrangement.spacedBy(8.dp), contentPadding = PaddingValues(14.dp, 0.dp, 14.dp, 8.dp)) {
                items(QUICK) { Chip(it, fill = if (ui.dark) ui.fillMore else ui.float) { mate.send(it) } }
            }
        }
        Column(Modifier.padding(horizontal = 12.dp).fillMaxWidth().card(ui, minOf(ui.r * 1.4f, 30.dp), ui.float, 1.5f).padding(6.dp)) {
            AnimatedVisibility(photo != null, enter = expandVertically(ui.move(260)) + fadeIn(ui.fade(200)), exit = shrinkVertically(ui.move(200)) + fadeOut(ui.fade(120))) {
                Row(Modifier.padding(start = 6.dp, top = 6.dp, bottom = 4.dp), Arrangement.spacedBy(12.dp), Alignment.CenterVertically) {
                    Box(Modifier.size(64.dp).clip(RoundedCornerShape(minOf(ui.mid, 16.dp))).background(ui.fill)) { small?.let { Image(it, "Your photo", Modifier.fillMaxSize(), contentScale = ContentScale.Crop) } }
                    Words("Ask me something about it, or just send it.", ui.small, ui.soft, Modifier.weight(1f))
                    Round(I.close, "Remove the photo", bare = true) { photo = null }
                }
            }
            Row(horizontalArrangement = Arrangement.spacedBy(4.dp), verticalAlignment = Alignment.Bottom) {
                Round(I.image, "Ask about a photo", size = 48.dp, bare = true, enabled = !busy, tint = ui.soft) { pick.launch("image/*") }
                Entry(input, { input = it }, if (photo == null) "Message" else "What about it?", Modifier.weight(1f), lines = 5, fill = Color.Transparent, ring = false,
                    ime = if (look.enterSends) ImeAction.Send else ImeAction.Default, done = ::send)
                when {
                    busy -> I.stop to "Stop"
                    input.isNotBlank() || photo != null -> I.send to "Send"
                    mate.speaker.speaking -> I.stop to "Stop speaking"
                    else -> I.mic to "Talk"
                }.let { (icon, name) -> Round(icon, name, size = 48.dp, main = true) { when (icon) { I.stop -> mate.hush(); I.send -> send(); else -> talk() } } }
            }
        }
    }
}
