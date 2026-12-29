package io.github.ygyash.epubaudio.data

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable

@Serializable
data class BookSummary(
    val id: String,
    val title: String,
    val author: String = "",
    val status: String = "queued",
    val error: String? = null,
    val created: Double = 0.0,
    @SerialName("has_cover") val hasCover: Boolean = false,
    @SerialName("chapters_total") val chaptersTotal: Int = 0,
    @SerialName("chapters_ready") val chaptersReady: Int = 0,
    @SerialName("duration_ready") val durationReady: Double = 0.0,
) {
    val isFinished: Boolean get() = status == "ready" || status == "failed"
}

@Serializable
data class Chapter(
    val index: Int,
    val title: String,
    val words: Int = 0,
    val status: String = "queued",
    val duration: Double? = null,
) {
    val isReady: Boolean get() = status == "ready"
}

@Serializable
data class BookDetail(
    val id: String,
    val title: String,
    val author: String = "",
    val status: String = "queued",
    val error: String? = null,
    @SerialName("has_cover") val hasCover: Boolean = false,
    @SerialName("chapters_total") val chaptersTotal: Int = 0,
    @SerialName("chapters_ready") val chaptersReady: Int = 0,
    @SerialName("duration_ready") val durationReady: Double = 0.0,
    @SerialName("has_m4b") val hasM4b: Boolean = false,
    val chapters: List<Chapter> = emptyList(),
) {
    val isFinished: Boolean get() = status == "ready" || status == "failed"
}

@Serializable
data class Health(val ok: Boolean = false, val engine: String = "", val director: String = "")
