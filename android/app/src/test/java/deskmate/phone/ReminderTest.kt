package deskmate.phone

import android.app.AlarmManager
import android.app.Application
import android.app.Notification
import android.app.NotificationManager
import android.app.job.JobScheduler
import android.content.ActivityNotFoundException
import android.os.Looper
import android.provider.AlarmClock
import androidx.test.core.app.ApplicationProvider
import org.json.JSONObject
import org.junit.After
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.Shadows.shadowOf
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode
import org.robolectric.shadows.ShadowAlarmManager
import java.time.LocalDateTime

@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [35], shadows = [StrictJobs::class])
/** Reminders come exactly once and with the app closed; alarms and timers are handed to the phone's own clock. */
class ReminderTest {
    private val app = ApplicationProvider.getApplicationContext<Application>()
    private val clock = app.getSystemService(AlarmManager::class.java)
    private val shade = app.getSystemService(NotificationManager::class.java)
    private val mate = FakePc(0)

    @Before fun start() { prefs(app).edit().putString("url", mate.url).commit(); keepSession(app, "x"); ShadowAlarmManager.setCanScheduleExactAlarms(true) }
    @After fun end() = mate.close()

    private fun idle() = shadowOf(Looper.getMainLooper()).idle()
    private fun soon(what: String, ready: () -> Boolean) { repeat(300) { idle(); if (ready()) return; Thread.sleep(10) }; error(what) }
    private fun seconds() = System.currentTimeMillis() / 1000
    private fun cards(tag: String) = shade.activeNotifications.filter { it.tag == tag }
    /** What Android will wake the app for. */
    private fun bell() = shadowOf(clock).scheduledAlarms.find { shadowOf(it.operation!!).savedIntent.action == "remind" }

    @Test fun remindsOnce() {
        val api = apiFrom(app)
        fun says(id: Int, about: Int?, text: String) { mate.notifications += JSONObject().put("id", id).put("reminder_id", about ?: JSONObject.NULL).put("message", text).put("created_at", System.currentTimeMillis() / 1000.0) }
        says(1, 77, "Long ago."); mate.reminders.clear()
        Reminders.sync(app, api); Thread.sleep(5)
        check(shade.activeNotifications.isEmpty()) { "what was there before is old news" }

        val tea = Reminder(5, "Drink water", seconds() + 600)
        Reminders.know(app, listOf(tea))
        check(bell()!!.triggerAtMs == tea.due * 1000)
        Reminders.know(app, listOf(tea.copy(due = seconds() - 2)))  // ten minutes later
        bell()!!.operation!!.send(); idle()
        val card = cards("reminder").single().notification
        check(card.extras.getString(Notification.EXTRA_TITLE) == "Drink water" && card.actions.map { "${it.title}" } == listOf("Done", "In 10 min"))
        shade.cancelAll()
        says(2, 5, "Water. Now."); says(3, 9, "Call your mom."); says(4, null, "Class in ten.")
        repeat(2) { Reminders.sync(app, api) }
        check(cards("reminder").single().id == 9) { "the phone had said 5 itself, 9 was new to it" }
        check(cards("character").size == 1)
        shade.cancelAll(); Reminders.sync(app, api); Reminders.due(app)
        check(shade.activeNotifications.isEmpty())
    }

    @Test fun answersWithoutOpeningTheApp() {
        fun due(id: Int, every: Long = 0): Notification {
            Reminders.know(app, listOf(Reminder(id, "Stretch", seconds() - 2, every))); Reminders.due(app)
            return cards("reminder").single().notification
        }
        fun told(id: Int) = mate.asked.find { it.startsWith("PATCH /api/reminders/$id ") }?.let { JSONObject(it.substringAfterLast(' ')) }
        due(1).actions[0].actionIntent.send(); soon("done") { told(1)?.optString("status") == "done" }
        check(cards("reminder").isEmpty() && bell() == null)
        due(2).actions[1].actionIntent.send(); soon("later") { told(2) != null }
        check(told(2)!!.getLong("next_due") - seconds() in 590..600 && bell()!!.triggerAtMs / 1000 == told(2)!!.getLong("next_due"))
        check(cards("reminder").isEmpty())
        due(3, 86_400).actions[0].actionIntent.send(); soon("done for today") { told(3) != null }
        check(told(3)!!.getLong("next_due") - seconds() in 86_390..86_400) { "a daily one goes on tomorrow" }

        Reminders.open(app); val jobs = app.getSystemService(JobScheduler::class.java)
        check(jobs.allPendingJobs.single().let { it.isPersisted && it.isPeriodic })
        Reminders.forget(app)
        check(jobs.allPendingJobs.isEmpty() && bell() == null && Reminders.known(app) == null)
    }

    @Test fun thePhonesOwnClock() {
        fun order(text: String) = clock(app, text) to shadowOf(app).nextStartedActivity
        val soon = LocalDateTime.now().plusMinutes(5)
        val (said, alarm) = order("set an alarm for ${soon.hour}:%02d called tea".format(soon.minute))
        check(alarm.action == AlarmClock.ACTION_SET_ALARM && alarm.getIntExtra(AlarmClock.EXTRA_HOUR, -1) == soon.hour && alarm.getIntExtra(AlarmClock.EXTRA_MINUTES, -1) == soon.minute && !alarm.hasExtra(AlarmClock.EXTRA_DAYS)) { "$said $alarm" }
        check(alarm.getStringExtra(AlarmClock.EXTRA_MESSAGE).equals("tea", true)) { alarm.extras.toString() }
        val (_, timer) = order("10 minute timer")
        check(timer.action == AlarmClock.ACTION_SET_TIMER && timer.getIntExtra(AlarmClock.EXTRA_LENGTH, 0) == 600)
        val (late, none) = order("set an alarm for 7 on ${LocalDateTime.now().plusDays(3).dayOfWeek.name.lowercase()}")
        check(none == null && "reminder" in late.orEmpty()) { "an alarm in three days would ring tomorrow: $late" }
        check(order("cancel all alarms").second.action == AlarmClock.ACTION_SHOW_ALARMS)
        check(order("what's on today") == null to null)
        shadowOf(app).checkActivities(true)
        check("clock" in clock(app, "10 minute timer").orEmpty()) { "a phone without a clock app says so" }
    }
}
