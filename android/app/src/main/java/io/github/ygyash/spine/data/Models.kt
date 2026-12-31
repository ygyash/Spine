package io.github.ygyash.spine.data

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import kotlinx.serialization.Transient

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
    /** True when the server didn't answer and this is the copy saved on the phone. Never saved or sent. */
    @Transient val offline: Boolean = false,
) {
    val isFinished: Boolean get() = status == "ready" || status == "failed"
}

@Serializable
data class Health(val ok: Boolean = false, val engine: String = "", val director: String = "")
