package deskmate.phone

import androidx.test.core.app.ApplicationProvider
import org.junit.Assert.assertEquals
import org.junit.Assert.assertThrows
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner

@RunWith(RobolectricTestRunner::class)  // FakePc uses org.json, which needs Android
class ApiTest {
    @Test fun keepsTheNewSessionNotTheDeletedOne() {
        val mate = FakePc()
        try {
            assertEquals("made-up", Api(mate.url).login("demo", "right"))  // the real server sends a delete first
        } finally { mate.close() }
    }

    /** The settings go into Google's backup, what signs you in doesn't. */
    @Test fun theSessionHasAFileOfItsOwn() {
        val app = ApplicationProvider.getApplicationContext<android.app.Application>()
        keepSession(app, "made-up"); assertEquals("made-up", apiFrom(app).session)
        assertEquals(emptySet<String>(), prefs(app).all.keys)
        for (rules in listOf(R.xml.backup, R.xml.data_extraction)) app.resources.getXml(rules).use { x ->
            val out = mutableListOf<String>(); while (x.next() != org.xmlpull.v1.XmlPullParser.END_DOCUMENT) if (x.eventType == org.xmlpull.v1.XmlPullParser.START_TAG && x.name == "exclude") out += x.getAttributeValue(null, "path")
            assertEquals(setOf("session.xml"), out.toSet())
        }
        keepSession(app, ""); assertEquals("", apiFrom(app).session)
    }

    /** Typed as the PC shows it, or in any other way people write addresses. */
    @Test fun readsAnAddress() {
        for ((typed, full) in listOf("192.0.2.7:8765" to "http://192.0.2.7:8765", " 192.0.2.7 " to "http://192.0.2.7:8765", "http://192.0.2.7:8765/" to "http://192.0.2.7:8765",
            "https://pc.example.net" to "https://pc.example.net", "my-pc:9000" to "http://my-pc:9000", "" to "")) assertEquals(full, address(typed))
    }

    /** One server at two addresses, as on the Wi-Fi at home and through a VPN. */
    @Test fun nothingIsDoneTwice() {
        val home = FakePc(0); val away = FakePc(0)
        try {
            val api = Api(home.url, "x", away.url)
            home.down = true  // it hears him, but no answer comes back
            assertThrows(java.io.IOException::class.java) { api.pc("open Blender") }
            assertEquals("he asked once", 0, away.asked.size)
            api.obj("/api/status"); assertEquals("away", api.via)  // asking for something does no harm
            home.close()
            Api(home.url, "x", away.url).pc("open Blender")  // nobody there: it was never heard
            assertEquals(1, away.asked.count { "/api/pc/command" in it })
        } finally { home.close(); away.close() }
    }

    @Test fun aNewAddressCountsAtOnce() {
        val old = FakePc(0); val new = FakePc(0)
        try {
            val api = Api(old.url, "x"); api.obj("/api/status")
            api.base = new.url; api.obj("/api/status")
            assertEquals(1, new.asked.size); assertEquals("home", api.via)
        } finally { old.close(); new.close() }
    }
}
