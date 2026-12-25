package deskmate.phone

import android.graphics.BitmapFactory
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.alpha
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.ImageBitmap
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.compose.LocalLifecycleOwner
import androidx.lifecycle.repeatOnLifecycle
import kotlinx.coroutines.delay

/** Screen frames requested at the same time; more hides the trip through the network. */
const val FRAMES_ON_THE_WAY = 3

/** Screen quality presets: label, width, JPEG quality. */
val QUALITY = listOf(Triple("Saver", 960, 40), Triple("Balanced", 1280, 55), Triple("Sharp", 1920, 70))

suspend fun frame(api: Api, preset: Int): ImageBitmap {
    val (_, w, q) = QUALITY[preset.coerceIn(0, 2)]
    // download and decode off the main thread, so the screen never stutters
    return io {
        val bytes = api.bytes("/api/pc/screen?width=$w&quality=$q")
        BitmapFactory.decodeByteArray(bytes, 0, bytes.size)?.asImageBitmap() ?: throw java.io.IOException("bad picture")
    }.getOrThrow()
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
fun PcPage(mate: Mate, nav: Nav) {
    val ui = ui; val context = LocalContext.current
    var input by rememberSaveable { mutableStateOf("") }
    var volume by rememberSaveable { mutableIntStateOf(-1) }  // the PC doesn't say how loud it is, so nobody knows until he sets it
    val online = mate.pc.on == true; val enabled = online && !mate.asking
    val here = LocalShown.current && nav.over == null
    val life = LocalLifecycleOwner.current.lifecycle
    LaunchedEffect(online, here, life) {
        if (online && here) life.repeatOnLifecycle(Lifecycle.State.RESUMED) { while (true) { mate.look(); delay(10_000) } }
    }
    fun send() { if (enabled && input.isNotBlank()) { mate.askPc(input); input = "" } }
    fun tell(command: String) = mate.askPc(command, quiet = true)
    ListPage("PC", tools = { Round(I.refresh, "Refresh") { mate.refresh("pc") } }) {
        item(key = "state") {
            Column(Modifier.fillMaxWidth().feature(ui).padding(14.dp), Arrangement.spacedBy(13.dp)) {
                Row(horizontalArrangement = Arrangement.spacedBy(12.dp), verticalAlignment = Alignment.CenterVertically) {
                    Badge(I.monitor, if (online) ui.green else ui.soft, 46.dp)
                    Column(Modifier.weight(1f)) {
                        Words(if (online) "Your PC is on" else if (mate.pc.on == null) "Looking for your PC…" else "Your PC is off", ui.big, lines = 1)
                        Words(if (online) listOf(mate.pc.app, mate.pc.doing).filter(String::isNotBlank).joinToString(" · ").ifEmpty { "Not doing much" } else if (mate.pc.on == null) "Give me a second." else "Turn it on and open Deskmate there.", ui.small, ui.soft, lines = 2)
                    }
                }
                if (online) {
                    val preview = mate.preview
                    Box(Modifier.fillMaxWidth().aspectRatio(16f / 9f).clip(RoundedCornerShape(ui.mid)).background(Color(0xFF17171B)).press(label = "Open remote", deep = .985f) { nav.over = Over.screen }, Alignment.Center) {
                        if (preview != null && mate.previewError.isEmpty()) Image(preview, "PC screen", Modifier.fillMaxSize(), contentScale = ContentScale.Fit)
                        else if (mate.previewError.isEmpty()) Dots(Color.White) else Words(mate.previewError, ui.small, Color.White, Modifier.padding(20.dp), align = TextAlign.Center)
                    }
                    Btn("Remote", Modifier.fillMaxWidth(), I.expand, main = true) { nav.over = Over.screen }
                }
            }
        }
        if (!online) return@ListPage
        item(key = "ask") {
            Column(Modifier.fillMaxWidth().card(ui).padding(14.dp), Arrangement.spacedBy(12.dp)) {
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalAlignment = Alignment.CenterVertically) {
                    Entry(input, { input = it }, "Open, find, close…", Modifier.weight(1f), ime = ImeAction.Send, done = ::send)
                    Round(I.send, "Send", size = 48.dp, main = true, enabled = enabled && input.isNotBlank(), onClick = ::send)
                }
                FlowRow(horizontalArrangement = Arrangement.spacedBy(7.dp), verticalArrangement = Arrangement.spacedBy(7.dp)) {
                    for (it in listOf("What's open?", "Open Discord", "Open Spotify", "Open youtube.com", "Show my desktop")) Chip(it, enabled = enabled) { mate.askPc(it) }
                }
            }
        }
        if (mate.asked.isNotEmpty()) item(key = "said") { Lines(mate.asked.toList(), glide()) { e -> Line(e.said, e.asked, ink = if (e.failed) ui.bad else ui.ink, lines = Int.MAX_VALUE) } }
        item(key = "sound") {
            Label("Sound")
            Column(Modifier.fillMaxWidth().card(ui).padding(horizontal = 14.dp, vertical = 10.dp)) {
                Row(horizontalArrangement = Arrangement.spacedBy(6.dp), verticalAlignment = Alignment.CenterVertically) {
                    Round(I.minus, "Quieter", enabled = enabled, bare = true) { tell("quieter"); volume = -1 }
                    Slide(if (volume < 0) 50 else volume, 0..100, "Volume", Modifier.weight(1f).alpha(if (volume < 0) .55f else 1f), enabled = online, done = { tell("set volume to $volume") }) { volume = it }
                    Round(I.plus, "Louder", enabled = enabled, bare = true) { tell("louder"); volume = -1 }
                    Words(if (volume < 0) "" else "$volume", ui.head.copy(fontFeatureSettings = "tnum"), ui.soft, Modifier.widthIn(min = 30.dp), 1, TextAlign.End)
                }
                Row(Modifier.fillMaxWidth(), Arrangement.SpaceEvenly, Alignment.CenterVertically) {
                    Round(I.mute, "Mute or unmute", enabled = enabled, bare = true) { tell("mute") }
                    Round(I.prev, "Previous track", enabled = enabled, bare = true) { tell("previous") }
                    Round(I.play, "Play or pause", size = 52.dp, main = true, enabled = enabled) { tell("play") }
                    Round(I.next, "Next track", enabled = enabled, bare = true) { tell("next") }
                }
            }
        }
        item(key = "power") {
            Label("Power")
            Column(Modifier.fillMaxWidth().card(ui).padding(14.dp), Arrangement.spacedBy(10.dp)) {
                Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                    Btn("Lock", Modifier.weight(1f), I.lock, enabled = enabled) { tell("lock the pc") }
                    Btn("Cancel shutdown", Modifier.weight(1f), quiet = true, enabled = enabled) { tell("cancel shutdown") }
                }
                Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                    Btn("Restart", Modifier.weight(1f), I.turn, bad = true, enabled = enabled) { tell("restart the pc") }
                    Btn("Shut down", Modifier.weight(1f), I.power, bad = true, enabled = enabled) { tell("shut down the pc") }
                }
                Words("I'll ask before I do one of the red ones.", ui.small, ui.soft)
            }
        }
    }
}
