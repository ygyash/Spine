package io.github.ygyash.spine.ui

import android.app.Application
import android.net.Uri
import android.provider.OpenableColumns
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import io.github.ygyash.spine.data.Api
import io.github.ygyash.spine.data.BookDetail
import io.github.ygyash.spine.data.BookSummary
import io.github.ygyash.spine.data.Library
import io.github.ygyash.spine.data.Prefs
import io.github.ygyash.spine.data.SyncWorker
import io.github.ygyash.spine.playback.ArtworkProvider
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch

sealed interface UploadState {
    data object Idle : UploadState
    data class Uploading(val name: String) : UploadState
    data class Done(val bookId: String, val title: String) : UploadState
    data class Failed(val message: String) : UploadState
}

class AppViewModel(app: Application) : AndroidViewModel(app) {
    val prefs = Prefs.get(app)
    private val api = Api.get(app)
    val library = Library.get(app)

    private val _books = MutableStateFlow<List<BookSummary>>(emptyList())
    val books: StateFlow<List<BookSummary>> = _books.asStateFlow()
    private val _error = MutableStateFlow<String?>(null)
    val error: StateFlow<String?> = _error.asStateFlow()
    private val _refreshing = MutableStateFlow(false)
    val refreshing: StateFlow<Boolean> = _refreshing.asStateFlow()
    private val _upload = MutableStateFlow<UploadState>(UploadState.Idle)
    val upload: StateFlow<UploadState> = _upload.asStateFlow()
    private val _configured = MutableStateFlow(prefs.isConfigured)
    val configured: StateFlow<Boolean> = _configured.asStateFlow()
    private val _offline = MutableStateFlow(false)
    val offline: StateFlow<Boolean> = _offline.asStateFlow()

    init {
        _books.value = library.cachedBooks().orEmpty()
        viewModelScope.launch {
            while (isActive) {
                if (_configured.value) loadBooks()
                val busy = _books.value.any { !it.isFinished }
                delay(if (busy) 5_000 else 30_000)
            }
        }
    }

    private suspend fun loadBooks() {
        try {
            val result = library.books()
            _books.value = result.books
            _offline.value = result.offline
            _error.value = null
            // New chapters on the server that aren't on the phone yet: fetch them now.
            if (!result.offline && result.books.any { library.settled(it.id) < it.chaptersReady }) {
                SyncWorker.runNow(getApplication())
            }
        } catch (e: Exception) {
            _error.value = e.message ?: "Couldn't reach the server"
        }
    }

    fun refresh() {
        viewModelScope.launch {
            _refreshing.value = true
            loadBooks()
            _refreshing.value = false
        }
    }

    suspend fun book(id: String): BookDetail = library.book(id)

    fun downloaded(id: String): Set<Int> = library.downloaded(id)

    /** Chapters whose audio was removed from the phone; they stream from the server if played. */
    fun cleared(id: String): Set<Int> = library.cleared(id)

    /** Removes these chapters' audio from the phone (the book stays on the server). */
    fun removeFromPhone(bookId: String, chapters: Collection<Int>) {
        chapters.forEach { library.clear(bookId, it) }
    }

    /** Puts removed chapters back on the download list and starts downloading them. */
    fun downloadAgain(bookId: String, chapters: Collection<Int>) {
        chapters.forEach { library.restore(bookId, it) }
        SyncWorker.runNow(getApplication())
    }

    // Covers come through the app's own provider, which keeps a copy on the phone for offline use.
    private fun cover(id: String): String = ArtworkProvider.uri(getApplication(), id).toString()
    fun coverUrl(book: BookSummary): String? = if (book.hasCover) cover(book.id) else null
    fun coverUrl(book: BookDetail): String? = if (book.hasCover) cover(book.id) else null

    fun upload(uri: Uri) {
        if (!prefs.isConfigured) {
            _upload.value = UploadState.Failed("Add your server address in Settings, then open the EPUB again.")
            return
        }
        viewModelScope.launch {
            val name = displayName(uri)
            _upload.value = UploadState.Uploading(name)
            _upload.value = try {
                val book = api.upload(getApplication<Application>().contentResolver, uri, name)
                loadBooks()
                UploadState.Done(book.id, book.title)
            } catch (e: Exception) {
                UploadState.Failed(e.message ?: "Upload failed")
            }
        }
    }

    fun clearUpload() {
        _upload.value = UploadState.Idle
    }

    fun delete(bookId: String) {
        viewModelScope.launch {
            runCatching { api.delete(bookId) }
            prefs.forget(bookId)
            library.forget(bookId)
            loadBooks()
        }
    }

    fun saveSettings(url: String, token: String) {
        prefs.serverUrl = url
        prefs.token = token
        _configured.value = prefs.isConfigured
        refresh()
    }

    fun setClearAfterPlaying(value: Boolean) {
        prefs.clearAfterPlaying = value
    }

    fun setWifiOnly(value: Boolean) {
        prefs.wifiOnly = value
        SyncWorker.schedule(getApplication())
    }

    /** Saves the settings, then checks the server answers. Returns a message for the user. */
    suspend fun testConnection(url: String, token: String): String {
        saveSettings(url, token)
        return try {
            val h = api.health()
            if (h.ok) "Connected. The server narrates with ${h.engine}." else "The server answered, but not as expected."
        } catch (e: Exception) {
            e.message ?: "Couldn't reach the server"
        }
    }

    private fun displayName(uri: Uri): String {
        val resolver = getApplication<Application>().contentResolver
        runCatching {
            resolver.query(uri, arrayOf(OpenableColumns.DISPLAY_NAME), null, null, null)?.use { c ->
                if (c.moveToFirst()) return c.getString(0)
            }
        }
        return uri.lastPathSegment?.substringAfterLast('/') ?: "book.epub"
    }
}
