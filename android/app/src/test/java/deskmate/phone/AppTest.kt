package deskmate.phone

import android.content.Intent
import android.net.Uri
import androidx.compose.ui.test.*
import androidx.test.platform.app.InstrumentationRegistry
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode

@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [35], qualifiers = "w411dp-h891dp-mdpi")
@OptIn(ExperimentalTestApi::class)
/** The real app against a pretend PC: every page opens, buttons do their job, and changing tabs never flashes. */
class AppTest : Phone() {
    @Test fun tabs() {
        rule.mainClock.autoAdvance = false
        repeat(4) { settle() }
        rule.onNodeWithText("3 Days").assertDoesNotExist()  // the other pages are built, but not there for you
        rule.onNodeWithText("Today").assertIsDisplayed()
        save("home")
        tap("Chat")
        rule.onNodeWithText("Message").assertIsDisplayed()
        save("chat")
        tap("How are you?")
        settle()
        rule.onNodeWithText("I heard you", substring = true).assertIsDisplayed()
        tap("Calendar")
        rule.onNodeWithText("3 Days").assertIsDisplayed()
        save("calendar")
        tap("List")
        rule.onNodeWithText("Mom's birthday").assertIsDisplayed()
        tap("3 Days")
        tap("Reminders")
        rule.onNodeWithText("Stretch").assertIsDisplayed()
        save("reminders")
        for (page in listOf("PC", "Settings")) {
            tap("More")
            tap(page)
            rule.onAllNodesWithText(page).onFirst().assertIsDisplayed()
            save(page.lowercase())
        }
        tap("Themes")
        rule.onNodeWithText("Rose").assertIsDisplayed()
        tap("Midnight")
        check(Looks.now.mode == "dark")
        save("themes")
        tap("Home")
        rule.onNodeWithText("Today").assertIsDisplayed()
        save("home_dark")
        for (page in listOf("Chat", "Calendar", "Reminders")) { tap(page); save("dark_" + page.lowercase()) }
    }

    private fun pixels() = copy().let { b -> IntArray(b.width * 780).also { b.getPixels(it, 0, b.width, 0, 0, b.width, 780) } }

    /** While one page fades into another, every point must lie between the two finished pages. */
    @Test fun tabsNeverFlash() {
        rule.mainClock.autoAdvance = false
        repeat(6) { settle() }
        val tabs = listOf("Chat", "Calendar", "Reminders", "Home")
        fun go(tab: String) { rule.onAllNodesWithText(tab).onLast().performClick() }
        val still = tabs.associateWith { go(it); repeat(2) { settle() }; pixels() }
        var was = "Home"; var worst = 0.0; var between = 0
        for (now in tabs) {
            val a = still.getValue(was); val b = still.getValue(now)
            go(now)
            repeat(14) {
                step()
                val seen = pixels()
                if (listOf(a, b).all { page -> seen.indices.count { i -> seen[i] != page[i] } > a.size / 5 }) between++
                val wrong = seen.withIndex().count { (i, p) -> listOf(0, 8, 16).any { s ->
                    val v = p shr s and 255; val x = a[i] shr s and 255; val y = b[i] shr s and 255
                    v < minOf(x, y) - 16 || v > maxOf(x, y) + 16
                } }.toDouble() / a.size
                worst = maxOf(worst, wrong)
                check(wrong < .01) { "$was to $now, frame $it: ${(wrong * 1000).toInt() / 10.0}% of the screen is wrong".also { save("flash") } }
            }
            settle(); was = now
        }
        check(between >= tabs.size) { "the test never saw a page fade" }
        println("$between frames half way, worst frame: ${(worst * 10000).toInt() / 100.0}% wrong")
    }

    @Test @Config(qualifiers = "w340dp-h680dp-mdpi") fun smallPhoneWithBigText() {
        rule.mainClock.autoAdvance = false
        rule.runOnUiThread { Looks.set("size" to 125) }
        repeat(4) { settle() }
        save("small_home")
        for (page in listOf("Chat", "Calendar", "Reminders")) { tap(page); save("small_" + page.lowercase()) }
        tap("More"); save("small_more"); tap("Settings"); tap("Home"); save("small_options")
    }

    @Test fun everySettingOpens() {
        rule.mainClock.autoAdvance = false
        repeat(3) { settle() }
        tap("Calendar"); tap("Month"); save("set_month")
        tap("More"); tap("Settings")
        for (part in listOf("Themes", "Background", "Text and movement", "Home", "Bar", "Chat", "Calendar", "Voice", "PC", "Connection")) {
            rule.onAllNodesWithText(part).onFirst().performScrollTo(); settle()
            rule.onAllNodesWithText(part).onFirst().performClick(); settle()
            rule.onNodeWithContentDescription("Back").assertIsDisplayed()
            save("set_" + part.substringBefore(" ").lowercase())
            rule.onNodeWithContentDescription("Back").performClick(); settle()
        }
        tap("Home"); tap("Call $me"); save("set_call")
        rule.onNodeWithContentDescription("End call").performClick(); settle()
        rule.onNodeWithText("Today").assertIsDisplayed()
    }

    @Test fun signsOutAndInAgain() {
        rule.mainClock.autoAdvance = false
        repeat(3) { settle() }
        tap("More"); tap("Settings")
        rule.onNodeWithContentDescription("Sign out").performClick(); settle()
        save("sign_out")
        tap("Sign out")
        save("sign_in")
        rule.onNodeWithText("deskmate").assertIsDisplayed()
        rule.onAllNodes(hasSetTextAction()).onLast().performTextInput("wrong"); settle()
        tap("Connect"); settle()
        rule.onNodeWithText("That name or password is wrong.").assertIsDisplayed()
        rule.onAllNodes(hasSetTextAction()).onLast().performTextReplacement("right"); settle()
        tap("Connect"); repeat(3) { settle() }
        rule.onNodeWithText("Today").assertIsDisplayed()
    }

    /** The page that the PC's code opens leads here. Nothing happens before a tap, and the PC he has stays his until the new one lets him in. */
    @Test fun pairsFromTheCodeOnThePc() {
        rule.mainClock.autoAdvance = false
        repeat(3) { settle() }
        val before = sessionOf(rule.activity); val own = rule.activity.intent  // by this one the test knows the app: it has to have it again
        fun open(link: String, flags: Int = 0) {
            rule.runOnUiThread { InstrumentationRegistry.getInstrumentation().callActivityOnNewIntent(rule.activity, Intent(Intent.ACTION_VIEW, Uri.parse(link)).setFlags(flags)); rule.activity.intent = own }
            repeat(2) { settle() }
        }
        val good = "deskmate://pair?pc=${Uri.encode(mate.url)}&code=k7m2q9x4wd"
        for (odd in listOf("deskmate:pair", "deskmate://pair", "deskmate://pair?pc=&code=abc", "deskmate://pair?pc=1.2.3.4&code=../x")) { open(odd); rule.onNodeWithText("Today").assertIsDisplayed() }
        open(good, Intent.FLAG_ACTIVITY_LAUNCHED_FROM_HISTORY); rule.onNodeWithText("Today").assertIsDisplayed()
        open("deskmate://pair?pc=${Uri.encode(mate.url)}&code=old")
        rule.onNodeWithText(mate.url.removePrefix("http://"), substring = true).assertIsDisplayed(); save("pair")
        check(mate.asked.none { "/auth/" in it }) { mate.asked }
        tap("Connect"); repeat(2) { settle() }
        rule.onNodeWithText("That code is used up. Scan the new one.").assertIsDisplayed(); save("pair_old")
        tap("Not now"); settle()
        rule.onNodeWithText("Today").assertIsDisplayed(); check(sessionOf(rule.activity) == before)
        open(good); rule.onNodeWithText("That code is used up. Scan the new one.").assertDoesNotExist()
        tap("Connect"); repeat(3) { settle() }
        rule.onNodeWithText("Today").assertIsDisplayed(); check(sessionOf(rule.activity) == "paired")
    }

    /** Its name and its pictures come from the PC, are there without it, and change when another one is picked. */
    @Test fun anotherCharacter() {
        rule.mainClock.autoAdvance = false
        repeat(3) { settle() }
        rule.onNodeWithText("Call Bolt").assertIsDisplayed()
        fun kept() = java.io.File(rule.activity.noBackupFilesDir, "character").list().orEmpty().toSet()
        val bolt = kept(); check(bolt.any { it.startsWith("figure ") }) { bolt }
        mate.character = "ember"
        org.robolectric.shadows.ShadowSystemClock.advanceBy(java.time.Duration.ofSeconds(16)); rule.mainClock.advanceTimeBy(2000); repeat(4) { settle() }
        rule.onNodeWithText("Call Ember").assertIsDisplayed(); save("home_ember")
        check(kept().count { it.startsWith("figure ") } == 1 && kept().none { it in bolt }) { kept() }
        mate.down = true
        check(Album(rule.activity, apiFrom(rule.activity)).let { album -> kotlinx.coroutines.runBlocking { album.load("figure", 300) } } != null) { "kept on the phone" }
    }
}

@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [35], qualifiers = "vi-rVN-w393dp-h873dp-xxhdpi")
/** Everything set differently, on a sharp screen and in another language. */
class DifferentTest : Phone() {
    override val look = """{"mode":"dark","accent":"#3b82f0","tint":"#9a6bdc","tintAmount":70,"back":"glow","drift":true,
        "glass":60,"shadow":90,"lines":true,"font":"serif","size":115,"weight":"strong","round":30,"room":"roomy","motion":"bouncy","change":"slide","buzz":true,
        "tabs":"home chat pc","barFloat":false,"start":"chat","hero":"large","widgets":"month3 pc1 today2 memories1 reminders2 lights9",
        "bubble":"round","chatSize":120,"view":"Week","weekStart":7,"clock24":true,"hourHeight":90,"dayStart":0,"solidEvents":true,"gone":"a setting of another version"}"""

    @Test fun everyPageOpens() {
        rule.mainClock.autoAdvance = false; repeat(4) { settle() }
        rule.onNodeWithText("Message").assertIsDisplayed()  // it starts where it was told to
        check(rule.activity.getSystemService(android.app.job.JobScheduler::class.java).allPendingJobs.size == 1) { "reminders must also come while the app is closed" }
        for (page in listOf("Home", "PC")) { tap(page); save("his_" + page.lowercase()) }
        for (page in listOf("Calendar", "Reminders", "Settings")) {
            tap("More"); tap(page)
            rule.onAllNodesWithText(page).onFirst().assertIsDisplayed()
            save("his_" + page.lowercase())
        }
    }
}
