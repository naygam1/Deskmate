package deskmate.phone

import android.Manifest
import android.app.job.JobInfo
import android.content.Context
import android.content.pm.PackageManager
import android.graphics.Bitmap
import android.os.Handler
import android.os.Looper
import android.view.PixelCopy
import android.view.Window
import androidx.activity.compose.setContent
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.snapshots.Snapshot
import androidx.compose.ui.graphics.luminance
import androidx.compose.ui.semantics.SemanticsActions
import androidx.compose.ui.semantics.SemanticsProperties
import androidx.compose.ui.semantics.getOrNull
import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import androidx.compose.ui.text.TextLayoutResult
import androidx.test.core.app.ApplicationProvider
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.cancel
import kotlinx.coroutines.test.StandardTestDispatcher
import org.junit.After
import org.junit.Rule
import org.junit.rules.ExternalResource
import org.junit.rules.RuleChain
import org.robolectric.Shadows.shadowOf
import org.robolectric.annotation.Config
import org.robolectric.annotation.Implementation
import org.robolectric.annotation.Implements
import org.robolectric.shadows.ShadowJobScheduler
import java.io.File

/** A rule of the real Android (14 and later) that the pretend phone leaves out: it refuses such a job, and that ended the app on his phone. */
@Implements(className = "android.app.JobSchedulerImpl", isInAndroidSdk = false)
class StrictJobs : ShadowJobScheduler.ShadowJobSchedulerImpl() {
    @Implementation override fun schedule(job: JobInfo): Int {
        val app = ApplicationProvider.getApplicationContext<Context>()
        val asked = app.packageManager.getPackageInfo(app.packageName, PackageManager.GET_PERMISSIONS).requestedPermissions.orEmpty()
        if (job.requiredNetwork != null && Manifest.permission.ACCESS_NETWORK_STATE !in asked) throw SecurityException("ACCESS_NETWORK_STATE required for jobs with a connectivity constraint")
        return super.schedule(job)
    }
}

/** The real app in front of a pretend PC, with a clock the test turns by hand. */
@Config(shadows = [StrictJobs::class])
@OptIn(ExperimentalTestApi::class, kotlinx.coroutines.ExperimentalCoroutinesApi::class)
abstract class Phone {
    protected open val look = ""  // the settings it starts with, if any
    protected lateinit var mate: FakePc
    protected val rule = createAndroidComposeRule<MainActivity>(effectContext = StandardTestDispatcher())
    @get:Rule val chain: RuleChain = RuleChain.outerRule(object : ExternalResource() {
        override fun before() {
            mate = FakePc(90)
            ApplicationProvider.getApplicationContext<Context>().getSharedPreferences("app", 0).edit().putString("url", mate.url).putString("look", look.ifEmpty { null }).putString("away", "").putBoolean("speak", false).commit()
            keepSession(ApplicationProvider.getApplicationContext(), "x")
        }
        override fun after() { mate.close(); shadowOf(Looper.getMainLooper()).idle() }  // what a failed test leaves waiting would block all tests after it
    }).around(rule)

    protected fun copy(of: Window = rule.activity.window): Bitmap {
        val view = of.decorView
        val b = Bitmap.createBitmap(view.width, view.height, Bitmap.Config.ARGB_8888)
        PixelCopy.request(of, b, { }, Handler(Looper.getMainLooper())); shadowOf(Looper.getMainLooper()).idle()
        return b
    }
    protected fun save(name: String, of: Window = rule.activity.window) {
        val folder = System.getProperty("shots").orEmpty()
        if (folder.isBlank()) return
        val frame = copy(of)
        File(folder, "$name.png").outputStream().use { frame.compress(Bitmap.CompressFormat.PNG, 100, it) }
    }
    protected fun step(ms: Long = 16) { Snapshot.sendApplyNotifications(); rule.mainClock.advanceTimeBy(ms); Thread.sleep(ms / 2); shadowOf(Looper.getMainLooper()).idle() }
    protected fun settle() = repeat(28) { step(30) }

    protected fun tap(text: String) {
        rule.onAllNodesWithText(text).onLast().performClick()
        settle()
    }

    /** A Compose test runs the network on the main thread, so nothing could happen while she thinks. Here it has its own, as on a phone. */
    private val line = CoroutineScope(Dispatchers.Main)
    @After fun hangUp() = line.cancel()
    protected fun asOnThePhone() = rule.runOnUiThread {
        val app = rule.activity; val api = apiFrom(app); val album = Album(app, api)
        val real = Mate(app, api, Speaker(app, api), album, line)
        app.setContent { AppTheme { CompositionLocalProvider(LocalAlbum provides album) { Backdrop(); Shell(real) {} } } }
    }
    protected fun say(text: String) {
        rule.onAllNodes(hasSetTextAction()).onLast().performTextInput(text); step(30)
        rule.onNodeWithContentDescription("Send").performClick()
    }

    /** Words that drown in what is around them: more than half of their place is about as bright as their letters are. What lies under a bar at [below] is meant to be covered. */
    protected fun drowned(below: Float = Float.MAX_VALUE): List<String> {
        val seen = copy()
        return rule.onAllNodes(SemanticsMatcher.keyIsDefined(SemanticsProperties.Text), true).fetchSemanticsNodes().mapNotNull { node ->
            val laid = mutableListOf<TextLayoutResult>(); val at = node.boundsInRoot
            node.config.getOrNull(SemanticsActions.GetTextLayoutResult)?.action?.invoke(laid)
            val covered = generateSequence(node) { it.parent }.any { it.config.isClearingSemantics || SemanticsProperties.Disabled in it.config }
            if (covered || !node.layoutInfo.isPlaced || at.bottom > below || laid.isEmpty() || at.width < 6 || at.height < laid[0].size.height * .8f) return@mapNotNull null
            val ink = laid[0].layoutInput.style.color.luminance(); var same = 0; var all = 0
            for (y in at.top.toInt() until at.bottom.toInt()) for (x in at.left.toInt() until at.right.toInt()) {
                val here = androidx.compose.ui.graphics.Color(seen.getPixel(x, y)).luminance(); all++
                if ((maxOf(here, ink) + .05f) / (minOf(here, ink) + .05f) < 3) same++
            }
            if (same * 2 > all) "${node.config[SemanticsProperties.Text].joinToString("")} ${same * 100 / all}%" else null
        }
    }
    /** What can be pressed but doesn't say what it is. */
    protected fun nameless() = rule.onAllNodes(hasClickAction() and isEnabled()).fetchSemanticsNodes().filter { node ->
        listOf(SemanticsProperties.ContentDescription, SemanticsProperties.Text, SemanticsProperties.EditableText).none { it in node.config } }.map { "nameless at ${it.boundsInRoot}" }
}
