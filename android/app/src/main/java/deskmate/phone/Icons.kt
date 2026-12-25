package deskmate.phone

import androidx.compose.foundation.Canvas
import androidx.compose.foundation.layout.size
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.StrokeJoin
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.drawscope.scale
import androidx.compose.ui.graphics.vector.PathParser
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp

// Line icons on a 24 x 24 grid, the same drawings as on the PC. o() and box() write circles and rounded boxes.
private fun o(x: Double, y: Double, r: Double) = "M${x - r} ${y}a$r $r 0 1 0 ${2 * r} 0a$r $r 0 1 0 ${-2 * r} 0z"
private fun box(x: Double, y: Double, w: Double, h: Double, r: Double) =
    "M${x + r} ${y}h${w - 2 * r}a$r $r 0 0 1 $r ${r}v${h - 2 * r}a$r $r 0 0 1 ${-r} ${r}h${2 * r - w}a$r $r 0 0 1 ${-r} ${-r}v${2 * r - h}a$r $r 0 0 1 $r ${-r}z"
private const val SPEAKER = "M4.5 9.7v4.6h3l4.5 3.5V6.2l-4.5 3.5z"

/** [inside] is what a soft wash fills when the icon is lit; only drawings with open lines need their own. */
enum class I(d: String, val solid: Boolean = false, inside: String = d) {
    home("M4 11l8-6.8 8 6.8V19a1.5 1.5 0 0 1-1.5 1.5h-4v-5.2h-5v5.2h-4A1.5 1.5 0 0 1 4 19z"),
    chat("M12 4.2c4.7 0 8.5 3.1 8.5 7s-3.8 7-8.5 7c-1.1 0-2.1-.2-3-.5L5 19.5l.9-3.5c-1.5-1.2-2.4-2.9-2.4-4.8 0-3.9 3.8-7 8.5-7z"),
    calendar(box(4.0, 5.5, 16.0, 14.5, 3.5) + "M4 10.3h16M8.5 3.5v4M15.5 3.5v4"),
    image(box(3.5, 4.5, 17.0, 15.0, 3.5) + o(9.0, 9.7, 1.6) + "M4.2 17l4.6-4.2 3.4 3 2.6-2.3 5 4.3"),
    sliders("M4 7.5h8.5M17.5 7.5H20M4 16.5h2.5M11.5 16.5H20" + o(15.0, 7.5, 2.4) + o(9.0, 16.5, 2.4)),
    voice(SPEAKER + "M15.5 9.5a3.6 3.6 0 0 1 0 5M18 7a7.1 7.1 0 0 1 0 10"),
    mute(SPEAKER + "M16 10l4.5 4.5M20.5 10L16 14.5"),
    sun(o(12.0, 12.0, 4.0) + "M12 3v1.6M12 19.4V21M3 12h1.6M19.4 12H21M5.6 5.6l1.2 1.2M17.2 17.2l1.2 1.2M18.4 5.6l-1.2 1.2M6.8 17.2l-1.2 1.2"),
    mic(box(9.0, 3.5, 6.0, 11.0, 3.0) + "M5.5 11.5a6.5 6.5 0 0 0 13 0M12 18v3"),
    micOff(box(9.0, 3.5, 6.0, 11.0, 3.0) + "M5.5 11.5a6.5 6.5 0 0 0 13 0M12 18v3M4.5 3.5l15 16"),
    send("M12 19V5.5M6 11.5l6-6 6 6"),
    plus("M12 5v14M5 12h14"), minus("M5 12h14"), close("M6.5 6.5l11 11M17.5 6.5l-11 11"), check("M5 12.8l4.5 4.4L19 7.5"),
    trash("M5 7h14M10 4h4M7 7l.8 11.2a2 2 0 0 0 2 1.8h4.4a2 2 0 0 0 2-1.8L17 7M10.5 11v5M13.5 11v5"),
    edit("M4.5 19.5l1-4L15.8 5.2a1.9 1.9 0 0 1 2.7 0l.3.3a1.9 1.9 0 0 1 0 2.7L8.5 18.5zM13.8 7.2l3 3"),
    left("M14.5 6l-6 6 6 6"), right("M9.5 6l6 6-6 6"), down("M6 9.5l6 6 6-6"), up("M6 14.5l6-6 6 6"),
    clock(o(12.0, 12.0, 8.3) + "M12 7.5V12l3 2"),
    bell("M6 16.5V11a6 6 0 0 1 12 0v5.5l1.5 2h-15zM10 21h4"),
    focus(o(12.0, 12.0, 8.3) + o(12.0, 12.0, 4.2) + "M12 12h.01"),
    sparkle("M11 5l1.7 4.8 4.8 1.7-4.8 1.7L11 18l-1.7-4.8-4.8-1.7 4.8-1.7zM18 4v3M16.5 5.5h3M18.5 16.5v2.5M17.2 17.8h2.6"),
    heart("M12 19.8S4.3 15.2 4.3 9.7A4.2 4.2 0 0 1 12 7.4a4.2 4.2 0 0 1 7.7 2.3c0 5.5-7.7 10.1-7.7 10.1z"),
    palette("M12 3.7a8.3 8.3 0 1 0 0 16.6c1.3 0 1.9-1 1.5-2.1-.5-1.4.5-2.6 1.9-2.6h1.4a3.5 3.5 0 0 0 3.5-3.5c0-4.8-3.7-8.4-8.3-8.4zM7.7 12h.01M9.5 8h.01M14 7.5h.01M17 11h.01"),
    monitor(box(3.0, 4.5, 18.0, 12.0, 2.8) + "M9 20h6M12 16.5V20"),
    keyboard(box(2.5, 6.0, 19.0, 12.0, 3.0) + "M6.5 10h.01M10 10h.01M14 10h.01M17.5 10h.01M8 14h8"),
    music("M9 17.5V6.5l10-2v11" + o(6.6, 17.5, 2.4) + o(16.6, 15.5, 2.4), inside = o(6.6, 17.5, 2.4) + o(16.6, 15.5, 2.4)),
    refresh("M19.5 12a7.5 7.5 0 1 1-2.2-5.3L19.5 9M19.5 4.5V9H15"),
    undo("M8 5L4 9l4 4M4 9h10a5.5 5.5 0 0 1 0 11h-3"),
    logout("M10 4.5H7.5A2.5 2.5 0 0 0 5 7v10a2.5 2.5 0 0 0 2.5 2.5H10M15 8l4 4-4 4M19 12h-9"),
    expand("M14.5 4.5h5v5M9.5 19.5h-5v-5M19 5l-5.5 5.5M5 19l5.5-5.5"),

    alarm(o(12.0, 13.0, 7.0) + "M12 9.2V13l2.6 1.7M4 6.8l3-2.6M20 6.8l-3-2.6M7 18.4l-1.6 1.8M17 18.4l1.6 1.8"),
    timer(o(12.0, 13.5, 7.0) + "M12 13.5l2.8-3M9.8 3.5h4.4M12 3.5v3M18 6.6l1.2 1.2"),
    repeat("M17 3.8l3 3-3 3M20 6.8H8.5A4.5 4.5 0 0 0 4 11.3v.7M7 20.2l-3-3 3-3M4 17.2h11.5a4.5 4.5 0 0 0 4.5-4.5V12"),
    end("M3.6 14.6l.3-1.7c.2-1 1-1.8 2-2.2a17.6 17.6 0 0 1 12.2 0c1 .4 1.8 1.2 2 2.2l.3 1.7a1.3 1.3 0 0 1-1.5 1.5l-2.9-.5a1.3 1.3 0 0 1-1-1.3v-1.5a11.6 11.6 0 0 0-6 0v1.5a1.3 1.3 0 0 1-1 1.3l-2.9.5a1.3 1.3 0 0 1-1.5-1.5z", true),

    copy(box(9.0, 9.0, 11.0, 11.0, 3.0) + "M15 6V5.5A2 2 0 0 0 13 3.5H5.5a2 2 0 0 0-2 2V13a2 2 0 0 0 2 2H6"),

    // only on the phone
    share("M12 15V4M7.8 7.8L12 3.6l4.2 4.2M5 12.5v5A2.5 2.5 0 0 0 7.5 20h9a2.5 2.5 0 0 0 2.5-2.5v-5"),
    call("M6.7 4.4h2.2l1.5 3.7-1.9 1.4a11.4 11.4 0 0 0 6 6l1.4-1.9 3.7 1.5v2.2a2.2 2.2 0 0 1-2.4 2.2A14.3 14.3 0 0 1 4.5 6.8a2.2 2.2 0 0 1 2.2-2.4z"),
    more(box(4.5, 4.5, 6.0, 6.0, 1.9) + box(13.5, 4.5, 6.0, 6.0, 1.9) + box(4.5, 13.5, 6.0, 6.0, 1.9) + box(13.5, 13.5, 6.0, 6.0, 1.9)),
    bar(box(3.5, 4.5, 17.0, 15.0, 3.5) + "M3.5 14.3h17M7.6 16.9h.01M12 16.9h.01M16.4 16.9h.01"),
    text("M5 7.2V5h14v2.2M12 5v14M9.5 19h5"),
    play("M8.2 5.8v12.4L18.6 12z", true),
    pause(box(7.2, 5.6, 3.0, 12.8, 1.0) + box(13.8, 5.6, 3.0, 12.8, 1.0), true),
    next("M5.8 6.4v11.2L14.6 12zM17.6 6.4v11.2", true), prev("M18.2 6.4v11.2L9.4 12zM6.4 6.4v11.2", true),
    stop(box(7.5, 7.5, 9.0, 9.0, 2.0), true),
    power("M12 3.5v8M7.2 6.4a7.6 7.6 0 1 0 9.6 0"),
    lock(box(5.5, 10.5, 13.0, 9.5, 2.8) + "M8.5 10.5V8a3.5 3.5 0 0 1 7 0v2.5"),
    wifi("M3.8 9.8a12 12 0 0 1 16.4 0M7 13.2a7.4 7.4 0 0 1 10 0M12 17.3h.01"),
    turn("M4.5 12a7.5 7.5 0 0 1 12.8-5.3L19.5 9M19.5 12a7.5 7.5 0 0 1-12.8 5.3L4.5 15M19.5 4.5V9H15M4.5 19.5V15H9");

    val path by lazy(LazyThreadSafetyMode.NONE) { PathParser().parsePathString(d).toPath() }
    val body by lazy(LazyThreadSafetyMode.NONE) { PathParser().parsePathString(inside).toPath() }
}

private val LINE = Stroke(1.7f, cap = StrokeCap.Round, join = StrokeJoin.Round)

/** [lit] (0 to 1) fills the drawing with a soft wash of its own colour. */
@Composable
fun Sign(icon: I, size: Dp = 22.dp, color: Color = ui.ink, modifier: Modifier = Modifier, lit: () -> Float = { 0f }) {
    Canvas(modifier.size(size)) {
        scale(this.size.width / 24f, Offset.Zero) {
            val wash = lit().coerceIn(0f, 1f)
            if (icon.solid) drawPath(icon.path, color) else if (wash > 0f) drawPath(icon.body, color, .26f * wash)
            drawPath(icon.path, color, style = LINE)
        }
    }
}
