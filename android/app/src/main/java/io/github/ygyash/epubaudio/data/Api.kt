package io.github.ygyash.epubaudio.data

import android.content.ContentResolver
import android.content.Context
import android.net.Uri
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.MultipartBody
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody
import okhttp3.Response
import okio.BufferedSink
import okio.source
import java.io.IOException
import java.net.URLEncoder
import java.util.concurrent.TimeUnit

class ApiException(val code: Int, message: String) : IOException(message)

/** Talks to the epub-audiobook service. The token is added to every request. */
class Api private constructor(private val prefs: Prefs) {
    val json = Json { ignoreUnknownKeys = true }

    val client: OkHttpClient = OkHttpClient.Builder()
        .connectTimeout(15, TimeUnit.SECONDS)
        .readTimeout(60, TimeUnit.SECONDS)
        .writeTimeout(10, TimeUnit.MINUTES)
        .addInterceptor { chain ->
            val token = prefs.token
            val request = if (token.isNotBlank()) {
                chain.request().newBuilder().header("Authorization", "Bearer $token").build()
            } else {
                chain.request()
            }
            chain.proceed(request)
        }
        .build()

    private fun url(path: String): String {
        val base = prefs.serverUrl
        if (base.isBlank()) throw ApiException(0, "Add your server address in Settings first.")
        return base + path
    }

    private fun check(response: Response): String {
        val body = response.body?.string().orEmpty()
        if (!response.isSuccessful) {
            val detail = runCatching {
                json.parseToJsonElement(body).jsonObject["detail"]?.jsonPrimitive?.content
            }.getOrNull()
            val msg = when (response.code) {
                401 -> "The server didn't accept the token. Check it in Settings."
                else -> detail ?: "Server error ${response.code}"
            }
            throw ApiException(response.code, msg)
        }
        return body
    }

    private suspend fun getText(path: String): String = withContext(Dispatchers.IO) {
        client.newCall(Request.Builder().url(url(path)).build()).execute().use { check(it) }
    }

    suspend fun health(): Health = json.decodeFromString(getText("/api/health"))

    suspend fun books(): List<BookSummary> = json.decodeFromString(getText("/api/books"))

    suspend fun book(id: String): BookDetail = json.decodeFromString(getText("/api/books/$id"))

    suspend fun delete(id: String) = withContext(Dispatchers.IO) {
        client.newCall(Request.Builder().url(url("/api/books/$id")).delete().build()).execute().use { check(it) }
        Unit
    }

    suspend fun upload(resolver: ContentResolver, uri: Uri, fileName: String): BookSummary =
        withContext(Dispatchers.IO) {
            val body = object : RequestBody() {
                override fun contentType() = "application/epub+zip".toMediaType()
                override fun writeTo(sink: BufferedSink) {
                    val input = resolver.openInputStream(uri) ?: throw IOException("Couldn't open that file")
                    input.source().use { sink.writeAll(it) }
                }
            }
            val form = MultipartBody.Builder()
                .setType(MultipartBody.FORM)
                .addFormDataPart("file", fileName, body)
                .build()
            val text = client.newCall(Request.Builder().url(url("/api/books")).post(form).build())
                .execute().use { check(it) }
            json.decodeFromString<BookSummary>(text)
        }

    fun coverUrl(id: String): String =
        "${prefs.serverUrl}/api/books/$id/cover?token=${URLEncoder.encode(prefs.token, "UTF-8")}"

    fun audioUrl(id: String, index: Int): String = "${prefs.serverUrl}/api/books/$id/chapters/$index/audio"

    companion object {
        @Volatile
        private var instance: Api? = null

        fun get(context: Context): Api =
            instance ?: synchronized(this) {
                instance ?: Api(Prefs.get(context)).also { instance = it }
            }
    }
}
