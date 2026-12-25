package deskmate.phone

import android.Manifest
import android.content.Intent
import android.content.pm.PackageManager
import android.graphics.drawable.ColorDrawable
import android.os.Build
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.BackHandler
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.compose.animation.*
import androidx.compose.animation.core.Animatable
import androidx.compose.foundation.Image
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.graphics.toArgb
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import kotlinx.coroutines.launch

class MainActivity : ComponentActivity() {
    private var speaker: Speaker? = null
    private var link by mutableStateOf<PcLink?>(null)

    override fun onCreate(saved: Bundle?) {
        enableEdgeToEdge()
        super.onCreate(saved)
        if (saved != null) intent.removeExtra("page")  // Android threw the app away and brings it back: he is where he was, not where it was opened hours ago
        else link = pcLink(intent)
        val store = prefs(this)
        val api = apiFrom(this)
        speaker = Speaker(this, api)
        Looks.open(this)
        Character.open(this)
        setContent {
            AppTheme {
                val page = ui.page
                SideEffect { window.setBackgroundDrawable(ColorDrawable(page.toArgb())) }  // nothing white behind the app while it opens or the keyboard moves
                var signedIn by remember { mutableStateOf(api.session.isNotEmpty()) }
                val album = remember(signedIn) { Album(this, api) }
                LaunchedEffect(signedIn) {  // asked once you are in, not on the way
                    val allowed = Build.VERSION.SDK_INT < 33 || checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) == PackageManager.PERMISSION_GRANTED
                    if (signedIn && !allowed) requestPermissions(arrayOf(Manifest.permission.POST_NOTIFICATIONS), 1)
                }
                CompositionLocalProvider(LocalAlbum provides album) {
                    Box(Modifier.fillMaxSize()) {
                        if (signedIn && link == null) {
                            val scope = rememberCoroutineScope()
                            val mate = remember { Mate(this@MainActivity, api, speaker!!, album, scope) }
                            Backdrop()
                            Shell(mate) {
                                speaker?.stop()
                                keepSession(this@MainActivity, "")
                                api.session = ""
                                mate.wipe()
                                gently { signedIn = false }
                            }
                        } else {
                            Login(api, link, { gently { link = null } }) {
                                store.edit().putString("url", api.base).apply()
                                keepSession(this@MainActivity, api.session)
                                gently { signedIn = true; link = null }
                            }
                        }
                        Ghost()
                    }
                }
            }
        }
    }

    override fun onNewIntent(intent: Intent) { setIntent(intent); link = pcLink(intent) ?: link; super.onNewIntent(intent) }  // when the app comes back with it, the pages are not there yet to hear of it
    override fun onDestroy() { speaker?.close(); super.onDestroy() }
}

/** The first page. With a [link] from the PC's pairing picture one tap is enough: any web page could send one, so it needs that tap. Else what the PC shows under "Phone app" is typed in here. */
@Composable
fun Login(api: Api, link: PcLink?, leave: () -> Unit, done: () -> Unit) {
    val ui = ui
    var url by rememberSaveable { mutableStateOf(api.base.removePrefix("http://")) }
    var user by rememberSaveable { mutableStateOf("deskmate") }  // what the PC calls it unless someone changed that
    var password by remember { mutableStateOf("") }  // never saved anywhere
    var error by remember { mutableStateOf("") }
    var busy by remember { mutableStateOf(false) }
    val scope = rememberCoroutineScope()
    val shake = remember { Animatable(0f) }
    val ready = !busy && (link != null || url.isNotBlank() && user.isNotBlank() && password.isNotBlank())
    BackHandler(link != null, leave)
    LaunchedEffect(link) { error = "" }
    fun go() {
        if (!ready) return
        busy = true; error = ""
        scope.launch {
            val pc = Api(address(link?.pc ?: url))  // the PC he has stays his until this one lets him in
            io { if (link != null) pc.pair(link.code) else pc.login(user.trim(), password.trim()) }
                .onSuccess { password = ""; api.base = pc.base; api.session = pc.session; done() }
                .onFailure {
                    error = if ((it as? Api.Failure)?.code != 401) friendly(it) else if (link != null) it.message!! else "That name or password is wrong."
                    if (ui.pace > 0) scope.launch { for (to in listOf(-9f, 8f, -6f, 4f, 0f)) shake.animateTo(to, ui.move(70)) }
                }
            busy = false
        }
    }
    Column(Modifier.fillMaxSize().safeDrawingPadding().verticalScroll(rememberScrollState()).padding(horizontal = 18.dp, vertical = 14.dp), Arrangement.Center, Alignment.CenterHorizontally) {
        Column(Modifier.widthIn(max = 440.dp).fillMaxWidth().graphicsLayer { translationX = shake.value.dp.toPx() }, horizontalAlignment = Alignment.CenterHorizontally) {
            Image(painterResource(R.drawable.nobody), null, Modifier.height(if (lying) 96.dp else 190.dp))
            Words("Deskmate", ui.title.copy(fontSize = 38.sp), modifier = Modifier.padding(top = 6.dp).semantics { heading() })
            Words(if (link != null) "Connect this phone to your PC at ${link.pc.removePrefix("http://")}?"
                else "Just installed? Go back to the page where you got this app, and tap “Connect” there.\n\nIf not, open Settings on your PC, then “Privacy & system”, and press “Pair…”. Or switch on “Phone app” there, and type in what it shows. Your phone has to be on the same Wi-Fi.", ui.body, ui.ink.copy(alpha = .82f), Modifier.padding(horizontal = 6.dp, vertical = 14.dp), align = TextAlign.Center)
            Column(Modifier.card(ui, fill = ui.float, lift = 1.5f).padding(14.dp), Arrangement.spacedBy(10.dp)) {
                if (link == null) {
                    Entry(url, { url = it; error = "" }, "Address, like 192.168.0.20:8765", keyboard = KeyboardType.Uri, ime = ImeAction.Next)
                    Entry(user, { user = it; error = "" }, "Name", keyboard = KeyboardType.Ascii, ime = ImeAction.Next)
                    Entry(password, { password = it; error = "" }, "Password", keyboard = KeyboardType.Ascii, ime = ImeAction.Go, done = ::go)  // readable: it was made up by the PC and is copied from its screen
                }
                AnimatedVisibility(error.isNotEmpty(), enter = expandVertically(ui.move(220)) + fadeIn(ui.fade(200)), exit = ExitTransition.None) {
                    Words(error, ui.small, ui.bad, Modifier.padding(horizontal = 4.dp).semantics { liveRegion = LiveRegionMode.Assertive })
                }
                Btn(if (busy) "Connecting…" else "Connect", Modifier.fillMaxWidth(), main = true, enabled = ready, onClick = ::go)
                if (link != null) Btn("Not now", Modifier.fillMaxWidth(), quiet = true, onClick = leave)
            }
        }
    }
}
