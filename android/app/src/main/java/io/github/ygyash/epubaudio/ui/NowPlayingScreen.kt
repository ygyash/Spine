package io.github.ygyash.epubaudio.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Bedtime
import androidx.compose.material.icons.filled.Forward30
import androidx.compose.material.icons.filled.KeyboardArrowDown
import androidx.compose.material.icons.filled.Pause
import androidx.compose.material.icons.filled.PlayArrow
import androidx.compose.material.icons.filled.Replay10
import androidx.compose.material.icons.filled.SkipNext
import androidx.compose.material.icons.filled.SkipPrevious
import androidx.compose.material3.AssistChip
import androidx.compose.material3.AssistChipDefaults
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.FilledIconButton
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.IconButtonDefaults
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Slider
import androidx.compose.material3.SliderDefaults
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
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
import io.github.ygyash.epubaudio.playback.PlaybackService

private val SPEEDS = listOf(0.8f, 1.0f, 1.1f, 1.25f, 1.5f, 1.75f, 2.0f)

@Composable
fun NowPlayingScreen(player: PlayerConnection, coverFor: (String) -> String?, onClose: () -> Unit) {
    val s by player.state.collectAsStateWithLifecycle()
    val cover = s.bookId?.let(coverFor)
    val tint = rememberCoverColor(cover)
    var dragging by remember { mutableStateOf<Float?>(null) }
    var sleepMenu by remember { mutableStateOf(false) }

    Column(
        Modifier
            .fillMaxSize()
            .background(Brush.verticalGradient(listOf(tint, MaterialTheme.colorScheme.background)))
            .statusBarsPadding()
            .navigationBarsPadding()
            .padding(horizontal = 24.dp),
    ) {
        Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
            IconButton(onClick = onClose) { Icon(Icons.Filled.KeyboardArrowDown, contentDescription = "Close player") }
            Column(Modifier.weight(1f), horizontalAlignment = Alignment.CenterHorizontally) {
                Text("PLAYING FROM", style = MaterialTheme.typography.labelSmall, color = Muted)
                Text(s.bookTitle, style = MaterialTheme.typography.labelLarge, fontWeight = FontWeight.Bold,
                    maxLines = 1, overflow = TextOverflow.Ellipsis)
            }
            Spacer(Modifier.size(48.dp))
        }
        Spacer(Modifier.weight(0.6f))
        Cover(
            cover, s.bookTitle, RoundedCornerShape(8.dp),
            Modifier.fillMaxWidth().aspectRatio(1f).shadow(32.dp, RoundedCornerShape(8.dp)),
        )
        Spacer(Modifier.weight(0.6f))
        Text(s.chapterTitle.ifEmpty { "Nothing playing" }, style = MaterialTheme.typography.headlineSmall,
            fontWeight = FontWeight.Bold, maxLines = 2, overflow = TextOverflow.Ellipsis)
        Text(s.bookTitle, color = Muted, maxLines = 1, overflow = TextOverflow.Ellipsis)
        Spacer(Modifier.height(16.dp))

        val duration = s.durationMs.coerceAtLeast(1)
        val shown = dragging ?: (s.positionMs.toFloat() / duration)
        Slider(
            value = shown.coerceIn(0f, 1f),
            onValueChange = { dragging = it },
            onValueChangeFinished = {
                dragging?.let { player.seekTo((it * duration).toLong()) }
                dragging = null
            },
            colors = SliderDefaults.colors(thumbColor = Color.White, activeTrackColor = Color.White,
                inactiveTrackColor = Color.White.copy(alpha = 0.25f)),
        )
        Row(Modifier.fillMaxWidth()) {
            Text(formatClock((shown * duration).toLong()), style = MaterialTheme.typography.labelSmall, color = Muted)
            Spacer(Modifier.weight(1f))
            Text("-" + formatClock(duration - (shown * duration).toLong()), style = MaterialTheme.typography.labelSmall,
                color = Muted)
        }
        Spacer(Modifier.height(8.dp))
        Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween,
            verticalAlignment = Alignment.CenterVertically) {
            IconButton(onClick = { player.previous() }) {
                Icon(Icons.Filled.SkipPrevious, contentDescription = "Previous chapter", modifier = Modifier.size(32.dp))
            }
            IconButton(onClick = { player.back() }) {
                Icon(Icons.Filled.Replay10, contentDescription = "Back 10 seconds", modifier = Modifier.size(32.dp))
            }
            FilledIconButton(
                onClick = player::togglePlay,
                modifier = Modifier.size(72.dp),
                shape = CircleShape,
                colors = IconButtonDefaults.filledIconButtonColors(containerColor = Color.White, contentColor = Color.Black),
            ) {
                Icon(if (s.isPlaying) Icons.Filled.Pause else Icons.Filled.PlayArrow,
                    contentDescription = if (s.isPlaying) "Pause" else "Play", modifier = Modifier.size(40.dp))
            }
            IconButton(onClick = { player.forward() }) {
                Icon(Icons.Filled.Forward30, contentDescription = "Forward 30 seconds", modifier = Modifier.size(32.dp))
            }
            IconButton(onClick = { player.next() }, enabled = s.hasNext) {
                Icon(Icons.Filled.SkipNext, contentDescription = "Next chapter", modifier = Modifier.size(32.dp))
            }
        }
        Spacer(Modifier.height(16.dp))
        Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween) {
            AssistChip(
                onClick = {
                    val i = SPEEDS.indexOfFirst { kotlin.math.abs(it - s.speed) < 0.01f }
                    player.setSpeed(SPEEDS[(i + 1) % SPEEDS.size])
                },
                label = { Text("${trim(s.speed)}×", textAlign = TextAlign.Center) },
                colors = AssistChipDefaults.assistChipColors(labelColor = Color.White),
            )
            Box {
                AssistChip(
                    onClick = { sleepMenu = true },
                    label = { Text(s.sleepLabel ?: "Sleep timer") },
                    leadingIcon = { Icon(Icons.Filled.Bedtime, contentDescription = null) },
                    colors = AssistChipDefaults.assistChipColors(labelColor = Color.White, leadingIconContentColor = Color.White),
                )
                DropdownMenu(expanded = sleepMenu, onDismissRequest = { sleepMenu = false }) {
                    listOf(15, 30, 45, 60).forEach { m ->
                        DropdownMenuItem(text = { Text("$m minutes") }, onClick = { sleepMenu = false; player.sleep(m) })
                    }
                    DropdownMenuItem(text = { Text("End of chapter") },
                        onClick = { sleepMenu = false; player.sleep(PlaybackService.SLEEP_END_OF_CHAPTER) })
                    DropdownMenuItem(text = { Text("Off") }, onClick = { sleepMenu = false; player.sleep(0) })
                }
            }
        }
        Spacer(Modifier.weight(0.4f))
    }
}

private fun trim(speed: Float): String {
    val s = String.format(java.util.Locale.US, "%.2f", speed).trimEnd('0').trimEnd('.')
    return if (s.contains('.')) s else "$s.0"
}
