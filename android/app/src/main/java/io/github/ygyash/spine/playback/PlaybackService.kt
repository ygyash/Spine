package io.github.ygyash.spine.playback

import android.app.PendingIntent
import android.content.Intent
import android.os.Bundle
import androidx.annotation.OptIn
import androidx.media3.common.AudioAttributes
import androidx.media3.common.C
import androidx.media3.common.MediaItem
import androidx.media3.common.PlaybackException
import androidx.media3.common.PlaybackParameters
import androidx.media3.common.Player
import androidx.media3.common.util.UnstableApi
import androidx.media3.datasource.DefaultDataSource
import androidx.media3.datasource.okhttp.OkHttpDataSource
import androidx.media3.exoplayer.ExoPlayer
import androidx.media3.exoplayer.source.DefaultMediaSourceFactory
import androidx.media3.session.LibraryResult
import androidx.media3.session.MediaLibraryService
import androidx.media3.session.MediaSession
import androidx.media3.session.SessionCommand
import androidx.media3.session.SessionResult
import com.google.common.collect.ImmutableList
import com.google.common.util.concurrent.Futures
import com.google.common.util.concurrent.ListenableFuture
import io.github.ygyash.spine.data.Api
import io.github.ygyash.spine.data.Library
import io.github.ygyash.spine.data.Prefs
import io.github.ygyash.spine.ui.MainActivity
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.delay
import kotlinx.coroutines.guava.future
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch

/**
 * Plays chapters in the background and exposes the library to Android Auto,
 * the notification, Bluetooth controls and the app's own UI.
 */
@OptIn(UnstableApi::class)
class PlaybackService : MediaLibraryService() {
    private lateinit var player: ExoPlayer
    private var session: MediaLibrarySession? = null
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.Main.immediate)
    private lateinit var prefs: Prefs
    private lateinit var api: Api
    private lateinit var library: Library
    private var sleepJob: Job? = null
    private var pauseAtChapterEnd = false
    private var currentChapterId: String? = null

    override fun onCreate() {
        super.onCreate()
        prefs = Prefs.get(this)
        api = Api.get(this)
        library = Library.get(this)
        val http = OkHttpDataSource.Factory(api.client)
        player = ExoPlayer.Builder(this)
            .setMediaSourceFactory(DefaultMediaSourceFactory(DefaultDataSource.Factory(this, http)))
            .setAudioAttributes(
                AudioAttributes.Builder()
                    .setUsage(C.USAGE_MEDIA)
                    .setContentType(C.AUDIO_CONTENT_TYPE_SPEECH)
                    .build(),
                /* handleAudioFocus = */ true,
            )
            .setHandleAudioBecomingNoisy(true)
            .setWakeMode(C.WAKE_MODE_NETWORK)
            .setSeekBackIncrementMs(10_000)
            .setSeekForwardIncrementMs(30_000)
            .build()
        player.setPlaybackSpeed(prefs.speed)
        player.addListener(object : Player.Listener {
            override fun onIsPlayingChanged(isPlaying: Boolean) = savePosition()

            override fun onMediaItemTransition(mediaItem: MediaItem?, reason: Int) {
                // Moving on by itself means the previous chapter was heard to the end.
                if (reason == Player.MEDIA_ITEM_TRANSITION_REASON_AUTO) currentChapterId?.let { chapterFinished(it) }
                currentChapterId = mediaItem?.mediaId
                savePosition()
                if (pauseAtChapterEnd && reason == Player.MEDIA_ITEM_TRANSITION_REASON_AUTO) {
                    pauseAtChapterEnd = false
                    player.pause()
                }
                if (player.currentMediaItemIndex == player.mediaItemCount - 1) appendNewChapters(false)
            }

            override fun onPlaybackStateChanged(playbackState: Int) {
                if (playbackState == Player.STATE_ENDED) {
                    player.currentMediaItem?.mediaId?.let { chapterFinished(it) }
                    appendNewChapters(true)
                }
            }

            override fun onPlayerError(error: PlaybackException) {
                // Replaying a chapter whose file was removed after it finished: stream it instead.
                if (streamRemovedChapters(includeCurrent = true)) player.prepare()
            }

            override fun onPlaybackParametersChanged(playbackParameters: PlaybackParameters) {
                prefs.speed = playbackParameters.speed
            }
        })

        val openApp = PendingIntent.getActivity(
            this, 0,
            Intent(this, MainActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP),
            PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT,
        )
        session = MediaLibrarySession.Builder(this, player, LibraryCallback())
            .setSessionActivity(openApp)
            .build()

        scope.launch {
            while (isActive) {
                delay(10_000)
                if (player.isPlaying) savePosition()
            }
        }
    }

    override fun onGetSession(controllerInfo: MediaSession.ControllerInfo): MediaLibrarySession? = session

    override fun onTaskRemoved(rootIntent: Intent?) {
        val p = session?.player
        if (p == null || !p.playWhenReady || p.mediaItemCount == 0 || p.playbackState == Player.STATE_ENDED) {
            stopSelf()
        }
    }

    override fun onDestroy() {
        savePosition()
        session?.run {
            player.release()
            release()
        }
        session = null
        scope.cancel()
        super.onDestroy()
    }

    private fun savePosition() {
        val id = player.currentMediaItem?.mediaId ?: return
        val (bookId, chapter) = Catalog.parseChapter(id) ?: return
        prefs.savePosition(bookId, chapter, player.currentPosition)
    }

    private fun setSleepTimer(minutes: Int) {
        sleepJob?.cancel()
        pauseAtChapterEnd = false
        when {
            minutes > 0 -> sleepJob = scope.launch {
                delay(minutes * 60_000L)
                player.pause()
            }
            minutes == SLEEP_END_OF_CHAPTER -> pauseAtChapterEnd = true
        }
    }

    /** A chapter played to the end: take its audio off the phone, unless that's switched off in Settings. */
    private fun chapterFinished(mediaId: String) {
        if (!prefs.clearAfterPlaying) return
        val (bookId, index) = Catalog.parseChapter(mediaId) ?: return
        library.clear(bookId, index)
        streamRemovedChapters()
    }

    /**
     * Queued chapters whose file has been removed from the phone play from the server instead, so the
     * player doesn't fail when it reaches them. The chapter playing right now keeps its open file;
     * if it's started again after its file is gone, [Player.Listener.onPlayerError] switches it.
     */
    private fun streamRemovedChapters(includeCurrent: Boolean = false): Boolean {
        var changed = false
        for (i in 0 until player.mediaItemCount) {
            if (i == player.currentMediaItemIndex && !includeCurrent) continue
            val item = player.getMediaItemAt(i)
            val uri = item.localConfiguration?.uri ?: continue
            if (uri.scheme != "file" || java.io.File(uri.path ?: continue).exists()) continue
            val (bookId, index) = Catalog.parseChapter(item.mediaId) ?: continue
            val book = library.cachedBook(bookId) ?: continue
            val chapter = book.chapters.firstOrNull { it.index == index } ?: continue
            player.replaceMediaItem(i, Catalog.chapterItem(this, api, book, chapter))
            changed = true
        }
        return changed
    }

    /** The server narrates while you listen; add chapters that became ready since the queue was built. */
    private fun appendNewChapters(playIfAdded: Boolean) {
        val last = player.currentMediaItem?.mediaId?.let { Catalog.parseChapter(it) } ?: return
        val bookId = last.first
        val have = (0 until player.mediaItemCount).mapNotNull {
            Catalog.parseChapter(player.getMediaItemAt(it).mediaId)?.second
        }.toSet()
        scope.launch {
            val book = runCatching { library.book(bookId) }.getOrNull() ?: return@launch
            val newer = book.chapters.filter { it.isReady && it.index !in have && it.index > (have.maxOrNull() ?: 0) }
            if (newer.isEmpty()) return@launch
            val before = player.mediaItemCount
            player.addMediaItems(newer.map { Catalog.chapterItem(this@PlaybackService, api, book, it) })
            if (playIfAdded && player.playbackState == Player.STATE_ENDED) {
                player.seekTo(before, 0)
                player.play()
            }
        }
    }

    private suspend fun queueFor(bookId: String, chapterIndex: Int?, startPositionMs: Long): MediaSession.MediaItemsWithStartPosition {
        val book = library.book(bookId)
        val ready = book.chapters.filter { it.isReady }
        if (ready.isEmpty()) throw IllegalStateException("No chapters are ready yet")
        val items = ready.map { Catalog.chapterItem(this, api, book, it) }
        val saved = prefs.position(bookId)
        val target = chapterIndex ?: saved?.first ?: ready.first().index
        val index = ready.indexOfFirst { it.index == target }.coerceAtLeast(0)
        val position = when {
            startPositionMs != C.TIME_UNSET && startPositionMs > 0 -> startPositionMs
            saved != null && saved.first == ready[index].index -> saved.second
            else -> 0L
        }
        return MediaSession.MediaItemsWithStartPosition(items, index, position)
    }

    private suspend fun resolve(item: MediaItem): MediaItem {
        if (item.localConfiguration != null) return item
        val (bookId, index) = Catalog.parseChapter(item.mediaId) ?: return item
        val book = library.book(bookId)
        val chapter = book.chapters.firstOrNull { it.index == index } ?: return item
        return Catalog.chapterItem(this, api, book, chapter)
    }

    private suspend fun children(parentId: String): List<MediaItem>? {
        if (parentId == Catalog.ROOT) {
            return library.books().books.filter { it.chaptersReady > 0 }.map { Catalog.bookItem(this, it) }
        }
        val bookId = Catalog.parseBook(parentId) ?: return null
        val book = library.book(bookId)
        return book.chapters.filter { it.isReady }.map { Catalog.chapterItem(this, api, book, it) }
    }

    private inner class LibraryCallback : MediaLibrarySession.Callback {

        override fun onConnect(session: MediaSession, controller: MediaSession.ControllerInfo): MediaSession.ConnectionResult {
            val commands = MediaSession.ConnectionResult.DEFAULT_SESSION_AND_LIBRARY_COMMANDS.buildUpon()
                .add(SessionCommand(CMD_SLEEP, Bundle.EMPTY))
                .add(SessionCommand(CMD_FILES_REMOVED, Bundle.EMPTY))
                .build()
            return MediaSession.ConnectionResult.AcceptedResultBuilder(session)
                .setAvailableSessionCommands(commands)
                .build()
        }

        override fun onCustomCommand(
            session: MediaSession,
            controller: MediaSession.ControllerInfo,
            customCommand: SessionCommand,
            args: Bundle,
        ): ListenableFuture<SessionResult> {
            if (customCommand.customAction == CMD_SLEEP) {
                setSleepTimer(args.getInt(ARG_MINUTES, 0))
                return Futures.immediateFuture(SessionResult(SessionResult.RESULT_SUCCESS))
            }
            if (customCommand.customAction == CMD_FILES_REMOVED) {
                streamRemovedChapters()
                return Futures.immediateFuture(SessionResult(SessionResult.RESULT_SUCCESS))
            }
            return super.onCustomCommand(session, controller, customCommand, args)
        }

        override fun onGetLibraryRoot(
            session: MediaLibrarySession,
            browser: MediaSession.ControllerInfo,
            params: LibraryParams?,
        ): ListenableFuture<LibraryResult<MediaItem>> =
            Futures.immediateFuture(LibraryResult.ofItem(Catalog.rootItem(), params))

        override fun onGetChildren(
            session: MediaLibrarySession,
            browser: MediaSession.ControllerInfo,
            parentId: String,
            page: Int,
            pageSize: Int,
            params: LibraryParams?,
        ): ListenableFuture<LibraryResult<ImmutableList<MediaItem>>> = scope.future {
            val items = runCatching { children(parentId) }.getOrNull()
            if (items == null) {
                LibraryResult.ofError(LibraryResult.RESULT_ERROR_IO)
            } else {
                LibraryResult.ofItemList(ImmutableList.copyOf(items), params)
            }
        }

        override fun onGetItem(
            session: MediaLibrarySession,
            browser: MediaSession.ControllerInfo,
            mediaId: String,
        ): ListenableFuture<LibraryResult<MediaItem>> = scope.future {
            val item = runCatching {
                when {
                    mediaId == Catalog.ROOT -> Catalog.rootItem()
                    Catalog.parseBook(mediaId) != null ->
                        library.books().books.firstOrNull { it.id == Catalog.parseBook(mediaId) }
                            ?.let { Catalog.bookItem(this@PlaybackService, it) }
                    else -> resolve(MediaItem.Builder().setMediaId(mediaId).build())
                        .takeIf { it.localConfiguration != null }
                }
            }.getOrNull()
            if (item == null) LibraryResult.ofError(LibraryResult.RESULT_ERROR_BAD_VALUE) else LibraryResult.ofItem(item, null)
        }

        override fun onAddMediaItems(
            mediaSession: MediaSession,
            controller: MediaSession.ControllerInfo,
            mediaItems: MutableList<MediaItem>,
        ): ListenableFuture<MutableList<MediaItem>> = scope.future {
            mediaItems.map { resolve(it) }.toMutableList()
        }

        override fun onSetMediaItems(
            mediaSession: MediaSession,
            controller: MediaSession.ControllerInfo,
            mediaItems: MutableList<MediaItem>,
            startIndex: Int,
            startPositionMs: Long,
        ): ListenableFuture<MediaSession.MediaItemsWithStartPosition> = scope.future {
            val firstId = mediaItems.firstOrNull()?.mediaId.orEmpty()
            val chapter = Catalog.parseChapter(firstId)
            val book = Catalog.parseBook(firstId)
            if (mediaItems.size == 1 && (chapter != null || book != null)) {
                // Playing one chapter (or a whole book) queues the book's ready chapters from there.
                queueFor(chapter?.first ?: book!!, chapter?.second, startPositionMs)
            } else {
                val resolved = mediaItems.map { resolve(it) }
                MediaSession.MediaItemsWithStartPosition(
                    resolved,
                    if (startIndex == C.INDEX_UNSET) 0 else startIndex,
                    startPositionMs,
                )
            }
        }

        override fun onPlaybackResumption(
            mediaSession: MediaSession,
            controller: MediaSession.ControllerInfo,
        ): ListenableFuture<MediaSession.MediaItemsWithStartPosition> = scope.future {
            val bookId = prefs.lastBookId ?: throw IllegalStateException("Nothing played yet")
            queueFor(bookId, null, C.TIME_UNSET)
        }
    }

    companion object {
        const val CMD_SLEEP = "io.github.ygyash.spine.SLEEP"
        const val ARG_MINUTES = "minutes"
        /** The app removed chapter files from the phone; switch any queued ones to streaming. */
        const val CMD_FILES_REMOVED = "io.github.ygyash.spine.FILES_REMOVED"
        const val SLEEP_END_OF_CHAPTER = -1
    }
}
