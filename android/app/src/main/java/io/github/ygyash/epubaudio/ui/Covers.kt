package io.github.ygyash.epubaudio.ui

import android.graphics.drawable.BitmapDrawable
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.MenuBook
import androidx.compose.material3.Icon
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Shape
import androidx.compose.ui.graphics.toArgb
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import androidx.palette.graphics.Palette
import coil.compose.SubcomposeAsyncImage
import coil.imageLoader
import coil.request.ImageRequest
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext

/** Book cover, or a warm placeholder when the EPUB has none. */
@Composable
fun Cover(url: String?, title: String, shape: Shape, modifier: Modifier = Modifier) {
    Box(modifier.clip(shape)) {
        if (url == null) {
            Placeholder(title)
        } else {
            SubcomposeAsyncImage(
                model = url,
                contentDescription = title,
                contentScale = ContentScale.Crop,
                modifier = Modifier.fillMaxSize(),
                error = { Placeholder(title) },
                loading = { Placeholder(title) },
            )
        }
    }
}

@Composable
private fun Placeholder(title: String) {
    val hue = (title.hashCode() and 0xFF) / 255f * 360f
    val top = Color.hsv(hue, 0.45f, 0.45f)
    Box(
        Modifier
            .fillMaxSize()
            .background(Brush.verticalGradient(listOf(top, CardColor))),
        contentAlignment = Alignment.Center,
    ) {
        Icon(Icons.Filled.MenuBook, contentDescription = null, tint = Color.White.copy(alpha = 0.7f),
            modifier = Modifier.padding(16.dp))
    }
}

/** A dark colour taken from the cover, for the gradient behind book and player screens. */
@Composable
fun rememberCoverColor(url: String?, fallback: Color = Color(0xFF3A2A22)): Color {
    val context = LocalContext.current
    var color by remember(url) { mutableStateOf(fallback) }
    LaunchedEffect(url) {
        if (url == null) return@LaunchedEffect
        val request = ImageRequest.Builder(context).data(url).allowHardware(false).build()
        val bitmap = (context.imageLoader.execute(request).drawable as? BitmapDrawable)?.bitmap ?: return@LaunchedEffect
        val argb = withContext(Dispatchers.Default) {
            val palette = Palette.from(bitmap).generate()
            palette.getDarkVibrantColor(palette.getDarkMutedColor(palette.getDominantColor(fallback.toArgb())))
        }
        color = Color(argb)
    }
    return color
}
