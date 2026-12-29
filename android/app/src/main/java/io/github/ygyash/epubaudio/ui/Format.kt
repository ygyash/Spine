package io.github.ygyash.epubaudio.ui

import java.util.Locale

fun formatClock(ms: Long): String {
    val total = (ms / 1000).coerceAtLeast(0)
    val h = total / 3600
    val m = (total % 3600) / 60
    val s = total % 60
    return if (h > 0) String.format(Locale.US, "%d:%02d:%02d", h, m, s) else String.format(Locale.US, "%d:%02d", m, s)
}

fun formatLength(seconds: Double): String {
    val mins = (seconds / 60).toInt()
    return when {
        mins >= 60 -> "${mins / 60} h ${mins % 60} min"
        mins >= 1 -> "$mins min"
        seconds > 0 -> "${seconds.toInt()} sec"
        else -> ""
    }
}

fun statusLabel(status: String): String = when (status) {
    "queued" -> "Waiting"
    "directing" -> "Reading the book"
    "narrating" -> "Narrating"
    "ready" -> "Ready"
    "failed" -> "Failed"
    else -> status
}
