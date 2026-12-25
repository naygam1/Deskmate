package deskmate.phone

import androidx.activity.compose.setContent
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.remember
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.test.*
import org.junit.Assert.assertEquals
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode

@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [35], qualifiers = "w411dp-h891dp-mdpi")
@OptIn(ExperimentalTestApi::class)
/** What you only see now and then: thinking, the menu of a message, no connection, a sheet under the finger, the phone lying down. */
class LookTest : Phone() {
    @Test fun talking() {
        rule.mainClock.autoAdvance = false
        mate.chat.addAll(0, (1..12).flatMap { listOf("user" to "old question $it", "assistant" to "old answer $it") })
        asOnThePhone()
        repeat(4) { settle() }
        tap("Chat"); settle()
        mate.think = 2500
        say("Did you miss me?"); repeat(24) { step(30) }
        save("chat_thinking")
        rule.onNodeWithContentDescription("Stop").performClick(); step(30)
        rule.onNodeWithText("I heard you", substring = true).assertDoesNotExist()
        mate.think = 0
        say("Hello?")  // the first reply is still finished, and only then this one is heard
        val end = System.currentTimeMillis() + 15000
        while (rule.onAllNodesWithText("I heard you", substring = true).fetchSemanticsNodes().size < 2 && System.currentTimeMillis() < end) step(30)
        repeat(2) { settle() }
        assertEquals(listOf("user", "assistant", "user", "assistant"), mate.chat.takeLast(4).map { it.first })
        save("chat_after")
        fun tops(text: String) = rule.onAllNodesWithText(text, substring = true).fetchSemanticsNodes().map { it.boundsInRoot.top }.sorted()
        val order = listOf(tops("Did you miss me?")[0], tops("I heard you")[0], tops("Hello?")[0], tops("I heard you")[1])
        assertEquals(order.sorted(), order)  // each reply is under what it answers
        rule.onNodeWithText("Did you miss me?").performTouchInput { longClick() }; settle()
        rule.onNodeWithText("Read aloud").assertIsDisplayed()
        save("chat_menu")
        rule.onNodeWithText("Copy").performClick(); settle()
        rule.onNodeWithText("Read aloud").assertDoesNotExist()
        rule.onRoot().performTouchInput { swipe(Offset(200f, 250f), Offset(200f, 650f), 250) }; settle()
        rule.onNodeWithText("Newest").assertIsDisplayed()  // reading further up, and one tap back
        save("chat_up")
        tap("Newest"); settle()
        rule.onNodeWithText("Newest").assertDoesNotExist()
    }

    @Test fun offlineAndBack() {
        mate.down = true
        rule.mainClock.autoAdvance = false
        rule.runOnUiThread { Looks.set("mode" to "dark") }
        repeat(4) { settle() }
        rule.onNodeWithText("I can’t reach your PC.").assertIsDisplayed()
        save("home_offline")
        mate.down = false; mate.chat.clear()
        tap("Try again"); settle()
        rule.onNodeWithText("Blender").assertIsDisplayed()
        rule.onNodeWithText("I can’t reach your PC.").assertDoesNotExist()
        tap("Chat"); settle(); save("chat_empty")
    }

    @Test fun sheetFollowsTheFinger() {
        rule.mainClock.autoAdvance = false
        repeat(3) { settle() }
        rule.onRoot().performTouchInput { swipe(Offset(200f, 700f), Offset(200f, 180f), 400) }; repeat(2) { settle() }
        save("home_scrolled")
        rule.onRoot().performTouchInput { swipe(Offset(200f, 700f), Offset(200f, 100f), 100) }; repeat(3) { settle() }
        save("home_end")
        tap("More")
        val grip = rule.onNodeWithContentDescription("Pull down to close")
        grip.performTouchInput { down(center); repeat(10) { moveBy(Offset(0f, 6f), 60) } }; step(30)
        save("sheet_pulled")
        grip.performTouchInput { advanceEventTime(300); up() }; settle()
        rule.onNodeWithText("Settings").assertIsDisplayed()  // a small pull springs back
        grip.performTouchInput { down(center); repeat(6) { moveBy(Offset(0f, 40f), 12) }; up() }; settle()
        rule.onNodeWithText("Settings").assertDoesNotExist()  // a flick closes
    }

    /** Everything can be read, and has a name for who can't see it. */
    @Test fun wordsCanBeRead() {
        rule.mainClock.autoAdvance = false; mate.chat.clear()
        val bad = mutableListOf<String>()
        fun look(name: String) = listOf("dark", "light").forEach { mode ->
            rule.runOnUiThread { Looks.set("mode" to mode, "back" to "glow") }
            repeat(2) { settle() }; save("read_${name}_$mode")
            val bar = rule.onAllNodesWithText("More").fetchSemanticsNodes().lastOrNull()?.let { it.boundsInRoot.top - 60 } ?: Float.MAX_VALUE
            (drowned(bar) + nameless()).forEach { bad += "$name, $mode: $it" }
        }
        repeat(4) { settle() }; look("home")
        tap("Chat"); look("chat_empty"); tap("How are you?"); settle(); look("chat")
        tap("Calendar"); look("calendar"); tap("List"); look("list"); tap("Month"); look("month")
        tap("Reminders"); look("reminders")
        for (page in listOf("PC", "Settings")) { tap("More"); tap(page); settle(); look(page.lowercase()) }
        tap("Home"); tap("Call $me"); settle(); look("call")
        rule.onNodeWithContentDescription("End call").performClick(); settle()
        tap("More"); tap("Settings"); rule.onNodeWithContentDescription("Sign out").performClick(); settle(); tap("Sign out"); settle(); look("sign_in")
        check(bad.isEmpty()) { bad.joinToString("\n", "\n") }
    }

    @Test @Config(qualifiers = "w800dp-h360dp-land-mdpi") fun lyingDown() {
        rule.mainClock.autoAdvance = false
        repeat(4) { settle() }
        save("land_home")
        tap("Chat"); save("land_chat")
        tap("More"); save("land_more")
        tap("Settings")
        rule.onNodeWithContentDescription("Sign out").performClick(); settle()
        tap("Sign out"); settle(); save("land_sign_in")
    }
}

class PausesTest {
    @Test fun timeIsShownAfterASilence() {
        val minute = 60_000L; val at = 1_000_000 * minute
        val lines = listOf(0L, at, at + minute, 0L, at + 32 * minute, at + 40 * minute).mapIndexed { i, time -> Say(i, i % 2 == 0, "", time) }
        assertEquals(setOf(1, 4), pauses(lines))
    }
}
