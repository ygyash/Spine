package io.github.ygyash.spine.ui

import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.grid.GridCells
import androidx.compose.foundation.lazy.grid.GridItemSpan
import androidx.compose.foundation.lazy.grid.LazyVerticalGrid
import androidx.compose.foundation.lazy.grid.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Add
import androidx.compose.material.icons.filled.Settings
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.ExtendedFloatingActionButton
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.material3.TopAppBar
import androidx.compose.material3.TopAppBarDefaults
import androidx.compose.material3.pulltorefresh.PullToRefreshBox
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import io.github.ygyash.spine.data.BookSummary

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun LibraryScreen(
    vm: AppViewModel,
    bottomBar: @Composable () -> Unit,
    onOpenBook: (String) -> Unit,
    onOpenSettings: () -> Unit,
) {
    val books by vm.books.collectAsStateWithLifecycle()
    val error by vm.error.collectAsStateWithLifecycle()
    val refreshing by vm.refreshing.collectAsStateWithLifecycle()
    val configured by vm.configured.collectAsStateWithLifecycle()
    val upload by vm.upload.collectAsStateWithLifecycle()
    val offline by vm.offline.collectAsStateWithLifecycle()
    val picker = rememberLauncherForActivityResult(ActivityResultContracts.OpenDocument()) { uri ->
        if (uri != null) vm.upload(uri)
    }

    Scaffold(
        topBar = {
            TopAppBar(
                title = { Text("Your audiobooks", fontWeight = FontWeight.Bold) },
                actions = {
                    IconButton(onClick = onOpenSettings) { Icon(Icons.Filled.Settings, contentDescription = "Settings") }
                },
                colors = TopAppBarDefaults.topAppBarColors(containerColor = MaterialTheme.colorScheme.background),
            )
        },
        floatingActionButton = {
            if (configured) {
                ExtendedFloatingActionButton(
                    onClick = { picker.launch(arrayOf("application/epub+zip", "application/octet-stream")) },
                    icon = { Icon(Icons.Filled.Add, contentDescription = null) },
                    text = { Text("Add EPUB") },
                )
            }
        },
        bottomBar = bottomBar,
    ) { padding ->
        PullToRefreshBox(
            isRefreshing = refreshing,
            onRefresh = vm::refresh,
            modifier = Modifier.padding(padding).fillMaxSize(),
        ) {
            LazyVerticalGrid(
                columns = GridCells.Adaptive(150.dp),
                contentPadding = PaddingValues(16.dp),
                horizontalArrangement = Arrangement.spacedBy(16.dp),
                verticalArrangement = Arrangement.spacedBy(20.dp),
                modifier = Modifier.fillMaxSize(),
            ) {
                if (!configured) {
                    item(span = { GridItemSpan(maxLineSpan) }) { SetupCard(onOpenSettings) }
                }
                if (upload is UploadState.Uploading) {
                    item(span = { GridItemSpan(maxLineSpan) }) { UploadingCard((upload as UploadState.Uploading).name) }
                }
                if (upload is UploadState.Failed) {
                    item(span = { GridItemSpan(maxLineSpan) }) {
                        MessageCard((upload as UploadState.Failed).message, "Dismiss", vm::clearUpload)
                    }
                }
                if (offline) {
                    item(span = { GridItemSpan(maxLineSpan) }) {
                        Text("Offline: showing what's on your phone. Downloaded chapters still play.",
                            color = Muted, style = MaterialTheme.typography.bodySmall)
                    }
                }
                if (configured && error != null && books.isEmpty()) {
                    item(span = { GridItemSpan(maxLineSpan) }) { MessageCard(error!!, "Try again", vm::refresh) }
                }
                if (configured && books.isEmpty() && error == null) {
                    item(span = { GridItemSpan(maxLineSpan) }) {
                        Text(
                            "Open an EPUB from your files, or tap Add EPUB. Chapters show up here as they're narrated.",
                            color = Muted,
                            modifier = Modifier.padding(vertical = 32.dp),
                        )
                    }
                }
                items(books, key = { it.id }) { book ->
                    BookTile(book, vm.coverUrl(book), vm.downloaded(book.id).size, offline) { onOpenBook(book.id) }
                }
                item(span = { GridItemSpan(maxLineSpan) }) { Spacer(Modifier.height(72.dp)) }
            }
        }
    }
}

@Composable
private fun BookTile(book: BookSummary, coverUrl: String?, onPhone: Int, offline: Boolean, onClick: () -> Unit) {
    Column(Modifier.clickable(onClick = onClick)) {
        Cover(coverUrl, book.title, RoundedCornerShape(8.dp), Modifier.fillMaxWidth().aspectRatio(2f / 3f))
        Spacer(Modifier.height(8.dp))
        Text(book.title, style = MaterialTheme.typography.titleSmall, fontWeight = FontWeight.SemiBold,
            maxLines = 2, overflow = TextOverflow.Ellipsis)
        Text(book.author, style = MaterialTheme.typography.bodySmall, color = Muted, maxLines = 1,
            overflow = TextOverflow.Ellipsis)
        if (!book.isFinished) {
            Spacer(Modifier.height(6.dp))
            LinearProgressIndicator(
                progress = { if (book.chaptersTotal == 0) 0f else book.chaptersReady / book.chaptersTotal.toFloat() },
                modifier = Modifier.fillMaxWidth(),
            )
            // Offline, this is the saved list: don't claim the server is narrating.
            val label = if (offline) "Server not reachable" else statusLabel(book.status)
            Text("$label · ${book.chaptersReady}/${book.chaptersTotal}",
                style = MaterialTheme.typography.labelSmall, color = Muted)
        } else if (book.status == "failed") {
            Text("Narration failed", style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.error)
        } else if (onPhone < book.chaptersReady) {
            Text("Downloading · $onPhone/${book.chaptersReady}", style = MaterialTheme.typography.labelSmall, color = Muted)
        }
    }
}

@Composable
private fun SetupCard(onOpenSettings: () -> Unit) {
    Card(colors = CardDefaults.cardColors(containerColor = CardColor)) {
        Column(Modifier.padding(20.dp)) {
            Text("Connect your audiobook server", style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.Bold)
            Spacer(Modifier.height(6.dp))
            Text("Add the server address and token once. After that, opening any EPUB sends it there for narration.",
                color = Muted)
            Spacer(Modifier.height(12.dp))
            Button(onClick = onOpenSettings) { Text("Open settings") }
        }
    }
}

@Composable
private fun UploadingCard(name: String) {
    Card(colors = CardDefaults.cardColors(containerColor = CardColor)) {
        Box(Modifier.fillMaxWidth().padding(20.dp), contentAlignment = Alignment.CenterStart) {
            Column {
                Text("Uploading", style = MaterialTheme.typography.titleSmall, fontWeight = FontWeight.Bold)
                Text(name, color = Muted, maxLines = 1, overflow = TextOverflow.Ellipsis)
                Spacer(Modifier.height(8.dp))
                LinearProgressIndicator(Modifier.fillMaxWidth())
            }
        }
    }
}

@Composable
fun MessageCard(message: String, action: String, onAction: () -> Unit) {
    Card(colors = CardDefaults.cardColors(containerColor = CardColor)) {
        Column(Modifier.padding(16.dp)) {
            Text(message)
            Spacer(Modifier.height(8.dp))
            Button(onClick = onAction) { Text(action) }
        }
    }
}

@Composable
fun Loading() {
    Box(Modifier.fillMaxSize(), contentAlignment = Alignment.Center) { CircularProgressIndicator() }
}
