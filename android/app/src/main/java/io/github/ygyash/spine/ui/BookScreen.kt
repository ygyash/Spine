package io.github.ygyash.spine.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.ArrowBack
import androidx.compose.material.icons.filled.CloudOff
import androidx.compose.material.icons.filled.Delete
import androidx.compose.material.icons.filled.DeleteSweep
import androidx.compose.material.icons.filled.Download
import androidx.compose.material.icons.filled.DownloadDone
import androidx.compose.material.icons.filled.GraphicEq
import androidx.compose.material.icons.filled.MoreVert
import androidx.compose.material.icons.filled.Pause
import androidx.compose.material.icons.filled.PlayArrow
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.FilledIconButton
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.IconButtonDefaults
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.shadow
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import io.github.ygyash.spine.data.BookDetail
import io.github.ygyash.spine.data.Chapter
import kotlinx.coroutines.delay

@Composable
fun BookScreen(
    bookId: String,
    vm: AppViewModel,
    player: PlayerConnection,
    bottomBar: @Composable () -> Unit,
    onBack: () -> Unit,
) {
    var book by remember(bookId) { mutableStateOf<BookDetail?>(null) }
    var error by remember(bookId) { mutableStateOf<String?>(null) }
    var confirmDelete by remember { mutableStateOf(false) }
    var onPhone by remember(bookId) { mutableStateOf(vm.downloaded(bookId)) }
    var removed by remember(bookId) { mutableStateOf(vm.cleared(bookId)) }
    val playing by player.state.collectAsStateWithLifecycle()

    // Poll while the server is still narrating, so new chapters appear by themselves.
    // Try again (when the server can't be reached) bumps retry, which restarts this right away.
    var retry by remember(bookId) { mutableStateOf(0) }
    var checking by remember(bookId) { mutableStateOf(false) }
    LaunchedEffect(bookId, retry) {
        while (true) {
            try {
                book = vm.book(bookId)
                error = null
            } catch (e: Exception) {
                error = e.message
            }
            checking = false
            onPhone = vm.downloaded(bookId)
            removed = vm.cleared(bookId)
            val allHere = book?.let { b ->
                b.chapters.filter { it.isReady }.all { it.index in onPhone || it.index in removed }
            } ?: false
            delay(if (book?.isFinished == true && allHere) 60_000 else 4_000)
        }
    }

    Scaffold(bottomBar = bottomBar) { padding ->
        val b = book
        if (b == null) {
            if (error != null) Box(Modifier.padding(padding).padding(16.dp)) { MessageCard(error!!, "Back", onBack) } else Loading()
            return@Scaffold
        }
        val cover = vm.coverUrl(b)
        val tint = rememberCoverColor(cover)
        val saved = vm.prefs.position(b.id)
        val isThisBook = playing.bookId == b.id
        val playingChapter = if (isThisBook) playing.chapterIndex else null
        fun refreshFiles() {
            onPhone = vm.downloaded(b.id)
            removed = vm.cleared(b.id)
        }
        fun removeFromPhone(chapters: Collection<Int>) {
            // The chapter playing right now keeps its file; it's removed once it finishes.
            vm.removeFromPhone(b.id, chapters.filter { it != playingChapter })
            player.filesRemoved()
            refreshFiles()
        }
        fun downloadAgain(chapters: Collection<Int>) {
            vm.downloadAgain(b.id, chapters)
            refreshFiles()
        }
        LazyColumn(Modifier.fillMaxSize().padding(padding)) {
            item {
                Header(
                    book = b,
                    cover = cover,
                    tint = tint,
                    resumeChapter = saved?.first,
                    onPhone = onPhone.size,
                    isPlaying = isThisBook && playing.isPlaying,
                    onBack = onBack,
                    onPlay = { if (isThisBook) player.togglePlay() else player.playBook(b.id) },
                    onDelete = { confirmDelete = true },
                    canRemoveAudio = onPhone.any { it != playingChapter },
                    canDownloadAgain = removed.isNotEmpty(),
                    onRemoveAudio = { removeFromPhone(b.chapters.filter { it.isReady }.map { it.index }) },
                    onDownloadAgain = { downloadAgain(removed) },
                )
            }
            if (b.offline && !b.isFinished) {
                item { ServerUnreachable(checking = checking, onRetry = { checking = true; retry++ }) }
            }
            items(b.chapters, key = { it.index }) { ch ->
                ChapterRow(
                    chapter = ch,
                    isCurrent = isThisBook && playing.chapterIndex == ch.index,
                    downloaded = ch.index in onPhone,
                    removed = ch.index in removed && ch.index !in onPhone,
                    onClick = { if (ch.isReady) player.playChapter(b.id, ch.index) },
                    onRemove = { removeFromPhone(listOf(ch.index)) },
                    onDownloadAgain = { downloadAgain(listOf(ch.index)) },
                )
            }
            item { Spacer(Modifier.height(24.dp)) }
        }
        if (confirmDelete) {
            AlertDialog(
                onDismissRequest = { confirmDelete = false },
                title = { Text("Remove this book?") },
                text = { Text("This deletes \"${b.title}\" and its audio from your server and from this phone.") },
                confirmButton = {
                    TextButton(onClick = { confirmDelete = false; vm.delete(b.id); onBack() }) { Text("Remove") }
                },
                dismissButton = { TextButton(onClick = { confirmDelete = false }) { Text("Keep") } },
            )
        }
    }
}

@Composable
private fun Header(
    book: BookDetail,
    cover: String?,
    tint: Color,
    resumeChapter: Int?,
    onPhone: Int,
    isPlaying: Boolean,
    onBack: () -> Unit,
    onPlay: () -> Unit,
    onDelete: () -> Unit,
    canRemoveAudio: Boolean,
    canDownloadAgain: Boolean,
    onRemoveAudio: () -> Unit,
    onDownloadAgain: () -> Unit,
) {
    var menu by remember { mutableStateOf(false) }
    Column(
        Modifier
            .fillMaxWidth()
            .background(Brush.verticalGradient(listOf(tint, MaterialTheme.colorScheme.background)))
            .statusBarsPadding()
            .padding(horizontal = 16.dp),
    ) {
        Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
            IconButton(onClick = onBack) { Icon(Icons.Filled.ArrowBack, contentDescription = "Back") }
            Spacer(Modifier.weight(1f))
            Box {
                IconButton(onClick = { menu = true }) { Icon(Icons.Filled.MoreVert, contentDescription = "More") }
                DropdownMenu(expanded = menu, onDismissRequest = { menu = false }) {
                    if (canRemoveAudio) {
                        DropdownMenuItem(
                            text = { Text("Remove audio from phone") },
                            leadingIcon = { Icon(Icons.Filled.DeleteSweep, contentDescription = null) },
                            onClick = { menu = false; onRemoveAudio() },
                        )
                    }
                    if (canDownloadAgain) {
                        DropdownMenuItem(
                            text = { Text("Download removed chapters") },
                            leadingIcon = { Icon(Icons.Filled.Download, contentDescription = null) },
                            onClick = { menu = false; onDownloadAgain() },
                        )
                    }
                    DropdownMenuItem(
                        text = { Text("Remove book") },
                        leadingIcon = { Icon(Icons.Filled.Delete, contentDescription = null) },
                        onClick = { menu = false; onDelete() },
                    )
                }
            }
        }
        Cover(
            cover, book.title, RoundedCornerShape(6.dp),
            Modifier
                .align(Alignment.CenterHorizontally)
                .width(200.dp)
                .height(300.dp)
                .shadow(24.dp, RoundedCornerShape(6.dp)),
        )
        Spacer(Modifier.height(20.dp))
        Text(book.title, style = MaterialTheme.typography.headlineSmall, fontWeight = FontWeight.Bold)
        Text(book.author, style = MaterialTheme.typography.bodyMedium, color = Muted)
        Spacer(Modifier.height(4.dp))
        val meta = buildList {
            if (book.chaptersReady < book.chaptersTotal) add("${book.chaptersReady} of ${book.chaptersTotal} chapters ready")
            else add("${book.chaptersTotal} chapters")
            formatLength(book.durationReady).takeIf { it.isNotEmpty() }?.let { add(it) }
            if (book.chaptersReady > 0) {
                add(if (onPhone >= book.chaptersReady) "all on your phone" else "$onPhone on your phone")
            }
        }.joinToString(" · ")
        Text(meta, style = MaterialTheme.typography.bodySmall, color = Muted)
        if (book.status == "failed") {
            Text("Narration stopped: ${book.error ?: "unknown error"}", color = MaterialTheme.colorScheme.error,
                style = MaterialTheme.typography.bodySmall)
        }
        Row(Modifier.fillMaxWidth().padding(vertical = 12.dp), verticalAlignment = Alignment.CenterVertically) {
            Column(Modifier.weight(1f)) {
                if (!book.isFinished && !book.offline) {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        CircularProgressIndicator(Modifier.size(14.dp), strokeWidth = 2.dp)
                        Spacer(Modifier.width(8.dp))
                        Text(statusLabel(book.status), style = MaterialTheme.typography.labelMedium, color = Muted)
                    }
                }
                if (resumeChapter != null) {
                    Text("Resume chapter $resumeChapter", style = MaterialTheme.typography.labelMedium, color = Muted)
                }
            }
            FilledIconButton(
                onClick = onPlay,
                enabled = book.chaptersReady > 0,
                modifier = Modifier.size(60.dp),
                shape = CircleShape,
                colors = IconButtonDefaults.filledIconButtonColors(containerColor = Accent, contentColor = Color.Black),
            ) {
                Icon(if (isPlaying) Icons.Filled.Pause else Icons.Filled.PlayArrow,
                    contentDescription = if (isPlaying) "Pause" else "Play", modifier = Modifier.size(34.dp))
            }
        }
    }
}

@Composable
private fun ChapterRow(
    chapter: Chapter,
    isCurrent: Boolean,
    downloaded: Boolean,
    removed: Boolean,
    onClick: () -> Unit,
    onRemove: () -> Unit,
    onDownloadAgain: () -> Unit,
) {
    var menu by remember { mutableStateOf(false) }
    val alpha = if (chapter.isReady) 1f else 0.45f
    Row(
        Modifier
            .fillMaxWidth()
            .clickable(enabled = chapter.isReady, onClick = onClick)
            .padding(horizontal = 16.dp, vertical = 10.dp),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(14.dp),
    ) {
        Box(Modifier.width(28.dp), contentAlignment = Alignment.Center) {
            if (isCurrent) {
                Icon(Icons.Filled.GraphicEq, contentDescription = "Playing", tint = Accent)
            } else {
                Text("${chapter.index}", color = Muted.copy(alpha = alpha), textAlign = TextAlign.Center)
            }
        }
        Column(Modifier.weight(1f)) {
            Text(
                chapter.title,
                color = (if (isCurrent) Accent else Color.White).copy(alpha = alpha),
                fontWeight = if (isCurrent) FontWeight.SemiBold else FontWeight.Normal,
                maxLines = 1,
                overflow = TextOverflow.Ellipsis,
            )
            val sub = when {
                chapter.isReady && downloaded -> formatLength(chapter.duration ?: 0.0)
                chapter.isReady && removed -> formatLength(chapter.duration ?: 0.0) + " · not on phone, streams"
                chapter.isReady -> formatLength(chapter.duration ?: 0.0) + " · downloading"
                chapter.status == "narrating" -> "Narrating now…"
                else -> "Not ready yet"
            }
            Text(sub, style = MaterialTheme.typography.bodySmall, color = Muted.copy(alpha = alpha))
        }
        if (downloaded) {
            Icon(Icons.Filled.DownloadDone, contentDescription = "On your phone", tint = Accent,
                modifier = Modifier.size(18.dp))
        }
        // Remove a chapter's audio by hand, or bring a removed one back. Not for the chapter playing now.
        val canRemove = downloaded && !isCurrent
        if (canRemove || removed) {
            Box {
                IconButton(onClick = { menu = true }, modifier = Modifier.size(32.dp)) {
                    Icon(Icons.Filled.MoreVert, contentDescription = "Chapter options", tint = Muted,
                        modifier = Modifier.size(18.dp))
                }
                DropdownMenu(expanded = menu, onDismissRequest = { menu = false }) {
                    if (canRemove) {
                        DropdownMenuItem(
                            text = { Text("Remove from phone") },
                            leadingIcon = { Icon(Icons.Filled.Delete, contentDescription = null) },
                            onClick = { menu = false; onRemove() },
                        )
                    }
                    if (removed) {
                        DropdownMenuItem(
                            text = { Text("Download again") },
                            leadingIcon = { Icon(Icons.Filled.Download, contentDescription = null) },
                            onClick = { menu = false; onDownloadAgain() },
                        )
                    }
                }
            }
        }
    }
}

/** Shown instead of "Narrating" when the server doesn't answer: we can't tell what it's doing. */
@Composable
private fun ServerUnreachable(checking: Boolean, onRetry: () -> Unit) {
    Row(
        Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 4.dp),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        Icon(Icons.Filled.CloudOff, contentDescription = null, tint = MaterialTheme.colorScheme.error)
        Column(Modifier.weight(1f)) {
            Text("Can't reach your server", style = MaterialTheme.typography.bodyMedium, fontWeight = FontWeight.SemiBold)
            Text("Narration shows here again once it answers. Chapters on your phone still play.",
                style = MaterialTheme.typography.bodySmall, color = Muted)
        }
        TextButton(onClick = onRetry, enabled = !checking) { Text(if (checking) "Checking…" else "Try again") }
    }
}
