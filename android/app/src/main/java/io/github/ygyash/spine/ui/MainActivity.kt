package io.github.ygyash.spine.ui

import android.Manifest
import android.content.Intent
import android.content.pm.PackageManager
import android.net.Uri
import android.os.Build
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.activity.viewModels
import androidx.compose.material3.SnackbarHost
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Surface
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.remember
import androidx.compose.ui.Modifier
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.ui.Alignment
import androidx.core.content.ContextCompat
import androidx.core.content.IntentCompat
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.navigation.compose.NavHost
import androidx.navigation.compose.composable
import androidx.navigation.compose.rememberNavController
import io.github.ygyash.spine.data.SyncWorker

class MainActivity : ComponentActivity() {
    private val vm: AppViewModel by viewModels()
    private lateinit var player: PlayerConnection

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        player = PlayerConnection(this)
        SyncWorker.schedule(this)
        SyncWorker.runNow(this)
        if (savedInstanceState == null) handleIntent(intent)
        if (Build.VERSION.SDK_INT >= 33 &&
            ContextCompat.checkSelfPermission(this, Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED
        ) {
            requestPermissions(arrayOf(Manifest.permission.POST_NOTIFICATIONS), 1)
        }
        setContent {
            AppTheme {
                Surface { AppRoot(vm, player) }
            }
        }
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        handleIntent(intent)
    }

    /** An EPUB opened from Files, a download or a share sheet gets uploaded straight away. */
    private fun handleIntent(intent: Intent?) {
        val uri: Uri? = when (intent?.action) {
            Intent.ACTION_VIEW -> intent.data
            Intent.ACTION_SEND -> IntentCompat.getParcelableExtra(intent, Intent.EXTRA_STREAM, Uri::class.java)
            else -> null
        }
        if (uri != null) vm.upload(uri)
    }

    override fun onDestroy() {
        player.release()
        super.onDestroy()
    }
}

@Composable
fun AppRoot(vm: AppViewModel, player: PlayerConnection) {
    val nav = rememberNavController()
    val upload by vm.upload.collectAsStateWithLifecycle()
    val books by vm.books.collectAsStateWithLifecycle()
    val snackbar = remember { SnackbarHostState() }
    val coverFor: (String) -> String? = { id -> books.firstOrNull { it.id == id }?.let { vm.coverUrl(it) } }

    LaunchedEffect(upload) {
        val done = upload as? UploadState.Done ?: return@LaunchedEffect
        vm.clearUpload()
        nav.navigate("book/${done.bookId}")
        snackbar.showSnackbar("\"${done.title}\" is on its way. Chapters appear as they're narrated.")
    }

    val mini: @Composable () -> Unit = { MiniPlayer(player, coverFor) { nav.navigate("player") } }

    Box(Modifier.fillMaxSize()) {
        NavHost(navController = nav, startDestination = "library") {
            composable("library") {
                LibraryScreen(
                    vm = vm,
                    bottomBar = mini,
                    onOpenBook = { nav.navigate("book/$it") },
                    onOpenSettings = { nav.navigate("settings") },
                )
            }
            composable("book/{id}") { entry ->
                val id = entry.arguments?.getString("id").orEmpty()
                BookScreen(id, vm, player, bottomBar = mini, onBack = { nav.popBackStack() })
            }
            composable("player") {
                NowPlayingScreen(player, coverFor, onClose = { nav.popBackStack() })
            }
            composable("settings") {
                SettingsScreen(vm, onBack = { nav.popBackStack() })
            }
        }
        SnackbarHost(snackbar, Modifier.align(Alignment.BottomCenter).navigationBarsPadding())
    }
}
