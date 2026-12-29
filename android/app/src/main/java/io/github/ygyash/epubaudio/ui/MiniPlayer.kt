package io.github.ygyash.epubaudio.ui

import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Pause
import androidx.compose.material.icons.filled.PlayArrow
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle

/** The bar above the navigation area that shows what's playing, like a music app. */
@Composable
fun MiniPlayer(player: PlayerConnection, coverFor: (String) -> String?, onOpen: () -> Unit) {
    val s by player.state.collectAsStateWithLifecycle()
    if (s.mediaId == null) return
    Surface(color = Color(0xFF2A2A2A), modifier = Modifier.navigationBarsPadding().padding(8.dp),
        shape = RoundedCornerShape(8.dp)) {
        Column {
            Row(
                Modifier.fillMaxWidth().clickable(onClick = onOpen).padding(8.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Cover(s.bookId?.let(coverFor), s.bookTitle, RoundedCornerShape(4.dp), Modifier.size(44.dp))
                Spacer(Modifier.width(12.dp))
                Column(Modifier.weight(1f)) {
                    Text(s.chapterTitle, fontWeight = FontWeight.SemiBold, maxLines = 1, overflow = TextOverflow.Ellipsis,
                        style = MaterialTheme.typography.bodyMedium)
                    Text(s.bookTitle, color = Muted, maxLines = 1, overflow = TextOverflow.Ellipsis,
                        style = MaterialTheme.typography.bodySmall)
                }
                IconButton(onClick = player::togglePlay) {
                    Icon(if (s.isPlaying) Icons.Filled.Pause else Icons.Filled.PlayArrow,
                        contentDescription = if (s.isPlaying) "Pause" else "Play")
                }
            }
            LinearProgressIndicator(
                progress = { if (s.durationMs > 0) s.positionMs / s.durationMs.toFloat() else 0f },
                modifier = Modifier.fillMaxWidth().padding(start = 8.dp, end = 8.dp, bottom = 2.dp).height(2.dp),
                color = Color.White,
                trackColor = Color.White.copy(alpha = 0.2f),
            )
        }
    }
}
