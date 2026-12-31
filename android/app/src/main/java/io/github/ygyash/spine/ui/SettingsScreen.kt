package io.github.ygyash.spine.ui

import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.ArrowBack
import androidx.compose.material3.Button
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.material3.TopAppBar
import androidx.compose.material3.TopAppBarDefaults
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.launch

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun SettingsScreen(vm: AppViewModel, onBack: () -> Unit) {
    var url by remember { mutableStateOf(vm.prefs.serverUrl) }
    var token by remember { mutableStateOf(vm.prefs.token) }
    var result by remember { mutableStateOf<String?>(null) }
    var testing by remember { mutableStateOf(false) }
    var wifiOnly by remember { mutableStateOf(vm.prefs.wifiOnly) }
    var clearAfterPlaying by remember { mutableStateOf(vm.prefs.clearAfterPlaying) }
    val scope = rememberCoroutineScope()

    Scaffold(
        topBar = {
            TopAppBar(
                title = { Text("Settings") },
                navigationIcon = { IconButton(onClick = onBack) { Icon(Icons.Filled.ArrowBack, contentDescription = "Back") } },
                colors = TopAppBarDefaults.topAppBarColors(containerColor = MaterialTheme.colorScheme.background),
            )
        },
    ) { padding ->
        Column(Modifier.padding(padding).padding(16.dp).fillMaxSize()) {
            Text("Audiobook server", style = MaterialTheme.typography.titleMedium)
            Spacer(Modifier.height(4.dp))
            Text("The address of the machine running epub-audiobook serve, for example http://192.168.1.20:8750 at home, " +
                "or its Tailscale or tunnel address when you're out.", color = Muted, style = MaterialTheme.typography.bodySmall)
            Spacer(Modifier.height(12.dp))
            OutlinedTextField(
                value = url, onValueChange = { url = it }, label = { Text("Server address") }, singleLine = true,
                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Uri), modifier = Modifier.fillMaxWidth(),
            )
            Spacer(Modifier.height(8.dp))
            OutlinedTextField(
                value = token, onValueChange = { token = it }, label = { Text("Token (AUDIOBOOK_TOKEN)") }, singleLine = true,
                visualTransformation = PasswordVisualTransformation(),
                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Password), modifier = Modifier.fillMaxWidth(),
            )
            Spacer(Modifier.height(16.dp))
            Row {
                OutlinedButton(enabled = !testing, onClick = {
                    testing = true
                    scope.launch {
                        result = vm.testConnection(url, token)
                        testing = false
                    }
                }) { Text(if (testing) "Checking…" else "Test connection") }
                Spacer(Modifier.width(12.dp))
                Button(onClick = { vm.saveSettings(url, token); onBack() }) { Text("Save") }
            }
            result?.let {
                Spacer(Modifier.height(12.dp))
                Text(it)
            }
            Spacer(Modifier.height(28.dp))
            Text("Downloads", style = MaterialTheme.typography.titleMedium)
            Spacer(Modifier.height(4.dp))
            Text("Finished chapters download to this phone automatically and play from there, also offline.",
                color = Muted, style = MaterialTheme.typography.bodySmall)
            Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.fillMaxWidth().padding(top = 8.dp)) {
                Text("Download only on Wi-Fi", modifier = Modifier.weight(1f))
                Switch(checked = wifiOnly, onCheckedChange = { wifiOnly = it; vm.setWifiOnly(it) })
            }
            Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.fillMaxWidth().padding(top = 8.dp)) {
                Column(Modifier.weight(1f)) {
                    Text("Remove chapters after listening")
                    Text("A chapter's audio leaves the phone once it has played to the end. Playing it again streams it.",
                        color = Muted, style = MaterialTheme.typography.bodySmall)
                }
                Switch(checked = clearAfterPlaying, onCheckedChange = { clearAfterPlaying = it; vm.setClearAfterPlaying(it) })
            }
            val usedMb = vm.library.bytesUsed() / 1_000_000
            Text("Using $usedMb MB on this phone", color = Muted, style = MaterialTheme.typography.bodySmall)
        }
    }
}
