package deskmate.phone

import android.app.Activity
import android.content.Intent
import android.net.Uri
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.semantics.SemanticsActions
import androidx.compose.ui.semantics.getOrNull
import androidx.compose.ui.test.*
import org.json.JSONObject
import org.junit.After
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.Robolectric
import org.robolectric.RobolectricTestRunner
import org.robolectric.Shadows.shadowOf
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode
import java.time.Instant
import java.time.LocalDate
import java.time.ZoneId
import java.time.format.DateTimeFormatter
import java.util.TimeZone

@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [35], qualifiers = "w411dp-h891dp-mdpi")
@OptIn(ExperimentalTestApi::class)
/** What you do on the pages: plan an event, shut down the PC, write a reminder. */
class PagesTest : Phone() {
    private fun start() { rule.mainClock.autoAdvance = false; repeat(3) { settle() } }
    private fun open(page: String) { if (page != "Reminders") tap("More"); tap(page) }
    private fun press(label: String) { rule.onAllNodesWithContentDescription(label).onLast().performClick(); settle() }

    @Test fun anEvent() {
        start(); tap("Calendar"); save("cal_3days")
        tap("Week"); save("cal_week"); tap("List"); save("cal_list"); tap("Month"); save("cal_month")
        press("New event"); rule.onNodeWithText("What's it called?").performTextInput("Swimming with Ren"); settle()
        rule.onNodeWithText("From").performClick(); settle(); save("cal_editor")
        tap("Weekly"); rule.onNodeWithText("Save").performScrollTo(); settle(); tap("Save"); repeat(2) { settle() }
        val made = mate.asked.last { it.startsWith("POST /api/routines") }
        check("Swimming with Ren" in made && "\"repeat\":\"Weekly\"" in made) { made }
        tap("List"); rule.onAllNodesWithText("Swimming with Ren").onFirst().performClick(); settle(); save("cal_details")
        tap("Delete"); tap("Delete"); repeat(2) { settle() }
        check(mate.asked.any { it.startsWith("DELETE /api/routines/") }) { mate.asked }
    }

    @Test fun shutDown() {
        start(); open("PC"); repeat(2) { settle() }; save("pc")
        rule.onRoot().performTouchInput { swipeUp() }; settle(); save("pc_power")  // performScrollTo would wait for a clock that stands still
        tap("Shut down"); rule.onNodeWithText("$me asks").assertIsDisplayed()
        check(mate.asked.none { "confirm\":true" in it.replace(" ", "") }) { "nothing happens before a yes" }
    }

    /** The PC goes away just as the button is pressed. */
    @Test fun whatWasTypedIsNotLost() {
        start(); open("Reminders"); mate.down = true
        rule.onNodeWithText("Call mom tomorrow at 6pm").performTextInput("buy milk tomorrow at 6pm"); settle()
        press("Add reminder"); settle()
        rule.onNodeWithText("buy milk tomorrow at 6pm").assertExists()
        rule.onRoot().performTouchInput { swipeUp() }; settle()
        rule.onNodeWithText("Something about you…").performTextInput("Hates mornings"); settle()
        press("Add memory"); settle()
        rule.onNodeWithText("Hates mornings").assertExists()
        tap("Chat"); press("Ask about a photo")
        shadowOf(rule.activity).run { receiveResult(nextStartedActivityForResult.intent, Activity.RESULT_OK, Intent().setData(Uri.parse("content://my/photo"))) }; settle()
        rule.onNodeWithText("What about it?").performTextInput("Who is this?"); settle(); press("Send"); settle()
        rule.onNodeWithText("Who is this?").assertExists(); rule.onNodeWithContentDescription("Send").assertExists()
    }

    /** Android threw the app away in the background. It comes back where it was, not where a notification had opened it hours ago. */
    @Test fun comesBackWhereItWas() {
        start(); rule.activity.intent.putExtra("page", "notes")
        rule.activityRule.scenario.recreate(); repeat(3) { settle() }
        rule.onNodeWithText("Call mom tomorrow at 6pm").assertDoesNotExist()
    }

    /** The same, but it is a new notification that brings the app back. */
    @Test fun opensWhereTheNotificationSays() {
        start()
        Robolectric.buildActivity(MainActivity::class.java).create(android.os.Bundle()).start().newIntent(android.content.Intent().putExtra("page", "notes")).resume().visible()
        repeat(3) { settle() }
        rule.onNodeWithText("Call mom tomorrow at 6pm").assertExists()
    }

    @Test fun nothingOn() {
        mate.pcOnline = false; mate.reminders.clear(); mate.memories.clear(); mate.plans.clear()
        start(); save("none_home"); open("Reminders"); save("none_reminders"); open("PC"); save("none_pc")
    }

    @Test @Config(qualifiers = "w340dp-h680dp-mdpi") fun smallAndDark() {
        Looks.set("mode" to "dark", "size" to 125); start()
        tap("Calendar"); save("s_cal"); tap("Month"); save("s_month")
        open("PC"); settle(); save("s_pc"); open("Settings"); save("s_settings"); tap("Themes"); save("s_themes")
    }

}

@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [35], qualifiers = "w411dp-h891dp-mdpi")
/** The app stays open while a day ends. Between these two time zones lie 26 hours, so moving from one to the other is a night, at any time of the day. */
class MidnightTest : Phone() {
    private val zone = TimeZone.getDefault().also { TimeZone.setDefault(TimeZone.getTimeZone("Etc/GMT+12")) }
    @After fun back() = TimeZone.setDefault(zone)

    @Test fun theNextMorning() {
        rule.mainClock.autoAdvance = false; repeat(3) { settle() }
        tap("Reminders"); tap("Calendar"); tap("Day")
        val date = DateTimeFormatter.ofPattern("EEEE, d MMMM"); val yesterday = LocalDate.now().format(date)
        rule.onNodeWithText(yesterday).assertExists()
        TimeZone.setDefault(TimeZone.getTimeZone("Pacific/Kiritimati"))
        rule.mainClock.advanceTimeBy(31_000); repeat(2) { settle() }
        rule.onNodeWithText(LocalDate.now().format(date)).assertExists()
        rule.onNodeWithText(yesterday).assertDoesNotExist()
        tap("Reminders")
        val stretch = Instant.ofEpochSecond(mate.reminders[0].getDouble("next_due").toLong()).atZone(ZoneId.systemDefault())
        rule.onAllNodesWithText(displayTime(stretch.hour * 60 + stretch.minute, false), substring = true).onFirst().assertExists()
    }
}

class WordsTest {
    @Test fun wordsStayWhole() {
        val fit = { text: String, lines: Int, wide: Int -> fitWords(text, lines, wide.toFloat()) { it.length.toFloat() } }
        check(fit("Study group", 2, 7) == "Study\ngroup")
        check(fit("Study group", 1, 7) == "Study…")
        check(fit("Dinner with Ren", 2, 9) == "Dinner\nwith Ren")
        check(fit("Dinner with Ren", 1, 11) == "Dinner…") { fit("Dinner with Ren", 1, 11) }  // "Dinner with" fits, but not with its dots
        check(fit("Appointment", 1, 6) == "Appoi…")
        check(fit("Appointment at six", 2, 6) == "Appoi…\nat six") { fit("Appointment at six", 2, 6) }
        check(fit("Gym", 3, 40) == "Gym" && fit("", 1, 5) == "")
    }
}
