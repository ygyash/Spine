package io.github.ygyash.spine.data

import android.content.Context
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import kotlinx.serialization.encodeToString
import okhttp3.Request
import java.io.File

data class BooksResult(val books: List<BookSummary>, val offline: Boolean)

/**
 * The phone's copy of your library. Chapter audio is downloaded here and played from here,
 * and the book list is saved so the app (and Android Auto) work with no connection.
 */
class Library private constructor(context: Context) {
    private val api = Api.get(context)
    private val json = api.json
    private val root = File(context.filesDir, "library")

    private fun bookDir(id: String): File = File(root, id).also { it.mkdirs() }

    fun audioFile(id: String, index: Int): File = File(bookDir(id), String.format("%03d.mp3", index))

    fun isDownloaded(id: String, index: Int): Boolean = audioFile(id, index).let { it.exists() && it.length() > 0 }

    fun downloaded(id: String): Set<Int> =
        File(root, id).listFiles()?.mapNotNull { f ->
            if (f.name.endsWith(".mp3") && f.length() > 0) f.name.removeSuffix(".mp3").toIntOrNull() else null
        }?.toSet() ?: emptySet()

    private fun clearedMarker(id: String, index: Int): File = File(bookDir(id), String.format("%03d.cleared", index))

    /** Chapters whose audio was removed from the phone (after playing, or by hand). Sync leaves these alone. */
    fun cleared(id: String): Set<Int> =
        File(root, id).listFiles()?.mapNotNull { f ->
            if (f.name.endsWith(".cleared")) f.name.removeSuffix(".cleared").toIntOrNull() else null
        }?.toSet() ?: emptySet()

    /** Chapters that are on the phone or were deliberately removed: nothing left for sync to fetch. */
    fun settled(id: String): Int = (downloaded(id) + cleared(id)).size

    /**
     * Removes one chapter's audio from the phone and remembers that, so the background sync doesn't
     * download it again. Playing it later streams it from the server.
     */
    fun clear(id: String, index: Int) {
        clearedMarker(id, index).createNewFile()
        audioFile(id, index).delete()
        File(audioFile(id, index).path + ".part").delete()
    }

    /** Lets sync download a removed chapter again. */
    fun restore(id: String, index: Int) {
        clearedMarker(id, index).delete()
    }

    fun bytesUsed(): Long = root.walkTopDown().filter { it.isFile }.sumOf { it.length() }

    /** Fresh list from the server, or the saved one when offline. */
    suspend fun books(): BooksResult = try {
        val list = api.books()
        saveBooks(list)
        BooksResult(list, offline = false)
    } catch (e: Exception) {
        val cached = cachedBooks() ?: throw e
        BooksResult(cached, offline = true)
    }

    suspend fun book(id: String): BookDetail = try {
        api.book(id).also { detail ->
            withContext(Dispatchers.IO) { File(bookDir(id), "book.json").writeText(json.encodeToString(detail)) }
        }
    } catch (e: Exception) {
        cachedBook(id)?.asOffline() ?: throw e
    }

    /**
     * The saved copy may have been written mid-narration. With the server unreachable we can't know what it's
     * doing, so don't show anything as narrating: unfinished chapters read as not ready yet.
     */
    private fun BookDetail.asOffline(): BookDetail = copy(
        offline = true,
        chapters = chapters.map { if (it.status == "narrating") it.copy(status = "queued") else it },
    )

    suspend fun saveBooks(list: List<BookSummary>) = withContext(Dispatchers.IO) {
        root.mkdirs()
        File(root, "books.json").writeText(json.encodeToString(list))
    }

    fun cachedBooks(): List<BookSummary>? = runCatching {
        json.decodeFromString<List<BookSummary>>(File(root, "books.json").readText())
    }.getOrNull()

    fun cachedBook(id: String): BookDetail? = runCatching {
        json.decodeFromString<BookDetail>(File(File(root, id), "book.json").readText())
    }.getOrNull()

    /** Downloads one chapter's MP3 to the phone. Returns false if it failed. */
    suspend fun download(id: String, index: Int): Boolean = withContext(Dispatchers.IO) {
        val target = audioFile(id, index)
        val tmp = File(target.path + ".part")
        runCatching {
            api.client.newCall(Request.Builder().url(api.audioUrl(id, index)).build()).execute().use { r ->
                val body = r.body
                if (!r.isSuccessful || body == null) return@withContext false
                tmp.outputStream().use { out -> body.byteStream().copyTo(out) }
            }
            // Removed while it was downloading (it finished playing as a stream): don't keep it.
            if (clearedMarker(id, index).exists()) {
                tmp.delete()
                return@withContext true
            }
            tmp.renameTo(target)
        }.getOrDefault(false)
    }

    /** Removes everything this phone holds for a book. */
    fun forget(id: String) {
        File(root, id).deleteRecursively()
        cachedBooks()?.filter { it.id != id }?.let { list ->
            runCatching { File(root, "books.json").writeText(json.encodeToString(list)) }
        }
    }

    companion object {
        @Volatile
        private var instance: Library? = null

        fun get(context: Context): Library =
            instance ?: synchronized(this) {
                instance ?: Library(context.applicationContext).also { instance = it }
            }
    }
}
