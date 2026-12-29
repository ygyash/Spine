package io.github.ygyash.spine.playback

import android.content.Context
import android.os.Bundle
import androidx.media3.common.MediaItem
import androidx.media3.common.MediaMetadata
import androidx.media3.common.MimeTypes
import androidx.media3.session.MediaConstants
import android.net.Uri
import io.github.ygyash.spine.data.Api
import io.github.ygyash.spine.data.Library
import io.github.ygyash.spine.data.BookDetail
import io.github.ygyash.spine.data.BookSummary
import io.github.ygyash.spine.data.Chapter

/** Media IDs: "root", "book:<id>", "chapter:<bookId>:<index>". Shared by the app UI and Android Auto. */
object Catalog {
    const val ROOT = "root"

    fun bookMediaId(bookId: String) = "book:$bookId"
    fun chapterMediaId(bookId: String, index: Int) = "chapter:$bookId:$index"

    fun parseBook(mediaId: String): String? =
        mediaId.removePrefix("book:").takeIf { mediaId.startsWith("book:") && it.isNotEmpty() }

    fun parseChapter(mediaId: String): Pair<String, Int>? {
        if (!mediaId.startsWith("chapter:")) return null
        val parts = mediaId.split(":")
        if (parts.size != 3) return null
        val index = parts[2].toIntOrNull() ?: return null
        return parts[1] to index
    }

    fun rootItem(): MediaItem {
        val extras = Bundle().apply {
            putInt(MediaConstants.EXTRAS_KEY_CONTENT_STYLE_BROWSABLE, MediaConstants.EXTRAS_VALUE_CONTENT_STYLE_GRID_ITEM)
            putInt(MediaConstants.EXTRAS_KEY_CONTENT_STYLE_PLAYABLE, MediaConstants.EXTRAS_VALUE_CONTENT_STYLE_LIST_ITEM)
        }
        return MediaItem.Builder()
            .setMediaId(ROOT)
            .setMediaMetadata(
                MediaMetadata.Builder()
                    .setTitle("Audiobooks")
                    .setIsBrowsable(true)
                    .setIsPlayable(false)
                    .setMediaType(MediaMetadata.MEDIA_TYPE_FOLDER_AUDIO_BOOKS)
                    .setExtras(extras)
                    .build()
            )
            .build()
    }

    fun bookItem(context: Context, book: BookSummary): MediaItem {
        val subtitle = if (book.chaptersReady < book.chaptersTotal) {
            "${book.chaptersReady} of ${book.chaptersTotal} chapters ready"
        } else {
            book.author
        }
        val meta = MediaMetadata.Builder()
            .setTitle(book.title)
            .setArtist(book.author)
            .setSubtitle(subtitle)
            .setIsBrowsable(true)
            .setIsPlayable(false)
            .setMediaType(MediaMetadata.MEDIA_TYPE_AUDIO_BOOK)
        if (book.hasCover) meta.setArtworkUri(ArtworkProvider.uri(context, book.id))
        return MediaItem.Builder().setMediaId(bookMediaId(book.id)).setMediaMetadata(meta.build()).build()
    }

    /** Plays the copy on the phone; only a chapter that hasn't finished downloading yet comes from the server. */
    fun chapterItem(context: Context, api: Api, book: BookDetail, chapter: Chapter): MediaItem {
        val library = Library.get(context)
        val source: Uri = if (library.isDownloaded(book.id, chapter.index)) {
            Uri.fromFile(library.audioFile(book.id, chapter.index))
        } else {
            Uri.parse(api.audioUrl(book.id, chapter.index))
        }
        val meta = MediaMetadata.Builder()
            .setTitle(chapter.title)
            .setDisplayTitle(chapter.title)
            .setSubtitle(book.title)
            .setArtist(book.author)
            .setAlbumTitle(book.title)
            .setAlbumArtist(book.author)
            .setTrackNumber(chapter.index)
            .setTotalTrackCount(book.chaptersTotal)
            .setIsBrowsable(false)
            .setIsPlayable(true)
            .setMediaType(MediaMetadata.MEDIA_TYPE_AUDIO_BOOK_CHAPTER)
        if (book.hasCover) meta.setArtworkUri(ArtworkProvider.uri(context, book.id))
        return MediaItem.Builder()
            .setMediaId(chapterMediaId(book.id, chapter.index))
            .setUri(source)
            .setMimeType(MimeTypes.AUDIO_MPEG)
            .setMediaMetadata(meta.build())
            .build()
    }
}
