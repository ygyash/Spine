package io.github.ygyash.epubaudio.playback

import android.content.ContentProvider
import android.content.ContentValues
import android.content.Context
import android.database.Cursor
import android.net.Uri
import android.os.ParcelFileDescriptor
import io.github.ygyash.epubaudio.data.Api
import okhttp3.Request
import java.io.File
import java.io.FileNotFoundException

/**
 * Hands book covers to Android Auto and the media notification as content:// URIs,
 * because those hosts can't send the server token themselves.
 */
class ArtworkProvider : ContentProvider() {
    override fun onCreate(): Boolean = true

    override fun openFile(uri: Uri, mode: String): ParcelFileDescriptor {
        val ctx = context ?: throw FileNotFoundException(uri.toString())
        val id = uri.lastPathSegment?.takeIf { s -> s.isNotEmpty() && s.all { it.isLetterOrDigit() } }
            ?: throw FileNotFoundException(uri.toString())
        val file = File(ctx.cacheDir, "covers/$id.img")
        if (!file.exists() || file.length() == 0L) {
            file.parentFile?.mkdirs()
            val api = Api.get(ctx)
            runCatching {
                api.client.newCall(Request.Builder().url(api.coverUrl(id)).build()).execute().use { r ->
                    val body = r.body
                    if (r.isSuccessful && body != null) {
                        val tmp = File(file.path + ".tmp")
                        tmp.outputStream().use { out -> body.byteStream().copyTo(out) }
                        tmp.renameTo(file)
                    }
                }
            }
        }
        if (!file.exists()) throw FileNotFoundException(uri.toString())
        return ParcelFileDescriptor.open(file, ParcelFileDescriptor.MODE_READ_ONLY)
    }

    override fun getType(uri: Uri): String = "image/*"
    override fun query(uri: Uri, p: Array<out String>?, s: String?, a: Array<out String>?, o: String?): Cursor? = null
    override fun insert(uri: Uri, values: ContentValues?): Uri? = null
    override fun delete(uri: Uri, s: String?, a: Array<out String>?): Int = 0
    override fun update(uri: Uri, v: ContentValues?, s: String?, a: Array<out String>?): Int = 0

    companion object {
        fun uri(context: Context, bookId: String): Uri =
            Uri.parse("content://${context.packageName}.artwork/cover/$bookId")
    }
}
