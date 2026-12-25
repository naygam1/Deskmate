package deskmate.phone

import android.app.Activity
import android.content.Intent
import android.os.Build
import androidx.activity.ComponentActivity
import androidx.activity.compose.BackHandler
import androidx.compose.animation.AnimatedVisibility
import androidx.compose.animation.core.Animatable
import androidx.compose.animation.core.animate
import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.animation.scaleIn
import androidx.compose.animation.scaleOut
import androidx.compose.animation.slideInVertically
import androidx.compose.animation.slideOutVertically
import androidx.compose.foundation.background
import androidx.compose.foundation.combinedClickable
import androidx.compose.foundation.gestures.Orientation
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.foundation.gestures.draggable
import androidx.compose.foundation.gestures.rememberDraggableState
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.interaction.collectIsPressedAsState
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.drawBehind
import androidx.compose.ui.draw.drawWithContent
import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Rect
import androidx.compose.ui.geometry.RoundRect
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.geometry.toRect
import androidx.compose.ui.graphics.BlendMode
import androidx.compose.ui.graphics.BlurEffect
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.ClipOp
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Paint
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.TileMode
import androidx.compose.ui.graphics.TransformOrigin
import androidx.compose.ui.graphics.drawscope.DrawScope
import androidx.compose.ui.graphics.drawscope.clipPath
import androidx.compose.ui.graphics.drawscope.clipRect
import androidx.compose.ui.graphics.drawscope.drawIntoCanvas
import androidx.compose.ui.graphics.drawscope.translate
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.graphics.layer.GraphicsLayer
import androidx.compose.ui.graphics.layer.drawLayer
import androidx.compose.ui.graphics.rememberGraphicsLayer
import androidx.compose.ui.input.nestedscroll.NestedScrollConnection
import androidx.compose.ui.input.nestedscroll.NestedScrollSource
import androidx.compose.ui.input.nestedscroll.nestedScroll
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.layout.Layout
import androidx.compose.ui.layout.boundsInRoot
import androidx.compose.ui.layout.layout
import androidx.compose.ui.layout.onGloballyPositioned
import androidx.compose.ui.layout.onSizeChanged
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.platform.LocalFocusManager
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.clearAndSetSemantics
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.dismiss
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.selected
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.IntSize
import androidx.compose.ui.unit.Velocity
import androidx.compose.ui.unit.dp
import androidx.core.util.Consumer
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.compose.LocalLifecycleOwner
import androidx.lifecycle.repeatOnLifecycle
import kotlin.math.roundToInt
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch

// Getting around: the pages, the bar at the bottom, the sheets that slide up, and what covers everything.

enum class Spot(val title: String, val icon: I) {
    home("Home", I.home), chat("Chat", I.chat), calendar("Calendar", I.calendar), notes("Reminders", I.bell), pc("PC", I.monitor), settings("Settings", I.sliders);
    companion object { fun of(name: String) = entries.find { it.name == name } }
}
enum class Over { screen, call }

/** The colour a page is known by. */
internal fun Ui.tone(spot: Spot): Color = when (spot) { Spot.pc -> blue; Spot.settings -> soft; else -> accent }

/** The pages in the bar, at most five. The rest are behind More. */
fun barPages(look: Look): List<Spot> = look.barPages

class Sheet(val body: @Composable ColumnScope.(close: () -> Unit) -> Unit) { var open by mutableStateOf(true) }

/** What a long press offers. It comes out of the thing you pressed ([from], in the window), on its [right] or left side. */
class Menu(val from: Rect, val right: Boolean, val title: String, val acts: List<Triple<I, String, () -> Unit>>) { var open by mutableStateOf(true) }

@Stable
class Nav(start: Spot) {
    var page by mutableStateOf(start); private set
    var last = start; private set
    var over by mutableStateOf<Over?>(null)
    /** The open part of Settings. */
    var part by mutableStateOf<String?>(null)
    val sheets = mutableStateListOf<Sheet>()
    var menu by mutableStateOf<Menu?>(null)

    // How much of each page is showing. All of them together are always exactly one whole page, also when you tap again half way.
    var swap by mutableFloatStateOf(1f)
    private var before = mapOf(start to 1f)
    fun share(spot: Spot): Float = (before[spot] ?: 0f) * (1 - swap) + if (spot == page) swap else 0f

    fun go(to: Spot) {
        if (to == page) return
        before = Spot.entries.associateWith(::share).filterValues { it > 0f }
        last = page; swap = 0f; page = to
    }
    fun show(body: @Composable ColumnScope.(close: () -> Unit) -> Unit) { sheets += Sheet(body) }

    /** Asks before something that can't be taken back. */
    fun ask(title: String, text: String, yes: String, bad: Boolean = true, no: () -> Unit = {}, act: () -> Unit) = show { close ->
        var answered by remember { mutableStateOf(false) }
        DisposableEffect(Unit) { onDispose { if (!answered) no() } }
        Words(title, ui.big)
        Words(text, ui.body, ui.soft)
        Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
            Btn("Cancel", Modifier.weight(1f), onClick = close)
            Btn(yes, Modifier.weight(1f), main = true, bad = bad) { answered = true; close(); act() }
        }
    }

    val deep get() = page != Spot.home
    fun back() {
        if (page == Spot.settings && part != null) part = null else go(Spot.home)
    }
}

/** All pages stay built. Changing tabs only blends one finished page into the other. */
@Composable
fun Pages(nav: Nav, page: @Composable (Spot) -> Unit) {
    val ui = ui
    val built = remember { mutableStateListOf(nav.page) }
    val pages = if (nav.page in built) built.toList() else built + nav.page
    LaunchedEffect(nav.page) { if (nav.page !in built) built += nav.page }
    LaunchedEffect(Unit) {  // the others are built one by one while nothing else happens
        for (spot in barPages(ui.look) + Spot.entries) if (spot !in built) { delay(260); if (spot !in built) built += spot }
    }
    val still = ui.pace == 0f || ui.look.change == "none"
    LaunchedEffect(nav.page) {
        if (!still && nav.swap < 1f) animate(nav.swap, 1f, animationSpec = if (ui.look.change == "slide") ui.move(320) else ui.fade(130)) { value, _ -> nav.swap = value.coerceIn(0f, 1f) }
        nav.swap = 1f
    }
    // pages you can't see wear a new look only once you are done choosing it
    val settled by produceState(ui, ui) { delay(300); value = ui }
    val places = barPages(ui.look).withIndex().associate { it.value to it.index }
    fun place(spot: Spot) = places[spot] ?: 9 + spot.ordinal
    val group = remember { Paint() }; val sum = remember { Paint().apply { blendMode = BlendMode.Plus } }
    Layout({
        for (spot in pages) key(spot) {
            val here = spot == nav.page
            Box(Modifier.drawWithContent {
                val share = if (still) 1f else nav.share(spot)
                if (share >= 1f) drawContent() else if (share > 0f) drawIntoCanvas {
                    sum.alpha = share
                    it.saveLayer(size.toRect(), sum)
                    drawContent()
                    it.restore()
                }
            }.graphicsLayer {
                if (ui.look.change == "slide" && !still) translationX = (1 - nav.share(spot)) * 30.dp.toPx() * if (if (here) place(spot) > place(nav.last) else place(spot) > place(nav.page)) 1 else -1
            }.then(if (here) Modifier else Modifier.clearAndSetSemantics { })) {
                CompositionLocalProvider(LocalUi provides if (here) ui else settled, LocalShown provides here) { page(spot) }
            }
        }
    }, Modifier.fillMaxSize().drawWithContent {
        // both pages are added together while they blend, so whatever is the same on both stays perfectly still
        if (nav.swap < 1f && !still) drawIntoCanvas { it.saveLayer(size.toRect(), group); drawContent(); it.restore() } else drawContent()
    }) { all, room ->
        val ready = all.map { it.measure(room) }
        layout(room.maxWidth, room.maxHeight) {
            pages.forEachIndexed { i, spot -> if (if (still) spot == nav.page else nav.share(spot) > 0f) ready[i].place(0, 0, if (spot == nav.page) 1f else 0f) }
        }
    }
}

@Composable
fun Shell(mate: Mate, signOut: () -> Unit) {
    val context = LocalContext.current
    var seat by rememberSaveable { mutableStateOf("") }
    val nav = remember { Nav(Spot.of(seat) ?: Spot.of(Looks.now.start) ?: Spot.home) }
    val focus = LocalFocusManager.current
    LaunchedEffect(nav.page) { seat = nav.page.name; focus.clearFocus() }

    val life = LocalLifecycleOwner.current.lifecycle
    LaunchedEffect(nav.page) { life.repeatOnLifecycle(Lifecycle.State.STARTED) { mate.watch(nav.page) } }
    LaunchedEffect(mate.signedOut) { if (mate.signedOut) signOut() }
    LaunchedEffect(Unit) {  // check-ins and reminders become notifications; a job does the same while the app is closed
        while (true) {
            io { Reminders.sync(context, mate.api) }.onFailure { if ((it as? Api.Failure)?.code == 401) signOut() }
            delay(if (life.currentState.isAtLeast(Lifecycle.State.STARTED)) 30_000 else 180_000)
        }
    }
    DisposableEffect(Unit) {  // he tapped one of them: it says which page it is about
        val app = context as? ComponentActivity
        val open = Consumer<Intent> { it.getStringExtra("page")?.let(Spot::of)?.let(nav::go); it.removeExtra("page") }
        app?.intent?.let(open::accept)
        app?.addOnNewIntentListener(open)
        onDispose { app?.removeOnNewIntentListener(open) }
    }
    LaunchedEffect(mate.confirm) {
        val question = mate.confirm ?: return@LaunchedEffect
        mate.confirm = null
        nav.ask("$me asks", question, "Do it", bad = question.contains("shut down", true) || question.contains("restart", true), no = { mate.askPc("no", quiet = true) }) { mate.askPc("yes", quiet = true) }
    }

    BackHandler(nav.deep) { nav.back() }
    BackHandler(nav.over != null) { nav.over = null }  // whatever covers the page closes before the page changes
    SystemSigns(!ui.dark && nav.over != Over.screen)  // that one is black
    val nature = WindowInsets.navigationBars.asPaddingValues().calculateBottomPadding()
    val bottom = nature + if (ui.look.barFloat) 80.dp else 60.dp
    val covered = nav.sheets.any { it.open } || nav.over != null || nav.menu?.open == true
    val call = { mate.speaker.stop(); focus.clearFocus(); nav.over = Over.call }
    val behind = rememberGraphicsLayer(); val bar = remember { mutableStateOf(Rect.Zero) }
    Box(Modifier.fillMaxSize()) {
        Box(Modifier.fillMaxSize().then(if (covered) Modifier.clearAndSetSemantics { } else Modifier)) {
            Box(Modifier.fillMaxSize().pane(behind, bar, barRound(ui), if (ui.look.barFloat) bottom else 0.dp)) {
                CompositionLocalProvider(LocalBottom provides bottom) {
                    Pages(nav) { spot ->
                        Box(Modifier.windowInsetsPadding(WindowInsets.safeDrawing.only(WindowInsetsSides.Horizontal))) {
                            when (spot) {
                                Spot.home -> Home(mate, nav, call)
                                Spot.chat -> Chat(mate, nav, call)
                                Spot.calendar -> CalendarPage(mate, nav)
                                Spot.notes -> Notes(mate, nav)
                                Spot.pc -> PcPage(mate, nav)
                                Spot.settings -> Settings(mate, nav, signOut)
                            }
                        }
                    }
                }
            }
            TabBar(nav, behind, bar, Modifier.align(Alignment.BottomCenter))
        }
        Cover(nav.over == Over.screen) { ScreenViewer(mate.api) { nav.over = null } }
        Cover(nav.over == Over.call) { Call(mate.api, mate.speaker) { nav.over = null; mate.refresh("chat") } }
        nav.menu?.let { key(it) { MenuCard(nav, it) } }
        for (sheet in nav.sheets.toList()) key(sheet) { SheetCard(nav, sheet) }
        Toasts(mate)
    }
}

/** Something that covers the whole screen. */
@Composable
private fun Cover(open: Boolean, body: @Composable () -> Unit) =
    AnimatedVisibility(open, enter = fadeIn(ui.fade(200)) + scaleIn(ui.move(), initialScale = .97f), exit = fadeOut(ui.fade(160)) + scaleOut(ui.fade(160), targetScale = .98f)) { body() }

private val GLASS = Build.VERSION.SDK_INT >= 33  // older phones can't blur, or forget to do it again when the page moves; there the bar is solid
private fun barRound(ui: Ui): Dp = if (ui.look.barFloat) minOf(ui.r * 1.4f, 31.dp) else 0.dp

/** The pages, kept as a picture for the glass of the bar: under the bar they are only seen through it, and around a floating one they melt away. */
private fun Modifier.pane(behind: GraphicsLayer, bar: State<Rect>, round: Dp, melts: Dp): Modifier = drawWithContent {
    behind.record { this@drawWithContent.drawContent() }
    val hole = Path().apply { if (GLASS) addRoundRect(RoundRect(bar.value, CornerRadius(minOf(round.toPx(), bar.value.height / 2)))) }
    val page: DrawScope.() -> Unit = { clipPath(hole, ClipOp.Difference) { drawLayer(behind) } }
    val to = size.height - melts.toPx()
    clipRect(bottom = to) { page() }
    melt(to, size.height, meltDown(to, size.height), page)
}

/** What lies behind, out of focus. */
@Composable
private fun Modifier.frost(behind: GraphicsLayer, place: State<Rect>, round: Dp): Modifier {
    val blur = rememberGraphicsLayer()
    val far = with(LocalDensity.current) { 20.dp.toPx() }
    remember(blur, far) { blur.renderEffect = BlurEffect(far, far, TileMode.Clamp) }
    return drawBehind {
        val at = place.value; val more = far * 1.5f  // the blur needs a little from beyond the edge
        blur.record(IntSize((size.width + 2 * more).toInt(), (size.height + 2 * more).toInt())) { translate(more - at.left, more - at.top) { drawLayer(behind) } }
        val shape = Path().apply { addRoundRect(RoundRect(size.toRect(), CornerRadius(minOf(round.toPx(), size.height / 2)))) }
        clipPath(shape) { translate(-more, -more) { drawLayer(blur) } }
    }
}

@OptIn(androidx.compose.foundation.ExperimentalFoundationApi::class)
@Composable
private fun TabBar(nav: Nav, behind: GraphicsLayer, place: MutableState<Rect>, modifier: Modifier = Modifier) {
    val ui = ui; val look = ui.look; val tick = tick()
    val tabs = barPages(look)
    val chosen = tabs.indexOf(nav.page).let { if (it < 0) tabs.size else it }
    // the front of the light runs ahead and the back follows, so it stretches on the way
    val front = animateFloatAsState(chosen.toFloat(), ui.move(250), label = "front"); val back = animateFloatAsState(chosen.toFloat(), ui.move(430), label = "back")
    val count = tabs.size + 1
    val radius = barRound(ui)
    val inner = if (look.barFloat) maxOf(0.dp, radius - 5.dp) else ui.mid
    val nature = WindowInsets.navigationBars.asPaddingValues().calculateBottomPadding()
    val light = remember(ui) { Brush.linearGradient(listOf(ui.accent.copy(alpha = if (ui.dark) .3f else .19f), ui.partner.copy(alpha = if (ui.dark) .34f else .24f))) }
    Box(modifier.windowInsetsPadding(WindowInsets.safeDrawing.only(WindowInsetsSides.Horizontal))
        .then(if (look.barFloat) Modifier.padding(bottom = nature).padding(horizontal = 14.dp, vertical = 9.dp).widthIn(max = 520.dp) else Modifier).fillMaxWidth()
        .onGloballyPositioned { place.value = it.boundsInRoot() }.then(if (GLASS) Modifier.frost(behind, place, radius) else Modifier)
        .card(ui, radius, if (GLASS) ui.glass else ui.float, if (look.barFloat) 1.7f else 1f).pointerInput(Unit) { detectTapGestures { } }) {
        Row(Modifier.fillMaxWidth().padding(bottom = if (look.barFloat) 0.dp else nature).height(if (look.barFloat) 62.dp else 60.dp).padding(5.dp).drawBehind {
            val w = size.width / count; val a = minOf(front.value, back.value) * w; val b = maxOf(front.value, back.value) * w + w
            drawRoundRect(light, Offset(a, 0f), Size(b - a, size.height), CornerRadius(minOf(inner.toPx(), size.height / 2)))
        }) {
            (tabs.map { Triple(it.title, it.icon, it) } + Triple("More", I.more, null)).forEachIndexed { i, (name, icon, spot) ->
                val on = i == chosen
                val color by androidx.compose.animation.animateColorAsState(if (on) ui.accentInk else ui.soft, ui.fade(), label = "color")
                val source = remember { MutableInteractionSource() }
                val down by source.collectIsPressedAsState()
                val lit = animateFloatAsState(if (on) 1f else 0f, ui.spring(), label = "lit"); val push = animateFloatAsState(if (down) 1f else 0f, ui.spring(), label = "push")
                Column(Modifier.weight(1f).fillMaxHeight().combinedClickable(source, null, role = Role.Tab, onLongClickLabel = "Choose what's in the bar", onLongClick = { nav.part = "bar"; nav.go(Spot.settings) }) {
                    tick()
                    if (spot == null) nav.show { close -> More(nav, close) } else if (on) nav.part = null else nav.go(spot)
                }.semantics(mergeDescendants = true) { selected = on; if (!look.barNames) contentDescription = name }, Arrangement.Center, Alignment.CenterHorizontally) {
                    Sign(icon, if (look.barNames) 23.dp else 26.dp, color, Modifier.graphicsLayer { val k = 1 + .1f * lit.value - .16f * push.value; scaleX = k; scaleY = k; translationY = -1.dp.toPx() * lit.value }) { lit.value }
                    if (look.barNames) Words(name, ui.tiny.copy(fontSize = ui.tiny.fontSize * .92f, fontWeight = FontWeight(if (on) 640 else 520)), color, Modifier.padding(horizontal = 2.dp).padding(top = 2.dp).fit(), lines = 1)
                }
            }
        }
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun ColumnScope.More(nav: Nav, close: () -> Unit) {
    val rest = Spot.entries - barPages(ui.look).toSet(); val across = if (lying) 5 else 3
    Words("More", ui.big)
    FlowRow(Modifier.fillMaxWidth(), Arrangement.spacedBy(10.dp), Arrangement.spacedBy(10.dp), maxItemsInEachRow = across) {
        for (spot in rest) Column(Modifier.weight(1f).press { close(); nav.part = null; nav.go(spot) }.clip(RoundedCornerShape(ui.mid)).background(if (spot == nav.page) ui.accentSoft else ui.accent.copy(alpha = .05f)).padding(horizontal = 6.dp, vertical = 14.dp),
            Arrangement.spacedBy(8.dp), Alignment.CenterHorizontally) {
            Badge(spot.icon, ui.tone(spot), 44.dp)
            Words(spot.title, ui.small.copy(fontWeight = FontWeight(540)), modifier = Modifier.fit(), lines = 1)
        }
        repeat((across - rest.size % across) % across) { Spacer(Modifier.weight(1f)) }
    }
    Btn("Choose what's in the bar", Modifier.fillMaxWidth(), I.bar, quiet = true) { close(); nav.part = "bar"; nav.go(Spot.settings) }
}

/** A card that slides up from the bottom and follows the finger. Pull or flick it down, tap beside it or go back to close it. */
@Composable
private fun SheetCard(nav: Nav, sheet: Sheet) {
    val ui = ui
    val scope = rememberCoroutineScope()
    val up = remember { Animatable(0f) }
    var pull by remember { mutableFloatStateOf(0f) }
    var tall by remember { mutableIntStateOf(1) }
    val close = { sheet.open = false }
    val flick = with(LocalDensity.current) { 700.dp.toPx() }
    LaunchedEffect(sheet.open) {
        up.animateTo(if (sheet.open) 1f else 0f, if (sheet.open) ui.move(380) else ui.fade(190))
        if (!sheet.open) nav.sheets -= sheet
    }
    BackHandler(sheet.open) { close() }
    val way = remember { arrayOfNulls<Job>(1) }  // springing up again, until a finger takes hold of it
    fun hold() { way[0]?.cancel() }
    fun drop(speed: Float) {
        if (pull > 0f && speed > flick || pull > tall * .35f && speed > -flick) close()
        else way[0] = scope.launch { animate(pull, 0f, speed, ui.spring()) { value, _ -> pull = maxOf(0f, value) } }
    }
    val drag = remember { object : NestedScrollConnection {  // what is in the sheet scrolls first; at its top the sheet itself moves
        override fun onPreScroll(available: Offset, source: NestedScrollSource): Offset {
            if (source == NestedScrollSource.UserInput) hold()
            if (pull <= 0f || available.y >= 0f) return Offset.Zero
            val was = pull
            pull = maxOf(0f, pull + available.y)
            return Offset(0f, pull - was)
        }
        override fun onPostScroll(consumed: Offset, available: Offset, source: NestedScrollSource): Offset {
            if (available.y <= 0f || source != NestedScrollSource.UserInput) return Offset.Zero
            pull += available.y
            return Offset(0f, available.y)
        }
        override suspend fun onPreFling(available: Velocity): Velocity = if (pull > 0f) { drop(available.y); available } else Velocity.Zero
    } }
    Box(Modifier.fillMaxSize()) {
        Box(Modifier.fillMaxSize().drawBehind { drawRect(Color.Black, alpha = (if (ui.dark) .5f else .32f) * up.value.coerceIn(0f, 1f) * (1 - .8f * (pull / tall).coerceIn(0f, 1f))) }.pointerInput(sheet) { detectTapGestures { close() } })
        Column(Modifier.align(Alignment.BottomCenter).onSizeChanged { tall = maxOf(1, it.height) }.graphicsLayer { translationY = (1 - up.value) * (size.height + 60.dp.toPx()) + pull }
            .windowInsetsPadding(WindowInsets.safeDrawing).padding(start = 9.dp, end = 9.dp, top = 30.dp, bottom = 9.dp).widthIn(max = 540.dp).fillMaxWidth()
            .card(ui, maxOf(ui.r * 1.25f, 10.dp), ui.solid, 2f).pointerInput(sheet) { detectTapGestures { } }.semantics { dismiss { close(); true } }.nestedScroll(drag)) {
            Box(Modifier.fillMaxWidth().height(26.dp).draggable(rememberDraggableState { hold(); pull = maxOf(0f, pull + it) }, Orientation.Vertical, onDragStopped = { drop(it) })
                .semantics { contentDescription = "Pull down to close" }, Alignment.Center) { Box(Modifier.size(38.dp, 5.dp).background(ui.fillMore, ui.pill)) }
            Column(Modifier.verticalScroll(rememberScrollState()).padding(start = 20.dp, end = 20.dp, top = 4.dp, bottom = 20.dp), Arrangement.spacedBy(15.dp)) { sheet.body(this, close) }
        }
    }
}

@Composable
private fun MenuCard(nav: Nav, menu: Menu) {
    val ui = ui
    val up = remember { Animatable(0f) }
    LaunchedEffect(menu.open) {
        up.animateTo(if (menu.open) 1f else 0f, if (menu.open) ui.spring() else ui.fade(130))
        if (!menu.open && nav.menu === menu) nav.menu = null
    }
    BackHandler(menu.open) { menu.open = false }
    Box(Modifier.fillMaxSize().drawBehind { drawRect(Color.Black, alpha = (if (ui.dark) .4f else .16f) * up.value.coerceIn(0f, 1f)) }.pointerInput(menu) { detectTapGestures { menu.open = false } }
        .windowInsetsPadding(WindowInsets.safeDrawing.only(WindowInsetsSides.Bottom))) {
        Column(Modifier.layout { card, room ->
            val it = card.measure(room.copy(minWidth = 0, minHeight = 0)); val gap = 6.dp.roundToPx(); val edge = 12.dp.roundToPx()
            val below = menu.from.bottom + gap + it.height <= room.maxHeight - edge
            val x = (if (menu.right) menu.from.right.roundToInt() - it.width else menu.from.left.roundToInt()).coerceIn(edge, maxOf(edge, room.maxWidth - edge - it.width))
            val y = if (below) menu.from.bottom.roundToInt() + gap else maxOf(edge, menu.from.top.roundToInt() - gap - it.height)
            layout(room.maxWidth, room.maxHeight) {
                it.placeWithLayer(x, y) {
                    val k = .7f + .3f * up.value
                    scaleX = k; scaleY = k; alpha = (up.value * 1.6f).coerceIn(0f, 1f); transformOrigin = TransformOrigin(if (menu.right) 1f else 0f, if (below) 0f else 1f)
                }
            }
        }.width(216.dp).card(ui, maxOf(ui.mid, 12.dp), ui.solid, 2f).pointerInput(menu) { detectTapGestures { } }.padding(horizontal = 14.dp, vertical = 6.dp)) {
            if (menu.title.isNotEmpty()) Words(menu.title, ui.tiny, ui.soft, Modifier.padding(top = 6.dp, bottom = 2.dp))
            for ((icon, name, act) in menu.acts) Row(Modifier.fillMaxWidth().press(deep = .97f) { menu.open = false; act() }.heightIn(min = 48.dp), Arrangement.spacedBy(12.dp), Alignment.CenterVertically) {
                Sign(icon, 20.dp, ui.accentInk)
                Words(name, ui.body, lines = 1)
            }
        }
    }
}

/** Short answers ("Paused it."), on top for a moment. */
@Composable
private fun BoxScope.Toasts(mate: Mate) {
    var text by remember { mutableStateOf("") }  // stays while it slides away
    LaunchedEffect(mate.toast) { if (mate.toast.isNotEmpty()) { text = mate.toast; delay(2400L + 40 * text.length); mate.toast = "" } }
    AnimatedVisibility(mate.toast.isNotEmpty(), Modifier.align(Alignment.TopCenter), enter = slideInVertically(ui.spring()) { -it } + fadeIn(ui.fade()) + scaleIn(ui.spring(), .85f), exit = slideOutVertically(ui.fade(150)) { -it } + fadeOut(ui.fade(150))) {
        Row(Modifier.windowInsetsPadding(WindowInsets.safeDrawing.only(WindowInsetsSides.Top + WindowInsetsSides.Horizontal)).padding(12.dp).widthIn(max = 460.dp).card(ui, 26.dp, ui.float, 1.7f).press(label = "Close", deep = .98f) { mate.toast = "" }
            .padding(start = 8.dp, end = 18.dp, top = 8.dp, bottom = 8.dp).semantics(mergeDescendants = true) { liveRegion = LiveRegionMode.Polite },
            Arrangement.spacedBy(10.dp), Alignment.CenterVertically) {
            Face(34.dp)
            Words(text, ui.small.copy(fontWeight = FontWeight(520)), modifier = Modifier.weight(1f, fill = false), lines = 4)
        }
    }
}

/** Runs [change] so that the whole screen fades into the new look. */
@Composable
fun softly(): (() -> Unit) -> Unit {
    val context = LocalContext.current
    return { change -> (context as? Activity)?.gently(change) ?: change() }
}
