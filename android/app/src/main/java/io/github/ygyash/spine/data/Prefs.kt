package io.github.ygyash.spine.data

import android.content.Context

/** Settings and listening positions, kept in plain SharedPreferences so the playback service can read them too. */
class Prefs private constructor(context: Context) {
    private val sp = context.getSharedPreferences("epub_audio", Context.MODE_PRIVATE)

    var serverUrl: String
        get() = sp.getString("server", "") ?: ""
        set(value) = sp.edit().putString("server", normalizeUrl(value)).apply()

    var token: String
        get() = sp.getString("token", "") ?: ""
        set(value) = sp.edit().putString("token", value.trim()).apply()

    var speed: Float
        get() = sp.getFloat("speed", 1f)
        set(value) = sp.edit().putFloat("speed", value).apply()

    /** Download chapters only on Wi-Fi (default: any connection). */
    var wifiOnly: Boolean
        get() = sp.getBoolean("wifi_only", false)
        set(value) = sp.edit().putBoolean("wifi_only", value).apply()

    /** Remove a chapter's audio from the phone once it has played to the end (default: on). */
    var clearAfterPlaying: Boolean
        get() = sp.getBoolean("clear_after_playing", true)
        set(value) = sp.edit().putBoolean("clear_after_playing", value).apply()

    val lastBookId: String?
        get() = sp.getString("last_book", null)

    val isConfigured: Boolean
        get() = serverUrl.isNotBlank()

    fun savePosition(bookId: String, chapter: Int, positionMs: Long) {
        sp.edit()
            .putString("pos:$bookId", "$chapter:${positionMs.coerceAtLeast(0)}")
            .putString("last_book", bookId)
            .apply()
    }

    /** Last chapter and position for a book, or null if it was never played. */
    fun position(bookId: String): Pair<Int, Long>? {
        val raw = sp.getString("pos:$bookId", null) ?: return null
        val parts = raw.split(":")
        if (parts.size != 2) return null
        val chapter = parts[0].toIntOrNull() ?: return null
        val pos = parts[1].toLongOrNull() ?: return null
        return chapter to pos
    }

    fun forget(bookId: String) {
        sp.edit().remove("pos:$bookId").apply()
    }

    companion object {
        @Volatile
        private var instance: Prefs? = null

        fun get(context: Context): Prefs =
            instance ?: synchronized(this) {
                instance ?: Prefs(context.applicationContext).also { instance = it }
            }

        fun normalizeUrl(raw: String): String {
            var url = raw.trim().trimEnd('/')
            if (url.isNotEmpty() && !url.startsWith("http://") && !url.startsWith("https://")) {
                url = "http://$url"
            }
            return url
        }
    }
}
