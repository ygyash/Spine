package io.github.ygyash.spine.data

import android.content.Context
import androidx.work.Constraints
import androidx.work.CoroutineWorker
import androidx.work.ExistingPeriodicWorkPolicy
import androidx.work.ExistingWorkPolicy
import androidx.work.NetworkType
import androidx.work.OneTimeWorkRequestBuilder
import androidx.work.PeriodicWorkRequestBuilder
import androidx.work.WorkManager
import androidx.work.WorkerParameters
import java.util.concurrent.TimeUnit

/** Downloads every chapter the server has finished that isn't on the phone yet. Runs in the background. */
class SyncWorker(context: Context, params: WorkerParameters) : CoroutineWorker(context, params) {
    override suspend fun doWork(): Result {
        val ctx = applicationContext
        if (!Prefs.get(ctx).isConfigured) return Result.success()
        val library = Library.get(ctx)
        val books = try {
            Api.get(ctx).books().also { library.saveBooks(it) }
        } catch (e: Exception) {
            return Result.retry()
        }
        var failed = false
        for (book in books) {
            if (book.chaptersReady == 0) continue
            val have = library.downloaded(book.id) + library.cleared(book.id)
            if (have.size >= book.chaptersReady) continue
            val detail = try {
                library.book(book.id)
            } catch (e: Exception) {
                failed = true
                continue
            }
            for (chapter in detail.chapters.filter { it.isReady && it.index !in have }) {
                if (isStopped) return Result.retry()
                if (!library.download(book.id, chapter.index)) failed = true
            }
        }
        return if (failed) Result.retry() else Result.success()
    }

    companion object {
        private fun constraints(context: Context) = Constraints.Builder()
            .setRequiredNetworkType(if (Prefs.get(context).wifiOnly) NetworkType.UNMETERED else NetworkType.CONNECTED)
            .setRequiresStorageNotLow(true)
            .build()

        /** Check for new chapters now (no-op if a check is already running). */
        fun runNow(context: Context) {
            WorkManager.getInstance(context).enqueueUniqueWork(
                "spine-sync-now",
                ExistingWorkPolicy.KEEP,
                OneTimeWorkRequestBuilder<SyncWorker>().setConstraints(constraints(context)).build(),
            )
        }

        /** Keep checking every 15 minutes even when the app is closed. */
        fun schedule(context: Context) {
            WorkManager.getInstance(context).enqueueUniquePeriodicWork(
                "spine-sync",
                ExistingPeriodicWorkPolicy.UPDATE,
                PeriodicWorkRequestBuilder<SyncWorker>(15, TimeUnit.MINUTES).setConstraints(constraints(context)).build(),
            )
        }
    }
}
