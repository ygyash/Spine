package io.github.ygyash.spine.ui

import android.content.ComponentName
import android.content.Context
import android.net.Uri
import android.os.Bundle
import androidx.core.content.ContextCompat
import androidx.media3.common.C
import androidx.media3.common.MediaItem
import androidx.media3.common.Player
import androidx.media3.session.MediaController
import androidx.media3.session.SessionCommand
import androidx.media3.session.SessionToken
import io.github.ygyash.spine.playback.Catalog
import io.github.ygyash.spine.playback.PlaybackService
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch

data class PlayerUiState(
    val connected: Boolean = false,
    val mediaId: String? = null,
    val chapterTitle: String = "",
    val bookTitle: String = "",
    val artwork: Uri? = null,
    val isPlaying: Boolean = false,
    val isBuffering: Boolean = false,
    val positionMs: Long = 0,
    val durationMs: Long = 0,
    val speed: Float = 1f,
    val hasNext: Boolean = false,
    val sleepLabel: String? = null,
) {
    val bookId: String? get() = mediaId?.let { Catalog.parseChapter(it)?.first }
    val chapterIndex: Int? get() = mediaId?.let { Catalog.parseChapter(it)?.second }
}

/** The UI's handle on the playback service. */
class PlayerConnection(context: Context) {
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.Main)
    private val _state = MutableStateFlow(PlayerUiState())
    val state: StateFlow<PlayerUiState> = _state
    private var controller: MediaController? = null
    private var sleepLabel: String? = null

    private val listener = object : Player.Listener {
        override fun onEvents(player: Player, events: Player.Events) = update()
    }

    init {
        val token = SessionToken(context, ComponentName(context, PlaybackService::class.java))
        val future = MediaController.Builder(context, token).buildAsync()
        future.addListener({
            runCatching { future.get() }.getOrNull()?.let {
                controller = it
                it.addListener(listener)
                update()
            }
        }, ContextCompat.getMainExecutor(context))
        scope.launch {
            while (isActive) {
                delay(500)
                if (controller?.isPlaying == true) update()
            }
        }
    }

    private fun update() {
        val c = controller ?: return
        val item = c.currentMediaItem
        val meta = item?.mediaMetadata
        _state.value = PlayerUiState(
            connected = true,
            mediaId = item?.mediaId,
            chapterTitle = meta?.title?.toString().orEmpty(),
            bookTitle = meta?.albumTitle?.toString().orEmpty(),
            artwork = meta?.artworkUri,
            isPlaying = c.isPlaying,
            isBuffering = c.playbackState == Player.STATE_BUFFERING,
            positionMs = c.currentPosition.coerceAtLeast(0),
            durationMs = c.duration.takeIf { it != C.TIME_UNSET } ?: 0,
            speed = c.playbackParameters.speed,
            hasNext = c.hasNextMediaItem(),
            sleepLabel = sleepLabel,
        )
    }

    fun playChapter(bookId: String, index: Int) = start(Catalog.chapterMediaId(bookId, index))

    /** Resume a book where you left off, or start it. */
    fun playBook(bookId: String) = start(Catalog.bookMediaId(bookId))

    private fun start(mediaId: String) {
        controller?.run {
            setMediaItem(MediaItem.Builder().setMediaId(mediaId).build())
            prepare()
            play()
        }
    }

    fun togglePlay() {
        controller?.run {
            if (isPlaying) {
                pause()
            } else {
                if (playbackState == Player.STATE_IDLE) prepare()
                play()
            }
        }
    }

    fun seekTo(ms: Long) = controller?.seekTo(ms)
    fun back() = controller?.seekBack()
    fun forward() = controller?.seekForward()
    fun next() = controller?.seekToNextMediaItem()
    fun previous() = controller?.seekToPrevious()
    fun setSpeed(speed: Float) = controller?.setPlaybackSpeed(speed)

    /** minutes > 0: pause after that long; -1: at the end of this chapter; 0: off. */
    fun sleep(minutes: Int) {
        sleepLabel = when {
            minutes > 0 -> "$minutes min"
            minutes == PlaybackService.SLEEP_END_OF_CHAPTER -> "End of chapter"
            else -> null
        }
        controller?.sendCustomCommand(
            SessionCommand(PlaybackService.CMD_SLEEP, Bundle.EMPTY),
            Bundle().apply { putInt(PlaybackService.ARG_MINUTES, minutes) },
        )
        update()
    }

    /** Tell the player some chapter files were removed, so queued ones play from the server instead. */
    fun filesRemoved() {
        controller?.sendCustomCommand(SessionCommand(PlaybackService.CMD_FILES_REMOVED, Bundle.EMPTY), Bundle.EMPTY)
    }

    fun release() {
        scope.cancel()
        controller?.removeListener(listener)
        controller?.release()
        controller = null
    }
}
